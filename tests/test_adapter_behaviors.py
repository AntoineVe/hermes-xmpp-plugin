"""Behavior tests for ``XMPPAdapter`` instance methods (TASK-3).

Covers, with a fake client and no network:
* ``get_chat_info`` -> ``{"name": chat_id, "type": "dm"}``;
* ``_sender_authorized`` (allow-all env, allowlist bare-JID match, default deny);
* ``edit_message`` refusing a XEP-0308 correction whose target is not the
  last-sent stanza id for the chat (no stanza may be emitted);
* ``send()`` wire chunking: a 4500-char text is split into 3 stanzas of at
  most ``_WIRE_CHUNK_SIZE`` (2000) chars each.

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio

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

from gateway.config import Platform
from slixmpp import JID

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

CHAT_ID = "alice@example.com"


def _run(coro):
    """Run a coroutine on a fresh event loop (no pytest-asyncio in the .venv)."""
    return asyncio.run(coro)


class FakeConfig:
    """Minimal stand-in for the gateway PlatformConfig (only ``extra`` is read)."""

    extra = {}


def _secret_lut(mapping):
    """Replacement for ``adapter._get_scoped_secret`` backed by a dict."""

    def _fake(name, default=None, *args, **kwargs):
        return mapping.get(name, default)

    return _fake


class _FakeStanza:
    """Stand-in for a slixmpp Message stanza: records fields and send()."""

    def __init__(self, client, mto, mtype):
        self._client = client
        self.mto = mto
        self.mtype = mtype
        self.fields = {}
        self.sent = False

    def __setitem__(self, key, value):
        self.fields[key] = value

    def __getitem__(self, key):
        return self.fields[key]

    def send(self):
        self.sent = True
        self._client.sent.append(self)


class _FakeClient:
    """Offline stand-in for ClientXMPP for the send/edit seams."""

    def __init__(self):
        self.sent = []
        self.make_calls = 0
        self._counter = 0
        self.boundjid = JID("bot@example.com/resource")

    def make_message(self, mto=None, mtype=None):
        self.make_calls += 1
        return _FakeStanza(self, mto, mtype)

    def new_id(self):
        self._counter += 1
        return f"fake-id-{self._counter}"


@pytest.fixture
def make_adapter(monkeypatch):
    """Build XMPPAdapter instances offline: fake config, dict-driven secrets.

    Closes the httpx client each __init__ creates so tests do not leak them.
    """
    created = []

    def _make(secrets=None):
        monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(secrets or {}))
        inst = adapter.XMPPAdapter(FakeConfig())
        # No OMEMO work can happen in these tests either way.
        monkeypatch.setattr(inst, "_omemo_plugin", lambda: None)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


def test_get_chat_info(monkeypatch, make_adapter):
    inst = make_adapter()
    info = _run(inst.get_chat_info(CHAT_ID))
    assert info == {"name": CHAT_ID, "type": "dm"}


def test_sender_authorized_allow_all(monkeypatch, make_adapter):
    inst = make_adapter({"XMPP_ALLOW_ALL_USERS": "true"})
    assert inst._sender_authorized("mallory@example.com") is True


def test_sender_authorized_allowlist_match(monkeypatch, make_adapter):
    inst = make_adapter({"XMPP_ALLOWED_USERS": "alice@example.com, bob@example.com"})
    assert inst._sender_authorized("alice@example.com") is True
    assert inst._sender_authorized("bob@example.com") is True
    assert inst._sender_authorized("mallory@example.com") is False


def test_sender_authorized_default_deny(monkeypatch, make_adapter):
    inst = make_adapter({})
    assert inst._sender_authorized("alice@example.com") is False


def test_edit_message_refuses_non_last_id(monkeypatch, make_adapter):
    """XEP-0308 can only correct the immediately previous message: a target
    that is not the chat's last-sent id must be refused and NO stanza sent."""
    inst = make_adapter({"XMPP_OMEMO_ENABLED": "false"})
    client = _FakeClient()
    inst.client = client
    # Establish a fully ready XMPP session (same normal setup as
    # test_retraction._mark_session_ready): decision-19 checks session
    # readiness before target eligibility, so the refusal under test must come
    # from the non-last target id, not a not-ready session.
    inst._running = True
    inst._session_started_event.set()
    client._session_started = True
    inst._last_sent_id[CHAT_ID] = "last-sent-id"

    result = _run(inst.edit_message(CHAT_ID, "some-older-id", "corrected text"))

    assert result.success is False
    assert result.error == "not the last message"
    assert client.make_calls == 0
    assert client.sent == []


def test_send_chunks_long_text(monkeypatch, make_adapter):
    """A 4500-char reply must go out as 3 wire chunks of <= 2000 chars each."""
    inst = make_adapter({"XMPP_OMEMO_ENABLED": "false"})
    client = _FakeClient()
    inst.client = client

    text = "a" * 4500
    result = _run(inst.send(CHAT_ID, text))

    assert result.success is True
    assert len(client.sent) == 3
    sizes = [len(stanza.fields["body"]) for stanza in client.sent]
    assert sizes == [2000, 2000, 500]
    assert all(size <= 2000 for size in sizes)
    assert sum(sizes) == len(text)
    assert all(stanza.sent for stanza in client.sent)
    # The last chunk's stanza id is remembered for future XEP-0308 edits.
    assert inst._last_sent_id[CHAT_ID] == client.sent[-1].fields["id"]


def test_send_short_text_single_stanza(monkeypatch, make_adapter):
    inst = make_adapter({"XMPP_OMEMO_ENABLED": "false"})
    client = _FakeClient()
    inst.client = client

    result = _run(inst.send(CHAT_ID, "hello"))

    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello"
