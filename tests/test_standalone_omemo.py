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

    def __init__(self, *args, fire_omemo_initialized=True, **kwargs):
        self.sent = []
        self._counter = 0
        self.boundjid = JID("bot@example.com/standalone-test")
        self.handlers = {}
        self.connected = False
        self.disconnect_calls = 0
        self.make_calls = 0
        self.fire_omemo_initialized = fire_omemo_initialized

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
    assert env.omemo.storage.save_calls == 0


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
