"""GREEN pinning tests for backlog TASK-22 (XEP-0461 threaded replies).

Covers the reconciled reply threading (adapter.py) ported from
fastfinge@7e627d9 (inbound extraction + optional first-class plugin
registration) and the fastfinge@d8390a7 outbound make_reply anchor — port B2
of the reconciliation program (decision-2), re-expressed on our lineage
(histories disjoint, decision-4). Upstream fastfinge@eef531c
tests/test_first_class_features.py has only MagicMock-based reply tests — an
outbound one via the immediate-send send_reply() (lines 303-316) and an
inbound one that merely verifies "no crash" with a conditional assertion
(lines 410-433) — none of which exercise our make_reply() stanza build, the
PR #9 enqueued-id semantics, or real parsed stanzas, so they are not
reusable; these tests are written from the TASK-22 acceptance list in this
repository's own harness style (tests/test_retraction.py /
tests/test_reactions.py fakes).

Pinned contract:
* registration: xep_0461 is registered OPTIONALLY in connect() (same
  try/except pattern as xep_0424 / xep_0444) — when the plugin is missing,
  connect() CONTINUES and logs a warning;
* inbound: a stanza carrying a <reply/> element puts the replied-to message
  id (reply_to_message_id, the <reply/> id) and the QUOTED text of the
  replied-to message (reply_to_text — the XEP-0428 fallback region
  body[start:end] sliced from the validated fallback span, the same bounds
  the aesgcm overlap guard scans — OpenCode PR #15 comments 1701/1703) on
  the MessageEvent; reply_to_text is None when the sender sent no XEP-0428
  fallback or the span bounds are invalid (negative start, start > end, end
  beyond the body, non-integer attributes — omitted on doubt, where
  slixmpp's get_fallback_body() would silently wrap/clamp/coerce) (the raw
  body is the reply's own text and is deliberately not used); presence is checked on the raw XML because
  slixmpp auto-vivifies msg["reply"] even when no <reply/> element is on the
  wire; the quote source is a genuinely plaintext wire stanza (no OMEMO
  payload) ONLY — slixmpp_omemo's decrypt_message() returns copy(wire
  stanza) with the body replaced by the plaintext, so the wire <reply/> +
  <fallback/> metadata is retained UNAUTHENTICATED on the decrypted stanza
  (OpenCode PR #15 comment 1690, finding 1; decision-19, amending
  decision-18): on ANY stanza carrying an OMEMO payload reply_to_text is
  None whatever the sending device's trust level (decryption success +
  TRUSTED is NOT sufficient), while reply_to_message_id is kept (an id is
  not content), with never any fallback to the unverified wire body of an
  OMEMO stanza; a
  stanza whose decryption fails is dropped with NO event dispatched; an
  aesgcm:// URL inside the QUOTED text nulls reply_to_text (XEP-0454: the
  URL fragment is the AES-256-GCM key — it must never reach the LLM), and so
  does a quote whose XEP-0428 fallback span OVERLAPS an aesgcm:// URL span
  in the source body (OpenCode PR #15 comment 1690, finding 2: a fallback
  region that cut mid-URL can carry only the key-bearing URL tail — e.g.
  "]/img.png#KEY" or "#KEY" — with no scheme left for the scheme guard),
  while one in the reply's own text outside the quoted region does NOT null
  the quote; every aesgcm:// URL
  is replaced IN FULL (the entire URL token, including IPv6 bracket hosts)
  by the placeholder [media chiffre] in the model-facing event
  text in ALL cases (download success, download failure, multiple
  URLs); no <reply/> element ->
  both fields None; groupchat events additionally carry reply_anchor_override
  = the room-assigned XEP-0359 stanza-id (by == the room bare JID exactly,
  direct children only), "" when the room assigned none (core do-not-quote
  semantics: the message cannot be replied to, so the send goes out
  unthreaded), and None for non-groupchat events (XEP-0461 §4.1: a room
  reply anchors on the room-assigned stanza-id, never the stanza id
  attribute). fastfinge@7e627d9 uses strip_fallback_content() here, which
  returns the body with the quote REMOVED (the reply's own new text) — an
  upstream semantic slip we do not port bug-for-bug; we extract the quoted
  fallback text instead;
* outbound: send()'s reply_to is wired through _send_text(); ONLY the first
  chunk threads, via the xep_0461 plugin's make_reply() (reply id = reply_to,
  NO fallback/quoted text — per XEP-0461 the <reply/> element carries only
  the id/to attributes, Reply.interfaces == {"id", "to"}; the optional to
  author hint is omitted in groupchat and kept as the conversation JID in
  DMs), and ONLY on the plaintext emission path: a chunk emitted OMEMO-encrypted is
  sent unthreaded (encrypt_message() clears the stanza payload;
  fastfinge's _send_encrypted does not thread either), while a chunk whose
  OMEMO attempt failed on a non-forced chat is threaded at its plaintext
  fallback emission; plugin unavailable -> plain send with a debug log;
* PR #9 enqueued-id semantics are preserved for reply stanzas: the stanza
  id is recorded (last-sent id + retractable window) ONLY after the
  stanza's send() succeeded — a reply stanza whose send() raises leaves the
  previous last-sent id untouched.

Environment: run with the repo .venv python (tests/conftest.py bootstraps
the Hermes core source onto sys.path only for that interpreter). Under any
other interpreter (e.g. system python3) this module skips cleanly. Async
tests use ``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
import logging
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape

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
from slixmpp.plugins.xep_0428 import stanza as fallback_stanza
from slixmpp.plugins.xep_0461 import stanza as reply_stanza
from slixmpp.stanza import Message

# The inbound tests parse real stanza XML (the way messages arrive from the
# wire); slixmpp only binds stanza-plugin interfaces (msg["reply"], the
# XEP-0428 "fallbacks") to parsed elements when the stanza plugins are
# registered on the Message class FIRST, so register them at import time.
fallback_stanza.register_plugins()
reply_stanza.register_plugins()

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

ROOM = "room@conference.example.com"
DM_FULL = "alice@example.com/home"
DM_BARE = "alice@example.com"

REPLY_NS = "urn:xmpp:reply:0"
FALLBACK_NS = "urn:xmpp:fallback:0"

# Generic outer body a fake OMEMO encrypt_message sets on the encrypted
# stanza (mirrors tests/test_retraction.py).
OMEMO_FALLBACK_BODY = "This message is OMEMO encrypted."

DEFAULT_SECRETS = {
    "XMPP_ALLOW_ALL_USERS": "true",
    "XMPP_OMEMO_ENABLED": "false",
    "XMPP_USER_JID": "hermes@example.com",
    "XMPP_PASSWORD": "secret",
}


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


class _Recorder:
    """Async stand-in for ``handle_message`` recording every inbound event."""

    def __init__(self):
        self.events = []

    async def __call__(self, event):
        self.events.append(event)


class _ReplyField(dict):
    """Dict-like <reply/> field mirroring slixmpp _set_attr semantics:
    setting an interface to '' or None REMOVES the attribute (probed against
    the .venv slixmpp 1.18), so fake and real stanzas agree."""

    def __setitem__(self, key, value):
        if value is None or value == "":
            self.pop(key, None)
        else:
            super().__setitem__(key, value)


class _FakeStanza:
    """Stand-in for an outbound slixmpp Message stanza: records fields/send()."""

    def __init__(self, client, mto, mtype):
        self._client = client
        self.mto = mto
        self.mtype = mtype
        self.fields = {}
        self.sent = False
        self.to = None
        self.from_ = None

    def __setitem__(self, key, value):
        self.fields[key] = value

    def __getitem__(self, key):
        if key == "reply":
            current = self.fields.get("reply")
            if not isinstance(current, _ReplyField):
                current = _ReplyField(current if isinstance(current, dict) else {})
                self.fields["reply"] = current
            return current
        return self.fields.setdefault(key, {})

    def set_to(self, jid):
        self.to = jid

    def set_from(self, jid):
        self.from_ = jid

    def send(self):
        if self._client.fail_send:
            # Test seam: simulate send() raising before the stanza is enqueued.
            raise RuntimeError("simulated send() failure")
        self.sent = True
        self._client.sent.append(self)


class _FakeClient:
    """Offline stand-in for ClientXMPP for the send seams."""

    def __init__(self, plugins=None):
        self.sent = []
        self.make_calls = 0
        self._counter = 0
        self.fail_send = False  # seam: when True, stanza.send() raises
        self.boundjid = JID("bot@example.com/resource")
        self.plugin = dict(plugins or {})

    def make_message(self, mto=None, mtype=None, mbody=None):
        self.make_calls += 1
        stanza = _FakeStanza(self, mto, mtype)
        if mbody is not None:
            stanza.fields["body"] = mbody
        return stanza

    def new_id(self):
        self._counter += 1
        return f"fake-id-{self._counter}"

    def __getitem__(self, name):
        return self.plugin[name]


class _FakeXep0461:
    """Recording stand-in for the slixmpp xep_0461 plugin's make_reply().

    Mirrors the real signature ``make_reply(reply_to, reply_id, **msg_kwargs)``
    (msg_kwargs feed make_message: mto/mbody/mtype) and returns the stanza
    WITHOUT sending, like slixmpp.
    """

    def __init__(self, client):
        self._client = client
        self.calls = []

    def make_reply(self, reply_to, reply_id, **msg_kwargs):
        self.calls.append(
            {"reply_to": reply_to, "reply_id": reply_id, "kwargs": dict(msg_kwargs)}
        )
        # Delegate to the client like real slixmpp make_reply() does
        # (self.xmpp.make_message(**msg_kwargs)) so the make_calls counter
        # stays meaningful, then set the <reply/> element via its interfaces
        # (the _ReplyField wrapper mirrors slixmpp _set_attr semantics).
        stanza = self._client.make_message(**msg_kwargs)
        stanza["reply"]["to"] = reply_to
        stanza["reply"]["id"] = reply_id
        return stanza


class _FakeOmemo:
    """Stand-in for the slixmpp-omemo plugin whose encrypt_message SUCCEEDS.

    Returns an independent COPY of the stanza (like the installed
    slixmpp-omemo) with a generic fallback body, mirroring
    tests/test_retraction.py's _FakeOmemo.
    """

    def __init__(self):
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        encrypted = type(msg)(msg._client, msg.mto, msg.mtype)
        encrypted.fields.update(msg.fields)
        encrypted.fields["body"] = OMEMO_FALLBACK_BODY
        return encrypted, []


class _FakeOmemoDropId:
    """OMEMO library stand-in that drops the stanza id on encrypted copy."""

    def __init__(self):
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        encrypted = type(msg)(msg._client, msg.mto, msg.mtype)
        encrypted.fields.update(msg.fields)
        encrypted.fields.pop("id", None)
        encrypted.fields["body"] = OMEMO_FALLBACK_BODY
        return encrypted, []


class _FakeOmemoSubstituteId:
    """OMEMO library stand-in that substitutes a different wire stanza id."""

    def __init__(self, wire_id="substituted-wire-id"):
        self.wire_id = wire_id
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        encrypted = type(msg)(msg._client, msg.mto, msg.mtype)
        encrypted.fields.update(msg.fields)
        encrypted.fields["id"] = self.wire_id
        encrypted.fields["body"] = OMEMO_FALLBACK_BODY
        return encrypted, []


class _FakeOmemoFail:
    """Stand-in whose encrypt_message FAILS (no devices): returns (None, errors)."""

    def __init__(self):
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        return None, ["no OMEMO devices"]


class _FakeDeviceInfo:
    """Stand-in for the slixmpp_omemo DeviceInformation returned alongside the
    decrypted stanza by decrypt_message(): carries the sending device's
    ``trust_level_name`` (TrustLevel values: TRUSTED / BLINDLY_TRUSTED /
    UNDECIDED / DISTRUSTED). TRUSTED is only assigned after manual fingerprint
    verification; BLINDLY_TRUSTED is auto-assigned when allow_untrusted=true."""

    def __init__(self, trust_level_name: str):
        self.device_id = 7
        self.trust_level_name = trust_level_name


class _FakeOmemoDecrypt:
    """Stand-in for the slixmpp-omemo plugin whose decrypt_message SUCCEEDS:
    returns a prebuilt DECRYPTED stanza (independent of the wire stanza, like
    the installed slixmpp-omemo) plus device info whose ``trust_level_name``
    is configurable (default TRUSTED — a manually verified device)."""

    def __init__(self, decrypted, trust_level_name: str = "TRUSTED"):
        self._decrypted = decrypted
        self._trust_level_name = trust_level_name
        self.decrypt_calls = []

    async def decrypt_message(self, msg):
        self.decrypt_calls.append(msg)
        return self._decrypted, _FakeDeviceInfo(self._trust_level_name)


class _FakeOmemoDecryptWireCopy:
    """Stand-in whose decrypt_message reproduces the REAL slixmpp_omemo
    2.2.0 xep_0384.decrypt_message() behavior exactly (OpenCode PR #15
    comment 1690, finding 1): the decrypted stanza is copy(wire stanza) —
    the body is deleted then set to the decrypted plaintext and the
    <encrypted/> elements are removed — so the wire <reply/> and <fallback/>
    elements are RETAINED on the decrypted stanza (they are not part of the
    authenticated payload; twomemo SCE unpacking is NotImplementedError).
    The device trust level is configurable (default TRUSTED) and, per
    decision-19, must NOT license a quote from an OMEMO-carrying stanza."""

    def __init__(self, plaintext: str, trust_level_name: str = "TRUSTED"):
        self._plaintext = plaintext
        self._trust_level_name = trust_level_name
        self.decrypt_calls = []

    async def decrypt_message(self, msg):
        from copy import copy

        self.decrypt_calls.append(msg)
        decrypted = copy(msg)
        # Remove the fallback body, then the OMEMO elements (library order).
        del decrypted["body"]
        for ns in (
            "{eu.siacs.conversations.axolotl}encrypted",
            "{urn:xmpp:omemo:2}encrypted",
        ):
            for elt in decrypted.xml.findall(ns):
                decrypted.xml.remove(elt)
        # oldmemo: set the body to the decrypted plaintext. The wire
        # <reply/> + <fallback/> elements ride along on the copy.
        decrypted["body"] = self._plaintext
        return decrypted, _FakeDeviceInfo(self._trust_level_name)


class _FakeOmemoDecryptFail:
    """Stand-in whose decrypt_message RAISES (undecryptable stanza); mirrors
    the adapter's recovery-notice seams (build_recovery_message /
    encrypt_message)."""

    def __init__(self):
        self.decrypt_calls = []
        self.recovery_calls = []

    async def decrypt_message(self, msg):
        self.decrypt_calls.append(msg)
        raise RuntimeError("simulated decryption failure")

    async def build_recovery_message(self, sender_bare, text):
        self.recovery_calls.append((sender_bare, text))

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        return None, ["no OMEMO devices"]


class _FakeConnectClient:
    """Offline stand-in for ClientXMPP that drives connect() up to session_start.

    ``fail_plugins`` names make register_plugin() raise, simulating a slixmpp
    without that plugin (the adapter's optional-registration fallback).
    """

    def __init__(self, fail_plugins=()):
        self.fail_plugins = set(fail_plugins)
        self.registered = []
        self.handlers = {}
        self.plugin = {}
        self.boundjid = JID("hermes@example.com/Hermes")
        self.use_message_ids = False

    def register_plugin(self, name, *args, **kwargs):
        if name in self.fail_plugins:
            raise RuntimeError(f"simulated missing plugin: {name}")
        self.registered.append(name)

    def add_event_handler(self, event, handler):
        self.handlers[event] = handler

    def connect(self, host=None, port=None):
        # Fire session_start like a real server would; the handler is a
        # coroutine, so schedule it on the running loop.
        handler = self.handlers.get("session_start")
        if handler is not None:
            asyncio.get_running_loop().create_task(handler(None))
        return None

    def send_presence(self, *args, **kwargs):
        pass

    def get_roster(self):
        return None


@pytest.fixture
def adapter_factory(monkeypatch):
    """Build XMPPAdapter instances offline: fake config, dict-driven secrets.

    ``omemo`` is installed as the adapter's ``_omemo_plugin()`` result (None
    by default). Closes the httpx client each __init__ creates so tests do not
    leak them.
    """
    created = []

    def _make(secrets=None, omemo=None):
        merged = dict(DEFAULT_SECRETS)
        merged.update(secrets or {})
        monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(merged))
        inst = adapter.XMPPAdapter(FakeConfig())
        monkeypatch.setattr(inst, "_omemo_plugin", lambda: omemo)
        # Authorization is not what these tests pin: allow every sender so a
        # future auth gate cannot mask the routing.
        monkeypatch.setattr(inst, "_sender_authorized", lambda bare: True)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


def _feed(inst, monkeypatch, msg):
    """Run _on_message with a recording handle_message; return the events."""
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)
    _run(inst._on_message(msg))
    return recorder.events


def _make_inbound(inner_xml: str, stanza_id: str = "s1", msg_type: str = "chat", sender: str = DM_FULL) -> Message:
    """Build a real inbound slixmpp Message by parsing XML — the way stanzas
    arrive from the wire, so the stanza plugins bind to their elements."""
    return Message(
        xml=ET.fromstring(
            f'<message xmlns="jabber:client" type="{msg_type}" '
            f'from="{sender}" to="hermes@example.com" id="{stanza_id}">'
            f"{inner_xml}</message>"
        )
    )


def _reply_inner_xml(body_text: str, reply_id: str, reply_to: str, quoted: str | None = None) -> str:
    """Inner XML of an inbound reply stanza: <body/>, <reply/>, and — when
    ``quoted`` is given — the XEP-0428 fallback markers covering the quoted
    prefix of the body (body_text must start with ``quoted``)."""
    parts = [f"<body>{_xml_escape(body_text)}</body>"]
    parts.append(
        f'<reply xmlns="{REPLY_NS}" to="{_xml_escape(reply_to)}" '
        f'id="{_xml_escape(reply_id)}"/>'
    )
    if quoted is not None:
        parts.append(
            f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
            f'<body start="0" end="{len(quoted)}"/></fallback>'
        )
    return "".join(parts)


def _make_sending_adapter(adapter_factory, secrets=None, omemo=None, with_threads=True):
    """Adapter + fake client for the outbound seams; returns (inst, threads)."""
    inst = adapter_factory(secrets, omemo=omemo)
    client = _FakeClient()
    threads = _FakeXep0461(client)
    if with_threads:
        client.plugin["xep_0461"] = threads
    inst.client = client
    return inst, threads


def _drive_connect(inst, monkeypatch, fake_client):
    """Drive connect() offline against a fake client; returns its result."""
    monkeypatch.setattr(adapter, "ClientXMPP", lambda *a, **k: fake_client)
    # No runtime-status file writes from the test process.
    monkeypatch.setattr(inst, "_write_runtime_status_safe", lambda *a, **k: None)

    async def _drive():
        ok = await inst.connect()
        task = inst._keepalive_task
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        return ok

    return _run(_drive())


# ----------------------------------------------------------------------
# Registration (real slixmpp wire form + connect() fallback)
# ----------------------------------------------------------------------


def test_xep_0461_make_reply_wire_form_offline():
    """The repo .venv slixmpp provides xep_0461 once xep_0030 is registered
    (xep_0428 auto-loads as a dependency), and make_reply() must produce the
    wire form _send_text() relies on: a <reply to=... id=.../> child, the
    chunk as <body/>, and NO quoted fallback content (the adapter passes no
    fallback argument — per XEP-0461 the <reply/> element carries only the
    id/to attributes, Reply.interfaces == {"id", "to"})."""
    from slixmpp import ClientXMPP

    client = ClientXMPP("bot@example.com", "secret")
    client.use_message_ids = True
    # Same registration order dependency as adapter.connect() (xep_0030 first).
    client.register_plugin("xep_0030")
    client.register_plugin("xep_0461")
    assert "xep_0461" in client.plugin
    assert "xep_0428" in client.plugin  # dependency auto-loaded by register_plugin

    plugin = client.plugin["xep_0461"]
    msg = plugin.make_reply(
        "alice@example.com/home", "orig-123",
        mto="alice@example.com", mbody="hello", mtype="chat",
    )
    reply_el = msg.xml.find(f"{{{REPLY_NS}}}reply")
    assert reply_el is not None
    assert reply_el.get("to") == "alice@example.com/home"
    assert reply_el.get("id") == "orig-123"
    assert msg.get("body") == "hello"
    # No XEP-0428 fallback element and no quoted text prepended to the body.
    assert msg.xml.find(f"{{{FALLBACK_NS}}}fallback") is None
    assert "orig-123" not in (msg.get("body") or "")


def test_make_reply_stanza_to_hint_groupchat_vs_dm_offline(adapter_factory):
    """Real-slixmpp pin of review r2 F2: _make_reply_stanza() OMITS the
    optional <reply/> 'to' author hint for groupchat sends (attribute
    removed — probed against the .venv slixmpp 1.18 _set_attr semantics:
    setting the interface to '' deletes the attribute) and KEEPS it for DMs,
    where the chat partner is the quoted author."""
    from slixmpp import ClientXMPP

    inst = adapter_factory()
    client = ClientXMPP("bot@example.com", "secret")
    client.use_message_ids = True
    client.register_plugin("xep_0030")
    client.register_plugin("xep_0461")
    inst.client = client

    room_stanza = inst._make_reply_stanza(JID(ROOM), "room-msg-1", "hello", "groupchat")
    room_reply = room_stanza.xml.find(f"{{{REPLY_NS}}}reply")
    assert room_reply is not None
    assert "to" not in room_reply.attrib, "groupchat reply must omit the optional to hint"
    assert room_reply.get("id") == "room-msg-1"
    assert room_stanza.get("body") == "hello"

    dm_stanza = inst._make_reply_stanza(JID(DM_BARE), "orig-123", "hello", "chat")
    dm_reply = dm_stanza.xml.find(f"{{{REPLY_NS}}}reply")
    assert dm_reply is not None
    assert dm_reply.get("to") == DM_BARE, "DM reply keeps the to hint (chat partner = quoted author)"
    assert dm_reply.get("id") == "orig-123"


def test_connect_registers_xep_0461_when_available(adapter_factory, monkeypatch):
    """connect() registers xep_0461 alongside the other plugins when the
    slixmpp provides it."""
    inst = adapter_factory()
    fake = _FakeConnectClient()
    ok = _drive_connect(inst, monkeypatch, fake)
    assert ok is True
    assert "xep_0461" in fake.registered


def test_connect_continues_when_xep_0461_missing(adapter_factory, monkeypatch, caplog):
    """Registration fallback: when register_plugin("xep_0461") raises (old
    slixmpp), connect() CONTINUES (same try/except pattern as
    xep_0424/xep_0444) and logs a warning — the whole connect must not fail
    over an optional capability."""
    inst = adapter_factory()
    fake = _FakeConnectClient(fail_plugins={"xep_0461"})
    with caplog.at_level(logging.WARNING, logger="adapter"):
        ok = _drive_connect(inst, monkeypatch, fake)
    assert ok is True, "connect must continue without the optional xep_0461 plugin"
    assert "xep_0461" not in fake.registered
    # The neighbouring optional plugins still registered around the failure.
    assert "xep_0424" in fake.registered
    assert "xep_0444" in fake.registered
    assert any("xep_0461 unavailable" in r.getMessage() for r in caplog.records)


# ----------------------------------------------------------------------
# Inbound reply context extraction
# ----------------------------------------------------------------------


def test_inbound_reply_with_fallback_markers(adapter_factory, monkeypatch):
    """A stanza with <reply/> AND XEP-0428 fallback markers puts the
    replied-to message id and the QUOTED text of the replied-to message
    (body[start:end] sliced from the single validated _reply_fallback_span —
    the XEP-0428 fallback portion of the body) on the
    event, per the hermes contract (reply_to_text = text of the replied-to
    message, rendered by the gateway as a 'Replying to:' pointer)."""
    inst = adapter_factory()
    quoted = "> Bob:\n> original question\n"
    body_text = quoted + "my answer"
    msg = _make_inbound(_reply_inner_xml(body_text, "orig-123", DM_FULL, quoted=quoted))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-123"
    assert ev.reply_to_text == quoted


def test_inbound_reply_text_is_quoted_not_own_text(adapter_factory, monkeypatch):
    """Explicit pin of the orchestrator ruling: with fallback markers present,
    reply_to_text must be the QUOTED (replied-to) text, NOT the reply's own
    new text — strip_fallback_content() would return the own text and make
    the gateway render 'Replying to:' pointing at the user's own new message.
    fastfinge@7e627d9 has that upstream slip; we do not port it bug-for-bug
    (decision-2). The own text still reaches the LLM as the event text."""
    inst = adapter_factory()
    quoted = "> Bob:\n> original question\n"
    own_text = "my answer"
    body_text = quoted + own_text
    msg = _make_inbound(_reply_inner_xml(body_text, "orig-999", DM_FULL, quoted=quoted))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-999"
    assert ev.reply_to_text == quoted
    assert ev.reply_to_text != own_text, "reply_to_text must not be the reply's own new text"
    assert own_text in ev.text  # the own text is still delivered as the message text


def test_inbound_reply_without_fallback_markers_text_none(adapter_factory, monkeypatch):
    """A stanza with <reply/> but NO XEP-0428 fallback markers: no quoted text
    is available, so reply_to_text is None (the raw body is the reply's own
    text and is deliberately not used — the gateway then skips the reply
    pointer) — while reply_to_message_id is still extracted from the
    <reply/> id."""
    inst = adapter_factory()
    msg = _make_inbound(_reply_inner_xml("plain reply no markers", "orig-456", DM_FULL))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-456"
    assert ev.reply_to_text is None


def test_inbound_reply_aesgcm_guard_nulls_text(adapter_factory, monkeypatch):
    """XEP-0454 guard: an aesgcm:// URL inside the QUOTED XEP-0428 fallback
    region carries its AES-256-GCM key in the fragment, so reply_to_text is
    nulled — key-bearing text must never reach the LLM through the reply
    context. The replied-to id is still extracted. (The aesgcm fragment here
    is deliberately invalid so the media download path returns before any
    network I/O.)"""
    inst = adapter_factory()
    quoted = "> Bob:\n> see aesgcm://example.com/f#abc\n"
    body_text = quoted + "my answer"
    msg = _make_inbound(_reply_inner_xml(body_text, "orig-789", DM_FULL, quoted=quoted))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-789"
    assert ev.reply_to_text is None


def test_inbound_no_reply_element_both_none(adapter_factory, monkeypatch):
    """No <reply/> element on the wire -> both fields None. Pins the
    auto-vivification trap: slixmpp's msg.get("reply") returns an empty
    auto-vivified element even when nothing is on the wire, so presence must
    be checked on the raw XML."""
    inst = adapter_factory()
    msg = _make_inbound(f"<body>{_xml_escape('hello there')}</body>")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id is None
    assert ev.reply_to_text is None


def test_inbound_groupchat_reply_context_extracted(adapter_factory, monkeypatch):
    """Inbound groupchat stanza (tracked room, XMPP_ALLOW_BOTS=all so the
    mention gate is bypassed — tests/test_muc_mentions.py pattern) carrying
    <reply/> + XEP-0428 markers: the reply context is extracted exactly like
    in DMs. Rooms are the plaintext default (decision-1) and the path where
    threading actually fires, so the room case must be pinned too."""
    inst = adapter_factory({"XMPP_ALLOW_BOTS": "all"})
    inst._muc_rooms = {ROOM}  # room-tracking contract (tests/test_muc.py)
    quoted = "> Bob:\n> room question\n"
    body_text = quoted + "room answer"
    inner = _reply_inner_xml(body_text, "room-orig-1", f"{ROOM}/bob", quoted=quoted)
    msg = _make_inbound(inner, stanza_id="g1", msg_type="groupchat", sender=f"{ROOM}/alice")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.source.chat_id == ROOM
    assert ev.reply_to_message_id == "room-orig-1"
    assert ev.reply_to_text == quoted


# ----------------------------------------------------------------------
# Outbound reply threading
# ----------------------------------------------------------------------


def test_outbound_first_chunk_threads_later_chunks_plain(adapter_factory):
    """Only the FIRST chunk threads: chunk 0 is built with make_reply (reply
    to = the resolved recipient, reply id = reply_to, mto/mbody/mtype passed
    through), later chunks stay plain make_message stanzas."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._record_inbound_reply_target(
        DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT
    )
    chunk1 = "x" * adapter._WIRE_CHUNK_SIZE
    chunk2 = "y" * 500
    result = _run(inst.send(DM_BARE, chunk1 + chunk2, reply_to="orig-123"))
    assert result.success is True, f"send failed: {result.error}"

    assert len(threads.calls) == 1, "exactly one chunk may thread"
    call = threads.calls[0]
    assert call["reply_to"] == DM_BARE
    assert call["reply_id"] == "orig-123"
    assert call["kwargs"]["mto"] == DM_BARE
    assert call["kwargs"]["mbody"] == chunk1
    assert call["kwargs"]["mtype"] == "chat"

    assert len(inst.client.sent) == 2
    first, second = inst.client.sent
    # F2: in DMs the optional to hint stays — the chat partner IS the quoted
    # author, so the hint is the conversation JID.
    assert first.fields["reply"]["to"] == DM_BARE
    assert first.fields.get("reply") == {"to": DM_BARE, "id": "orig-123"}
    assert first.fields.get("body") == chunk1
    assert "reply" not in second.fields
    assert second.fields.get("body") == chunk2
    # make_reply delegates to client.make_message (real slixmpp does too), so
    # the counter counts both stanza builds: threaded chunk 0 + plain chunk 1.
    assert inst.client.make_calls == 2

    # PR #9: each chunk's id is recorded only after its own send(); the last
    # enqueued chunk wins.
    assert inst._last_sent_id[DM_BARE] == second.fields["id"]
    assert result.message_id == second.fields["id"]


