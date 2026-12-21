"""Tests for TASK-21: XEP-0444 message reactions (port from the fastfinge lineage).

Pinned contract (adapter.py on branch port/xep-0444-reactions):

* ``connect()`` registers slixmpp ``xep_0444`` inside a try/except
  warn-continue (its ``xep_0030`` / ``xep_0334`` deps are registered
  earlier in the same method), so a slixmpp without the plugin still
  connects.
* The adapter overrides BOTH processing hooks (PR #1 counter-review B4):
  ``on_processing_start()`` sends the 👀 ack and records it on the event
  (``event._xmpp_pending_ack``); ``on_processing_complete()`` retracts the
  ack and adds ✅/❌ (CANCELLED leaves the message unreacted). The base
  class DEFAULT ``on_processing_complete()`` cannot be used: it only passes
  ``(chat_id, message_id)`` to ``_add_reaction``/``_remove_reaction``, and
  that key is NOT unique for room events (two occupants can send the same
  stanza id in one room). All reaction state — the routing
  (``event._xmpp_reaction_route`` = {"target_id", "mtype", "to",
  "encrypted"}) and the
  pending ack — is attached to the MessageEvent itself; without a captured
  route the hooks emit NOTHING (fail closed, no bare-JID fallback, so a
  reaction to a MUC private message can never leak as public groupchat).
* ``_send_reaction(route, reactions)`` builds the stanza with ``make_message`` so the type
  is ``chat`` or ``groupchat`` per XEP-0444 §4 (Gajim drops type="normal"
  reactions), calls the plugin's ``set_reactions(msg, target_id,
  reactions)``, sets the XEP-0334 ``store`` hint and a fresh stanza id. An
  empty reactions list is the retraction form. No route / no target_id →
  nothing is emitted (fail closed).
* ``_reactions_enabled()`` is a METHOD reading ``XMPP_REACTIONS`` (default
  true) on every call — the base contract only honors it when callable.
* Reaction stanzas on genuinely plaintext targets stay plaintext
  (decision-1 / decision-7: plaintext rooms and non-OMEMO DMs are
  unaffected). A reaction targeting an OMEMO-protected message is REFUSED
  fail-closed (decision-19, accepted — OpenCode PR #15 comment 1690;
  partially replaces decision-6 items 1-2): slixmpp-omemo's
  encrypt_message() returns None for body-less stanzas (twomemo SCE is not
  implemented), so the action cannot be OMEMO-protected and is never sent
  plaintext — no stanza, no state change, an explicit warning distinct from
  the decision-7 room-plaintext warning, and the session/reception of
  following messages is unaffected. The refusal fires when the captured
  route's ``encrypted`` flag is True (the target stanza carries an OMEMO
  payload) OR the destination chat is OMEMO-required (``_omemo_required``:
  OMEMO-active DM, or a room opted in via XMPP_ROOM_OMEMO=true).
* Inbound ``MessageEvent`` construction carries ``message_id`` (the stanza
  id, or the dedup-style ``origin:<id>`` key derived from the XEP-0359
  origin-id when the stanza carries no id attribute — counter-review B5) so
  the hooks can target the message; inbound reaction stanzas (empty
  body, no media URL) stay dropped.
* PR #1 review blockers (OpenCode, 2026-12-20 16:11 UTC), fixed on top of
  97878ae: (B1) the reaction target id is captured at inbound time — the
  room-assigned XEP-0359 stanza-id for groupchat messages (fail closed, no
  reaction, when the room assigned none), else the origin-id with the
  stanza id fallback; (B2) the outgoing mtype/destination preserve the
  incoming conversation type, so a reaction to a PRIVATE room message goes
  as mtype=chat to the occupant full JID, never as public groupchat; (B3)
  body-less reaction / chat-state stanzas leave the OMEMO-active set
  (``_omemo_chats``) untouched.
* PR #1 COUNTER-review blockers (OpenCode, 2026-12-20 16:37 UTC), fixed on
  top of ef7cbc6: (B4) the reaction routing and the pending ack are
  attached to the event itself and the hooks fail closed without a route
  (concurrency + missing-route tests below, through the completion hook);
  (B5) origin-id/stanza-id are read among the DIRECT children of the
  message only, the room stanza-id requires ``by`` == the room bare JID
  exactly (a resourced JID is not folded onto the room), and the capture
  does not depend on the message-level id attribute; (B6) the
  OMEMO-isolation gate also covers XEP-0333 markers
  (displayed/received/acknowledged) and the legacy chatstates namespace.
* Final review (OpenCode comment 1589 on PR #1): (P1) the reaction-route
  capture is not gated on the message-level id — a groupchat message
  carrying ONLY a room-assigned XEP-0359 stanza-id (no id attribute, no
  origin-id) still gets a route targeted at that stanza-id, covered through
  BOTH processing hooks; (P2) the OMEMO-isolation no-text condition
  applies to ALL metadata exemptions (decision-1): a stanza WITH text goes
  through normal OMEMO accounting even when it carries markers, while the
  body-less marker / chat-state / reaction isolation cases are kept.

Environment: run with the repo .venv python (tests/conftest.py bootstraps
the Hermes core source onto sys.path only for that interpreter). Under any
other interpreter this module skips cleanly. Async tests use ``asyncio.run``
wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
import logging
import xml.etree.ElementTree as ET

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
from gateway.platforms.base import MessageEvent, MessageType, ProcessingOutcome
from slixmpp import JID
from slixmpp.stanza import Message

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

ROOM = "room@conference.example.com"
DM_FULL = "alice@example.com/home"
DM_BARE = "alice@example.com"

DEFAULT_SECRETS = {
    "XMPP_ALLOW_ALL_USERS": "true",
    "XMPP_OMEMO_ENABLED": "false",
}

REACTIONS_NS = "{urn:xmpp:reactions:0}"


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


class _FakeStanza:
    """Stand-in for an outbound slixmpp Message stanza: records fields/send()."""

    def __init__(self, client, mto, mtype):
        self._client = client
        self.mto = mto
        self.mtype = mtype
        self.fields = {}
        self.sent = False
        self.enabled_hints = []

    def __setitem__(self, key, value):
        self.fields[key] = value

    def __getitem__(self, key):
        return self.fields[key]

    def enable(self, hint):
        self.enabled_hints.append(hint)

    def send(self):
        self.sent = True
        self._client.sent.append(self)


class _FakeClient:
    """Offline stand-in for ClientXMPP for the send seams."""

    def __init__(self, plugins=None):
        self.sent = []
        self.make_calls = 0
        self._counter = 0
        self.boundjid = JID("bot@example.com/resource")
        self.plugin = dict(plugins or {})

    def make_message(self, mto=None, mtype=None):
        self.make_calls += 1
        return _FakeStanza(self, mto, mtype)

    def new_id(self):
        self._counter += 1
        return f"fake-id-{self._counter}"

    def __getitem__(self, name):
        return self.plugin[name]


class _FakeXep0444:
    """Recording stand-in for the slixmpp xep_0444 plugin's set_reactions()."""

    def __init__(self):
        self.calls = []  # list of (msg, target_id, reactions)

    def set_reactions(self, msg, target_id, reactions):
        reactions = list(reactions)
        self.calls.append((msg, target_id, reactions))
        msg["reactions"] = {"id": target_id, "values": reactions}


