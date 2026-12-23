"""Tests for standalone XMPP OMEMO (TASK-26 / ticket #28 / decision-23).

Offline tests with fakes (no network), following the patterns of
``tests/test_adapter_behaviors.py``:

1. encrypted path: OMEMO used, EME tagged, result
   ``{"success": True, "encryption": "omemo"}``;
2. pre-send encryption failure: plaintext fallback with
   ``fallback_reason == "encrypt_failed"`` and the explicit TLS-only warning;
3. uncertainty after ``encrypted.send()``: no plaintext resend, result
   ``{"success": False, "encryption": "omemo", "uncertain": True, "error": ...}``;
4. dedicated per-account store path from the lowercased bare JID hash,
   distinct from the gateway's ``omemo.json``, 0o600;
5. cross-process lock: ``.lock`` file created, ``flock(LOCK_EX)`` called,
   busy lock falls back ``lock_timeout``, lock released after send;
6. ``XMPP_OMEMO_ENABLED=false``: plaintext with ``fallback_reason ==
   "omemo_disabled"``;
7. MUC/room recipient: OMEMO never attempted, plaintext by policy
   (decision-1) with ``fallback_reason == "room_plaintext"`` (decision-25),
   an explicit policy log and no TLS-fallback WARNING;
plus the remaining normalized fallback reasons (``omemo_unavailable``,
``no_recipient_bundles``, ``untrusted_device``, ``init_failed``) and the
distinct connection resource (never ``/Hermes``).

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter).
"""

import asyncio
import hashlib
import json
import logging
import os
import stat
import threading
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pytest.importorskip("slixmpp")

try:
    import adapter
except ImportError as exc:
    pytest.skip(
        f"adapter not importable in this interpreter ({exc}); run with the "
        "repo .venv python (see the Hermes core bootstrap in tests/conftest.py)",
        allow_module_level=True,
    )

from slixmpp import JID


def _run(coro):
    """Run a coroutine on a fresh event loop (no pytest-asyncio in the .venv)."""
    return asyncio.run(coro)


class FakeConfig:
    """Minimal stand-in for the gateway PlatformConfig (only ``extra`` is read)."""

    def __init__(self):
        # B2 (PR #37 review): instance attribute, not a class-level mutable.
        self.extra = {}


def _secret_lut(mapping):
    """Replacement for ``adapter._get_scoped_secret`` backed by a dict."""

    def _fake(name, default=None, *args, **kwargs):
        return mapping.get(name, default)

    return _fake


class _FakeStanza:
    """Stand-in for a slixmpp Message stanza: records fields and send()."""

    def __init__(
        self,
        client,
        mto,
        mtype,
        *,
        kind="plaintext",
        xml=None,
        raise_on_send=False,
    ):
        self._client = client
        self.mto = mto
        self.mtype = mtype
        self.kind = kind
        self.fields = {}
        self.sent = False
        self.to = None
        self.from_ = None
        self.raise_on_send = raise_on_send
        if xml is not None:
            self.xml = xml

    def __setitem__(self, key, value):
        self.fields[key] = value

    def __getitem__(self, key):
        return self.fields[key]

    def set_to(self, value):
        self.to = value

    def set_from(self, value):
        self.from_ = value

    def send(self):
        self.sent = True
        self._client.sent.append(self)
        if self.raise_on_send:
            raise RuntimeError("wire send failed")


class _FakeClient:
    """Offline stand-in for ClientXMPP for the standalone send seam."""

    def __init__(self, *args, fire_omemo_initialized=True, tls=True, **kwargs):
        self.sent = []
        self._counter = 0
        self.boundjid = JID("bot@example.com/standalone-test")
        self.handlers = {}
        self.connected = False
        self.disconnect_calls = 0
        self.make_calls = 0
        self.fire_omemo_initialized = fire_omemo_initialized
        # Finding 2: a verified TLS transport by default; tls=False simulates a
        # session_start that fired without STARTTLS.
        self.ssl_object = object() if tls else None

    def add_event_handler(self, name, handler):
        self.handlers.setdefault(name, []).append(handler)

    def connect(self, host=None, port=None):
        self.connected = True
        for handler in list(self.handlers.get("session_start", [])):
            handler(None)
        if self.fire_omemo_initialized:
            for handler in list(self.handlers.get("omemo_initialized", [])):
                handler(None)

    async def disconnect(self, wait=False):
        self.disconnect_calls += 1

    def make_message(self, mto=None, mtype=None):
        self.make_calls += 1
        return _FakeStanza(self, mto, mtype)

    def new_id(self):
        self._counter += 1
        return f"fake-id-{self._counter}"


class _FakeStorage:
    def __init__(self):
        self.save_calls = 0

    async def _save(self):
        self.save_calls += 1


class _FakeOmemo:
    """Stand-in for HermesOMEMO with selectable encryption behavior."""

    def __init__(self, mode="encrypted", exc=None, errors=(), raise_on_send=False):
        self.mode = mode
        self.exc = exc
        self.errors = errors
        self.raise_on_send = raise_on_send
        self.calls = []
        self.storage = _FakeStorage()

    async def encrypt_message(self, msg, recipient_jids, identifier):
        self.calls.append((msg, recipient_jids, identifier))
        if self.mode == "raise":
            raise self.exc or RuntimeError("encryption failed")
        if self.mode == "none":
            return None, self.errors
        client = msg._client
        encrypted = _FakeStanza(
            client,
            msg.mto,
            msg.mtype,
            kind="encrypted",
            xml=ET.Element("message"),
            raise_on_send=self.raise_on_send,
        )
        # slixmpp-omemo returns a copy of the input stanza: carry to/from over.
        if msg.to is not None:
            encrypted.set_to(msg.to)
        if msg.from_ is not None:
            encrypted.set_from(msg.from_)
        return encrypted, self.errors