def test_outbound_reply_to_none_all_plain(adapter_factory):
    """reply_to=None -> every chunk is a plain make_message stanza; make_reply
    is never called."""
    inst, threads = _make_sending_adapter(adapter_factory)
    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True
    assert threads.calls == []
    assert inst.client.make_calls == 1
    assert len(inst.client.sent) == 1
    assert "reply" not in inst.client.sent[0].fields


def test_outbound_plugin_unavailable_sends_plain(adapter_factory, caplog):
    """Plugin unavailable -> plain send with a debug log (documented
    degradation; connect() already warned at registration time)."""
    inst, threads = _make_sending_adapter(adapter_factory, with_threads=False)
    inst._record_inbound_reply_target(
        DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT
    )
    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result = _run(inst.send(DM_BARE, "hello", reply_to="orig-123"))
    assert result.success is True
    assert threads.calls == []
    assert inst.client.make_calls == 1
    assert len(inst.client.sent) == 1
    assert "reply" not in inst.client.sent[0].fields
    assert any("xep_0461 unavailable" in r.getMessage() for r in caplog.records)


def test_outbound_forced_omemo_dm_sent_unthreaded(adapter_factory, caplog):
    """Forced-OMEMO DM (fail-closed) with reply_to: the message is STILL sent
    — encrypted on the OMEMO path — but never threaded: make_reply is not
    called and the stanza that fed encrypt_message was built plain
    (documented choice: encrypt_message() clears the stanza payload, and
    fastfinge's _send_encrypted does not thread either)."""
    omemo = _FakeOmemo()
    inst, threads = _make_sending_adapter(
        adapter_factory, secrets={"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo
    )
    inst._omemo_chats.add(DM_BARE)  # forced-OMEMO DM
    inst._record_inbound_reply_target(
        DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT
    )
    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result = _run(inst.send(DM_BARE, "hello", reply_to="orig-123"))
    assert result.success is True, f"send failed: {result.error}"

    assert len(omemo.encrypt_calls) == 1
    assert len(inst.client.sent) == 1
    sent = inst.client.sent[0]
    assert sent.fields.get("body") == OMEMO_FALLBACK_BODY

    assert threads.calls == [], "the OMEMO path must never call make_reply"
    assert "reply" not in omemo.encrypt_calls[0]["msg"].fields
    assert "reply" not in sent.fields
    assert any("OMEMO-encrypted" in r.getMessage() for r in caplog.records)

    # PR #9: the encrypted stanza's id is the recorded last-sent id.
    assert inst._last_sent_id[DM_BARE] == sent.fields["id"]
    assert result.message_id == sent.fields["id"]


def test_outbound_omemo_attempt_failed_fallback_threads(adapter_factory):
    """Non-forced DM whose opportunistic OMEMO attempt FAILS: the chunk falls
    back to the plaintext emission, where it IS threaded (reply threading is
    plaintext-path only — this pins the documented fallback behavior; the
    plain stanza that fed the attempt was never sent)."""
    omemo = _FakeOmemoFail()
    inst, threads = _make_sending_adapter(
        adapter_factory, secrets={"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo
    )
    # NOT in _omemo_chats: non-forced DM, encryption failure falls back to
    # plaintext (decision-1 fail-closed applies to forced chats only) when the
    # reply target is explicitly known_plaintext.
    inst._record_inbound_reply_target(
        DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT
    )
    result = _run(inst.send(DM_BARE, "hello", reply_to="orig-123"))
    assert result.success is True, f"send failed: {result.error}"

    assert len(omemo.encrypt_calls) == 1
    assert "reply" not in omemo.encrypt_calls[0]["msg"].fields  # attempt fed a plain stanza
    assert len(threads.calls) == 1, "the plaintext fallback emission threads chunk 0"
    assert len(inst.client.sent) == 1
    sent = inst.client.sent[0]
    assert sent.fields.get("reply") == {"to": DM_BARE, "id": "orig-123"}
    assert sent.fields.get("body") == "hello"
    assert inst._last_sent_id[DM_BARE] == sent.fields["id"]
    assert result.message_id == sent.fields["id"]


def test_outbound_room_first_chunk_threads_groupchat(adapter_factory):
    """Room case: rooms are the plaintext default (decision-1) and the path
    where threading actually fires. An outbound send to a tracked room with
    reply_to threads the FIRST chunk as a groupchat reply via make_reply
    (mtype="groupchat", addressed to the room bare JID), later chunks plain."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._muc_rooms = {ROOM}  # room-tracking contract (tests/test_muc.py)
    inst._record_inbound_reply_target(
        ROOM,
        "room-msg-1",
        adapter._REPLY_TARGET_PLAINTEXT,
        namespace=adapter._REPLY_TARGET_NS_ROOM_CANONICAL,
    )
    chunk1 = "x" * adapter._WIRE_CHUNK_SIZE
    chunk2 = "y" * 100
    result = _run(inst.send(ROOM, chunk1 + chunk2, reply_to="room-msg-1"))
    assert result.success is True, f"send failed: {result.error}"

    assert len(threads.calls) == 1, "exactly one chunk may thread"
    call = threads.calls[0]
    assert call["reply_id"] == "room-msg-1"
    assert call["kwargs"]["mto"] == ROOM
    assert call["kwargs"]["mbody"] == chunk1
    assert call["kwargs"]["mtype"] == "groupchat"

    assert len(inst.client.sent) == 2
    first, second = inst.client.sent
    assert first.mtype == "groupchat"
    # F2: in groupchat the optional <reply/> "to" author hint is OMITTED (the
    # room JID is not the quoted author); clients resolve the reply by id.
    assert "to" not in first.fields["reply"]
    assert first.fields["reply"]["id"] == "room-msg-1"
    assert first.fields.get("body") == chunk1
    assert second.mtype == "groupchat"
    assert "reply" not in second.fields
    assert second.fields.get("body") == chunk2
    # make_reply delegates to client.make_message (real slixmpp does too), so
    # the counter counts both stanza builds: threaded chunk 0 + plain chunk 1.
    assert inst.client.make_calls == 2
    assert inst._last_sent_id[ROOM] == second.fields["id"]
    assert result.message_id == second.fields["id"]


# ----------------------------------------------------------------------
# Instance-local outbound target ids (TASK-22 follow-up)
# ----------------------------------------------------------------------


def test_outbound_text_target_ids_are_instance_local_and_monotonic(adapter_factory):
    inst, _ = _make_sending_adapter(adapter_factory)
    prefix = inst._outbound_target_prefix
    assert prefix.startswith("hx-") and len(prefix) == len("hx-") + 16
    inst._record_inbound_reply_target(
        DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT
    )

    first = _run(inst.send(DM_BARE, "one"))
    second = _run(inst.send(DM_BARE, "two", reply_to="orig-123"))
    assert first.success is True and second.success is True

    first_id = inst.client.sent[0].fields["id"]
    second_id = inst.client.sent[1].fields["id"]
    assert first_id.startswith(prefix + "-")
    assert second_id.startswith(prefix + "-")
    assert first_id != second_id
    assert int(first_id.rsplit("-", 1)[1]) + 1 == int(second_id.rsplit("-", 1)[1])
    assert first.message_id == first_id
    assert second.message_id == second_id
    assert inst._resolve_outbound_target_state(DM_BARE, first_id) == (
        adapter._REPLY_TARGET_PLAINTEXT
    )
    assert inst._resolve_outbound_target_state(DM_BARE, second_id) == (
        adapter._REPLY_TARGET_PLAINTEXT
    )


def test_outbound_text_target_id_not_reused_after_tracking_eviction(adapter_factory):
    """Evicting bounded per-chat tracking must not let a later send reuse its id."""
    inst, _ = _make_sending_adapter(adapter_factory)
    first = _run(inst.send(DM_BARE, "one"))
    assert first.success is True
    first_id = inst.client.sent[0].fields["id"]

    inst._last_sent_id.pop(DM_BARE, None)
    inst._retractable_ids.pop(DM_BARE, None)
    for attr in (
        "_outbound_plaintext_ids",
        "_outbound_protected_ids",
        "_outbound_ambiguous_ids",
        "_outbound_independent_ids",
        "_outbound_chain_root_of",
    ):
        getattr(inst, attr).pop(DM_BARE, None)

    second = _run(inst.send(DM_BARE, "two"))
    assert second.success is True
    second_id = inst.client.sent[1].fields["id"]
    assert second_id != first_id
    assert second_id.startswith(inst._outbound_target_prefix + "-")
    assert second.message_id == second_id
    assert inst._resolve_outbound_target_state(DM_BARE, second_id) == (
        adapter._REPLY_TARGET_PLAINTEXT
    )


def test_outbound_omemo_library_preserved_expected_id(adapter_factory):
    omemo = _FakeOmemo()
    inst, _ = _make_sending_adapter(
        adapter_factory, secrets={"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo
    )
    inst._omemo_chats.add(DM_BARE)
    result = _run(inst.send(DM_BARE, "secret text"))
    assert result.success is True, f"send failed: {result.error}"

    expected_id = omemo.encrypt_calls[0]["msg"].fields["id"]
    sent = inst.client.sent[0]
    assert sent.fields["id"] == expected_id
    assert expected_id.startswith(inst._outbound_target_prefix + "-")
    assert result.message_id == expected_id
    assert inst._last_sent_id[DM_BARE] == expected_id
    assert inst._resolve_outbound_target_state(DM_BARE, expected_id) == (
        adapter._REPLY_TARGET_PROTECTED
    )


def test_outbound_omemo_library_missing_id_is_filled_with_expected(adapter_factory):
    omemo = _FakeOmemoDropId()
    inst, _ = _make_sending_adapter(
        adapter_factory, secrets={"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo
    )
    inst._omemo_chats.add(DM_BARE)
    result = _run(inst.send(DM_BARE, "secret text"))
    assert result.success is True, f"send failed: {result.error}"

    expected_id = omemo.encrypt_calls[0]["msg"].fields["id"]
    sent = inst.client.sent[0]
    assert sent.fields["id"] == expected_id
    assert expected_id.startswith(inst._outbound_target_prefix + "-")
    assert result.message_id == expected_id
    assert inst._last_sent_id[DM_BARE] == expected_id
    assert inst._resolve_outbound_target_state(DM_BARE, expected_id) == (
        adapter._REPLY_TARGET_PROTECTED
    )


def test_outbound_omemo_library_substituted_id_protects_both_and_reports_wire_id(
    adapter_factory,
):
    omemo = _FakeOmemoSubstituteId()
    inst, _ = _make_sending_adapter(
        adapter_factory, secrets={"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo
    )
    inst._omemo_chats.add(DM_BARE)
    result = _run(inst.send(DM_BARE, "secret text"))
    assert result.success is True, f"send failed: {result.error}"

    expected_id = omemo.encrypt_calls[0]["msg"].fields["id"]
    sent = inst.client.sent[0]
    wire_id = sent.fields["id"]
    assert wire_id == "substituted-wire-id"
    assert wire_id != expected_id
    assert result.message_id == wire_id
    assert inst._last_sent_id[DM_BARE] == wire_id
    assert inst._resolve_outbound_target_state(DM_BARE, wire_id) == (
        adapter._REPLY_TARGET_PROTECTED
    )
    assert inst._resolve_outbound_target_state(DM_BARE, expected_id) == (
        adapter._REPLY_TARGET_PROTECTED
    )


def test_clear_text_observed_collision_withholds_known_clear(adapter_factory, caplog):
    inst, _ = _make_sending_adapter(adapter_factory)
    expected_id = inst._next_outbound_target_id()
    first = inst.client.make_message(mto=JID(DM_BARE), mtype="chat")
    first["body"] = "one"
    first["id"] = expected_id
    assert inst._record_enqueued_id(
        DM_BARE, first, expected_id=expected_id
    ) == expected_id
    assert inst._resolve_outbound_target_state(DM_BARE, expected_id) == (
        adapter._REPLY_TARGET_PLAINTEXT
    )

    duplicate = inst.client.make_message(mto=JID(DM_BARE), mtype="chat")
    duplicate["body"] = "two"
    duplicate["id"] = expected_id
    with caplog.at_level(logging.WARNING, logger="adapter"):
        wire_id = inst._record_enqueued_id(
            DM_BARE, duplicate, expected_id=expected_id
        )

    assert wire_id == expected_id
    assert inst._resolve_outbound_target_state(DM_BARE, wire_id) != (
        adapter._REPLY_TARGET_PLAINTEXT
    )
    assert any(
        "outbound text target id authority mismatch" in r.getMessage()
        for r in caplog.records
    )


def test_clear_text_wire_id_mismatch_withholds_known_clear(adapter_factory, caplog):
    inst, _ = _make_sending_adapter(adapter_factory)
    expected_id = inst._next_outbound_target_id()
    msg = inst.client.make_message(mto=JID(DM_BARE), mtype="chat")
    msg["body"] = "hello"
    msg["id"] = "foreign-wire-id"

    with caplog.at_level(logging.WARNING, logger="adapter"):
        wire_id = inst._record_enqueued_id(
            DM_BARE, msg, expected_id=expected_id
        )

    assert wire_id == "foreign-wire-id"
    assert inst._last_sent_id[DM_BARE] == wire_id
    assert inst._resolve_outbound_target_state(DM_BARE, wire_id) != (
        adapter._REPLY_TARGET_PLAINTEXT
    )
    assert any(
        "outbound text target id authority mismatch" in r.getMessage()
        for r in caplog.records
    )


# ----------------------------------------------------------------------
# PR #9 enqueued-id semantics for reply stanzas
# ----------------------------------------------------------------------


def test_enqueued_id_recorded_only_after_successful_send(adapter_factory):
    """PR #9 round 5 preserved for reply stanzas: the id is recorded (last-sent
    id + TASK-23 retractable window) ONLY after the stanza's send() succeeded.
    A reply stanza whose send() raises is built but never recorded — the
    previous valid last-sent id is preserved."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._record_inbound_reply_target(
        DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT
    )
    inst._record_inbound_reply_target(
        DM_BARE, "orig-456", adapter._REPLY_TARGET_PLAINTEXT
    )

    ok = _run(inst.send(DM_BARE, "first"))
    assert ok.success is True
    first_id = inst._last_sent_id[DM_BARE]

    inst.client.fail_send = True
    failed = _run(inst.send(DM_BARE, "second", reply_to="orig-123"))
    assert failed.success is False
    assert inst._last_sent_id[DM_BARE] == first_id, "previous valid id must be preserved"
    # The reply stanza was built (make_reply called) but never enqueued.
    assert len(threads.calls) == 1
    assert len(inst.client.sent) == 1  # only the first send is on the wire
    assert list(inst._retractable_ids[DM_BARE]) == [first_id]

    inst.client.fail_send = False
    ok2 = _run(inst.send(DM_BARE, "third", reply_to="orig-456"))
    assert ok2.success is True
    reply_id = inst.client.sent[-1].fields["id"]
    assert reply_id != first_id
    assert inst._last_sent_id[DM_BARE] == reply_id
    assert ok2.message_id == reply_id
    # TASK-23 interop: the enqueued reply stanza is retractable like any send.
    assert reply_id in inst._retractable_ids[DM_BARE]
    assert first_id in inst._retractable_ids[DM_BARE]