def _make_dm(stanza_id, body="hello", sender=DM_FULL):
    """Build a real slixmpp chat Message stanza (plaintext, no OMEMO payload)."""
    msg = Message()
    msg["type"] = "chat"
    msg["from"] = sender
    if body:
        msg["body"] = body
    if stanza_id:
        msg["id"] = stanza_id
    return msg


def _make_groupchat(stanza_id, nick="alice", body="hello room", room=ROOM):
    """Build a real slixmpp groupchat Message stanza from a room nick."""
    msg = Message()
    msg["type"] = "groupchat"
    msg["from"] = f"{room}/{nick}"
    if body:
        msg["body"] = body
    if stanza_id:
        msg["id"] = stanza_id
    return msg


def _add_stanza_id(msg, stanza_id, by):
    """Append an XEP-0359 stanza-id element (unique stable id assigned by
    the entity in ``by`` — the room bare JID for groupchat)."""
    el = ET.Element("{urn:xmpp:sid:0}stanza-id")
    el.set("id", stanza_id)
    el.set("by", by)
    msg.xml.append(el)


def _add_origin_id(msg, origin_id, ns="{urn:xmpp:sid:0}origin-id"):
    """Append an XEP-0359 origin-id element (id assigned by the sender's
    client; ``ns`` also accepts the legacy urn:xmpp:origin-id:0 form)."""
    el = ET.Element(ns)
    el.set("id", origin_id)
    msg.xml.append(el)


def _feed(inst, monkeypatch, msg):
    """Run _on_message with a recording handle_message; return the events."""
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)
    _run(inst._on_message(msg))
    return recorder.events


def _make_event(inst, chat_id=DM_BARE, message_id="m1", chat_type="dm", user_id=DM_BARE):
    """Build a real Hermes MessageEvent the way _on_message constructs it."""
    source = inst.build_source(
        chat_id=chat_id,
        chat_name=chat_id,
        chat_type=chat_type,
        user_id=user_id,
        user_name=user_id,
        thread_id=None,
    )
    return MessageEvent(
        text="hello",
        message_type=MessageType.TEXT,
        source=source,
        raw_message=None,
        message_id=message_id,
        metadata={},
    )


def _make_route(
    inst,
    target_id,
    mtype,
    to,
    encrypted=False,
    *,
    provenance_key=None,
    provenance_chat=None,
    provenance_namespace=None,
    register_clear=True,
):
    """Build a captured route and register legitimate plaintext provenance.

    Synthesizes the same provenance fields _capture_reaction_route() sets
    from the inbound stanza, recording ``known_plaintext`` for the exact
    provenance key unless ``register_clear=False`` (unknown-refusal tests).
    """
    namespace = provenance_namespace or (
        adapter._REPLY_TARGET_NS_ROOM_CANONICAL
        if mtype == "groupchat"
        else adapter._REPLY_TARGET_NS_DM
    )
    key = target_id if provenance_key is None else provenance_key
    chat = str(JID(to).bare) if provenance_chat is None else provenance_chat
    if register_clear and key:
        inst._record_inbound_reply_target(
            chat,
            key,
            adapter._REPLY_TARGET_PLAINTEXT,
            namespace=namespace,
        )
    return {
        "target_id": target_id,
        "provenance_key": key,
        "provenance_chat": chat,
        "provenance_namespace": namespace,
        "mtype": mtype,
        "to": to,
        "encrypted": encrypted,
    }


def _with_route(inst, event, target_id, mtype, to, encrypted=False, **kwargs):
    """Attach a captured XEP-0444 reaction route to an event (PR #1 B4) —
    what _capture_reaction_route() sets in _on_message(). Since decision-19
    (OpenCode PR #15 comment 1690) the route also carries ``encrypted``, and
    since OpenCode PR #15 comments 1702/1703 it carries the exact provenance
    key/chat/namespace required by _send_reaction()'s positive-clearance gate."""
    event._xmpp_reaction_route = _make_route(
        inst, target_id, mtype, to, encrypted, **kwargs
    )
    return event