class _Env:
    def __init__(self):
        self.secrets = {
            "XMPP_USER_JID": "bot@example.com",
            "XMPP_PASSWORD": "secret",
        }
        self.clients = []
        self.client_args = []
        self.register_calls = []
        self.omemo = None


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Wire fakes into the adapter module namespace and isolate HERMES_HOME."""
    state = _Env()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(state.secrets))
    monkeypatch.setattr(adapter, "_omemo_available", lambda: True)
    monkeypatch.setattr(adapter, "_STANDALONE_OMEMO_LOCK_TIMEOUT", 0.5)
    monkeypatch.setattr(adapter, "_STANDALONE_OMEMO_INIT_TIMEOUT", 0.5)

    def _client_factory(jid, password):
        state.client_args.append((jid, password))
        client = _FakeClient()
        state.clients.append(client)
        return client

    monkeypatch.setattr(adapter, "ClientXMPP", _client_factory)

    def _register(client, storage_path, allow_untrusted):
        state.register_calls.append((client, storage_path, allow_untrusted))
        return state.omemo

    monkeypatch.setattr(adapter, "_standalone_register_omemo", _register)
    return state


# --- 1. Encrypted path ------------------------------------------------------


def test_encrypted_path_omemo(env):
    env.omemo = _FakeOmemo()
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "secret hello")
    )

    assert result == {"success": True, "encryption": "omemo"}

    client = env.clients[0]
    assert len(client.sent) == 1
    stanza = client.sent[0]
    assert stanza.kind == "encrypted"
    assert stanza.sent is True
    assert stanza.to == JID("alice@example.com")
    assert stanza.from_ == client.boundjid

    eme = stanza.xml.find("{urn:xmpp:eme:0}encryption")
    assert eme is not None
    assert eme.get("namespace") == "eu.siacs.conversations.axolotl"
    assert eme.get("name") == "OMEMO"

    msg, recipient_jids, identifier = env.omemo.calls[0]
    assert recipient_jids == {JID("alice@example.com")}
    assert identifier == "alice@example.com"

    _, storage_path, allow_untrusted = env.register_calls[0]
    expected_store = adapter._standalone_omemo_store_path("bot@example.com")
    assert storage_path == expected_store
    assert storage_path.name != "omemo.json"
    assert allow_untrusted is True
    assert storage_path.exists()
    assert stat.S_IMODE(storage_path.stat().st_mode) == 0o600
    assert env.omemo.storage.save_calls >= 1

    lock_path = Path(str(storage_path) + ".lock")
    assert lock_path.exists()
    handle = _run(adapter._acquire_file_lock(lock_path, 0.2))
    assert handle is not None
    adapter._release_file_lock(handle)

    connect_jid, _password = env.client_args[0]
    assert connect_jid.startswith("bot@example.com/standalone-")
    assert not connect_jid.endswith("/Hermes")


# --- 2. Pre-send encryption failure fallback -------------------------------


def test_fallback_encrypt_failure(env, caplog):
    env.omemo = _FakeOmemo(mode="raise", exc=RuntimeError("no session"))
    with caplog.at_level(logging.WARNING):
        result = _run(
            adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
        )

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "encrypt_failed",
    }
    client = env.clients[0]
    assert len(client.sent) == 1
    assert client.sent[0].kind == "plaintext"
    assert client.sent[0].fields["body"] == "hello"
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any(
        "transport TLS seul, pas de chiffrement de bout en bout" in m for m in warnings
    )


# --- 3. Uncertainty rule (XEP-0384) ----------------------------------------


def test_uncertain_after_encrypted_send_no_plaintext(env, caplog):
    env.omemo = _FakeOmemo(raise_on_send=True)
    with caplog.at_level(logging.WARNING):
        result = _run(
            adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
        )

    assert result["success"] is False
    assert result["encryption"] == "omemo"
    assert result["uncertain"] is True
    assert "uncertain" in result["error"].lower()

    client = env.clients[0]
    # Only the encrypted stanza was handed to the wire; plaintext NEVER resent.
    assert len(client.sent) == 1
    assert all(stanza.kind == "encrypted" for stanza in client.sent)
    assert all("body" not in stanza.fields for stanza in client.sent)
    # F1 (decision-23 §2): teardown always flushes the store after quiescence,
    # including on the uncertain exit path, before the flock is released.
    assert env.omemo.storage.save_calls >= 1


# --- 4. Dedicated store path ------------------------------------------------


def test_store_path_dedicated_per_account(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    path = adapter._standalone_omemo_store_path("Bot@Example.com/Resource")
    same = adapter._standalone_omemo_store_path("bot@example.com")
    other = adapter._standalone_omemo_store_path("other@example.com")
    digest = hashlib.sha256(b"bot@example.com").hexdigest()[:16]
    expected = (
        tmp_path / "plugin-data" / "xmpp-platform" / f"omemo-standalone-{digest}.json"
    )

    assert path == expected
    assert same == path
    assert other != path
    assert path.name != "omemo.json"
    assert path.parent == tmp_path / "plugin-data" / "xmpp-platform"


# --- 5. Cross-process lock --------------------------------------------------


def test_lock_file_flock_and_serialization(tmp_path, monkeypatch):
    calls = []
    real_flock = adapter.fcntl.flock

    def _spy(fd, op):
        calls.append(op)
        return real_flock(fd, op)

    monkeypatch.setattr(adapter.fcntl, "flock", _spy)
    lock_path = tmp_path / "standalone.lock"

    first = _run(adapter._acquire_file_lock(lock_path, 0.2))
    assert first is not None
    assert lock_path.exists()
    assert any(op & adapter.fcntl.LOCK_EX for op in calls)
    assert any(op & adapter.fcntl.LOCK_NB for op in calls)

    second = _run(adapter._acquire_file_lock(lock_path, 0.2))
    assert second is None

    adapter._release_file_lock(first)
    third = _run(adapter._acquire_file_lock(lock_path, 0.2))
    assert third is not None
    adapter._release_file_lock(third)


def test_busy_lock_falls_back_tls_only(env, caplog):
    env.omemo = _FakeOmemo()
    store_path = adapter._standalone_omemo_store_path("bot@example.com")
    lock_path = Path(str(store_path) + ".lock")
    holder = _run(adapter._acquire_file_lock(lock_path, 0.2))
    assert holder is not None
    try:
        with caplog.at_level(logging.WARNING):
            result = _run(
                adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
            )
    finally:
        adapter._release_file_lock(holder)

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "lock_timeout",
    }
    assert env.register_calls == []
    client = env.clients[0]
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello"
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any(
        "transport TLS seul, pas de chiffrement de bout en bout" in m for m in warnings
    )


def test_lock_degrades_gracefully_without_fcntl(env, monkeypatch, caplog):
    """R-C5: with fcntl unavailable (non-POSIX interpreter), the module stays
    importable and the lock helpers degrade to the logged lock_timeout
    fallback instead of an import-time hard failure (decision-23 accepts only
    the POSIX runtime limitation). Zero behavior change on POSIX."""
    monkeypatch.setattr(adapter, "fcntl", None)
    env.omemo = _FakeOmemo()
    with caplog.at_level(logging.WARNING):
        result = _run(
            adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
        )

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "lock_timeout",
    }
    assert env.register_calls == []
    client = env.clients[0]
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello"
    # The degradation itself is logged, and _release_file_lock(None) in the
    # finally path is a no-op that must not raise.
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("fcntl indisponible" in m for m in warnings)
    adapter._release_file_lock(None)


# --- 6. OMEMO disabled ------------------------------------------------------


def test_omemo_disabled(env, caplog):
    env.secrets["XMPP_OMEMO_ENABLED"] = "false"
    env.omemo = _FakeOmemo()
    with caplog.at_level(logging.WARNING):
        result = _run(
            adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
        )

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "omemo_disabled",
    }
    assert env.register_calls == []
    client = env.clients[0]
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello"
    assert not adapter._standalone_omemo_store_path("bot@example.com").exists()
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any(
        "transport TLS seul, pas de chiffrement de bout en bout" in m for m in warnings
    )


# --- 7. MUC / room recipient stays plaintext -------------------------------


@pytest.mark.parametrize(
    "chat_id,extra_secrets",
    [
        ("room@conference.example.com", {}),
        ("salon@example.com", {"XMPP_ALLOWED_ROOMS": "salon@example.com"}),
        # R-C3(ii): a configured entry carrying a resource on a
        # non-conference./muc. domain must still classify the bare-JID
        # recipient as a room (bare-JID normalization both sides).
        ("salon@example.com", {"XMPP_ALLOWED_ROOMS": "salon@example.com/hermes"}),
    ],
)
def test_muc_recipient_plaintext(env, chat_id, extra_secrets, caplog):
    """decision-25: a room recipient is plaintext by policy, not by fallback.

    The result carries the normalized code ``room_plaintext`` (not
    ``omemo_disabled``), the policy log fires explicitly, and the TLS-fallback
    WARNING must NOT fire for this branch.
    """
    env.secrets.update(extra_secrets)
    env.omemo = _FakeOmemo()
    with caplog.at_level(logging.INFO):
        result = _run(adapter._standalone_send(FakeConfig(), chat_id, "hello room"))

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "room_plaintext",
    }
    assert env.register_calls == []
    client = env.clients[0]
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello room"
    assert not adapter._standalone_omemo_store_path("bot@example.com").exists()
    messages = [r.getMessage() for r in caplog.records]
    assert any("salon en clair par politique" in m for m in messages)
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert not any("transport TLS seul" in m for m in warnings)


# --- Remaining normalized fallback reasons & hard failure ------------------


def test_fallback_omemo_unavailable(env, monkeypatch):
    monkeypatch.setattr(adapter, "_omemo_available", lambda: False)
    env.omemo = _FakeOmemo()
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "omemo_unavailable",
    }
    assert env.register_calls == []
    assert not adapter._standalone_omemo_store_path("bot@example.com").exists()


def test_fallback_init_failed(env):
    env.omemo = None
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "init_failed",
    }


def test_fallback_no_recipient_bundles(env):
    from omemo.session_manager import BundleNotFound

    class _Err:
        exception = BundleNotFound("no bundle")

    env.omemo = _FakeOmemo(mode="none", errors=(_Err(),))
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "no_recipient_bundles",
    }


def test_fallback_untrusted_device(env):
    from omemo.session_manager import StillUndecided

    env.omemo = _FakeOmemo(mode="raise", exc=StillUndecided("undecided"))
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "untrusted_device",
    }


def test_allow_untrusted_conflicting_sources_env_otr_wins(env):
    """R-C4 (PR #37): standalone trust order aligned on the gateway's.

    Conflicting case: ``extra["omemo_allow_untrusted"]=true`` must NOT
    override ``XMPP_OTR_ALLOW_UNTRUSTED=false`` — the env var wins, exactly
    like the gateway (adapter.py, ``self.omemo_allow_untrusted``). The
    untrusted device is therefore refused and the send falls back
    (fail-closed direction, decision-23 §3).
    """
    from omemo.session_manager import StillUndecided

    env.secrets["XMPP_OTR_ALLOW_UNTRUSTED"] = "false"
    config = FakeConfig()
    config.extra = {"omemo_allow_untrusted": "true"}
    env.omemo = _FakeOmemo(mode="raise", exc=StillUndecided("undecided"))

    result = _run(adapter._standalone_send(config, "alice@example.com", "hello"))

    # The env var beat the config-file value during resolution.
    _, _, allow_untrusted = env.register_calls[0]
    assert allow_untrusted is False
    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "untrusted_device",
    }


def test_hard_transport_failure(env, monkeypatch):
    def _failing_client(*args, **kwargs):
        raise RuntimeError("connect boom")

    monkeypatch.setattr(adapter, "ClientXMPP", _failing_client)
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result == {
        "success": False,
        "error": "XMPP standalone send failed: connect boom",
    }


# --- 11. Security: OMEMO store mode 0o600 (PR #37 blocking finding) ---------


@pytest.fixture
def real_storage_class():
    """The REAL JSONFileStorage class (skips when slixmpp-omemo is absent)."""
    return pytest.importorskip("omemo_plugin").JSONFileStorage


def _store_mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_real_storage_mode_0o600_at_rest(tmp_path, real_storage_class):
    """Root fix: the REAL JSONFileStorage keeps the store at 0o600 (umask 022).

    Regression guard for the PR #37 blocking finding: Path.write_text() applied
    0666 & ~umask (typically 0644) and tmp.replace() transferred that mode to
    the store, leaving the OMEMO keys readable by other local users.
    """
    store = tmp_path / "omemo-standalone-deadbeef.json"
    old_umask = os.umask(0o022)
    try:
        storage = real_storage_class(store)
        # Creation goes through os.open(..., 0o600), not write_text (0644).
        assert _store_mode(store) == 0o600
        assert json.loads(store.read_text()) == {}

        async def _exercise():
            # Real save: _store -> _save -> asyncio.to_thread(_write_sync).
            await storage._store("/own_device_id", 12345)
            # sanitize_device_lists rewrites through _write_sync as well.
            storage._data["/devices/alice@example.com/list"] = [1, 2]
            storage._data["/devices/alice@example.com/1/namespaces"] = [
                "urn:xmpp:omemo:2"
            ]
            assert storage.sanitize_device_lists() == 1
            # A store degraded to 0o644 by an earlier version is repaired on
            # the next real save (chmod after tmp.replace).
            os.chmod(store, 0o644)
            await storage._store("/own_device_id", 99)

        _run(_exercise())
        assert _store_mode(store) == 0o600
        # No content change, only file modes.
        data = json.loads(store.read_text())
        assert data["/own_device_id"] == 99
        assert data["/devices/alice@example.com/list"] == [1]

        # __init__ also re-asserts 0o600 on an existing degraded store.
        os.chmod(store, 0o644)
        real_storage_class(store)
        assert _store_mode(store) == 0o600
    finally:
        os.umask(old_umask)


class _RealStoreOmemo(_FakeOmemo):
    """Fake OMEMO plugin backed by the REAL JSONFileStorage (PR #37 regression).

    encrypt_message() persists key material through the real storage (the
    asyncio.to_thread(_write_sync) path), then degrades the store mode to
    0o644 to simulate the pre-fix write path: the exit-path re-chmod in
    adapter.py must repair it to 0o600.
    """

    def __init__(self, storage, **kwargs):
        super().__init__(**kwargs)
        self.storage = storage

    async def encrypt_message(self, msg, recipient_jids, identifier):
        await self.storage._store("/devices/alice@example.com/list", [12345])
        os.chmod(self.storage._path, 0o644)
        return await super().encrypt_message(msg, recipient_jids, identifier)


def _wire_real_store_omemo(env, monkeypatch, storage_class, **omemo_kwargs):
    """Replace the env's OMEMO registration with one backed by the REAL storage.

    Returns a dict holding the constructed omemo/storage for assertions.
    """
    holder = {}

    def _register(client, storage_path, allow_untrusted):
        env.register_calls.append((client, storage_path, allow_untrusted))
        storage = storage_class(Path(storage_path))
        omemo = _RealStoreOmemo(storage, **omemo_kwargs)
        holder["omemo"] = omemo
        holder["storage"] = storage
        return omemo

    monkeypatch.setattr(adapter, "_standalone_register_omemo", _register)
    return holder


def test_exit_path_success_store_mode_0o600(env, monkeypatch, real_storage_class):
    holder = _wire_real_store_omemo(env, monkeypatch, real_storage_class)
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result == {"success": True, "encryption": "omemo"}
    store = holder["storage"]._path
    assert store.exists()
    assert _store_mode(store) == 0o600
    assert json.loads(store.read_text())["/devices/alice@example.com/list"] == [
        12345
    ]


def test_exit_path_tls_fallback_store_mode_0o600(
    env, monkeypatch, real_storage_class
):
    holder = _wire_real_store_omemo(
        env,
        monkeypatch,
        real_storage_class,
        mode="raise",
        exc=RuntimeError("no session"),
    )
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result["success"] is True
    assert result["encryption"] == "tls-only"
    # OMEMO was initialized and persisted key material before failing: the
    # fallback exit path must have re-asserted 0o600 on the store.
    store = holder["storage"]._path
    assert _store_mode(store) == 0o600
    assert json.loads(store.read_text())["/devices/alice@example.com/list"] == [
        12345
    ]


def test_exit_path_uncertain_store_mode_0o600(env, monkeypatch, real_storage_class):
    holder = _wire_real_store_omemo(
        env, monkeypatch, real_storage_class, raise_on_send=True
    )
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result["success"] is False
    assert result["encryption"] == "omemo"
    assert result["uncertain"] is True
    # The uncertain exit path must also re-assert 0o600 on the store.
    store = holder["storage"]._path
    assert _store_mode(store) == 0o600


# --- R-C6 (PR #37 targeted review): previously untested branches ------------


def test_omemo_init_timeout_falls_back(env, monkeypatch, caplog):
    """R-C6(1): the OMEMO-init timeout branch in _standalone_send.

    The fake client stays silent on ``omemo_initialized``: the bounded wait
    times out and the send falls back with ``init_failed`` and the explicit
    TLS-only warning (the pre-send fallback stays strictly pre-send).
    """

    def _silent_client_factory(jid, password):
        env.client_args.append((jid, password))
        client = _FakeClient(fire_omemo_initialized=False)
        env.clients.append(client)
        return client

    monkeypatch.setattr(adapter, "ClientXMPP", _silent_client_factory)
    env.omemo = _FakeOmemo()
    with caplog.at_level(logging.WARNING):
        result = _run(
            adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
        )

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "init_failed",
    }
    client = env.clients[0]
    assert len(client.sent) == 1
    assert client.sent[0].kind == "plaintext"
    assert client.sent[0].fields["body"] == "hello"
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("OMEMO did not initialize" in m for m in warnings)
    assert any(
        "transport TLS seul, pas de chiffrement de bout en bout" in m for m in warnings
    )


def test_lock_released_on_post_acquisition_failure(env, monkeypatch):
    """R-C6(2): a failure after the lock was acquired (here connect()
    raises) still releases the .lock file in the finally path — an immediate
    re-acquisition succeeds."""

    class _BoomClient(_FakeClient):
        def connect(self, host=None, port=None):
            raise RuntimeError("connect boom")

    def _boom_factory(jid, password):
        env.client_args.append((jid, password))
        client = _BoomClient()
        env.clients.append(client)
        return client

    monkeypatch.setattr(adapter, "ClientXMPP", _boom_factory)
    env.omemo = _FakeOmemo()
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )

    assert result == {
        "success": False,
        "error": "XMPP standalone send failed: connect boom",
    }
    store_path = adapter._standalone_omemo_store_path("bot@example.com")
    lock_path = Path(str(store_path) + ".lock")
    assert lock_path.exists()
    # The finally path released the flock: re-acquisition succeeds at once.
    handle = _run(adapter._acquire_file_lock(lock_path, 0.2))
    assert handle is not None
    adapter._release_file_lock(handle)


class _RecordingClient:
    """Fake client recording register_plugin calls for the real contract test."""

    def __init__(self):
        self.registered = {}
        self.plugins = {}

    def register_plugin(self, name, pconfig=None):
        self.registered[name] = pconfig
        self.plugins[name] = object()

    def __getitem__(self, name):
        return self.plugins[name]


# --- Security audit blocking findings 1-3 regressions -----------------------


def test_init_timeout_teardown_fences_store(env, monkeypatch):
    """Finding 1: on OMEMO init timeout the background task (prepare task and
    its nested SessionManager signed-prekey rotation task created just before
    the timeout) is cancelled and awaited BEFORE the flock is released, so no
    store write can land after the lock is dropped (decision-23 §2)."""
    events = {"teardown_done": False, "writes": 0, "writes_after_release": 0}
    release_snapshots = []
    store_path = adapter._standalone_omemo_store_path("bot@example.com")

    class _NestedRotationManager:
        """Fake SessionManager WITHOUT shutdown(): nested task only."""

        def _write(self):
            events["writes"] += 1
            data = json.loads(store_path.read_text() or "{}")
            data.setdefault("writes", []).append(events["writes"])
            store_path.write_text(json.dumps(data))

    async def _manage_signed_pre_key_rotation(manager):
        try:
            while True:
                await asyncio.sleep(0.01)
                manager._write()
        except asyncio.CancelledError:
            events["teardown_done"] = True
            raise

    async def _background_prepare(storage, manager):
        try:
            while True:
                await asyncio.sleep(0.01)
                storage.save_calls += 1
        except asyncio.CancelledError:
            raise

    def _register(client, storage_path, allow_untrusted):
        env.register_calls.append((client, storage_path, allow_untrusted))
        omemo = _FakeOmemo()
        # Simulates slixmpp-omemo's in-flight _prepare task still running when
        # the omemo_initialized wait times out, with the SessionManager (and
        # its nested rotation task) already created inside _prepare.
        manager = _NestedRotationManager()
        setattr(
            manager,
            "_SessionManager__signed_pre_key_management_task",
            asyncio.create_task(_manage_signed_pre_key_rotation(manager)),
        )
        # Manager not yet published on the plugin (init timed out), but expose
        # the prepare task seam.
        omemo.prepare_task = asyncio.create_task(
            _background_prepare(omemo.storage, manager)
        )
        omemo._timed_out_manager = manager
        env.omemo = omemo
        return omemo

    def _silent_client_factory(jid, password):
        env.client_args.append((jid, password))
        client = _FakeClient(fire_omemo_initialized=False)
        env.clients.append(client)
        return client

    real_release = adapter._release_file_lock

    def _spy_release(handle):
        release_snapshots.append(
            (events["teardown_done"], events["writes"])
        )
        return real_release(handle)

    monkeypatch.setattr(adapter, "ClientXMPP", _silent_client_factory)
    monkeypatch.setattr(adapter, "_standalone_register_omemo", _register)
    monkeypatch.setattr(adapter, "_release_file_lock", _spy_release)
    monkeypatch.setattr(adapter, "_STANDALONE_OMEMO_TEARDOWN_TIMEOUT", 2.0)

    async def _scenario():
        result = await adapter._standalone_send(
            FakeConfig(), "alice@example.com", "hello"
        )
        writes_at_release = release_snapshots[0][1]
        # Let the loop spin past the delayed rotation writer; no write may land.
        await asyncio.sleep(0.08)
        locked = await adapter._acquire_file_lock(
            Path(str(store_path) + ".lock"), 0.2
        )
        extracted = None
        if locked is not None:
            try:
                extracted = json.loads(store_path.read_text() or "{}")
            finally:
                adapter._release_file_lock(locked)
        return result, writes_at_release, extracted

    result, writes_at_release, extracted = _run(_scenario())

    assert result == {
        "success": True,
        "encryption": "tls-only",
        "fallback_reason": "init_failed",
    }
    # Teardown completed before the flock was released (the first release is
    # the standalone send's fence; the second is the test's re-acquisition).
    assert events["teardown_done"] is True
    assert release_snapshots[0] == (True, writes_at_release)
    # The prepare task and the nested rotation task were cancelled and stopped
    # writing before the lock was released.
    assert env.omemo.prepare_task.done()
    manager = env.omemo._timed_out_manager
    nested_task = getattr(
        manager, "_SessionManager__signed_pre_key_management_task"
    )
    assert nested_task.done()
    assert nested_task.cancelled()
    assert events["writes"] == writes_at_release
    # Second sender (subsequent lock acquisition) loads consistent JSON: no
    # late writer corrupted the store after lock release.
    assert extracted == {"writes": list(range(1, events["writes"] + 1))}


def test_teardown_shuts_down_manager_rotation_before_lock_release(env, monkeypatch):
    """Finding 1: after a SUCCESSFUL init (prepare handle already None), the
    real SessionManager's background signed-prekey rotation loop must be shut
    down and awaited before the flock is released (decision-23 §2)."""
    events = {"shutdown_started": False, "shutdown_done": False, "writes": 0}
    release_snapshots = []
    store_path = adapter._standalone_omemo_store_path("bot@example.com")

    class _Manager:
        def __init__(self):
            self.shutdown_calls = 0
            self.task = None

        def _write(self):
            events["writes"] += 1
            data = json.loads(store_path.read_text() or "{}")
            data.setdefault("writes", []).append(events["writes"])
            store_path.write_text(json.dumps(data))

        async def shutdown(self):
            self.shutdown_calls += 1
            events["shutdown_started"] = True
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            events["shutdown_done"] = True

    async def _rotation_loop(manager):
        while True:
            await asyncio.sleep(0.02)
            manager._write()

    def _register(client, storage_path, allow_untrusted):
        env.register_calls.append((client, storage_path, allow_untrusted))
        omemo = _FakeOmemo()
        manager = _Manager()
        manager.task = asyncio.create_task(_rotation_loop(manager))
        # Slixmpp-omemo publishes the manager in the name-mangled attribute
        # once init succeeded; the prepare handle is already None then.
        setattr(omemo, "_XEP_0384__session_manager", manager)
        env.omemo = omemo
        env.manager = manager
        return omemo

    real_release = adapter._release_file_lock

    def _spy_release(handle):
        release_snapshots.append(
            (events["shutdown_done"], events["writes"], handle is not None)
        )
        return real_release(handle)

    monkeypatch.setattr(adapter, "_standalone_register_omemo", _register)
    monkeypatch.setattr(adapter, "_release_file_lock", _spy_release)
    monkeypatch.setattr(adapter, "_STANDALONE_OMEMO_TEARDOWN_TIMEOUT", 2.0)

    async def _scenario():
        result = await adapter._standalone_send(
            FakeConfig(), "alice@example.com", "hello"
        )
        writes_at_release = release_snapshots[0][1]
        await asyncio.sleep(0.1)
        locked = await adapter._acquire_file_lock(
            Path(str(store_path) + ".lock"), 0.2
        )
        extracted = None
        if locked is not None:
            try:
                extracted = json.loads(store_path.read_text() or "{}")
            finally:
                adapter._release_file_lock(locked)
        return result, writes_at_release, extracted

    result, writes_at_release, extracted = _run(_scenario())

    assert result == {"success": True, "encryption": "omemo"}
    manager = env.manager
    # The SessionManager shutdown API was used and awaited before release.
    assert manager.shutdown_calls == 1
    assert events["shutdown_started"] is True
    assert events["shutdown_done"] is True
    assert manager.task.done()
    assert manager.task.cancelled()
    assert release_snapshots[0] == (True, writes_at_release, True)
    # No write landed after the lock was released.
    assert events["writes"] == writes_at_release
    # Second sender's lock acquisition loads consistent data.
    assert extracted == (
        {"writes": list(range(1, events["writes"] + 1))}
        if events["writes"]
        else {}
    )


def test_teardown_falls_back_to_nested_manager_task_and_flushes():
    """Finding 1: when a SessionManager has no shutdown()/stop() API, teardown
    cancels and awaits its nested signed-prekey task handle, then ALWAYS
    flushes the store (no early return when no plugin-level task exists)."""
    events = {"cancelled": False, "save_after_cancel": None}

    class _FakeStore:
        def __init__(self):
            self.save_calls = 0
            self.order = []

        async def _save(self):
            self.save_calls += 1
            self.order.append(("save", events["cancelled"]))

    class _ManagerWithoutShutdown:
        pass

    async def _manage_signed_pre_key_rotation():
        try:
            while True:
                await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            events["cancelled"] = True
            raise

    async def _scenario():
        omemo = _FakeOmemo()
        store = _FakeStore()
        omemo.storage = store
        manager = _ManagerWithoutShutdown()
        task = asyncio.create_task(_manage_signed_pre_key_rotation())
        await asyncio.sleep(0)  # let the task enter its try/sleep body
        setattr(
            manager, "_SessionManager__signed_pre_key_management_task", task
        )
        setattr(omemo, "_XEP_0384__session_manager", manager)
        await adapter._standalone_omemo_teardown(omemo)
        return store, task

    store, task = _run(_scenario())

    assert task.done()
    assert task.cancelled()
    assert events["cancelled"] is True
    # Store flush ran AFTER quiescence and was not skipped.
    assert store.save_calls == 1
    assert store.order == [("save", True)]


def test_tls_not_negotiated_refuses_to_send(env, monkeypatch, caplog):
    """Finding 2: without TLS, zero stanzas are sent and a hard error returned."""
    def _plaintext_client_factory(jid, password):
        env.client_args.append((jid, password))
        client = _FakeClient(tls=False)
        env.clients.append(client)
        return client

    monkeypatch.setattr(adapter, "ClientXMPP", _plaintext_client_factory)
    env.omemo = _FakeOmemo()
    with caplog.at_level(logging.ERROR):
        result = _run(
            adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
        )

    assert result == {
        "success": False,
        "error": (
            "XMPP standalone send failed: TLS (STARTTLS) not negotiated; "
            "refusing to send unverified transport"
        ),
    }
    client = env.clients[0]
    assert client.sent == []
    assert client.disconnect_calls >= 1
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert any("TLS (STARTTLS) not negotiated" in m for m in errors)


def test_tls_not_negotiated_blocks_fallback_too(env, monkeypatch):
    """Finding 2: the TLS-only fallback is NOT allowed on a cleartext session."""
    env.secrets["XMPP_OMEMO_ENABLED"] = "false"

    def _plaintext_client_factory(jid, password):
        env.client_args.append((jid, password))
        client = _FakeClient(tls=False)
        env.clients.append(client)
        return client

    monkeypatch.setattr(adapter, "ClientXMPP", _plaintext_client_factory)
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result["success"] is False
    assert "TLS (STARTTLS) not negotiated" in result["error"]
    assert env.clients[0].sent == []


def test_tls_verified_allows_send(env):
    """Finding 2 control: with a verified TLS object, the normal path sends."""
    env.omemo = _FakeOmemo()
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result == {"success": True, "encryption": "omemo"}
    assert len(env.clients[0].sent) == 1


def test_dependency_debug_logs_redact_aesgcm(env, caplog):
    """Finding 3: dependency DEBUG logs never expose aesgcm:// keys, for both
    the encrypted and the TLS-fallback send paths."""
    # Ensure the dependency loggers exist before the send installs the filter.
    logging.getLogger("slixmpp.xmlstream.xmlstream")
    logging.getLogger("slixmpp_omemo.xep_0384")
    adapter._install_dependency_log_redaction()
    secret_body = "look aesgcm://example/key123"

    with caplog.at_level(logging.DEBUG):
        env.omemo = _FakeOmemo()
        encrypted_result = _run(
            adapter._standalone_send(
                FakeConfig(), "alice@example.com", secret_body
            )
        )
        logging.getLogger("slixmpp.xmlstream.xmlstream").debug(
            "SEND: %s", f"<message><body>{secret_body}</body></message>"
        )
        logging.getLogger("slixmpp_omemo.xep_0384").debug(
            "plaintext body: %s", secret_body
        )

        env.omemo = _FakeOmemo(mode="raise", exc=RuntimeError("no session"))
        fallback_result = _run(
            adapter._standalone_send(
                FakeConfig(), "alice@example.com", secret_body
            )
        )
        logging.getLogger("slixmpp.xmlstream.xmlstream").debug(
            "SEND: %s", f"<message><body>{secret_body}</body></message>"
        )
        logging.getLogger("slixmpp_omemo.xep_0384").debug(
            "plaintext body: %s", secret_body
        )

    assert encrypted_result == {"success": True, "encryption": "omemo"}
    assert fallback_result["encryption"] == "tls-only"
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "key123" not in text
    assert "aesgcm://" not in text
    # The filter actually ran on dependency records (placeholder present).
    assert "[media chiffre]" in text


def test_hard_error_message_redacts_aesgcm(env, monkeypatch):
    """Finding 3: exception strings in the hard-error return are redacted."""
    def _failing_client(*args, **kwargs):
        raise RuntimeError("boom aesgcm://example/key123")

    monkeypatch.setattr(adapter, "ClientXMPP", _failing_client)
    result = _run(
        adapter._standalone_send(FakeConfig(), "alice@example.com", "hello")
    )
    assert result["success"] is False
    assert "key123" not in result["error"]
    assert "aesgcm://" not in result["error"]
    assert result["error"] == "XMPP standalone send failed: boom [media chiffre]"


def test_register_omemo_real_contract(tmp_path):
    """R-C6(3): the REAL _standalone_register_omemo registers ``xep_0384``
    on the client with the expected ``pconfig`` (contract test against the
    real function, not a wholesale fake)."""
    client = _RecordingClient()
    store = tmp_path / "omemo-standalone-contract.json"

    omemo = adapter._standalone_register_omemo(client, store, True)

    assert client.registered["xep_0384"] == {
        "allow_untrusted": True,
        "storage_path": str(store),
    }
    assert omemo is client.plugins["xep_0384"]

    client2 = _RecordingClient()
    omemo2 = adapter._standalone_register_omemo(client2, store, False)
    assert client2.registered["xep_0384"] == {
        "allow_untrusted": False,
        "storage_path": str(store),
    }
    assert omemo2 is client2.plugins["xep_0384"]


# --- Finding 1 (round 3): cancellation-safe write drain ---------------------


def test_cancelled_save_keeps_lock_until_worker_write_ends(
    tmp_path, real_storage_class
):
    """Finding 1 (PR #37 round 3): cancelling the task awaiting _save() must
    NOT release _save_lock while the worker thread is still writing. The real
    JSONFileStorage + adapter teardown sequence (flush -> lock release) must
    observe write_end BEFORE lock_released, and flush drains the write."""
    events = []
    order_lock = threading.Lock()
    write_started = threading.Event()
    release_write = threading.Event()

    def _record(name):
        with order_lock:
            events.append(name)

    storage = real_storage_class(tmp_path / "omemo-standalone-f1.json")
    real_write = storage._write_sync
    first = {"seen": False}

    def _blocking_write(data):
        _record("write_start")
        if not first["seen"]:
            first["seen"] = True
            write_started.set()
            release_write.wait(5)
        real_write(data)
        _record("write_end")

    storage._write_sync = _blocking_write

    async def _scenario():
        save_task = asyncio.create_task(storage._save())
        assert await asyncio.to_thread(write_started.wait, 5)
        save_task.cancel()

        async def _release_after_flush_wait():
            await asyncio.sleep(0.05)
            release_write.set()

        release_task = asyncio.create_task(_release_after_flush_wait())
        # Same sequence the adapter teardown performs before releasing the
        # flock: cancelled task drain + flush, then lock release.
        await storage.flush()
        _record("lock_released")
        result = await asyncio.gather(save_task, return_exceptions=True)
        await release_task
        return result

    result = _run(_scenario())

    assert isinstance(result[0], asyncio.CancelledError)
    assert "write_start" in events and "write_end" in events
    last_write_end = max(i for i, e in enumerate(events) if e == "write_end")
    assert last_write_end < events.index("lock_released")
    assert storage.drain_writes(1.0) is True


def test_teardown_awaits_in_flight_uncancelled_save_before_lock_release(
    tmp_path, real_storage_class
):
    """Finding 1 (PR #37 round 3): an in-flight save NOT cancelled by teardown
    (still running in the worker thread) is awaited by the teardown flush; the
    final flush serializes behind _save_lock, so no write lands after release."""
    events = []
    order_lock = threading.Lock()
    write_started = threading.Event()
    release_write = threading.Event()

    def _record(name):
        with order_lock:
            events.append(name)

    storage = real_storage_class(tmp_path / "omemo-standalone-f1b.json")
    real_write = storage._write_sync
    first = {"seen": False}

    def _blocking_write(data):
        _record("write_start")
        if not first["seen"]:
            first["seen"] = True
            write_started.set()
            release_write.wait(5)
        real_write(data)
        _record("write_end")

    storage._write_sync = _blocking_write
    storage._data["/own_device_id"] = 7
    omemo = _FakeOmemo()
    omemo.storage = storage

    async def _scenario():
        in_flight = asyncio.create_task(storage._save())
        assert await asyncio.to_thread(write_started.wait, 5)

        async def _release_after_teardown_wait():
            await asyncio.sleep(0.05)
            release_write.set()

        release_task = asyncio.create_task(_release_after_teardown_wait())
        await adapter._standalone_omemo_teardown(omemo)
        _record("lock_released")
        await release_task
        await in_flight

    _run(_scenario())

    assert "write_start" in events and "write_end" in events
    last_write_end = max(i for i, e in enumerate(events) if e == "write_end")
    assert last_write_end < events.index("lock_released")
    assert storage.drain_writes(1.0) is True
    assert json.loads(storage._path.read_text())["/own_device_id"] == 7