# ----------------------------------------------------------------------
# F1: groupchat reply anchor (XEP-0461 §4.1 + XEP-0359)
# ----------------------------------------------------------------------


def test_inbound_groupchat_reply_anchor_is_room_stanza_id(adapter_factory, monkeypatch):
    """A groupchat event anchors its reply on the ROOM-ASSIGNED XEP-0359
    stanza-id (by == the room bare JID exactly, direct children only), NOT on
    the stanza id attribute — event.message_id keeps its existing semantics
    (the stanza id attribute) untouched."""
    inst = adapter_factory({"XMPP_ALLOW_BOTS": "all"})
    inst._muc_rooms = {ROOM}  # room-tracking contract (tests/test_muc.py)
    inner = (
        f"<body>{_xml_escape('hello room')}</body>"
        f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="S1"/>'
    )
    msg = _make_inbound(inner, stanza_id="m1", msg_type="groupchat", sender=f"{ROOM}/alice")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.message_id == "m1"
    assert ev.reply_anchor_override == "S1"


def test_inbound_groupchat_without_stanza_id_anchor_empty_string(adapter_factory, monkeypatch):
    """When the room assigned no XEP-0359 stanza-id, the groupchat reply
    anchor is EXACTLY "" (core do-not-quote semantics: the message cannot be
    replied to per XEP-0461 §4.1, so the send goes out unthreaded) — not
    None."""
    inst = adapter_factory({"XMPP_ALLOW_BOTS": "all"})
    inst._muc_rooms = {ROOM}
    msg = _make_inbound(
        f"<body>{_xml_escape('hello room')}</body>",
        stanza_id="m2", msg_type="groupchat", sender=f"{ROOM}/alice",
    )
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_anchor_override == ""
    assert ev.reply_anchor_override is not None