@pytest.fixture
def adapter_factory(monkeypatch):
    """Build XMPPAdapter instances offline: fake config, dict-driven secrets.

    Closes the httpx client each __init__ creates so tests do not leak them.
    """
    created = []

    def _make(secrets=None):
        merged = dict(DEFAULT_SECRETS)
        merged.update(secrets or {})
        monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(merged))
        inst = adapter.XMPPAdapter(FakeConfig())
        # Mark session ready by default for reaction emission tests.
        inst._running = True
        inst._session_started_event.set()
        # Authorization is not what these tests pin: allow every sender.
        monkeypatch.setattr(inst, "_sender_authorized", lambda bare: True)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


# ----------------------------------------------------------------------
# Registration / wire form (real slixmpp, offline)
# ----------------------------------------------------------------------


def test_xep_0444_registers_offline_with_connect_deps():
    """The repo .venv slixmpp must provide xep_0444 once the deps connect()
    registers first (xep_0030, xep_0334) are loaded, and set_reactions()
    must produce the XEP-0444 wire form _send_reaction() relies on."""
    from slixmpp import ClientXMPP

    client = ClientXMPP("bot@example.com", "secret")
    client.use_message_ids = True
    # Same registration order as adapter.connect().
    client.register_plugin("xep_0030")
    client.register_plugin("xep_0334")
    client.register_plugin("xep_0444")
    assert "xep_0444" in client.plugin

    plugin = client.plugin["xep_0444"]
    msg = client.make_message(mto=JID(DM_BARE), mtype="chat")
    plugin.set_reactions(msg, "target-1", ["👀"])
    msg.enable("store")
    reactions_el = msg.xml.find(f"{REACTIONS_NS}reactions")
    assert reactions_el is not None
    assert reactions_el.get("id") == "target-1"
    values = [el.text for el in reactions_el.findall(f"{REACTIONS_NS}reaction")]
    assert values == ["👀"]

    # Retraction form: an empty list still emits the (empty) reactions
    # element targeting the original id.
    msg2 = client.make_message(mto=JID(DM_BARE), mtype="chat")
    plugin.set_reactions(msg2, "target-1", [])
    el2 = msg2.xml.find(f"{REACTIONS_NS}reactions")
    assert el2 is not None
    assert el2.get("id") == "target-1"
    assert el2.findall(f"{REACTIONS_NS}reaction") == []


# ----------------------------------------------------------------------
# _send_reaction stanza construction
# ----------------------------------------------------------------------


def test_send_reaction_builds_chat_vs_groupchat(adapter_factory):
    """_send_reaction must emit mtype chat for DMs and groupchat for rooms
    (XEP-0444 §4) from the captured route, call set_reactions with the
    target id, and set the store hint plus a fresh stanza id on every
    reaction stanza."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    dm_route = _make_route(inst, "m1", "chat", DM_BARE, encrypted=False)
    room_route = _make_route(inst, "sid-room-1", "groupchat", ROOM, encrypted=False)
    assert _run(inst._send_reaction(dm_route, ["👀"])) is True
    assert _run(inst._send_reaction(room_route, ["✅"])) is True

    assert len(inst.client.sent) == 2
    dm_msg, room_msg = inst.client.sent
    assert dm_msg.mtype == "chat"
    assert str(dm_msg.mto) == DM_BARE
    assert room_msg.mtype == "groupchat"
    assert str(room_msg.mto) == ROOM

    assert [(c[1], c[2]) for c in xep0444.calls] == [("m1", ["👀"]), ("sid-room-1", ["✅"])]
    for msg in (dm_msg, room_msg):
        assert "store" in msg.enabled_hints
        assert msg.fields.get("id")
        assert msg.sent


def test_send_reaction_missing_plugin_degrades_gracefully(adapter_factory):
    """Without xep_0444 registered (warn-continue connect path), sending a
    reaction must no-op without raising and report False."""
    inst = adapter_factory()
    inst.client = _FakeClient()  # no xep_0444 plugin
    route = _make_route(inst, "m1", "chat", DM_BARE)

    assert _run(inst._send_reaction(route, ["👀"])) is False
    assert inst.client.sent == []


def test_send_reaction_without_route_fails_closed(adapter_factory, caplog):
    """B4: with no captured route — or a route without a target_id (room
    message with no room-assigned stanza-id, XEP-0444 §4.2) —
    _send_reaction emits NOTHING. There is deliberately no bare-JID
    fallback: re-deriving the destination from chat_id would turn a
    reaction to a MUC private message into a public groupchat reaction."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst._send_reaction(None, ["👀"])) is False
        assert _run(inst._send_reaction({"target_id": None, "mtype": "groupchat", "to": ROOM}, ["👀"])) is False
    assert inst.client.sent == []
    assert xep0444.calls == []
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "decision-19" in r.getMessage()
    ]
    assert len(warnings) == 2, "each missing reaction target must emit a fixed warning"
    assert all(ROOM not in msg for msg in warnings)


# ----------------------------------------------------------------------
# decision-19 (OpenCode PR #15 comment 1690): fail-closed reactions on
# OMEMO targets — no plaintext send, explicit warning, no state change.
# ----------------------------------------------------------------------