def test_inbound_dm_reply_anchor_none(adapter_factory, monkeypatch):
    """Non-groupchat events keep the None default (the core derives the reply
    anchor from message_id) — even when the DM stanza carries a stanza-id
    element."""
    inst = adapter_factory()
    inner = (
        f"<body>{_xml_escape('hello')}</body>"
        f'<stanza-id xmlns="urn:xmpp:sid:0" by="{DM_BARE}" id="S5"/>'
    )
    msg = _make_inbound(inner, stanza_id="d1")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    assert events[0].reply_anchor_override is None


def test_inbound_groupchat_resourced_stanza_id_by_ignored(adapter_factory, monkeypatch):
    """A stanza-id whose `by` is a RESOURCED JID (room/nick) is not the
    room's own assignment — XEP-0359 `by` must equal the room bare JID
    exactly — so it is ignored and the anchor stays ""."""
    inst = adapter_factory({"XMPP_ALLOW_BOTS": "all"})
    inst._muc_rooms = {ROOM}
    inner = (
        f"<body>{_xml_escape('hello room')}</body>"
        f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}/alice" id="S9"/>'
    )
    msg = _make_inbound(inner, stanza_id="m3", msg_type="groupchat", sender=f"{ROOM}/alice")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    assert events[0].reply_anchor_override == ""


def test_outbound_room_reply_to_stanza_id_threads_first_chunk(adapter_factory):
    """Outbound groupchat send with reply_to = the room-assigned stanza-id:
    the FIRST chunk is a groupchat message to the room bare JID whose
    <reply/> carries id=S1 and NO to attribute (the XEP-0461 §4.1 anchor);
    later chunks are plain follow-ups with no reply element."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._muc_rooms = {ROOM}
    inst._record_inbound_reply_target(
        ROOM,
        "S1",
        adapter._REPLY_TARGET_PLAINTEXT,
        namespace=adapter._REPLY_TARGET_NS_ROOM_CANONICAL,
    )
    chunk1 = "x" * adapter._WIRE_CHUNK_SIZE
    chunk2 = "y" * 100
    result = _run(inst.send(ROOM, chunk1 + chunk2, reply_to="S1"))
    assert result.success is True, f"send failed: {result.error}"

    assert len(threads.calls) == 1, "exactly one chunk may thread"
    call = threads.calls[0]
    assert call["reply_id"] == "S1"
    assert call["kwargs"]["mto"] == ROOM
    assert call["kwargs"]["mtype"] == "groupchat"

    assert len(inst.client.sent) == 2
    first, second = inst.client.sent
    assert first.mtype == "groupchat"
    assert first.mto == ROOM, "addressed to the room bare JID"
    assert first.fields["reply"] == {"id": "S1"}, "groupchat reply omits the to hint"
    assert first.fields.get("body") == chunk1
    assert "reply" not in second.fields
    assert second.fields.get("body") == chunk2


def test_outbound_room_reply_to_empty_string_unthreaded(adapter_factory):
    """reply_to="" (the room assigned no stanza-id, so the core's reply
    anchor is the do-not-quote empty string) is falsy at the threading gate:
    NO chunk carries a <reply/> element — the send goes out unthreaded."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._muc_rooms = {ROOM}
    result = _run(inst.send(ROOM, "hello room", reply_to=""))
    assert result.success is True, f"send failed: {result.error}"
    assert threads.calls == []
    assert len(inst.client.sent) == 1
    sent = inst.client.sent[0]
    assert sent.mtype == "groupchat"
    assert "reply" not in sent.fields


# ----------------------------------------------------------------------
# F2: quote confidentiality (XEP-0454 + OMEMO)
# ----------------------------------------------------------------------


def test_inbound_reply_aesgcm_in_own_text_keeps_quote(adapter_factory, monkeypatch):
    """No over-blocking: an aesgcm:// URL in the reply's OWN text — OUTSIDE
    the quoted XEP-0428 fallback region — does NOT null reply_to_text; the
    guard scans the exact transmitted quote, not the whole body. (The
    fragment is deliberately invalid so the media download path returns
    before any network I/O.)"""
    inst = adapter_factory()
    quoted = "> Bob:\n> original question\n"
    own_text = "my answer, see aesgcm://example.com/f#abc"
    body_text = quoted + own_text
    msg = _make_inbound(_reply_inner_xml(body_text, "orig-555", DM_FULL, quoted=quoted))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-555"
    assert ev.reply_to_text == quoted


def test_inbound_omemo_reply_trusted_device_quote_dropped(adapter_factory, monkeypatch):
    """(OpenCode PR #15 comment 1690, finding 1; decision-19, amending
    decision-18): even when OMEMO decryption succeeds AND the sending device
    is manually verified (trust level TRUSTED), NO quote is transmitted from
    a stanza carrying an OMEMO payload — slixmpp_omemo's decrypt_message()
    returns copy(wire stanza) with the body replaced, so the <reply/> +
    <fallback/> metadata on the decrypted stanza is still unauthenticated
    wire metadata (the quoted text and its designating metadata are never
    both authenticated). reply_to_text is None; reply_to_message_id is kept
    (an id is not content); the decrypted body still reaches the model as
    the event text, and the wire stanza is left unmodified."""
    quoted = "> Bob:\n> secret question\n"
    own_text = "secret answer"
    decrypted = _make_inbound(
        _reply_inner_xml(quoted + own_text, "orig-777", DM_FULL, quoted=quoted),
        stanza_id="dec-1",
    )
    omemo = _FakeOmemoDecrypt(decrypted, trust_level_name="TRUSTED")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    wire_inner = (
        "<body>This message is OMEMO encrypted.</body>"
        '<encrypted xmlns="eu.siacs.conversations.axolotl"><header sid="123"/></encrypted>'
    )
    wire = _make_inbound(wire_inner, stanza_id="w1")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-777", "the replied-to id is kept"
    assert ev.reply_to_text is None, "no quote from any OMEMO-carrying stanza"
    assert own_text in ev.text  # the decrypted body still reaches the model
    # The wire stanza is NOT modified by the extraction.
    assert wire.xml.find(f"{{{REPLY_NS}}}reply") is None
    assert wire.get("body") == "This message is OMEMO encrypted."


def test_inbound_mixed_stanza_wire_reply_ignored_fail_closed(adapter_factory, monkeypatch):
    """Fail-closed mix: the wire stanza carries BOTH an OMEMO encrypted
    payload AND a cleartext body with <reply/> + fallback whose quoted region
    contains an aesgcm:// key URL. Decryption succeeds (TRUSTED device), so
    the extraction source is the DECRYPTED stanza — the unauthenticated wire
    reply is ignored: reply_to_text is None and no aesgcm fragment reaches
    the event text or the reply context."""
    wire_quoted = "> Bob:\n> see aesgcm://example.com/f#abc\n"
    wire_body = wire_quoted + "wire own text"
    decrypted = _make_inbound("<body>secret decrypted text</body>", stanza_id="dec-2")
    omemo = _FakeOmemoDecrypt(decrypted, trust_level_name="TRUSTED")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    wire_inner = (
        _reply_inner_xml(wire_body, "wire-reply-1", DM_FULL, quoted=wire_quoted)
        + '<encrypted xmlns="eu.siacs.conversations.axolotl"><header sid="123"/></encrypted>'
    )
    wire = _make_inbound(wire_inner, stanza_id="w2")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id is None, "wire reply ignored: source = decrypted stanza"
    assert ev.reply_to_text is None
    assert "aesgcm" not in ev.text
    assert "aesgcm" not in (ev.reply_to_text or "")


def test_inbound_omemo_decrypt_failure_drops_stanza(adapter_factory, monkeypatch):
    """An OMEMO payload that FAILS to decrypt drops the stanza entirely: no
    event is dispatched (the ciphertext must never reach the agent), and the
    recovery path runs (session re-establishment notice)."""
    omemo = _FakeOmemoDecryptFail()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()  # the recovery notice is built via the client
    wire_inner = (
        "<body>This message is OMEMO encrypted.</body>"
        '<encrypted xmlns="eu.siacs.conversations.axolotl"><header sid="123"/></encrypted>'
    )
    wire = _make_inbound(wire_inner, stanza_id="w3")
    events = _feed(inst, monkeypatch, wire)
    assert events == [], "no event may be dispatched for an undecryptable stanza"
    assert len(omemo.decrypt_calls) == 1
    assert omemo.recovery_calls == [(DM_BARE, "")]


# ----------------------------------------------------------------------
# PR #15 counter-review blocking findings on the inbound quote gate:
# - OpenCode comment 1686 (superseded in its gate form by comment 1690):
#   (A) verified-origin quote gate, (B) aesgcm redaction in ALL cases.
# - OpenCode comment 1690 (current, decision-19 amending decision-18):
#   (A) the quote gate is PAYLOAD-based — on ANY stanza carrying an OMEMO
#       payload reply_to_text is None whatever the device trust level,
#       because slixmpp_omemo's decrypt_message() retains the
#       UNAUTHENTICATED wire <reply/> + <fallback/> metadata on the
#       decrypted copy (decryption success + TRUSTED is NOT sufficient);
#       reply_to_message_id is kept (an id is not content), and there is
#       never any fallback to the unverified wire body of an OMEMO stanza.
#   (B) every aesgcm:// URL is redacted IN FULL (entire token, IPv6 bracket
#       hosts included) from the model-facing text in ALL cases, and any
#       quote whose fallback span overlaps an aesgcm:// URL is omitted.
# ----------------------------------------------------------------------

_OMEMO_WIRE_INNER = (
    "<body>This message is OMEMO encrypted.</body>"
    '<encrypted xmlns="eu.siacs.conversations.axolotl"><header sid="123"/></encrypted>'
)


def test_inbound_omemo_reply_blindly_trusted_device_quote_dropped(adapter_factory, monkeypatch):
    """(A) Decryption succeeds but the sending device is only
    BLINDLY_TRUSTED (auto-assigned when allow_untrusted=true — NOT manually
    verified): pinned a fortiori under the comment-1690 payload-based gate —
    no quote from ANY OMEMO-carrying stanza whatever the trust level, so
    reply_to_text is None while reply_to_message_id is kept."""
    quoted = "> Bob:\n> secret question\n"
    decrypted = _make_inbound(
        _reply_inner_xml(quoted + "secret answer", "orig-888", DM_FULL, quoted=quoted),
        stanza_id="dec-3",
    )
    omemo = _FakeOmemoDecrypt(decrypted, trust_level_name="BLINDLY_TRUSTED")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    wire = _make_inbound(_OMEMO_WIRE_INNER, stanza_id="w4")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-888", "the replied-to id is kept"
    assert ev.reply_to_text is None, "untrusted device: no quote may be transmitted"
    assert "secret answer" in ev.text  # the decrypted body still reaches the model


def test_inbound_omemo_reply_undecided_device_quote_dropped(adapter_factory, monkeypatch):
    """(A) Decryption succeeds but the sending device is UNDECIDED (no trust
    decision made): same payload-based gate as BLINDLY_TRUSTED (comment
    1690) — reply_to_text is None, reply_to_message_id is kept."""
    quoted = "> Bob:\n> secret question\n"
    decrypted = _make_inbound(
        _reply_inner_xml(quoted + "secret answer", "orig-889", DM_FULL, quoted=quoted),
        stanza_id="dec-4",
    )
    omemo = _FakeOmemoDecrypt(decrypted, trust_level_name="UNDECIDED")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    wire = _make_inbound(_OMEMO_WIRE_INNER, stanza_id="w5")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-889"
    assert ev.reply_to_text is None


def test_inbound_omemo_stanza_no_decrypt_attempt_quote_dropped(adapter_factory, monkeypatch):
    """(A) The stanza carries an OMEMO payload but NO decryption is attempted
    (OMEMO disabled / plugin missing): the cleartext body of an OMEMO stanza
    is unverified, so even a well-formed <reply/> + XEP-0428 fallback riding
    on it must never be cited — reply_to_text is None (never any fallback to
    the unverified wire body), reply_to_message_id is kept."""
    inst = adapter_factory()  # XMPP_OMEMO_ENABLED=false, no omemo plugin
    quoted = "> Bob:\n> wire question\n"
    body_text = quoted + "wire answer"
    inner = (
        _reply_inner_xml(body_text, "orig-999", DM_FULL, quoted=quoted)
        + '<encrypted xmlns="eu.siacs.conversations.axolotl"><header sid="123"/></encrypted>'
    )
    wire = _make_inbound(inner, stanza_id="w6")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-999", "the replied-to id is kept"
    assert ev.reply_to_text is None, "unverified wire body of an OMEMO stanza is never cited"


def test_inbound_omemo_reply_wire_metadata_retained_quote_dropped(
    adapter_factory, monkeypatch
):
    """REGRESSION (OpenCode PR #15 comment 1690, finding 1; decision-19):
    reproduces the REAL slixmpp_omemo decrypt_message() behavior — the
    decrypted stanza is copy(wire stanza) with the body deleted then set to
    the decrypted plaintext and the <encrypted/> elements removed, so the
    wire <reply/> + <fallback/> elements are RETAINED on the decrypted
    stanza (unauthenticated wire metadata). Even with a TRUSTED device,
    reply_to_text must be None on any stanza carrying an OMEMO payload;
    reply_to_message_id (the wire <reply/> id) is kept — an id is not
    content."""
    quoted = "> Bob:\n> wire question\n"
    wire_body = quoted + "wire answer"
    wire_inner = (
        _reply_inner_xml(wire_body, "orig-wire-1", DM_FULL, quoted=quoted)
        + '<encrypted xmlns="eu.siacs.conversations.axolotl"><header sid="123"/></encrypted>'
    )
    wire = _make_inbound(wire_inner, stanza_id="w7")
    omemo = _FakeOmemoDecryptWireCopy(
        "decrypted plaintext answer", trust_level_name="TRUSTED"
    )
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)

    events = _feed(inst, monkeypatch, wire)

    assert len(events) == 1
    ev = events[0]
    # The fake mirrors the library: the decrypted copy retains the wire
    # <reply/> element, so the id extraction sees it — and the gate still
    # drops the quote.
    assert len(omemo.decrypt_calls) == 1
    assert ev.reply_to_message_id == "orig-wire-1", "the replied-to id is kept"
    assert ev.reply_to_text is None, (
        "wire reply/fallback metadata retained on the decrypted copy is "
        "unauthenticated — no quote from an OMEMO-carrying stanza"
    )
    assert "decrypted plaintext answer" in ev.text  # the decrypted body reaches the model


def test_inbound_aesgcm_download_success_text_has_local_path(adapter_factory, monkeypatch):
    """(B) aesgcm:// URL in the body + download SUCCEEDS: the event text
    carries the local media path (extracted URL replaced) and any RESIDUAL
    aesgcm:// occurrence (a second URL that was not the extracted one) is
    redacted to the placeholder — no aesgcm:// and no key fragment reach the
    model-facing text."""
    inst = adapter_factory()
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    fragment1 = "aa" * 32
    fragment2 = "bb" * 32

    async def _fake_download(url):
        return png

    monkeypatch.setattr(inst, "_download_aesgcm", _fake_download)
    monkeypatch.setattr(
        inst, "_cache_media", lambda data, kind="image", ext=None: "/cache/xmpp_fake.png"
    )
    body = (
        f"pic aesgcm://example.com/f#{fragment1}"
        f" and aesgcm://example.com/g#{fragment2}"
    )
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m10")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "pic /cache/xmpp_fake.png and [media chiffre]"
    assert "aesgcm://" not in ev.text
    assert fragment1 not in ev.text
    assert fragment2 not in ev.text
    assert ev.media_urls == ["/cache/xmpp_fake.png"]


def test_inbound_aesgcm_download_failure_text_redacted(adapter_factory, monkeypatch):
    """(B) aesgcm:// URL in the body + download FAILS: the raw body would
    carry the key-bearing URL, so the model-facing text must show the neutral
    placeholder instead — no aesgcm:// occurrence, no fragment/key."""
    inst = adapter_factory()
    fragment = "cd" * 32

    async def _fake_download(url):
        return None

    monkeypatch.setattr(inst, "_download_aesgcm", _fake_download)
    body = f"see aesgcm://example.com/f#{fragment} for details"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m11")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "see [media chiffre] for details"
    assert "aesgcm://" not in ev.text
    assert fragment not in ev.text
    assert "#" not in ev.text
    assert ev.media_urls == []


def test_inbound_multiple_aesgcm_urls_all_redacted(adapter_factory, monkeypatch):
    """(B) Every aesgcm:// URL is redacted, not just the first extracted one:
    the extracted URL here is a plain https link (not media, so no download
    is attempted) and TWO aesgcm:// URLs ride later in the body — both become
    the placeholder, the https link is preserved, and trailing sentence
    punctuation after a URL is kept."""
    inst = adapter_factory()
    fragment1 = "ef" * 32
    fragment2 = "12" * 32
    body = (
        f"see https://example.com/page then aesgcm://example.com/a#{fragment1}"
        f" and aesgcm://example.com/b#{fragment2}."
    )
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m12")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text.count("[media chiffre]") == 2
    assert "aesgcm://" not in ev.text
    assert fragment1 not in ev.text
    assert fragment2 not in ev.text
    assert "https://example.com/page" in ev.text, "plain https links are untouched"
    assert ev.text.endswith("."), "sentence punctuation after the URL is preserved"


def test_inbound_plain_https_media_url_unchanged(adapter_factory, monkeypatch):
    """(B) No over-redaction: a plaintext https:// media URL keeps the
    existing behavior (downloaded, replaced by the local media path) — no
    placeholder appears."""
    inst = adapter_factory()
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    async def _fake_download(url):
        return png

    monkeypatch.setattr(inst, "_download_url", _fake_download)
    monkeypatch.setattr(
        inst, "_cache_media", lambda data, kind="image", ext=None: "/cache/xmpp_pic.png"
    )
    body = "look at https://example.com/pic.jpg please"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m13")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert "[media chiffre]" not in ev.text
    assert ev.text == "look at /cache/xmpp_pic.png please"
    assert ev.media_urls == ["/cache/xmpp_pic.png"]


def test_inbound_uppercase_aesgcm_url_redacted(adapter_factory, monkeypatch):
    """(B) URI schemes are case-insensitive (RFC 3986): an UPPERCASE
    AESGCM:// URL in the body bypasses the case-sensitive download path
    (url.startswith("aesgcm://") and _extract_url stay case-sensitive —
    pre-existing, out of scope), so NO download is attempted and the body is
    treated as plain text — but the model-facing redaction must still catch
    it: the placeholder appears and neither the scheme nor the key fragment
    reaches the event text."""
    inst = adapter_factory()
    fragment = "ab" * 44  # 88 hex chars, the real aesgcm fragment length
    body = f"see AESGCM://example.com/f#{fragment} now"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m14")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "see [media chiffre] now"
    assert "[media chiffre]" in ev.text
    assert "AESGCM" not in ev.text
    assert "aesgcm" not in ev.text.lower()
    assert fragment not in ev.text
    assert "#" not in ev.text
    assert ev.media_urls == []


# ----------------------------------------------------------------------
# OpenCode PR #15 comment 1690, finding 2 (decision-18 hardening): the
# aesgcm:// redaction pattern matches the ENTIRE URL token — IPv6 bracket
# hosts included — and any quote whose XEP-0428 fallback span overlaps an
# aesgcm:// URL span in the source body is omitted (a fallback region that
# cut mid-URL can carry only the key-bearing URL tail, no scheme left).
# NOTE: _extract_url() and the case-sensitive download path are deliberately
# UNCHANGED (decision-18), so a body-extracted IPv6 URL is truncated at "]"
# for the download; the full-token masking below pins the model-facing text
# on every path that can carry the URL (download failure, residual after a
# successful download, case-variant bypass, plain body).
# ----------------------------------------------------------------------

_IPV6_AESGCM_URL = "aesgcm://[2001:db8::1]/img.png#SECRETKEY"


def test_inbound_aesgcm_ipv6_download_failure_text_fully_masked(adapter_factory, monkeypatch):
    """(1) Body carrying aesgcm://[2001:db8::1]/img.png#SECRETKEY + download
    FAILURE: the model-facing text shows the placeholder and NEITHER the key
    fragment NOR the URL tail "]/img.png" survives — the old pattern stopped
    at "]" and left "]/img.png#SECRETKEY" in the text."""
    inst = adapter_factory()

    async def _fake_download(url):
        return None

    monkeypatch.setattr(inst, "_download_aesgcm", _fake_download)
    body = f"see {_IPV6_AESGCM_URL} now"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m20")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "see [media chiffre] now"
    assert "[media chiffre]" in ev.text
    assert "SECRETKEY" not in ev.text
    assert "]/img.png" not in ev.text
    assert "aesgcm" not in ev.text.lower()
    assert "#" not in ev.text
    assert ev.media_urls == []