def test_send_reaction_omemo_target_refused_fail_closed(adapter_factory, caplog):
    """decision-19: a reaction targeting an OMEMO-protected message is
    REFUSED fail-closed — returns False, emits NO stanza. Two refusal
    triggers are pinned: (1) the route's ``encrypted`` flag (the target
    stanza carries an OMEMO payload) and (2) ``_omemo_required`` (an
    OMEMO-active DM), which fires even on a route whose flag is False.
    The warning is explicit and distinct from the decision-7
    room-plaintext warning."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    # (1) route flagged encrypted: the target stanza carries an OMEMO payload
    omemo_route = _make_route(inst, "m1", "chat", DM_BARE, encrypted=True)
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst._send_reaction(omemo_route, ["👀"])) is False
    assert inst.client.sent == [], "no stanza may be emitted on an OMEMO target"
    assert xep0444.calls == []
    assert any("decision-19" in r.getMessage() for r in caplog.records), (
        "the refusal must log an explicit decision-19 warning"
    )

    # (2) OMEMO-active DM (chat in _omemo_chats) even with a plaintext route
    inst._omemo_chats.add(DM_BARE)
    plain_route = _make_route(inst, "m2", "chat", DM_BARE, encrypted=False)
    assert _run(inst._send_reaction(plain_route, ["👀"])) is False
    assert inst.client.sent == []
    assert xep0444.calls == []


def test_send_reaction_plaintext_targets_unaffected(adapter_factory):
    """decision-19 keeps genuinely plaintext targets working (decision-1 /
    decision-7): with OMEMO enabled globally, a non-OMEMO DM reaction and a
    plaintext-room reaction (tracked room, XMPP_ROOM_OMEMO unset) are still
    sent — only OMEMO-protected targets are refused."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    dm_route = _make_route(inst, "m1", "chat", DM_BARE, encrypted=False)
    room_route = _make_route(inst, "sid-1", "groupchat", ROOM, encrypted=False)
    assert _run(inst._send_reaction(dm_route, ["👀"])) is True
    assert _run(inst._send_reaction(room_route, ["✅"])) is True
    assert len(inst.client.sent) == 2
    assert [(c[1], c[2]) for c in xep0444.calls] == [("m1", ["👀"]), ("sid-1", ["✅"])]


def test_send_reaction_unknown_provenance_refused_not_clear(adapter_factory, caplog):
    """OpenCode PR #15 comments 1702/1703: ``encrypted=False`` alone is not
    clearance. A route whose exact provenance key has no positive
    known_plaintext record (here deliberately unregistered, and also a
    legacy route missing provenance fields) is refused fail-closed with a
    fixed warning, no stanza, and no state change."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    unknown_route = _make_route(
        inst, "m-unknown", "chat", DM_BARE, encrypted=False, register_clear=False
    )
    legacy_route = {
        "target_id": "m-legacy",
        "mtype": "chat",
        "to": DM_BARE,
        "encrypted": False,
    }
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst._send_reaction(unknown_route, ["👀"])) is False
        assert _run(inst._send_reaction(legacy_route, ["👀"])) is False

    assert inst.client.sent == []
    assert xep0444.calls == []
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "decision-19" in r.getMessage()
    ]
    assert len(warnings) == 2
    assert all("m-unknown" not in msg and "m-legacy" not in msg for msg in warnings)


def test_send_reaction_refuses_conflicting_protection_on_alternate_representation(
    adapter_factory, caplog
):
    """OpenCode PR #15 comments 1702/1703: the raw wire target id and its
    ``origin:<id>`` form name the same direct-message wire id. Known-clear
    provenance on one form must not override retained protection on the
    other; the refusal emits nothing (dummy ids only)."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    # Wire target in prefixed form; raw form is protected.
    prefixed_route = _make_route(
        inst, "origin:dummy-wire-a", "chat", DM_BARE, encrypted=False
    )
    inst._record_inbound_reply_target(
        DM_BARE,
        "dummy-wire-a",
        adapter._REPLY_TARGET_PROTECTED,
        namespace=adapter._REPLY_TARGET_NS_DM,
    )

    # Wire target in raw form; prefixed origin form is protected.
    raw_route = _make_route(
        inst,
        "dummy-wire-b",
        "chat",
        DM_BARE,
        encrypted=False,
        provenance_key="dummy-wire-b",
    )
    inst._record_inbound_reply_target(
        DM_BARE,
        "origin:dummy-wire-b",
        adapter._REPLY_TARGET_PROTECTED,
        namespace=adapter._REPLY_TARGET_NS_DM,
    )

    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst._send_reaction(prefixed_route, ["👀"])) is False
        assert _run(inst._send_reaction(raw_route, ["👀"])) is False

    assert inst.client.sent == []
    assert xep0444.calls == []