def test_inbound_aesgcm_ipv6_residual_after_download_success_fully_masked(
    adapter_factory, monkeypatch
):
    """(2) Download SUCCESS path: the extracted URL is a plain https media
    link (downloaded and replaced by the local path) and the IPv6 aesgcm://
    URL rides as a RESIDUAL occurrence in the body — the redaction must mask
    the ENTIRE token: placeholder present, no key fragment, no "]/img.png"
    tail. (A body-extracted IPv6 URL itself is truncated at "]" by
    _extract_url — unchanged per decision-18 — so the success path reaches
    the model-facing text through residual occurrences like this one.)"""
    inst = adapter_factory()
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    async def _fake_download(url):
        return png

    monkeypatch.setattr(inst, "_download_url", _fake_download)
    monkeypatch.setattr(
        inst, "_cache_media", lambda data, kind="image", ext=None: "/cache/xmpp_fake.png"
    )
    body = f"pic https://example.com/p.png and {_IPV6_AESGCM_URL}"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m21")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "pic /cache/xmpp_fake.png and [media chiffre]"
    assert "SECRETKEY" not in ev.text
    assert "]/img.png" not in ev.text
    assert "aesgcm" not in ev.text.lower()
    assert ev.media_urls == ["/cache/xmpp_fake.png"]


def test_inbound_uppercase_aesgcm_ipv6_url_fully_masked(adapter_factory, monkeypatch):
    """(3) UPPERCASE AESGCM:// variant with an IPv6 bracket host: the
    case-sensitive download path is bypassed (no download is attempted —
    pre-existing, out of scope), but the case-insensitive redaction must
    still mask the ENTIRE URL token including the brackets."""
    inst = adapter_factory()
    body = f"see {_IPV6_AESGCM_URL.upper()} now"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m22")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "see [media chiffre] now"
    assert "SECRETKEY" not in ev.text
    assert "]/IMG.PNG" not in ev.text
    assert "AESGCM" not in ev.text
    assert "aesgcm" not in ev.text.lower()
    assert "#" not in ev.text
    assert ev.media_urls == []


def test_inbound_reply_quote_overlapping_aesgcm_url_dropped(adapter_factory, monkeypatch):
    """(4) The XEP-0428 fallback span cuts MID-URL: the quoted region carries
    only the URL TAIL "]/img.png#SECRETKEY" — no aesgcm:// scheme left, so
    the scheme guard cannot see it — but the quote span overlaps the aesgcm://
    URL span in the source body, so reply_to_text is None (the key-bearing
    tail must never reach the LLM through the reply context).
    reply_to_message_id is kept."""
    inst = adapter_factory()

    async def _fake_download(url):
        return None

    monkeypatch.setattr(inst, "_download_aesgcm", _fake_download)
    full_url = _IPV6_AESGCM_URL
    body_text = f"see {full_url} now"
    url_start = body_text.index(full_url)
    url_end = url_start + len(full_url)
    # Quote span = the URL tail starting at the "]" (mid-URL, past the scheme).
    quote_start = body_text.index("]")
    quote_end = url_end
    quoted_tail = body_text[quote_start:quote_end]
    assert quoted_tail == "]/img.png#SECRETKEY"
    assert "aesgcm://" not in quoted_tail.lower()
    inner = (
        f"<body>{_xml_escape(body_text)}</body>"
        f'<reply xmlns="{REPLY_NS}" to="{DM_FULL}" id="orig-ov1"/>'
        f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
        f'<body start="{quote_start}" end="{quote_end}"/></fallback>'
    )
    msg = _make_inbound(inner, stanza_id="m23")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-ov1", "the replied-to id is kept"
    assert ev.reply_to_text is None, "a quote overlapping an aesgcm URL is omitted"


def test_inbound_reply_quote_adjacent_to_aesgcm_url_kept(adapter_factory, monkeypatch):
    """(5) No over-blocking: a quote whose fallback span is DISJOINT from the
    aesgcm:// URL span (here strictly adjacent — the quote ends exactly where
    the URL begins) is still kept; the URL in the reply's own text does not
    null the quote. (The fragment is deliberately invalid so the media
    download path returns before any network I/O.)"""
    inst = adapter_factory()
    quoted = "> Bob:\n> original question\n"
    own_text = "aesgcm://example.com/f#abc"  # invalid fragment: no network I/O
    body_text = quoted + own_text
    quote_end = len(quoted)
    inner = (
        f"<body>{_xml_escape(body_text)}</body>"
        f'<reply xmlns="{REPLY_NS}" to="{DM_FULL}" id="orig-ov2"/>'
        f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
        f'<body start="0" end="{quote_end}"/></fallback>'
    )
    msg = _make_inbound(inner, stanza_id="m24")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-ov2"
    assert ev.reply_to_text == quoted, "a non-overlapping quote is kept"


def test_inbound_aesgcm_ipv6_plain_body_fully_masked(adapter_factory, monkeypatch):
    """(6) Plain body (no media download: the extracted URL is a plain https
    hyperlink, not media) carrying an IPv6 aesgcm:// URL — the model-facing
    redaction masks the ENTIRE token: placeholder present, no key fragment,
    no "]/img.png" tail, and the plain https link is preserved."""
    inst = adapter_factory()
    body = f"see https://example.com/page then {_IPV6_AESGCM_URL}"
    msg = _make_inbound(f"<body>{_xml_escape(body)}</body>", stanza_id="m25")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.text == "see https://example.com/page then [media chiffre]"
    assert "SECRETKEY" not in ev.text
    assert "]/img.png" not in ev.text
    assert "aesgcm" not in ev.text.lower()
    assert "https://example.com/page" in ev.text, "plain https links are untouched"
    assert ev.media_urls == []


# ----------------------------------------------------------------------
# OpenCode PR #15 comments 1701/1703 (W1): ONE validated fallback span
# serves BOTH the quote extraction and the aesgcm overlap check — the
# quote is sliced from the same bounds that were validated against the
# source body (0 <= start <= end <= len(body)) and is omitted on any
# doubt, instead of slixmpp's get_fallback_body() whose unchecked
# body[start:end] slice silently wraps on a negative start, clamps an
# oversized end, and coerces non-integer attributes to 0.
# ----------------------------------------------------------------------


def _span_reply_inner_xml(body_text: str, reply_id: str, start_attr: str, end_attr: str) -> str:
    """Inner XML of an inbound reply stanza with CUSTOM XEP-0428 fallback
    span attributes (W1 tests: invalid bounds must omit the quote)."""
    return (
        f"<body>{_xml_escape(body_text)}</body>"
        f'<reply xmlns="{REPLY_NS}" to="{DM_FULL}" id="{_xml_escape(reply_id)}"/>'
        f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
        f'<body start="{start_attr}" end="{end_attr}"/></fallback>'
    )


def test_inbound_reply_fallback_span_negative_start_omitted(adapter_factory, monkeypatch):
    """W1 (comments 1701/1703): a NEGATIVE fallback start would make
    slixmpp's get_fallback_body() slice body[-2:4] — a silent wraparound
    that yields a wrong non-empty quote ("d" here) — the validated span
    rejects it (0 <= start fails) and the quote is omitted on doubt; the
    replied-to id is kept (an id is not content)."""
    inst = adapter_factory()
    msg = _make_inbound(_span_reply_inner_xml("abcde", "orig-neg1", "-2", "4"))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-neg1"
    assert ev.reply_to_text is None, "a negative start must omit the quote"


def test_inbound_reply_fallback_span_start_after_end_omitted(adapter_factory, monkeypatch):
    """W1: start > end is an invalid span — the quote is omitted on doubt
    (get_fallback_body() returns "" here, but the raw span must not be
    trusted for the overlap guard either); the replied-to id is kept."""
    inst = adapter_factory()
    msg = _make_inbound(_span_reply_inner_xml("abcdefgh", "orig-sw1", "10", "3"))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-sw1"
    assert ev.reply_to_text is None


def test_inbound_reply_fallback_span_end_beyond_body_omitted(adapter_factory, monkeypatch):
    """W1: an end beyond the body length would make get_fallback_body()
    clamp the slice and return the WHOLE body — i.e. the reply's OWN text
    presented as the quote of the replied-to message. The validated span
    rejects it (end <= len(body) fails) and the quote is omitted."""
    inst = adapter_factory()
    msg = _make_inbound(_span_reply_inner_xml("hi there", "orig-end1", "0", "99"))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-end1"
    assert ev.reply_to_text is None, "an oversized end must omit the quote"


def test_inbound_reply_fallback_span_non_integer_attrs_omitted(adapter_factory, monkeypatch):
    """W1: non-integer span attributes must not be coerced — slixmpp's
    _int_or_zero would turn start="abc" into 0 and slice body[0:5],
    producing a quote from unvalidated bounds. The validated span rejects
    the non-integer attribute and the quote is omitted on doubt."""
    inst = adapter_factory()
    msg = _make_inbound(_span_reply_inner_xml("abcdefgh", "orig-ni1", "abc", "5"))
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-ni1"
    assert ev.reply_to_text is None, "non-integer attrs must omit the quote"


def test_inbound_reply_valid_span_quote_equals_body_slice(adapter_factory, monkeypatch):
    """W1 positive: a VALID span extracts exactly body[start:end] — here a
    MID-BODY span (non-zero start) pins that the quote comes from the same
    validated bounds the aesgcm overlap guard scans (comments 1701/1703:
    same bounds for extraction and overlap check)."""
    inst = adapter_factory()
    body_text = "HEADER quoted text TRAILER own answer"
    start = body_text.index("quoted")
    end = start + len("quoted text")
    msg = _make_inbound(
        _span_reply_inner_xml(body_text, "orig-ok1", str(start), str(end))
    )
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_to_message_id == "orig-ok1"
    assert ev.reply_to_text == body_text[start:end] == "quoted text"


# ----------------------------------------------------------------------
# OpenCode PR #15 comments 1702/1703 (W3): never emit a cleartext <reply/>
# pointing at an OMEMO-payload message — the thread is BROKEN rather than
# mixed. Inbound OMEMO-payload stanza ids are tracked in
# _omemo_inbound_ids (event message id + room-assigned stanza-id for
# groupchat); on the plaintext emission paths _send_text sends chunk 1
# UNTHREADED and logs a WARNING when reply_to hits one of those ids.
# ----------------------------------------------------------------------


def _make_send_capable(inst):
    """Install the fake client + recording xep_0461 plugin on an EXISTING
    adapter (W3 tests combine inbound reception and outbound send on the
    same instance). Returns the recording threads plugin."""
    client = _FakeClient()
    threads = _FakeXep0461(client)
    client.plugin["xep_0461"] = threads
    inst.client = client
    return threads


def test_outbound_reply_to_inbound_omemo_message_sent_unthreaded(
    adapter_factory, monkeypatch, caplog
):
    """W3 (comments 1702/1703): an inbound OMEMO-payload message (id X) is
    classified as known_protected; an outbound reply with reply_to=X when
    OMEMO is disabled/unavailable must emit ZERO chunks (no plaintext body,
    no cleartext <reply/>, no network notice) and log a clear WARNING."""
    inst = adapter_factory()  # OMEMO disabled: no decryption, plaintext chat
    threads = _make_send_capable(inst)
    wire = _make_inbound(_OMEMO_WIRE_INNER, stanza_id="omemo-in-1")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "omemo-in-1")
        == adapter._REPLY_TARGET_PROTECTED
    )
    assert DM_BARE not in inst._omemo_chats, "the chat stays plaintext"

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, "answer", reply_to="omemo-in-1"))

    assert result.success is False
    assert threads.calls == [], "no make_reply call: send refused"
    assert inst.client.sent == [], "zero chunks emitted when encryption unavailable"
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "reply send refused" in warnings[0]
    assert "known_protected" in warnings[0]


def test_outbound_reply_to_plaintext_inbound_message_threads_normally(
    adapter_factory, monkeypatch
):
    """W3 positive counterpart: a reply to a genuinely PLAINTEXT inbound
    message (id Y, classified known_plaintext) threads normally — the gate
    must not over-block genuine cleartext threads (decision-1 / decision-7)."""
    inst = adapter_factory()
    threads = _make_send_capable(inst)
    plain = _make_inbound("<body>plain question</body>", stanza_id="plain-in-1")
    events = _feed(inst, monkeypatch, plain)
    assert len(events) == 1
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "plain-in-1")
        == adapter._REPLY_TARGET_PLAINTEXT
    )

    result = _run(inst.send(DM_BARE, "answer", reply_to="plain-in-1"))

    assert result.success is True, f"send failed: {result.error}"
    assert len(threads.calls) == 1, "a known_plaintext target threads normally"
    assert threads.calls[0]["reply_id"] == "plain-in-1"
    sent = inst.client.sent[0]
    assert sent.fields["reply"]["id"] == "plain-in-1"
    assert sent.fields.get("body") == "answer"


def test_outbound_room_reply_to_inbound_omemo_stanza_id_unthreaded(
    adapter_factory, monkeypatch, caplog
):
    """W3 groupchat anchor case: an inbound OMEMO-payload room message
    classifies BOTH the event message id and the room-assigned XEP-0359
    stanza-id as known_protected; an outbound room reply with reply_to = that
    stanza-id when encryption is unavailable produces zero sent chunks and a
    clear WARNING log."""
    inst = adapter_factory({"XMPP_ALLOW_BOTS": "all"})
    inst._muc_rooms = {ROOM}  # room-tracking contract (tests/test_muc.py)
    threads = _make_send_capable(inst)
    inner = (
        _OMEMO_WIRE_INNER
        + f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="room-sid-9"/>'
    )
    wire = _make_inbound(
        inner, stanza_id="g-omemo-1", msg_type="groupchat", sender=f"{ROOM}/alice"
    )
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    ev = events[0]
    assert ev.reply_anchor_override == "room-sid-9"
    assert (
        inst._get_inbound_reply_target_state(ROOM, "g-omemo-1")
        == adapter._REPLY_TARGET_PROTECTED
    )
    assert (
        inst._get_inbound_reply_target_state(ROOM, "room-sid-9")
        == adapter._REPLY_TARGET_PROTECTED
    )

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(ROOM, "room answer", reply_to="room-sid-9"))

    assert result.success is False
    assert threads.calls == [], "no make_reply call: send refused"
    assert inst.client.sent == [], "zero chunks emitted when encryption unavailable"
    assert any(
        "reply send refused" in r.getMessage() and "known_protected" in r.getMessage()
        for r in caplog.records
    )


# ----------------------------------------------------------------------
# Defensive reply-target policy: encrypted send, unknown/evicted target,
# non-downgrade, decrypt failure classification, and revalidation.
# ----------------------------------------------------------------------


def test_outbound_omemo_attempt_failed_fallback_to_omemo_target_unthreaded(
    adapter_factory, monkeypatch, caplog
):
    """On a non-forced chat whose opportunistic OMEMO attempt FAILS for a
    known_protected reply target, NO plaintext fallback is emitted: zero
    chunks sent, make_reply never called, and a WARNING is logged."""
    inst = adapter_factory()  # OMEMO disabled at construction: inbound feed
    threads = _make_send_capable(inst)
    wire = _make_inbound(_OMEMO_WIRE_INNER, stanza_id="omemo-in-fb1")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "omemo-in-fb1")
        == adapter._REPLY_TARGET_PROTECTED
    )
    assert DM_BARE not in inst._omemo_chats, "the chat stays non-forced"

    # Enable a FAILING opportunistic OMEMO attempt on this non-forced chat.
    omemo = _FakeOmemoFail()
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: omemo)
    inst.omemo_enabled = True

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, "answer", reply_to="omemo-in-fb1"))

    assert result.success is False
    assert len(omemo.encrypt_calls) == 1, "the OMEMO attempt was made and failed"
    assert threads.calls == [], "no make_reply call: send refused"
    assert inst.client.sent == [], "no plaintext fallback for protected target"
    assert any(
        "reply send refused" in r.getMessage() and "known_protected" in r.getMessage()
        for r in caplog.records
    )


def test_omemo_inbound_ids_window_bounded_oldest_evicted(
    adapter_factory, monkeypatch
):
    """``_protected_reply_targets`` is bounded per chat to
    ``_PROTECTED_REPLY_TARGETS_CAP`` entries (FIFO eviction on overflow):
    after CAP+1 recorded ids the oldest becomes ``unknown``, saturation is
    latched for that chat, and the newest stays ``known_protected``."""
    monkeypatch.setattr(adapter, "_PROTECTED_REPLY_TARGETS_CAP", 4)
    inst = adapter_factory()
    cap = adapter._PROTECTED_REPLY_TARGETS_CAP

    for i in range(cap + 1):
        inst._record_inbound_reply_target(
            DM_BARE, f"omemo-in-{i}", adapter._REPLY_TARGET_PROTECTED
        )

    bucket = inst._protected_reply_targets[DM_BARE]
    assert len(bucket) == cap, "the per-chat protected window must be capped"
    assert DM_BARE in inst._reply_targets_saturated
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "omemo-in-0")
        == adapter._REPLY_TARGET_UNKNOWN
    ), "the oldest id must have been evicted to unknown"
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, f"omemo-in-{cap}")
        == adapter._REPLY_TARGET_PROTECTED
    ), "the newest id must remain protected"


def test_outbound_reply_to_protected_target_encrypts_without_reply_link(
    adapter_factory, monkeypatch, caplog
):
    """When body encryption succeeds for a known_protected target, the
    encrypted body is emitted with NO <reply/> element and a thread-break
    WARNING is logged."""
    inst = adapter_factory()
    threads = _make_send_capable(inst)
    wire = _make_inbound(_OMEMO_WIRE_INNER, stanza_id="omemo-enc-1")
    events = _feed(inst, monkeypatch, wire)
    assert len(events) == 1

    omemo = _FakeOmemo()
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: omemo)
    inst.omemo_enabled = True

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, "synthetic answer", reply_to="omemo-enc-1"))

    assert result.success is True, f"send failed: {result.error}"
    assert len(omemo.encrypt_calls) == 1
    assert threads.calls == []
    assert len(inst.client.sent) == 1
    sent = inst.client.sent[0]
    assert sent.fields.get("body") == OMEMO_FALLBACK_BODY
    assert "reply" not in sent.fields
    assert any("thread broken" in r.getMessage() for r in caplog.records)


def test_outbound_reply_to_unknown_target_refused_in_plaintext(
    adapter_factory, caplog
):
    """An unobserved (unknown) target is never permitted plaintext emission
    or a cleartext <reply/> link."""
    inst, threads = _make_sending_adapter(adapter_factory)
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "unseen-1")
        == adapter._REPLY_TARGET_UNKNOWN
    )

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, "synthetic answer", reply_to="unseen-1"))

    assert result.success is False
    assert threads.calls == []
    assert inst.client.sent == []
    assert any(
        "reply send refused" in r.getMessage() and "unknown" in r.getMessage()
        for r in caplog.records
    )


def test_outbound_reply_to_evicted_target_refused_in_plaintext(
    adapter_factory, monkeypatch, caplog
):
    """A target that fell out of the bounded plaintext window becomes unknown
    and is never sent in plaintext or given a cleartext <reply/> link."""
    monkeypatch.setattr(adapter, "_PLAINTEXT_REPLY_TARGETS_CAP", 3)
    inst, threads = _make_sending_adapter(adapter_factory)
    cap = adapter._PLAINTEXT_REPLY_TARGETS_CAP
    inst._record_inbound_reply_target(
        DM_BARE, "old-plain", adapter._REPLY_TARGET_PLAINTEXT
    )
    for i in range(cap):
        inst._record_inbound_reply_target(
            DM_BARE, f"newer-plain-{i}", adapter._REPLY_TARGET_PLAINTEXT
        )
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "old-plain")
        == adapter._REPLY_TARGET_UNKNOWN
    )

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, "synthetic answer", reply_to="old-plain"))

    assert result.success is False
    assert threads.calls == []
    assert inst.client.sent == []
    assert any(
        "reply send refused" in r.getMessage() and "unknown" in r.getMessage()
        for r in caplog.records
    )


def test_inbound_omemo_decrypt_failure_still_classifies_protected(
    adapter_factory, monkeypatch
):
    """Presence of an OMEMO envelope classifies the target as known_protected
    even when decryption fails and _on_message returns early."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true", "XMPP_ALLOW_BOTS": "all"})
    inst.client = _FakeClient()
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _FakeOmemoDecryptFail())
    inner = (
        _OMEMO_WIRE_INNER
        + f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="room-fail-sid"/>'
    )
    wire = _make_inbound(
        inner,
        stanza_id="omemo-fail-1",
        msg_type="groupchat",
        sender=f"{ROOM}/alice",
    )
    inst._muc_rooms = {ROOM}
    events = _feed(inst, monkeypatch, wire)
    assert events == []
    assert (
        inst._get_inbound_reply_target_state(ROOM, "omemo-fail-1")
        == adapter._REPLY_TARGET_PROTECTED
    )
    assert (
        inst._get_inbound_reply_target_state(ROOM, "room-fail-sid")
        == adapter._REPLY_TARGET_PROTECTED
    )


def test_inbound_protected_never_downgraded_by_plaintext_observation(
    adapter_factory,
):
    """Protection is monotonic: a later/duplicate plaintext observation for
    the same (chat, id) never downgrades known_protected."""
    inst = adapter_factory()
    inst._record_inbound_reply_target(
        DM_BARE, "dup-id", adapter._REPLY_TARGET_PROTECTED
    )
    inst._record_inbound_reply_target(
        DM_BARE, "dup-id", adapter._REPLY_TARGET_PLAINTEXT
    )
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "dup-id")
        == adapter._REPLY_TARGET_PROTECTED
    )


def test_outbound_revalidates_reply_target_after_encrypt_failure_await(
    adapter_factory, monkeypatch, caplog
):
    """If the target upgrades to known_protected during the awaited OMEMO
    attempt on a non-forced chat, the post-await fallback refuses plaintext
    emission and makes zero make_reply calls."""

    class _UpgradingOmemoFail:
        def __init__(self, adapter_inst):
            self._adapter = adapter_inst

        async def encrypt_message(self, msg, recipient_jids, identifier):
            self._adapter._record_inbound_reply_target(
                DM_BARE, "race-id", adapter._REPLY_TARGET_PROTECTED
            )
            return None, {"error": "unavailable"}

    inst, threads = _make_sending_adapter(adapter_factory)
    inst._record_inbound_reply_target(
        DM_BARE, "race-id", adapter._REPLY_TARGET_PLAINTEXT
    )
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _UpgradingOmemoFail(inst))
    inst.omemo_enabled = True

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, "synthetic answer", reply_to="race-id"))

    assert result.success is False
    assert threads.calls == []
    assert inst.client.sent == []
    assert any(
        "reply send refused" in r.getMessage() and "known_protected" in r.getMessage()
        for r in caplog.records
    )


def test_outbound_revalidates_subsequent_chunk_after_sleep_await(
    adapter_factory, monkeypatch, caplog
):
    """If a known_plaintext target upgrades to known_protected while waiting
    between chunks, chunk 2 is refused instead of emitted in plaintext."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._record_inbound_reply_target(
        DM_BARE, "chunk-race", adapter._REPLY_TARGET_PLAINTEXT
    )
    orig_sleep = asyncio.sleep

    async def _upgrade_during_sleep(_delay):
        inst._record_inbound_reply_target(
            DM_BARE, "chunk-race", adapter._REPLY_TARGET_PROTECTED
        )
        await orig_sleep(0)

    monkeypatch.setattr(adapter.asyncio, "sleep", _upgrade_during_sleep)
    chunk1 = "a" * adapter._WIRE_CHUNK_SIZE
    chunk2 = "b" * 100

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(DM_BARE, chunk1 + chunk2, reply_to="chunk-race"))

    assert result.success is False
    assert len(threads.calls) == 1
    assert len(inst.client.sent) == 1, "chunk 2 must be refused after upgrade"
    assert any(
        "reply send refused" in r.getMessage() and "known_protected" in r.getMessage()
        for r in caplog.records
    )


def test_inbound_duplicate_omemo_after_plaintext_upgrades_without_redispatch(
    adapter_factory, monkeypatch
):
    """A duplicate inbound stanza carrying an OMEMO envelope is still dropped
    by dedup (no extra event dispatch), yet upgrades the recorded target class
    from known_plaintext to known_protected."""
    inst = adapter_factory()
    plain = _make_inbound("<body>dummy plain</body>", stanza_id="dup-upgrade-1")
    events1 = _feed(inst, monkeypatch, plain)
    assert len(events1) == 1
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "dup-upgrade-1")
        == adapter._REPLY_TARGET_PLAINTEXT
    )

    dup_omemo = _make_inbound(_OMEMO_WIRE_INNER, stanza_id="dup-upgrade-1")
    events2 = _feed(inst, monkeypatch, dup_omemo)
    assert events2 == [], "ordinary duplicate handling skips second dispatch"
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "dup-upgrade-1")
        == adapter._REPLY_TARGET_PROTECTED
    ), "protected duplicate observation must upgrade classification"


def test_send_diagnostics_exclude_content_and_raw_exception(
    adapter_factory, monkeypatch, caplog
):
    """send() and _send_text() logs/errors exclude message content previews
    and raw exception details/tracebacks."""
    dummy_body = "dummy-body-marker"
    dummy_exc = "dummy-exc-detail"

    class _RaisingOmemo:
        async def encrypt_message(self, msg, recipient_jids, identifier):
            raise RuntimeError(dummy_exc)

    inst, _threads = _make_sending_adapter(adapter_factory)
    inst._omemo_chats.add(DM_BARE)
    inst.omemo_enabled = True
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _RaisingOmemo())

    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result = _run(inst.send(DM_BARE, dummy_body, reply_to="unknown-diag-id"))

    assert result.success is False
    assert result.error == "OMEMO encryption required but failed"
    assert dummy_body not in (result.error or "")
    assert dummy_exc not in (result.error or "")
    combined_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert dummy_body not in combined_logs
    assert dummy_exc not in combined_logs
    assert all(r.exc_info is None for r in caplog.records)

    # Outer _send_text exception path also returns a fixed error without traceback.
    caplog.clear()
    inst._omemo_chats.clear()
    inst.omemo_enabled = False

    def _boom(**_kwargs):
        raise RuntimeError(dummy_exc)

    monkeypatch.setattr(inst.client, "make_message", _boom)
    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result2 = _run(inst.send(DM_BARE, dummy_body))

    assert result2.success is False
    assert result2.error == "send failed"
    combined_logs2 = "\n".join(r.getMessage() for r in caplog.records)
    assert dummy_body not in combined_logs2
    assert dummy_exc not in combined_logs2
    assert all(r.exc_info is None for r in caplog.records)