def test_processing_start_omemo_target_no_ack_no_state_change(adapter_factory):
    """decision-19 through the processing hook: an event whose captured
    route targets an OMEMO-protected message emits NO ack stanza and sets
    NO pending ack (no state change) — the refusal must not alter the
    session or the reception of following messages."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(
        inst,
        _make_event(inst, chat_id=DM_BARE, message_id="m1"),
        "m1", "chat", DM_BARE, encrypted=True,
    )

    _run(inst.on_processing_start(event))

    assert inst.client.sent == []
    assert xep0444.calls == []
    assert getattr(event, "_xmpp_pending_ack", None) is None


def test_inbound_omemo_payload_stanza_route_flagged_reaction_refused(
    adapter_factory, monkeypatch
):
    """End-to-end pin of the decision-19 route flag: an inbound stanza
    carrying an OMEMO payload (here OMEMO is disabled, so no decryption is
    attempted and the wire body is processed) gets a reaction route whose
    ``encrypted`` flag is True — and the processing hook then REFUSES the
    reaction fail-closed (no stanza, no pending ack)."""
    inst = adapter_factory()  # XMPP_OMEMO_ENABLED=false, no omemo plugin
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    msg = _make_dm("m-omemo-1", body="This message is OMEMO encrypted.")
    msg.xml.append(ET.Element("{eu.siacs.conversations.axolotl}encrypted"))

    events = _feed(inst, monkeypatch, msg)

    assert len(events) == 1
    route = getattr(events[0], "_xmpp_reaction_route", None)
    assert route is not None, "the inbound stanza must get a reaction route"
    assert route.get("encrypted") is True, "the OMEMO payload must flag the route"
    _run(inst.on_processing_start(events[0]))
    assert inst.client.sent == [], "the reaction on the OMEMO target is refused"
    assert getattr(events[0], "_xmpp_pending_ack", None) is None


# ----------------------------------------------------------------------
# Processing lifecycle hooks (base-class contract)
# ----------------------------------------------------------------------


def test_processing_start_sends_ack_and_records_pending(adapter_factory):
    """on_processing_start sends exactly one 👀 reaction stanza using the
    event-attached route and records the pending ack ON THE EVENT
    (event._xmpp_pending_ack, PR #1 B4)."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(inst, _make_event(inst, chat_id=DM_BARE, message_id="m1"), "m1", "chat", DM_BARE)

    _run(inst.on_processing_start(event))

    assert len(inst.client.sent) == 1
    ack = inst.client.sent[0]
    assert ack.mtype == "chat"
    assert [(c[1], c[2]) for c in xep0444.calls] == [("m1", ["👀"])]
    assert event._xmpp_pending_ack == "👀"


def test_processing_start_dm_without_route_is_noop(adapter_factory):
    """A DM event without a captured reaction route (and with no message_id)
    emits no stanza, sets no pending ack, and raises no exception."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _make_event(inst, chat_id=DM_BARE, message_id=None)

    _run(inst.on_processing_start(event))

    assert inst.client.sent == []
    assert getattr(event, "_xmpp_pending_ack", None) is None


def test_processing_hooks_without_route_emit_nothing(adapter_factory):
    """B4 missing route, through the completion hook: an event whose
    chat_id is a tracked room and that carries NO captured route must emit
    nothing at all — neither the ack nor the outcome emoji. The old
    bare-JID fallback would have re-derived groupchat to the room bare JID
    from exactly these inputs, leaking a reaction to a MUC private message
    as public groupchat."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)
    # Synthetic event (no _on_message capture): chat_id is the room bare
    # JID and message_id is set — exactly the inputs the old fallback used.
    event = _make_event(inst, chat_id=ROOM, message_id="pm1", chat_type="group", user_id="alice")

    _run(inst.on_processing_start(event))
    _run(inst.on_processing_complete(event, ProcessingOutcome.SUCCESS))

    assert inst.client.sent == []
    assert xep0444.calls == []
    assert getattr(event, "_xmpp_pending_ack", None) is None


def test_processing_complete_success_retracts_ack_and_sends_ok(adapter_factory):
    """Our on_processing_complete override (PR #1 B4) drives the
    remove-then-add lifecycle from the event-attached route: retract the 👀
    (empty reactions), add ✅, and clear the pending ack on the event."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(inst, _make_event(inst, chat_id=DM_BARE, message_id="m1"), "m1", "chat", DM_BARE)
    _run(inst.on_processing_start(event))
    assert event._xmpp_pending_ack == "👀"

    _run(inst.on_processing_complete(event, ProcessingOutcome.SUCCESS))

    assert [(c[1], c[2]) for c in xep0444.calls] == [
        ("m1", ["👀"]),
        ("m1", []),
        ("m1", ["✅"]),
    ]
    assert event._xmpp_pending_ack is None
    assert len(inst.client.sent) == 3


def test_processing_complete_failure_sends_fail(adapter_factory):
    """Same lifecycle with a FAILURE outcome ends on ❌."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(inst, _make_event(inst, chat_id=DM_BARE, message_id="m1"), "m1", "chat", DM_BARE)
    _run(inst.on_processing_start(event))

    _run(inst.on_processing_complete(event, ProcessingOutcome.FAILURE))

    assert [(c[1], c[2]) for c in xep0444.calls] == [
        ("m1", ["👀"]),
        ("m1", []),
        ("m1", ["❌"]),
    ]
    assert event._xmpp_pending_ack is None


def test_processing_complete_cancelled_leaves_unreacted(adapter_factory):
    """CANCELLED retracts the ack and adds no outcome emoji."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(inst, _make_event(inst, chat_id=DM_BARE, message_id="m1"), "m1", "chat", DM_BARE)
    _run(inst.on_processing_start(event))

    _run(inst.on_processing_complete(event, ProcessingOutcome.CANCELLED))

    assert [(c[1], c[2]) for c in xep0444.calls] == [("m1", ["👀"]), ("m1", [])]
    assert event._xmpp_pending_ack is None


def test_processing_complete_keeps_pending_ack_when_removal_fails(adapter_factory, monkeypatch):
    """Pending ack stays set if retracting the ack returns False (refused or failed)."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(inst, _make_event(inst, chat_id=DM_BARE, message_id="m1"), "m1", "chat", DM_BARE)
    event._xmpp_pending_ack = "👀"

    calls = []

    async def _stub_send_reaction(route, emojis):
        calls.append((route, list(emojis)))
        return False if emojis == [] else True

    monkeypatch.setattr(inst, "_send_reaction", _stub_send_reaction)

    _run(inst.on_processing_complete(event, ProcessingOutcome.SUCCESS))

    assert [emojis for _, emojis in calls] == [[]]
    assert event._xmpp_pending_ack == "👀"


def test_reactions_disabled_via_env(adapter_factory):
    """XMPP_REACTIONS=false disables the whole lifecycle: neither hook
    sends anything, even with a captured route on the event."""
    inst = adapter_factory(secrets={"XMPP_REACTIONS": "false"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(inst, _make_event(inst, chat_id=DM_BARE, message_id="m1"), "m1", "chat", DM_BARE)

    _run(inst.on_processing_start(event))
    _run(inst.on_processing_complete(event, ProcessingOutcome.SUCCESS))

    assert inst.client.sent == []
    assert xep0444.calls == []
    assert getattr(event, "_xmpp_pending_ack", None) is None


def test_room_ack_uses_groupchat(adapter_factory):
    """The 👀 ack for a room message goes out as a groupchat stanza
    addressed to the room bare JID, per the captured route."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    event = _with_route(
        inst,
        _make_event(inst, chat_id=ROOM, message_id="g1", chat_type="group", user_id="alice"),
        "sid-room-1",
        "groupchat",
        ROOM,
    )

    _run(inst.on_processing_start(event))

    assert len(inst.client.sent) == 1
    assert inst.client.sent[0].mtype == "groupchat"
    assert str(inst.client.sent[0].mto) == ROOM
    assert event._xmpp_pending_ack == "👀"


# ----------------------------------------------------------------------
# Inbound side
# ----------------------------------------------------------------------


def test_inbound_event_carries_stanza_id_as_message_id(adapter_factory, monkeypatch):
    """_on_message must stamp the inbound stanza id onto MessageEvent
    .message_id — that is what the processing hooks target."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_dm("d42", body="hello")))

    assert len(recorder.events) == 1
    assert recorder.events[0].message_id == "d42"


def test_inbound_reaction_stanza_stays_dropped(adapter_factory, monkeypatch):
    """Inbound XEP-0444 reaction stanzas (reactions element, NO body, no
    media URL) must keep being dropped before handle_message — same
    behavior as the fastfinge lineage."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    for msg in (_make_dm("r1", body=""), _make_groupchat("r2", body="")):
        reactions_el = ET.Element(f"{REACTIONS_NS}reactions")
        reactions_el.set("id", "m0")
        reaction_el = ET.SubElement(reactions_el, f"{REACTIONS_NS}reaction")
        reaction_el.text = "👍"
        msg.xml.append(reactions_el)
        _run(inst._on_message(msg))

    assert recorder.events == []


# ----------------------------------------------------------------------
# PR #1 review blockers (OpenCode, 2026-12-20 16:11 UTC)
# ----------------------------------------------------------------------


def test_room_reaction_targets_room_assigned_stanza_id(adapter_factory, monkeypatch):
    """B1: for a room message the outgoing reaction must target the XEP-0359
    stanza-id assigned by the room (by == room bare JID), NOT the incoming
    stanza id, and go out as groupchat to the room bare JID."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    msg = _make_groupchat("g42", nick="alice", body="hello room")
    _add_stanza_id(msg, "sid-room-1", by=ROOM)
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    assert events[0].message_id == "g42"

    _run(inst.on_processing_start(events[0]))

    assert len(inst.client.sent) == 1
    ack = inst.client.sent[0]
    assert ack.mtype == "groupchat"
    assert str(ack.mto) == ROOM
    # The reaction targets the ROOM-assigned stanza-id, not "g42".
    assert [(c[1], c[2]) for c in xep0444.calls] == [("sid-room-1", ["👀"])]
    assert events[0]._xmpp_pending_ack == "👀"


def test_room_reaction_without_room_stanza_id_fails_closed(adapter_factory, monkeypatch):
    """B1: when the room assigned no XEP-0359 stanza-id, no room reaction is
    emitted at all (XEP-0444 §4.2 forbids targeting the plain stanza id in
    a room) — for the ack as well as the outcome emoji."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    events = _feed(inst, monkeypatch, _make_groupchat("g43", nick="alice", body="hello room"))
    assert len(events) == 1

    _run(inst.on_processing_start(events[0]))
    _run(inst.on_processing_complete(events[0], ProcessingOutcome.SUCCESS))

    assert inst.client.sent == []
    assert xep0444.calls == []
    assert getattr(events[0], "_xmpp_pending_ack", None) is None
    # The route was captured but carries no room-assigned target id: the
    # hooks fail closed on it (B4).
    assert events[0]._xmpp_reaction_route["target_id"] is None


def test_dm_reaction_prefers_origin_id(adapter_factory, monkeypatch):
    """B1: in a DM the reaction targets the XEP-0359 origin-id when present
    (final urn:xmpp:sid:0 namespace), not the stanza id."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    msg = _make_dm("d42", body="hello")
    _add_origin_id(msg, "origin-1")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1

    _run(inst.on_processing_start(events[0]))

    assert len(inst.client.sent) == 1
    ack = inst.client.sent[0]
    assert ack.mtype == "chat"
    assert str(ack.mto) == DM_BARE
    assert [(c[1], c[2]) for c in xep0444.calls] == [("origin-1", ["👀"])]


def test_dm_reaction_falls_back_to_stanza_id(adapter_factory, monkeypatch):
    """B1: without an origin-id the DM reaction targets the stanza id; the
    legacy urn:xmpp:origin-id:0 namespace is honored too."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    events = _feed(inst, monkeypatch, _make_dm("d50", body="hello"))
    legacy = _make_dm("d51", body="hello again")
    _add_origin_id(legacy, "origin-legacy", ns="{urn:xmpp:origin-id:0}origin-id")
    events += _feed(inst, monkeypatch, legacy)
    assert len(events) == 2

    _run(inst.on_processing_start(events[0]))
    _run(inst.on_processing_start(events[1]))

    assert [(c[1], c[2]) for c in xep0444.calls] == [
        ("d50", ["👀"]),
        ("origin-legacy", ["👀"]),
    ]


def test_private_room_message_reaction_never_groupchat(adapter_factory, monkeypatch):
    """B2: a reaction to a PRIVATE room message (chat-type stanza from a
    room occupant's full JID) must go out as mtype=chat addressed to the
    occupant FULL JID — never as public groupchat to the room bare JID,
    even though the inbound chat_id is the room bare JID."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    pm = Message()
    pm["type"] = "chat"
    pm["from"] = f"{ROOM}/alice"
    pm["body"] = "private hello"
    pm["id"] = "pm1"
    events = _feed(inst, monkeypatch, pm)
    assert len(events) == 1
    # Inbound routing contract (unchanged): the hooks receive the room bare
    # JID as chat_id — the captured routing is what keeps the reply private.
    assert events[0].source.chat_id == ROOM

    _run(inst.on_processing_start(events[0]))

    assert len(inst.client.sent) == 1
    ack = inst.client.sent[0]
    assert ack.mtype == "chat"
    assert str(ack.mto) == f"{ROOM}/alice"
    assert [(c[1], c[2]) for c in xep0444.calls] == [("pm1", ["👀"])]


# ----------------------------------------------------------------------
# PR #1 counter-review blockers (OpenCode, 2026-12-20 16:37 UTC)
# ----------------------------------------------------------------------


def test_concurrent_room_events_keep_their_own_route(adapter_factory, monkeypatch):
    """B4 concurrency: two occupants of the same room send the SAME stanza
    id, so the (chat_id, message_id) key collides. Each event must keep its
    own captured route through the whole lifecycle (ack → retract →
    outcome), with no cross-talk between the two processings — a
    (chat_id, message_id)-keyed map would let the second capture overwrite
    the first event's route."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    msg_a = _make_groupchat("g42", nick="alice", body="hello from alice")
    _add_stanza_id(msg_a, "sid-alice", by=ROOM)
    msg_b = _make_groupchat("g42", nick="bob", body="hello from bob")
    _add_stanza_id(msg_b, "sid-bob", by=ROOM)
    events = _feed(inst, monkeypatch, msg_a) + _feed(inst, monkeypatch, msg_b)
    assert len(events) == 2
    event_a, event_b = events
    # Same (chat_id, message_id) key for both events...
    assert event_a.source.chat_id == event_b.source.chat_id == ROOM
    assert event_a.message_id == event_b.message_id == "g42"
    # ...but each carries its own route (B4).
    assert event_a._xmpp_reaction_route["target_id"] == "sid-alice"
    assert event_b._xmpp_reaction_route["target_id"] == "sid-bob"

    _run(inst.on_processing_start(event_a))
    _run(inst.on_processing_start(event_b))
    _run(inst.on_processing_complete(event_a, ProcessingOutcome.SUCCESS))
    _run(inst.on_processing_complete(event_b, ProcessingOutcome.SUCCESS))

    assert [(c[1], c[2]) for c in xep0444.calls] == [
        ("sid-alice", ["👀"]),
        ("sid-bob", ["👀"]),
        ("sid-alice", []),
        ("sid-alice", ["✅"]),
        ("sid-bob", []),
        ("sid-bob", ["✅"]),
    ]
    for stanza in inst.client.sent:
        assert stanza.mtype == "groupchat"
        assert str(stanza.mto) == ROOM
    assert event_a._xmpp_pending_ack is None
    assert event_b._xmpp_pending_ack is None


def test_xep_0359_ids_read_from_direct_children_only(adapter_factory, monkeypatch):
    """B5: origin-id and stanza-id are read among the DIRECT children of
    the message only — an id nested inside another element (e.g. a quoted
    or forwarded payload) does not identify this message."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    # DM: a NESTED origin-id must be ignored; the reaction targets the
    # stanza id.
    dm = _make_dm("d60", body="hello")
    wrapper = ET.Element("{urn:example:quoted}x")
    nested_origin = ET.SubElement(wrapper, "{urn:xmpp:sid:0}origin-id")
    nested_origin.set("id", "origin-nested")
    dm.xml.append(wrapper)
    events = _feed(inst, monkeypatch, dm)
    assert len(events) == 1
    _run(inst.on_processing_start(events[0]))
    assert [(c[1], c[2]) for c in xep0444.calls] == [("d60", ["👀"])]

    # Room: a NESTED stanza-id by=ROOM must be ignored → fail closed.
    room_msg = _make_groupchat("g60", nick="alice", body="hello room")
    wrapper2 = ET.Element("{urn:example:quoted}x")
    nested_sid = ET.SubElement(wrapper2, "{urn:xmpp:sid:0}stanza-id")
    nested_sid.set("id", "sid-nested")
    nested_sid.set("by", ROOM)
    room_msg.xml.append(wrapper2)
    events += _feed(inst, monkeypatch, room_msg)
    assert len(events) == 2
    _run(inst.on_processing_start(events[1]))
    # Still only the DM ack went out; the room message emitted nothing.
    assert len(inst.client.sent) == 1


def test_room_stanza_id_requires_exact_room_bare_jid(adapter_factory, monkeypatch):
    """B5: for a room message the stanza-id's `by` must be the room bare
    JID EXACTLY — a resourced JID (room/nick) is not folded onto the room,
    so the reaction fails closed instead of targeting an id that was not
    assigned by the room itself."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    msg = _make_groupchat("g61", nick="alice", body="hello room")
    _add_stanza_id(msg, "sid-resourced", by=f"{ROOM}/alice")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1

    _run(inst.on_processing_start(events[0]))
    _run(inst.on_processing_complete(events[0], ProcessingOutcome.SUCCESS))

    assert inst.client.sent == []
    assert xep0444.calls == []


def test_message_id_derived_from_origin_id_when_stanza_id_absent(adapter_factory, monkeypatch):
    """B5: the XEP-0359 capture must not depend on the message-level id
    attribute — a DM stanza with NO id attribute but an origin-id still
    gets a message_id (the dedup-style "origin:<id>" key) and its reaction
    targets the origin-id itself."""
    inst = adapter_factory()
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})

    msg = _make_dm(None, body="hello without stanza id")  # no id attribute
    _add_origin_id(msg, "origin-9")
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    assert events[0].message_id == "origin:origin-9"

    _run(inst.on_processing_start(events[0]))

    assert len(inst.client.sent) == 1
    assert [(c[1], c[2]) for c in xep0444.calls] == [("origin-9", ["👀"])]


def test_room_reaction_lifecycle_uses_captured_target(adapter_factory, monkeypatch):
    """B1+B2 end to end: the whole 👀 → retract → ✅ lifecycle for a room
    message targets the room-assigned stanza-id every time, and completion
    clears the pending acknowledgment."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    msg = _make_groupchat("g42", nick="alice", body="hello room")
    _add_stanza_id(msg, "sid-room-1", by=ROOM)
    events = _feed(inst, monkeypatch, msg)
    event = events[0]

    _run(inst.on_processing_start(event))
    _run(inst.on_processing_complete(event, ProcessingOutcome.SUCCESS))

    assert [(c[1], c[2]) for c in xep0444.calls] == [
        ("sid-room-1", ["👀"]),
        ("sid-room-1", []),
        ("sid-room-1", ["✅"]),
    ]
    for stanza in inst.client.sent:
        assert stanza.mtype == "groupchat"
        assert str(stanza.mto) == ROOM
    assert event._xmpp_pending_ack is None


def test_room_message_with_only_stanza_id_gets_reaction_route(adapter_factory, monkeypatch):
    """Final review P1 (OpenCode comment 1589): the reaction-route capture
    must not be gated on the message-level id — a groupchat message with NO
    id attribute and NO origin-id, carrying only a room-assigned XEP-0359
    stanza-id, still gets a route, so the full 👀 → retract → ✅ lifecycle
    (on_processing_start AND on_processing_complete) targets that
    stanza-id."""
    inst = adapter_factory(secrets={"XMPP_ALLOW_BOTS": "all"})
    xep0444 = _FakeXep0444()
    inst.client = _FakeClient(plugins={"xep_0444": xep0444})
    inst._muc_rooms.add(ROOM)

    msg = _make_groupchat(None, nick="alice", body="hello room")  # no id attribute
    _add_stanza_id(msg, "sid-room-9", by=ROOM)
    events = _feed(inst, monkeypatch, msg)
    assert len(events) == 1
    event = events[0]
    assert event.message_id is None  # no id attr, no origin-id
    assert event._xmpp_reaction_route == {
        "target_id": "sid-room-9",
        "provenance_key": "sid-room-9",
        "provenance_chat": ROOM,
        "provenance_namespace": adapter._REPLY_TARGET_NS_ROOM_CANONICAL,
        "mtype": "groupchat",
        "to": ROOM,
        "encrypted": False,  # decision-19 route flag: plaintext stanza
    }

    _run(inst.on_processing_start(event))
    _run(inst.on_processing_complete(event, ProcessingOutcome.SUCCESS))

    assert [(c[1], c[2]) for c in xep0444.calls] == [
        ("sid-room-9", ["👀"]),
        ("sid-room-9", []),
        ("sid-room-9", ["✅"]),
    ]
    for stanza in inst.client.sent:
        assert stanza.mtype == "groupchat"
        assert str(stanza.mto) == ROOM
    assert event._xmpp_pending_ack is None


def test_bodyless_metadata_stanzas_keep_omemo_state(adapter_factory, monkeypatch):
    """B3+B6+P2: an active OMEMO conversation stays in _omemo_chats after
    inbound BODY-LESS metadata stanzas — XEP-0444 reactions, XEP-0085 chat
    states, XEP-0333 markers (displayed/received/acknowledged) and the
    legacy chatstates namespace. Per decision-1 (final review P2) the
    no-text condition applies to ALL metadata exemptions: a stanza WITH
    text goes through normal OMEMO accounting even when it carries a
    marker. A stanza without any such metadata keeps the legacy
    plaintext-downgrade semantics — that is the scope boundary of the fix.
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)

    reaction = _make_dm("r1", body="")
    reactions_el = ET.Element(f"{REACTIONS_NS}reactions")
    reactions_el.set("id", "m0")
    reaction_el = ET.SubElement(reactions_el, f"{REACTIONS_NS}reaction")
    reaction_el.text = "👍"
    reaction.xml.append(reactions_el)

    chat_state = _make_dm("r2", body="")
    chat_state.xml.append(ET.Element("{urn:xmpp:chat-states:0}composing"))

    markers = []
    for i, name in enumerate(("displayed", "received", "acknowledged")):
        marker = _make_dm(f"r3{i}", body="")
        marker.xml.append(ET.Element(f"{{urn:xmpp:chat-markers:0}}{name}"))
        markers.append(marker)

    legacy_chatstate = _make_dm("r4", body="")
    legacy_chatstate.xml.append(ET.Element("{http://jabber.org/protocol/chatstates}composing"))

    events = _feed(inst, monkeypatch, reaction)
    events += _feed(inst, monkeypatch, chat_state)
    for marker in markers:
        events += _feed(inst, monkeypatch, marker)
    events += _feed(inst, monkeypatch, legacy_chatstate)
    assert events == []  # body-less metadata stanzas still dropped before handle_message
    assert DM_BARE in inst._omemo_chats, (
        "body-less reaction / chat-state / marker stanzas must not touch the OMEMO-active set (PR #1 B3/B6)"
    )

    # Final review P2 (decision-1): the no-text condition applies to ALL
    # metadata exemptions — a stanza WITH text goes through normal OMEMO
    # accounting even when it carries a marker, so this plaintext
    # text+marker message DOWNGRADES the OMEMO-active chat like any other
    # plaintext message (and is still dispatched as a message).
    marker_with_body = _make_dm("r5", body="see you there")
    marker_with_body.xml.append(ET.Element("{urn:xmpp:chat-markers:0}received"))
    events = _feed(inst, monkeypatch, marker_with_body)
    assert len(events) == 1
    assert DM_BARE not in inst._omemo_chats, (
        "a stanza with text must go through normal OMEMO accounting even when it carries a marker (decision-1, final review P2)"
    )

    # Scope boundary: a body-less stanza with no reaction/chat-state/marker
    # metadata keeps the pre-existing downgrade behavior.
    inst._omemo_chats.add(DM_BARE)
    _feed(inst, monkeypatch, _make_dm("r6", body=""))
    assert DM_BARE not in inst._omemo_chats