def test_inbound_unmentioned_room_omemo_recorded_without_dispatch_and_plain_not_authorized(
    adapter_factory, monkeypatch
):
    """Unmentioned non-self room stanzas carrying an OMEMO envelope still
    record known_protected for their ids without dispatching an event, while
    unmentioned plaintext room stanzas are neither dispatched nor authorized
    as known_plaintext, and self-echo room stanzas are ignored."""
    inst = adapter_factory({"XMPP_MUC_NICK": "hermes"})
    inst._muc_rooms = {ROOM}

    # Unmentioned OMEMO room stanza: recorded as protected, not dispatched.
    omemo_inner = (
        _OMEMO_WIRE_INNER
        + f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="room-sid-filtered-1"/>'
    )
    omemo_wire = _make_inbound(
        omemo_inner,
        stanza_id="g-filtered-omemo-1",
        msg_type="groupchat",
        sender=f"{ROOM}/alice",
    )
    assert _feed(inst, monkeypatch, omemo_wire) == []
    assert (
        inst._get_inbound_reply_target_state(ROOM, "g-filtered-omemo-1")
        == adapter._REPLY_TARGET_PROTECTED
    )
    assert (
        inst._get_inbound_reply_target_state(ROOM, "room-sid-filtered-1")
        == adapter._REPLY_TARGET_PROTECTED
    )

    # Unmentioned plaintext room stanza: neither dispatched nor recorded.
    plain_inner = (
        "<body>dummy unmentioned plain</body>"
        + f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="room-sid-filtered-plain-1"/>'
    )
    plain_wire = _make_inbound(
        plain_inner,
        stanza_id="g-filtered-plain-1",
        msg_type="groupchat",
        sender=f"{ROOM}/alice",
    )
    assert _feed(inst, monkeypatch, plain_wire) == []
    assert (
        inst._get_inbound_reply_target_state(ROOM, "g-filtered-plain-1")
        == adapter._REPLY_TARGET_UNKNOWN
    )
    assert (
        inst._get_inbound_reply_target_state(ROOM, "room-sid-filtered-plain-1")
        == adapter._REPLY_TARGET_UNKNOWN
    )

    # Self-echo room stanza carrying OMEMO: ignored before observation recording.
    self_inner = (
        _OMEMO_WIRE_INNER
        + f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="room-sid-self-1"/>'
    )
    self_wire = _make_inbound(
        self_inner,
        stanza_id="g-self-omemo-1",
        msg_type="groupchat",
        sender=f"{ROOM}/hermes",
    )
    assert _feed(inst, monkeypatch, self_wire) == []
    assert (
        inst._get_inbound_reply_target_state(ROOM, "g-self-omemo-1")
        == adapter._REPLY_TARGET_UNKNOWN
    )
    assert (
        inst._get_inbound_reply_target_state(ROOM, "room-sid-self-1")
        == adapter._REPLY_TARGET_UNKNOWN
    )


def test_send_text_omemo_return_errors_and_eme_exception_use_fixed_diagnostics(
    adapter_factory, monkeypatch, caplog
):
    """encrypt_message() returned errors and EME tagging exceptions are never
    interpolated into logs or results; fixed diagnostics preserve behavior."""
    dummy_return_err = {"detail": "dummy-return-error-marker"}
    dummy_eme_exc = "dummy-eme-exc-marker"

    class _ReturningNoneWithErrors:
        async def encrypt_message(self, msg, recipient_jids, identifier):
            return None, dummy_return_err

    inst, _threads = _make_sending_adapter(adapter_factory)
    inst._omemo_chats.add(DM_BARE)
    inst.omemo_enabled = True
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _ReturningNoneWithErrors())

    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result = _run(inst.send(DM_BARE, "dummy-body-marker"))

    assert result.success is False
    assert result.error == "OMEMO encryption required but failed"
    combined_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "dummy-return-error-marker" not in combined_logs
    assert "dummy-return-error-marker" not in (result.error or "")
    assert "has_errors=True" in combined_logs
    assert all(r.exc_info is None for r in caplog.records)

    # EME tagging failure still sends the encrypted stanza with a fixed log line.
    caplog.clear()

    class _BadEmeStanza:
        def __init__(self):
            self.sent = False

        def __getitem__(self, key):
            if key == "eme":
                raise RuntimeError(dummy_eme_exc)
            if key == "id":
                return "enc-id-1"
            raise KeyError(key)

        def send(self):
            self.sent = True

    bad_stanza = _BadEmeStanza()

    class _ReturningBadEmeWithErrors:
        async def encrypt_message(self, msg, recipient_jids, identifier):
            return bad_stanza, dummy_return_err

    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _ReturningBadEmeWithErrors())

    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result2 = _run(inst.send(DM_BARE, "dummy-body-marker"))

    assert result2.success is True
    assert bad_stanza.sent is True
    combined_logs2 = "\n".join(r.getMessage() for r in caplog.records)
    assert "dummy-return-error-marker" not in combined_logs2
    assert dummy_eme_exc not in combined_logs2
    assert "XMPP: failed to set EME namespace" in combined_logs2
    assert "has_errors=True" in combined_logs2
    assert all(r.exc_info is None for r in caplog.records)


def test_room_canonical_threads_and_raw_plain_emits_no_link(
    adapter_factory, monkeypatch
):
    """In a room, only a known room_canonical id may emit an XEP-0461 <reply/>
    link; a known raw clear room id emits ordinary clear text with no link."""
    inst = adapter_factory({"XMPP_ALLOW_BOTS": "all"})
    inst._muc_rooms = {ROOM}
    threads = _make_send_capable(inst)
    inner = (
        "<body>plain room question</body>"
        f'<stanza-id xmlns="urn:xmpp:sid:0" by="{ROOM}" id="canon-sid-1"/>'
    )
    msg = _make_inbound(
        inner, stanza_id="raw-room-1", msg_type="groupchat", sender=f"{ROOM}/alice"
    )
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1

    # Canonical room stanza-id: clear AND linked.
    res_canon = _run(inst.send(ROOM, "canon reply", reply_to="canon-sid-1"))
    assert res_canon.success is True
    assert len(threads.calls) == 1
    assert inst.client.sent[-1].fields["reply"]["id"] == "canon-sid-1"

    # Raw clear room id: ordinary clear text with NO XEP-0461 link.
    res_raw = _run(inst.send(ROOM, "raw reply", reply_to="raw-room-1"))
    assert res_raw.success is True
    assert len(threads.calls) == 1, "raw room id must not call make_reply"
    assert "reply" not in inst.client.sent[-1].fields
    assert inst.client.sent[-1].fields.get("body") == "raw reply"


def test_protected_alias_dominates_and_purges_matching_plaintext(
    adapter_factory, caplog
):
    """Protected evidence for an id string dominates across namespaces and
    purges matching plaintext authorizations so clear emission is refused."""
    inst, threads = _make_sending_adapter(adapter_factory)
    inst._muc_rooms = {ROOM}
    inst._record_inbound_reply_target(
        ROOM,
        "shared-id-1",
        adapter._REPLY_TARGET_PLAINTEXT,
        namespace=adapter._REPLY_TARGET_NS_ROOM_CANONICAL,
    )
    assert inst._resolve_inbound_reply_target(ROOM, "shared-id-1", True) == (
        adapter._REPLY_TARGET_PLAINTEXT,
        True,
    )

    # Protected observation in the disjoint `raw` namespace purges canonical clear.
    inst._record_inbound_reply_target(
        ROOM,
        "shared-id-1",
        adapter._REPLY_TARGET_PROTECTED,
        namespace=adapter._REPLY_TARGET_NS_RAW,
    )
    assert inst._resolve_inbound_reply_target(ROOM, "shared-id-1", True) == (
        adapter._REPLY_TARGET_PROTECTED,
        False,
    )
    assert (
        adapter._REPLY_TARGET_NS_ROOM_CANONICAL,
        "shared-id-1",
    ) not in inst._plaintext_reply_targets.get(ROOM, {})

    with caplog.at_level(logging.WARNING, logger="adapter"):
        result = _run(inst.send(ROOM, "dummy answer", reply_to="shared-id-1"))
    assert result.success is False
    assert threads.calls == []
    assert inst.client.sent == []


def test_protected_survives_plaintext_eviction(adapter_factory, monkeypatch):
    """Plaintext window eviction only yields unknown for old clear ids and
    never evicts protected tombstones."""
    monkeypatch.setattr(adapter, "_PLAINTEXT_REPLY_TARGETS_CAP", 2)
    inst = adapter_factory()
    inst._record_inbound_reply_target(
        DM_BARE, "prot-keep", adapter._REPLY_TARGET_PROTECTED
    )
    for i in range(5):
        inst._record_inbound_reply_target(
            DM_BARE, f"plain-{i}", adapter._REPLY_TARGET_PLAINTEXT
        )
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "prot-keep")
        == adapter._REPLY_TARGET_PROTECTED
    )
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "plain-0")
        == adapter._REPLY_TARGET_UNKNOWN
    )


def test_protected_saturation_latches_and_unanchored_fallback_allowed(
    adapter_factory, monkeypatch, caplog
):
    """On first protected eviction, the chat latches anchor-only saturation:
    evicted protected id becomes unknown (refused in clear), no new clear
    authorizations are added, existing disjoint clear entries remain valid,
    and unanchored fallback sends remain allowed."""
    monkeypatch.setattr(adapter, "_PROTECTED_REPLY_TARGETS_CAP", 2)
    inst, threads = _make_sending_adapter(adapter_factory)

    inst._record_inbound_reply_target(
        DM_BARE, "pre-clear", adapter._REPLY_TARGET_PLAINTEXT
    )
    inst._record_inbound_reply_target(
        DM_BARE, "prot-0", adapter._REPLY_TARGET_PROTECTED
    )
    inst._record_inbound_reply_target(
        DM_BARE, "prot-1", adapter._REPLY_TARGET_PROTECTED
    )
    assert DM_BARE not in inst._reply_targets_saturated

    # Third protected entry forces eviction of prot-0 and latches saturation.
    inst._record_inbound_reply_target(
        DM_BARE, "prot-2", adapter._REPLY_TARGET_PROTECTED
    )
    assert DM_BARE in inst._reply_targets_saturated

    # Evicted protected id is now unknown -> refused in plaintext.
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "prot-0")
        == adapter._REPLY_TARGET_UNKNOWN
    )
    with caplog.at_level(logging.WARNING, logger="adapter"):
        res_evicted = _run(inst.send(DM_BARE, "dummy", reply_to="prot-0"))
    assert res_evicted.success is False
    assert inst.client.sent == []

    # New clear authorization is blocked after saturation latch.
    inst._record_inbound_reply_target(
        DM_BARE, "post-clear", adapter._REPLY_TARGET_PLAINTEXT
    )
    assert (
        inst._get_inbound_reply_target_state(DM_BARE, "post-clear")
        == adapter._REPLY_TARGET_UNKNOWN
    )

    # Pre-existing disjoint clear entry stays usable until expiry/purge.
    res_pre = _run(inst.send(DM_BARE, "dummy pre", reply_to="pre-clear"))
    assert res_pre.success is True
    assert len(threads.calls) == 1
    assert inst.client.sent[-1].fields["reply"]["id"] == "pre-clear"

    # Unanchored fallback remains allowed.
    res_unanchored = _run(inst.send(DM_BARE, "dummy unanchored"))
    assert res_unanchored.success is True
    assert "reply" not in inst.client.sent[-1].fields


# ----------------------------------------------------------------------
# Strict XEP-0461 quote-range validation (_reply_fallback_span):
# keep exactly one valid, nonempty, in-range, explicitly bounded reply
# fallback declaration; omit incomplete/empty bounds and ambiguous
# duplicate reply fallback/body declarations while preserving a plain
# valid declaration and ignoring unrelated fallback namespaces.
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id,inner_xml,expected",
    [
        (
            "valid_plain",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="0" end="5"/></fallback>'
            ),
            (0, 5),
        ),
        (
            "valid_with_unrelated_fallback_ns",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="urn:xmpp:other:0">'
                '<body start="0" end="3"/></fallback>'
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="6" end="11"/></fallback>'
            ),
            (6, 11),
        ),
        (
            "missing_start",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body end="5"/></fallback>'
            ),
            None,
        ),
        (
            "missing_end",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="0"/></fallback>'
            ),
            None,
        ),
        (
            "empty_start",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="" end="5"/></fallback>'
            ),
            None,
        ),
        (
            "empty_end",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="0" end=""/></fallback>'
            ),
            None,
        ),
        (
            "empty_range_zero",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="0" end="0"/></fallback>'
            ),
            None,
        ),
        (
            "empty_range_nonzero",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="2" end="2"/></fallback>'
            ),
            None,
        ),
        (
            "duplicate_reply_fallback",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="0" end="5"/></fallback>'
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="6" end="11"/></fallback>'
            ),
            None,
        ),
        (
            "duplicate_reply_body",
            (
                "<body>hello world</body>"
                f'<fallback xmlns="{FALLBACK_NS}" for="{REPLY_NS}">'
                '<body start="0" end="5"/>'
                '<body start="6" end="11"/></fallback>'
            ),
            None,
        ),
    ],
)
def test_reply_fallback_span_strict_validation(case_id, inner_xml, expected):
    """_reply_fallback_span accepts only one valid, nonempty, in-range,
    explicitly bounded reply fallback declaration and omits incomplete,
    empty, or ambiguous duplicate declarations."""
    msg = _make_inbound(inner_xml)
    assert adapter._reply_fallback_span(msg) == expected, case_id
