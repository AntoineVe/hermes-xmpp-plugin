"""GREEN pinning tests for backlog TASK-23 (XEP-0424 message retraction).

Covers the reconciled ``delete_message`` (adapter.py) on the decision-1 /
decision-19 OMEMO policy (decision-19 partially replaces decision-17 §1 /
decision-6 item 2), ported from fastfinge@314dde3 (delete_message half)
and fastfinge@c04530e (MUC guard) — port B3 of the reconciliation program
(decision-2), re-expressed on our lineage (histories disjoint, decision-4).
NOTE: fastfinge@d8390a7 (reference clone) contains NO XEP-0424 tests (its
only "retract" hits are XEP-0346 jingle-message retractions in
tests/calls_engine, unrelated to XEP-0424), so these tests are written from
the TASK-23 acceptance list in this repository's own harness style
(tests/test_edit_corrections.py fakes).

Pinned contract:
* a DM retraction emits exactly ONE stanza: mtype=chat, addressed to the
  resolved recipient, carrying a FRESH stanza id and exactly one
  ``<retract id=.../>`` direct child in the XEP-0424 namespace, with NO
  ``<body/>`` (body-less signaling stanza) and the best-effort XEP-0334
  ``<store/>`` hint (urn:xmpp:hints) that slixmpp's own ``send_retraction``
  sets;
* the wire namespace is ``urn:xmpp:message-retract:1`` — the FINAL XEP-0424
  namespace implemented by the installed slixmpp. The TASK-23 mission
  envelope mentioned ``urn:xmpp:message-retract:0`` (the pre-final draft
  namespace); that is NOT what our slixmpp emits and is flagged in the
  TASK-23 notes;
* decision-19 (accepted — OpenCode PR #15 comment 1690; partially replaces
  decision-17 §1 / decision-6 item 2): the retraction stanza is body-less
  and slixmpp-omemo cannot encrypt body-less stanzas, so a retraction whose
  TARGET is OMEMO-scoped is REFUSED fail-closed — zero
  ``encrypt_message`` calls, NOTHING on the wire, an explicit warning, and
  the id stays in ``_retractable_ids`` (no local modification, retry
  allowed). The scope is checked at two levels: the OMEMO-active chat
  (``_omemo_chats``) AND the per-message record (``_outbound_protected_ids`` —
  reviewer r11 F1: outbound DMs encrypt OPPORTUNISTICALLY, independently of
  ``_omemo_chats``, so a bot-first OMEMO-encrypted DM must be refused too).
  No cleartext action is mixed into an OMEMO exchange; retractions
  in genuinely plaintext DMs (decision-1 / decision-7) are unaffected and go
  out plaintext, built directly and never routed through the OMEMO
  encryption path;
* MUC guard (fastfinge@c04530e kept): a room retraction returns False and
  emits NOTHING, even for an id we sent — XEP-0424 §5.1 requires the
  room-assigned XEP-0359 ``<stanza-id>``, and we track only
  client-generated ids for our own outgoing stanzas (room stanza-ids are
  captured for INBOUND messages only, via ``_room_assigned_stanza_id``);
* refusal semantics: an unknown / foreign message id (never sent by this
  adapter, or sent in a different chat) is refused with NOTHING on the
  wire; so are a client whose session is not ready (PR #12 comment 1649,
  B3 — client presence is not session readiness) and a missing xep_0424
  plugin;
* double-emission guard: a successfully retracted id is discarded from
  ``_retractable_ids``, so duplicate ``delete_message`` calls emit nothing;
* failure semantics (reviewer task23 F4): a stanza whose ``send()`` raised
  BEFORE ``_record_enqueued_id`` runs is never recorded in
  ``_retractable_ids`` and is refused by ``delete_message`` (nothing on the
  wire); a retraction whose own ``send()`` raises inside ``delete_message``
  returns False AND keeps the target id retractable (retry allowed);
* bounded retraction window (reviewer task23 F5): ``_retractable_ids``
  keeps only the last ``_RETRACTABLE_IDS_CAP`` ids per chat (deque maxlen
  trims the oldest on insert) — recent ids stay retractable, ids older
  than the window are refused like any unknown id;
* state hygiene: retracting the chat's last-sent id clears ``_last_sent_id``
  and the XEP-0308 correction-chain state, so a following ``edit_message``
  of the retracted message is refused ("not the last message") and the
  gateway falls back to a fresh send; retracting an OLDER message leaves
  the current edit chain fully intact (gateway fresh-final cleanup flow:
  send final reply, retract stale preview, keep editing the final reply);
* ``edit_message`` records its correction stanza's fresh id as retractable
  (the gateway may hold it via ``SendResult.message_id`` chaining).
* review round 2 (PR #12 comment 1649): a retraction emits the ORIGINAL
  message id (XEP-0424 §5) — a correction fresh id resolves to its chain
  root, even after a more recent send (chat-scoped ``_outbound_chain_root_of``
  mapping, which survives the singleton chain state a fresh send pops); on
  success ALL ids of the retracted message (original + correction fresh
  ids) are invalidated and only that message's chain is closed, on failure
  everything is preserved; and the retraction is refused while the session
  is not ready (slixmpp would park the stanza on a client that a reconnect
  replaces), WITHOUT consuming the id so the caller's retry can succeed.
* review round 3 (PR #12 comment 1652 follow-ups): eviction edge cases of
  the bounded window — at exactly CAP sends every id is still retractable
  and the CAP+1th send evicts the OLDEST id and only it; an evicted id is
  refused (False, nothing on the wire) and the refusal does not re-record
  it; evicting a CORRECTION fresh id keeps it out of ``_retractable_ids``
  (the chat-scoped chain record still resolves its root and the retraction
  is refused); retracting
  the NEWEST id with the window exactly full succeeds and shrinks the
  window to CAP-1; and after 2*CAP sends the window length stays exactly
  CAP (it holds precisely the last CAP ids, in send order).

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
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
from slixmpp import JID

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

ROOM = "room@conference.example.com"
DM_FULL = "alice@example.com/home"
DM_BARE = "alice@example.com"
OTHER_BARE = "bob@example.com"

# FINAL XEP-0424 namespace, as implemented by the installed slixmpp
# (slixmpp/plugins/xep_0424/stanza.py: NS = 'urn:xmpp:message-retract:1').
# The pre-final draft used ...:0 — see the module docstring.
RETRACT_NS = "urn:xmpp:message-retract:1"
CORRECT_REPLACE = ".//{urn:xmpp:message-correct:0}replace"

# Generic outer body the real slixmpp-omemo encrypt_message sets on the
# encrypted stanza (mirrors tests/test_edit_corrections.py).
OMEMO_FALLBACK_BODY = "This message is OMEMO encrypted."

DEFAULT_SECRETS = {
    "XMPP_ALLOW_ALL_USERS": "true",
    "XMPP_OMEMO_ENABLED": "false",
    "XMPP_USER_JID": "hermes@example.com",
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


class _ReplaceField(dict):
    """Dict-like XEP-0308 ``replace`` field that mirrors ``id`` onto XML."""

    def __init__(self, stanza, initial=None):
        super().__init__(initial or {})
        self._stanza = stanza

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key == "id":
            self._stanza._sync_replace_xml(self)


class _RetractField(dict):
    """Dict-like XEP-0424 ``retract`` field that mirrors ``id`` onto XML."""

    def __init__(self, stanza, initial=None):
        super().__init__(initial or {})
        self._stanza = stanza

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key == "id":
            self._stanza._sync_retract_xml(self)


class _FakeStanza:
    """Stand-in for an outbound slixmpp Message stanza: records fields/send().

    Modeled on tests/test_edit_corrections.py: ``__getitem__`` auto-vivifies
    missing keys as dicts so nested plugin interfaces like
    ``msg["retract"]["id"]`` work, and root ``id``, ``<body/>``,
    ``<replace/>`` and ``<retract/>`` are mirrored onto ``self.xml`` so
    pre-send XML matches what slixmpp builds. ``enable()`` records XEP-0334
    hints (the adapter sets ``store`` on retractions, like slixmpp's own
    ``send_retraction``).
    """

    def __init__(self, client, mto, mtype):
        self._client = client
        self.mto = mto
        self.mtype = mtype
        self.fields = {}
        self.sent = False
        self.xml = ET.Element("message")
        self.to = None
        self.from_ = None
        self.enabled = []

    def _sync_body_xml(self, value):
        for existing in list(self.xml.findall("body")):
            self.xml.remove(existing)
        if value is not None:
            body_el = ET.SubElement(self.xml, "body")
            body_el.text = str(value)

    def _sync_replace_xml(self, value):
        for existing in list(self.xml.findall("{urn:xmpp:message-correct:0}replace")):
            self.xml.remove(existing)
        target_id = value.get("id") if isinstance(value, dict) else None
        if target_id is not None:
            replace_el = ET.SubElement(self.xml, "{urn:xmpp:message-correct:0}replace")
            replace_el.set("id", str(target_id))

    def _sync_retract_xml(self, value):
        for existing in list(self.xml.findall(f"{{{RETRACT_NS}}}retract")):
            self.xml.remove(existing)
        target_id = value.get("id") if isinstance(value, dict) else None
        if target_id is not None:
            retract_el = ET.SubElement(self.xml, f"{{{RETRACT_NS}}}retract")
            retract_el.set("id", str(target_id))

    def __setitem__(self, key, value):
        if key == "replace" and isinstance(value, dict):
            value = _ReplaceField(self, value)
        elif key == "retract" and isinstance(value, dict):
            value = _RetractField(self, value)
        self.fields[key] = value
        if key == "id":
            if value is None:
                self.xml.attrib.pop("id", None)
            else:
                self.xml.set("id", str(value))
        elif key == "body":
            self._sync_body_xml(value)
        elif key == "replace":
            self._sync_replace_xml(value)
        elif key == "retract":
            self._sync_retract_xml(value)

    def __getitem__(self, key):
        if key == "replace":
            current = self.fields.get("replace")
            if not isinstance(current, _ReplaceField):
                current = _ReplaceField(self, current if isinstance(current, dict) else None)
                self.fields["replace"] = current
            return current
        if key == "retract":
            current = self.fields.get("retract")
            if not isinstance(current, _RetractField):
                current = _RetractField(self, current if isinstance(current, dict) else None)
                self.fields["retract"] = current
            return current
        return self.fields.setdefault(key, {})

    def set_to(self, jid):
        self.to = jid

    def set_from(self, jid):
        self.from_ = jid

    def enable(self, name):
        self.enabled.append(name)

    def send(self):
        if self._client.fail_send:
            # Test seam (reviewer task23 F4): simulate send() raising before
            # the stanza is enqueued / emitted.
            raise RuntimeError("simulated send() failure")
        self.sent = True
        self._client.sent.append(self)


class _FakeClient:
    """Offline stand-in for ClientXMPP for the send/edit/retract seams."""

    def __init__(self):
        self.sent = []
        self.make_calls = 0
        self._counter = 0
        self.fail_send = False  # F4 seam: when True, stanza.send() raises
        self.boundjid = JID("bot@example.com/resource")
        self.plugin = {}
        # Mirrors slixmpp XMLStream._session_started (False until the
        # session_start event) — read by the adapter's _session_ready()
        # gate (PR #12 comment 1649, B3).
        self._session_started = False

    def make_message(self, mto=None, mtype=None):
        self.make_calls += 1
        return _FakeStanza(self, mto, mtype)

    def new_id(self):
        self._counter += 1
        return f"fake-id-{self._counter}"

    def __getitem__(self, name):
        return self.plugin[name]


class _FakeMucPlugin:
    """Recording stand-in for the slixmpp xep_0045 (MUC) plugin."""

    def __init__(self):
        self.joins = []

    async def join_muc_wait(self, room, nick=None, **kwargs):
        self.joins.append((str(room), nick))


class _FakeMucClient(_FakeClient):
    """Fake client exposing a recording xep_0045 plugin."""

    def __init__(self):
        super().__init__()
        self.muc = _FakeMucPlugin()
        self.plugin = {"xep_0045": self.muc}


class _FakeOmemo:
    """Stand-in for the slixmpp-omemo plugin (xep_0384).

    Counts ``encrypt_message`` calls (the decision-19 pin: a retraction on
    an OMEMO target is refused before any encryption attempt, so it adds
    ZERO) and mirrors the real ``encrypt_message`` for the "encrypted"
    case — an independent COPY of the stanza with its payload cleared, a
    generic fallback body, and an OMEMO-2 ``<encrypted/>`` element.
    """

    def __init__(self):
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        encrypted = type(msg)(msg._client, msg.mto, msg.mtype)
        encrypted.to = msg.to
        encrypted.from_ = msg.from_
        encrypted.xml = ET.Element(msg.xml.tag, dict(msg.xml.attrib))
        if "id" in msg.fields:
            encrypted["id"] = msg.fields["id"]
        encrypted["body"] = OMEMO_FALLBACK_BODY
        encrypted.xml.append(ET.Element("{urn:xmpp:omemo:2}encrypted"))
        return encrypted, []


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


def _make_joined(adapter_factory, secrets=None, omemo=None):
    """Build an adapter that has joined ROOM through the TASK-7 plumbing."""
    merged = {"XMPP_ALLOWED_ROOMS": ROOM}
    merged.update(secrets or {})
    inst = adapter_factory(merged, omemo=omemo)
    inst.client = _FakeMucClient()
    _run(inst._join_muc_rooms())
    return inst


def _enable_retraction(inst):
    """Mark the xep_0424 plugin as available on the fake client."""
    inst.client.plugin["xep_0424"] = object()


def _mark_session_ready(inst):
    """Simulate a fully established XMPP session (PR #12 comment 1649, B3):
    the adapter's connected state, the session_start event for the current
    client, and slixmpp's own session flag on the fake client."""
    inst._running = True
    inst._session_started_event.set()
    inst.client._session_started = True


def _retract_elements(stanza):
    """All ``<retract/>`` elements of a fake stanza, in document order."""
    return stanza.xml.findall(f".//{{{RETRACT_NS}}}retract")


def test_retract_namespace_matches_installed_slixmpp():
    """The wire namespace is the FINAL XEP-0424 namespace
    ``urn:xmpp:message-retract:1`` — pin both the installed slixmpp constant
    and a real offline stanza serialization. (The TASK-23 mission envelope
    mentioned ``...:0``, the pre-final draft namespace; our slixmpp emits
    ``...:1`` — flagged in the TASK-23 notes.)"""
    from slixmpp import Message
    from slixmpp.plugins.xep_0424 import stanza as retract_stanza

    assert retract_stanza.NS == RETRACT_NS
    retract_stanza.register_plugins()
    msg = Message()
    msg["retract"]["id"] = "abc-123"
    serialized = ET.tostring(msg.xml, encoding="unicode")
    assert RETRACT_NS in serialized
    assert 'id="abc-123"' in serialized
    assert "<body" not in serialized
    # Parse back: exactly one <retract/> in the XEP-0424 namespace.
    root = ET.fromstring(serialized)
    retracts = root.findall(f"{{{RETRACT_NS}}}retract")
    assert len(retracts) == 1 and retracts[0].get("id") == "abc-123"


def test_dm_retraction_sends_retract_stanza(adapter_factory):
    """A DM retraction emits exactly ONE body-less stanza: mtype=chat to the
    resolved recipient, a FRESH stanza id, exactly one ``<retract/>`` direct
    child in the XEP-0424 namespace targeting the sent id, and the
    best-effort XEP-0334 ``store`` hint (like slixmpp's send_retraction)."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert len(inst.client.sent) == 1

    ok = _run(inst.delete_message(DM_BARE, target_id))

    assert ok is True
    assert len(inst.client.sent) == 2, "a retraction must emit exactly one stanza"
    stanza = inst.client.sent[-1]
    assert stanza.mtype == "chat"
    assert stanza.mto == JID(DM_BARE)
    fresh_id = stanza.fields.get("id")
    assert fresh_id and fresh_id != target_id, "the retraction needs its own fresh id"
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1, f"expected exactly one <retract/>, got {len(retracts)}"
    assert retracts[0].get("id") == target_id
    direct = stanza.xml.findall(f"{{{RETRACT_NS}}}retract")
    assert direct == retracts, "the <retract/> must be a direct child of <message>"
    # Body-less signaling stanza: no <body/>, no fallback text (plaintext
    # DM here — decision-19 refuses OMEMO-active targets).
    assert stanza.xml.find("body") is None
    assert not stanza.fields.get("body")
    # XEP-0334 <store/> hint, best-effort (mirrors slixmpp send_retraction).
    assert "store" in stanza.enabled


def test_retraction_in_omemo_dm_refused_fail_closed(adapter_factory, caplog):
    """decision-19 (accepted — OpenCode PR #15 comment 1690; partially
    replaces decision-17 §1 / decision-6 item 2): a retraction targeting an
    OMEMO-active DM is REFUSED fail-closed — returns False, emits NO stanza,
    makes NO encrypt_message call, and leaves the id in ``_retractable_ids``
    (no local modification, so a retry can succeed if the chat ever leaves
    OMEMO). slixmpp-omemo cannot encrypt body-less stanzas, so the action
    cannot be OMEMO-protected and must never go out plaintext; the refusal
    logs an explicit warning distinct from the decision-7 room-plaintext
    warning."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    inst._omemo_chats.add(DM_BARE)

    result = _run(inst.send(DM_BARE, "secret preview"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert len(omemo.encrypt_calls) == 1, "the send itself must have encrypted"
    omemo.encrypt_calls.clear()
    sent_before = len(inst.client.sent)

    with caplog.at_level(logging.WARNING, logger="adapter"):
        ok = _run(inst.delete_message(DM_BARE, target_id))

    assert ok is False, "the retraction on an OMEMO-active DM must be refused"
    assert omemo.encrypt_calls == [], "no OMEMO attempt on a refused retraction"
    assert len(inst.client.sent) == sent_before, "nothing may be emitted"
    assert target_id in inst._retractable_ids[DM_BARE], (
        "the id stays retractable — no local modification on refusal"
    )
    assert any("decision-19" in r.getMessage() for r in caplog.records), (
        "the refusal must log an explicit decision-19 warning"
    )


def test_retraction_of_opportunistically_encrypted_dm_refused_fail_closed(adapter_factory, caplog):
    """decision-19 TARGET-scoped fail-closed (reviewer r11 F1, BLOCKING): the
    chat-level gate (``_omemo_chats``) is mutated only by INBOUND stanzas,
    while outbound DMs encrypt OPPORTUNISTICALLY whenever the plugin is
    enabled — so a bot-first OMEMO-encrypted DM (chat NEVER in
    ``_omemo_chats``) was recorded as retractable and could still be
    retracted via a PLAINTEXT body-less stanza. The per-message
    ``_outbound_protected_ids`` record now refuses it: returns False, emits NO
    stanza, makes NO new ``encrypt_message`` call, and leaves the id in
    ``_retractable_ids`` (no local modification, retry allowed)."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    # The chat is NOT OMEMO-active: no inbound encrypted stanza ever marked
    # it — only the opportunistic outbound encryption protects the message.
    assert DM_BARE not in inst._omemo_chats

    result = _run(inst.send(DM_BARE, "secret preview"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert len(omemo.encrypt_calls) == 1, "the opportunistic DM send must have encrypted"
    assert target_id in inst._outbound_protected_ids.get(DM_BARE, ()), (
        "the encrypted send must record its id as OMEMO-protected"
    )
    encrypt_calls_before = len(omemo.encrypt_calls)
    sent_before = len(inst.client.sent)

    with caplog.at_level(logging.WARNING, logger="adapter"):
        ok = _run(inst.delete_message(DM_BARE, target_id))

    assert ok is False, "the retraction of an OMEMO-encrypted target must be refused"
    assert len(inst.client.sent) == sent_before, "nothing may be emitted"
    assert len(omemo.encrypt_calls) == encrypt_calls_before, (
        "no OMEMO attempt on a refused retraction"
    )
    assert target_id in inst._retractable_ids[DM_BARE], (
        "the id stays retractable — no local modification on refusal"
    )
    assert any("decision-19" in r.getMessage() for r in caplog.records), (
        "the refusal must log an explicit decision-19 warning"
    )


def test_plaintext_dm_retraction_still_allowed_with_omemo_enabled(adapter_factory):
    """Positive counterpart of the target-scoped gate (reviewer r11 F1): with
    OMEMO enabled but no OMEMO plugin installed, the DM send goes out
    PLAINTEXT (nothing was encrypted, so no per-message protection is
    recorded) and its retraction still succeeds — the new gate must not
    over-refuse genuinely plaintext targets (decision-1 / decision-7)."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=None)
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert DM_BARE not in inst._outbound_protected_ids, (
        "a plaintext send records no OMEMO protection"
    )

    ok = _run(inst.delete_message(DM_BARE, target_id))

    assert ok is True
    assert len(inst.client.sent) == 2, "the plaintext retraction must be emitted"


def test_muc_retraction_returns_false_guard(adapter_factory):
    """fastfinge@c04530e guard kept: a room retraction returns False and
    emits NOTHING, even for an id this adapter sent — XEP-0424 §5.1 requires
    the room-assigned XEP-0359 <stanza-id>, and we track only
    client-generated ids for our own outgoing stanzas (room stanza-ids are
    captured for INBOUND messages only)."""
    inst = _make_joined(adapter_factory)
    _enable_retraction(inst)
    _mark_session_ready(inst)
    # Even a KNOWN id (one we sent) must be refused in a room, so the only
    # possible refusal reason is the MUC guard itself.
    inst._retractable_ids[ROOM] = {"room-msg-1"}
    inst._last_sent_id[ROOM] = "room-msg-1"

    ok = _run(inst.delete_message(ROOM, "room-msg-1"))

    assert ok is False
    assert inst.client.sent == [], "the MUC guard must emit nothing"


def test_unknown_or_foreign_id_refused_nothing_on_wire(adapter_factory, caplog):
    """Refusal semantics: an id we never sent, an id sent in a DIFFERENT
    chat, and an id in an unknown chat are all refused with nothing on the
    wire — we only retract messages this adapter sent in that chat."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    known_id = inst._last_sent_id[DM_BARE]
    sent_before = len(inst.client.sent)

    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst.delete_message(DM_BARE, "never-sent-id")) is False
        assert _run(inst.delete_message(OTHER_BARE, known_id)) is False
        assert _run(inst.delete_message("nobody@example.com", known_id)) is False
    assert len(inst.client.sent) == sent_before, "refusals must emit nothing"
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and "decision-19" in r.getMessage()
    ]
    assert len(warnings) == 3, "each untracked retraction must emit a fixed warning"
    assert all(
        DM_BARE not in msg
        and OTHER_BARE not in msg
        and "nobody@example.com" not in msg
        and "never-sent-id" not in msg
        and known_id not in msg
        for msg in warnings
    )


def test_double_emission_guard(adapter_factory):
    """A successfully retracted id is discarded from ``_retractable_ids``:
    duplicate ``delete_message`` calls are refused and emit nothing."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    target_id = inst._last_sent_id[DM_BARE]

    assert _run(inst.delete_message(DM_BARE, target_id)) is True
    assert len(inst.client.sent) == 2
    assert _run(inst.delete_message(DM_BARE, target_id)) is False
    assert _run(inst.delete_message(DM_BARE, target_id)) is False
    assert len(inst.client.sent) == 2, "duplicate retractions must emit nothing"


def test_retraction_does_not_break_following_edit_chain(adapter_factory):
    """Gateway fresh-final cleanup flow: send a preview, send the final
    reply, retract the stale preview — a following ``edit_message`` of the
    final reply must still correct it (the retraction stanza never becomes
    the last-sent id and older-id retraction leaves the chain intact)."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    r1 = _run(inst.send(DM_BARE, "still working"))
    assert r1.success is True, f"preview send failed: {r1.error}"
    preview_id = inst._last_sent_id[DM_BARE]
    r2 = _run(inst.send(DM_BARE, "final reply"))
    assert r2.success is True, f"final send failed: {r2.error}"
    final_id = inst._last_sent_id[DM_BARE]
    assert final_id != preview_id

    # Retract the stale preview (NOT the last-sent message).
    assert _run(inst.delete_message(DM_BARE, preview_id)) is True
    assert len(inst.client.sent) == 3
    assert inst._last_sent_id[DM_BARE] == final_id, (
        "the retraction stanza must not become the last-sent id"
    )

    # The edit chain of the final reply is fully intact.
    r3 = _run(inst.edit_message(DM_BARE, final_id, "final reply (edited)"))
    assert r3.success is True, f"edit after retraction failed: {r3.error}"
    stanza = inst.client.sent[-1]
    replaces = stanza.xml.findall(CORRECT_REPLACE)
    assert len(replaces) == 1 and replaces[0].get("id") == final_id
    assert len(inst.client.sent) == 4


def test_retracting_last_sent_message_kills_its_correction_chain(adapter_factory):
    """Retracting the chat's last-sent id clears ``_last_sent_id`` and the
    correction-chain state: a following ``edit_message`` of the retracted
    message is refused ("not the last message") and emits nothing, so the
    gateway falls back to a fresh send instead of correcting a message that
    no longer exists."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    target_id = inst._last_sent_id[DM_BARE]

    assert _run(inst.delete_message(DM_BARE, target_id)) is True
    assert DM_BARE not in inst._last_sent_id

    result = _run(inst.edit_message(DM_BARE, target_id, "too late"))
    assert result.success is False
    assert result.error == "not the last message"
    assert len(inst.client.sent) == 2, "send + retraction only, no obsolete correction"


def test_correction_fresh_id_is_retractable(adapter_factory):
    """``edit_message`` records its correction stanza's fresh id as
    retractable (the gateway may hold it via ``SendResult.message_id``
    chaining), so the correction itself can be retracted.

    PR #12 comment 1649 (B1/B2): the retraction emits the ORIGINAL id
    (XEP-0424 §5), not the correction's fresh id; on success the whole
    chain is invalidated and closed — the original id is no longer
    retractable and a following edit of the message is refused."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    original_id = inst._last_sent_id[DM_BARE]
    result = _run(inst.edit_message(DM_BARE, original_id, "edited"))
    assert result.success is True, f"correction failed: {result.error}"
    fresh_id = result.message_id
    assert fresh_id and fresh_id != original_id

    # B1: retracting the correction's fresh id emits the ORIGINAL id.
    assert _run(inst.delete_message(DM_BARE, fresh_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == original_id

    # B2: the whole chain is invalidated and closed — the original id is
    # no longer retractable and an edit of the retracted message is refused.
    sent_before = len(inst.client.sent)
    assert _run(inst.delete_message(DM_BARE, original_id)) is False
    result = _run(inst.edit_message(DM_BARE, original_id, "too late"))
    assert result.success is False
    assert result.error == "not the last message"
    assert len(inst.client.sent) == sent_before, "refusals must emit nothing"


def test_delete_message_refused_when_not_connected_or_plugin_missing(adapter_factory):
    """Not connected, or xep_0424 not registered: False, nothing on the
    wire (optional capability — the adapter keeps working without it)."""
    inst = adapter_factory()
    assert _run(inst.delete_message(DM_BARE, "x")) is False

    inst.client = _FakeClient()  # plugin dict has no xep_0424
    _mark_session_ready(inst)
    inst._retractable_ids[DM_BARE] = {"known-id"}
    assert _run(inst.delete_message(DM_BARE, "known-id")) is False
    assert inst.client.sent == []


def test_send_failure_before_enqueue_leaves_id_non_retractable(adapter_factory):
    """Reviewer task23 F4(a): when ``send()`` raises BEFORE
    ``_record_enqueued_id`` runs, the stanza id is never recorded in
    ``_retractable_ids`` — ``delete_message`` on that id is refused and
    emits NOTHING (a stanza that was never enqueued is never retractable).
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    inst.client.fail_send = True

    created = []
    original_make_message = inst.client.make_message

    def _capturing_make_message(mto=None, mtype=None):
        stanza = original_make_message(mto=mto, mtype=mtype)
        created.append(stanza)
        return stanza

    inst.client.make_message = _capturing_make_message

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is False, "the simulated send() failure must surface"

    # The constructed stanza carries the generator's attempted id but was
    # never enqueued, so it must not be retractable.
    assert len(created) == 1
    failed_id = created[0].fields.get("id")
    assert failed_id
    assert inst._is_instance_outbound_target_id(failed_id)
    assert failed_id not in inst._retractable_ids.get(DM_BARE, ())
    assert _run(inst.delete_message(DM_BARE, failed_id)) is False
    assert inst.client.sent == [], "the refused retraction must emit nothing"


def test_failed_retraction_send_keeps_id_retractable(adapter_factory):
    """Reviewer task23 F4(b): when the retraction stanza's ``send()``
    raises inside ``delete_message``, the call returns False AND the target
    id REMAINS in ``_retractable_ids`` — a retry is allowed (the message is
    still on the wire, so retracting it later is still valid).
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]

    inst.client.fail_send = True
    assert _run(inst.delete_message(DM_BARE, target_id)) is False
    assert len(inst.client.sent) == 1, "the failed retraction emits nothing"
    assert target_id in inst._retractable_ids[DM_BARE], (
        "a failed retraction must keep the id retractable (retry allowed)"
    )

    # Retry once the send path works again: the retraction goes out.
    inst.client.fail_send = False
    assert _run(inst.delete_message(DM_BARE, target_id)) is True
    assert len(inst.client.sent) == 2


def test_retractable_ids_window_bounded_oldest_evicted(adapter_factory):
    """Reviewer task23 F5: ``_retractable_ids`` is bounded per chat to the
    last ``_RETRACTABLE_IDS_CAP`` ids — after more than CAP sends the
    OLDEST id has fallen out of the window and is refused (nothing on the
    wire), while the NEWEST id is still retractable.
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    cap = adapter._RETRACTABLE_IDS_CAP

    ids = []
    for i in range(cap + 1):
        result = _run(inst.send(DM_BARE, f"message {i}"))
        assert result.success is True, f"send {i} failed: {result.error}"
        ids.append(inst._last_sent_id[DM_BARE])

    oldest_id, newest_id = ids[0], ids[-1]
    window = inst._retractable_ids[DM_BARE]
    assert len(window) == cap, "the per-chat window must be capped"
    assert oldest_id not in window, "the oldest id must have been evicted"
    assert newest_id in window

    sent_before = len(inst.client.sent)
    assert _run(inst.delete_message(DM_BARE, oldest_id)) is False
    assert len(inst.client.sent) == sent_before, "evicted-id refusal emits nothing"
    assert _run(inst.delete_message(DM_BARE, newest_id)) is True


def test_retract_correction_fresh_id_after_newer_send_emits_original(adapter_factory):
    """PR #12 comment 1649 (B1): resolving a correction fresh id to its
    ORIGINAL id must survive a more recent send — the fresh send pops the
    singleton ``_correction_root``/``_correction_fresh_id`` chain state, so
    the resolution relies on the chat-scoped ``_outbound_chain_root_of`` mapping."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    original_id = inst._last_sent_id[DM_BARE]
    result = _run(inst.edit_message(DM_BARE, original_id, "edited"))
    assert result.success is True, f"correction failed: {result.error}"
    fresh_id = result.message_id
    # A newer, unrelated send pops the singleton correction-chain state.
    r2 = _run(inst.send(DM_BARE, "unrelated newer message"))
    assert r2.success is True, f"newer send failed: {r2.error}"
    assert DM_BARE not in inst._correction_root

    assert _run(inst.delete_message(DM_BARE, fresh_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == original_id


def test_retract_original_after_newer_unrelated_send_emits_original(adapter_factory):
    """PR #12 comment 1649 (B1/B2): retracting the ORIGINAL id after a
    newer unrelated send still emits the original id on the wire, and only
    the retracted message's chain is closed — the newer message's edit
    chain stays intact."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    original_id = inst._last_sent_id[DM_BARE]
    result = _run(inst.edit_message(DM_BARE, original_id, "edited"))
    assert result.success is True, f"correction failed: {result.error}"
    r2 = _run(inst.send(DM_BARE, "unrelated newer message"))
    assert r2.success is True, f"newer send failed: {r2.error}"
    newer_id = inst._last_sent_id[DM_BARE]

    assert _run(inst.delete_message(DM_BARE, original_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == original_id

    # B2: only the retracted message's chain is closed — the newer
    # message's edit chain is fully intact.
    assert inst._last_sent_id[DM_BARE] == newer_id
    r3 = _run(inst.edit_message(DM_BARE, newer_id, "newer message (edited)"))
    assert r3.success is True, f"edit of the newer message failed: {r3.error}"


def test_retract_original_invalidates_correction_ids(adapter_factory):
    """PR #12 comment 1649 (B2): after retracting the ORIGINAL id, its
    correction fresh ids are no longer retractable and an edit must not
    target the message — the whole chain is invalidated and closed."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    original_id = inst._last_sent_id[DM_BARE]
    result = _run(inst.edit_message(DM_BARE, original_id, "edited"))
    assert result.success is True, f"correction failed: {result.error}"
    fresh_id = result.message_id

    assert _run(inst.delete_message(DM_BARE, original_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == original_id

    sent_before = len(inst.client.sent)
    # The correction fresh id is no longer retractable.
    assert _run(inst.delete_message(DM_BARE, fresh_id)) is False
    # An edit must not target the retracted message (either id).
    result = _run(inst.edit_message(DM_BARE, original_id, "too late"))
    assert result.success is False
    assert result.error == "not the last message"
    result = _run(inst.edit_message(DM_BARE, fresh_id, "too late"))
    assert result.success is False
    assert result.error == "not the last message"
    assert len(inst.client.sent) == sent_before, "refusals must emit nothing"


def test_failed_retraction_preserves_full_chain(adapter_factory):
    """PR #12 comment 1649 (B2): on FAILURE everything is preserved — the
    original id AND its correction fresh ids stay retractable and the
    correction chain stays open, so a retry can succeed."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    _run(inst.send(DM_BARE, "hello"))
    original_id = inst._last_sent_id[DM_BARE]
    result = _run(inst.edit_message(DM_BARE, original_id, "edited"))
    assert result.success is True, f"correction failed: {result.error}"
    fresh_id = result.message_id

    inst.client.fail_send = True
    assert _run(inst.delete_message(DM_BARE, original_id)) is False
    assert len(inst.client.sent) == 2, "the failed retraction emits nothing"
    window = inst._retractable_ids[DM_BARE]
    assert original_id in window and fresh_id in window, (
        "a failed retraction must keep every id of the message retractable"
    )
    assert inst._last_sent_id[DM_BARE] == fresh_id
    assert inst._correction_root.get(DM_BARE) == original_id
    assert inst._correction_fresh_id.get(DM_BARE) == fresh_id

    # Retry once the send path works again: the retraction goes out,
    # emitting the ORIGINAL id.
    inst.client.fail_send = False
    assert _run(inst.delete_message(DM_BARE, fresh_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == original_id


def test_retraction_refused_while_session_not_ready_keeps_id_retractable(adapter_factory):
    """PR #12 comment 1649 (B3): client presence is not session readiness.
    With the client installed but the session not established, the
    retraction is refused (False), NOTHING is emitted, and the id stays
    retractable; once the session is ready the retry goes out."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    # NOT marked ready: the adapter has never connected (not _running, no
    # session_start event for this client).
    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]

    assert _run(inst.delete_message(DM_BARE, target_id)) is False
    assert len(inst.client.sent) == 1, "the not-ready refusal must emit nothing"
    assert target_id in inst._retractable_ids[DM_BARE], (
        "a not-ready refusal must not consume the id (retry allowed)"
    )

    # Session established: the retry succeeds and the retract hits the wire.
    _mark_session_ready(inst)
    assert _run(inst.delete_message(DM_BARE, target_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == target_id


def test_retraction_refused_mid_reconnect_id_preserved(adapter_factory):
    """PR #12 comment 1649 (B3): mid-reconnect (the client object exists
    but the session is not started — slixmpp would PARK the stanza on a
    client that a further reconnect replaces), the retraction is refused
    and the id preserved; after the reconnect completes, the retry goes
    out."""
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]

    # Simulate a reconnect in flight: the client object exists but the
    # adapter is not marked connected, the session_start event was cleared
    # at the top of connect(), and slixmpp's own session flag is down.
    inst._running = False
    inst._session_started_event.clear()
    inst.client._session_started = False

    assert _run(inst.delete_message(DM_BARE, target_id)) is False
    assert len(inst.client.sent) == 1, "the mid-reconnect refusal must emit nothing"
    assert target_id in inst._retractable_ids[DM_BARE], (
        "a mid-reconnect refusal must not consume the id (retry allowed)"
    )

    # Reconnect completed: session ready again — the retry hits the wire.
    _mark_session_ready(inst)
    assert _run(inst.delete_message(DM_BARE, target_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == target_id


def test_window_exactly_at_cap_all_retractable_then_oldest_only_evicted(adapter_factory):
    """PR #12 comment 1652 follow-up (a): at EXACTLY
    ``_RETRACTABLE_IDS_CAP`` sends every id is still in the per-chat window
    (membership in ``_retractable_ids`` is the exact gate ``delete_message``
    checks, so all CAP ids are retractable); the CAP+1th send evicts the
    OLDEST id and ONLY it — every other id stays in the window and the
    window length stays CAP.
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    cap = adapter._RETRACTABLE_IDS_CAP

    ids = []
    for i in range(cap):
        result = _run(inst.send(DM_BARE, f"message {i}"))
        assert result.success is True, f"send {i} failed: {result.error}"
        ids.append(inst._last_sent_id[DM_BARE])

    window = inst._retractable_ids[DM_BARE]
    assert len(window) == cap
    assert all(tracked_id in window for tracked_id in ids), (
        "at exactly CAP sends every id must still be retractable"
    )

    # The CAP+1th send evicts the OLDEST id and only it.
    result = _run(inst.send(DM_BARE, "message cap"))
    assert result.success is True, f"CAP+1th send failed: {result.error}"
    ids.append(inst._last_sent_id[DM_BARE])
    assert len(window) == cap, "the window length must stay capped"
    assert ids[0] not in window, "the CAP+1th send must evict the oldest id"
    assert all(tracked_id in window for tracked_id in ids[1:]), (
        "only the oldest id may be evicted"
    )


def test_retract_evicted_id_refused_nothing_on_wire(adapter_factory):
    """PR #12 comment 1652 follow-up (b): an id that fell out of the bounded
    window is refused like any unknown id — ``delete_message`` returns
    False, NOTHING is emitted on the wire, and the refusal does not
    re-record the id (it stays evicted).
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    cap = adapter._RETRACTABLE_IDS_CAP

    ids = []
    for i in range(cap + 1):
        result = _run(inst.send(DM_BARE, f"message {i}"))
        assert result.success is True, f"send {i} failed: {result.error}"
        ids.append(inst._last_sent_id[DM_BARE])

    evicted_id = ids[0]
    window = inst._retractable_ids[DM_BARE]
    assert evicted_id not in window, "the oldest id must have been evicted"

    sent_before = len(inst.client.sent)
    assert _run(inst.delete_message(DM_BARE, evicted_id)) is False
    assert len(inst.client.sent) == sent_before, "the refusal must emit nothing"
    assert evicted_id not in window, "a refusal must not re-record the id"


def test_eviction_of_correction_fresh_id_refuses_retraction(adapter_factory):
    """PR #12 comment 1652 follow-up (c): when a CORRECTION fresh id is
    evicted from ``_retractable_ids``, the chat-scoped
    ``_outbound_chain_root_of`` mapping still resolves it to its root and
    ``delete_message`` refuses it (False, nothing on the wire) because it is
    no longer in the retractable window.
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    cap = adapter._RETRACTABLE_IDS_CAP

    result = _run(inst.send(DM_BARE, "original"))
    assert result.success is True, f"initial send failed: {result.error}"
    original_id = inst._last_sent_id[DM_BARE]
    result = _run(inst.edit_message(DM_BARE, original_id, "edited"))
    assert result.success is True, f"correction failed: {result.error}"
    fresh_id = result.message_id
    assert fresh_id and fresh_id != original_id
    assert inst._outbound_chain_root_of[DM_BARE][fresh_id] == original_id

    # Fill the window past the cap so BOTH the original id and the
    # correction fresh id are evicted (the fresh id goes last, as the oldest
    # remaining entry once the original id has fallen out).
    for i in range(cap):
        result = _run(inst.send(DM_BARE, f"filler {i}"))
        assert result.success is True, f"filler send {i} failed: {result.error}"

    window = inst._retractable_ids[DM_BARE]
    assert len(window) == cap
    assert fresh_id not in window and original_id not in window
    # Chat-scoped provenance still resolves the chain root after eviction...
    assert inst._resolve_outbound_target(DM_BARE, fresh_id).root_id == original_id
    # ...and the retraction itself is refused, nothing on the wire.
    sent_before = len(inst.client.sent)
    assert _run(inst.delete_message(DM_BARE, fresh_id)) is False
    assert len(inst.client.sent) == sent_before, "the refusal must emit nothing"


def test_retract_newest_id_right_at_full_window_boundary(adapter_factory):
    """PR #12 comment 1652 follow-up (d): boundary retraction — with the
    window exactly FULL (CAP ids), retracting the NEWEST id succeeds: one
    retraction stanza targeting that id goes out, the id leaves the window
    (length CAP-1) and every other id stays retractable; the retraction
    stanza itself is never recorded in the window.
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    cap = adapter._RETRACTABLE_IDS_CAP

    ids = []
    for i in range(cap):
        result = _run(inst.send(DM_BARE, f"message {i}"))
        assert result.success is True, f"send {i} failed: {result.error}"
        ids.append(inst._last_sent_id[DM_BARE])

    window = inst._retractable_ids[DM_BARE]
    assert len(window) == cap, "the window must be exactly full"
    newest_id = ids[-1]

    assert _run(inst.delete_message(DM_BARE, newest_id)) is True
    stanza = inst.client.sent[-1]
    retracts = _retract_elements(stanza)
    assert len(retracts) == 1 and retracts[0].get("id") == newest_id
    assert len(window) == cap - 1, "the retracted id must leave the window"
    assert newest_id not in window
    assert all(tracked_id in window for tracked_id in ids[:-1]), (
        "the other ids must stay retractable"
    )


def test_double_eviction_stress_window_stays_capped(adapter_factory):
    """PR #12 comment 1652 follow-up (e): double-eviction stress — after
    2*CAP sends the window length stays EXACTLY CAP and holds precisely the
    last CAP ids in send order (the first CAP ids are all evicted).
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)
    cap = adapter._RETRACTABLE_IDS_CAP

    ids = []
    for i in range(2 * cap):
        result = _run(inst.send(DM_BARE, f"message {i}"))
        assert result.success is True, f"send {i} failed: {result.error}"
        ids.append(inst._last_sent_id[DM_BARE])

    window = inst._retractable_ids[DM_BARE]
    assert len(window) == cap, "the window length must stay == CAP"
    assert list(window) == ids[cap:], (
        "the window must hold exactly the last CAP ids, in send order"
    )
    assert all(tracked_id not in window for tracked_id in ids[:cap])


def test_retraction_refused_when_chain_correction_was_encrypted(
    adapter_factory, caplog
):
    """W2 / PR #15: a plaintext root R linked to a protected correction alias F
    protects the WHOLE chain — delete_message(R) and delete_message(F) are BOTH
    refused (False), NOTHING is emitted on the wire, and both ids stay
    retractable (no local modification). Even after active edit pointers
    expire, the chat-scoped bounded outbound protection and chain records keep
    refusing both ids non-destructively."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=None)
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    root_id = inst._last_sent_id[DM_BARE]
    assert DM_BARE not in inst._outbound_protected_ids, "the plaintext send records no protection"

    # Simulate a protected correction alias recorded in the chain (edit_message
    # itself refuses to encrypt corrections with oldmemo).
    fresh_id = "corr-protected-1"
    inst._record_retractable_id(DM_BARE, fresh_id)
    inst._record_omemo_sent_id(DM_BARE, fresh_id)
    inst._record_outbound_chain_link(DM_BARE, fresh_id, root_id)
    assert DM_BARE not in inst._omemo_chats, "the chat-level gate does not apply"

    sent_before = len(inst.client.sent)
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst.delete_message(DM_BARE, root_id)) is False, (
            "retracting the plaintext root of a chain with an encrypted"
            " correction must be refused"
        )
        assert _run(inst.delete_message(DM_BARE, fresh_id)) is False, (
            "retracting the encrypted correction fresh id must be refused"
        )
    assert len(inst.client.sent) == sent_before, "nothing may be emitted"
    window = inst._retractable_ids[DM_BARE]
    assert root_id in window and fresh_id in window, (
        "both ids stay retractable — no local modification on refusal"
    )
    assert any("decision-19" in r.getMessage() for r in caplog.records), (
        "the refusal must log an explicit decision-19 warning"
    )

    # Even after active edit pointers expire, chat-scoped outbound
    # chain/protection records still refuse both root and alias.
    inst._correction_root.clear()
    inst._correction_fresh_id.clear()
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst.delete_message(DM_BARE, root_id)) is False
        assert _run(inst.delete_message(DM_BARE, fresh_id)) is False
    assert len(inst.client.sent) == sent_before
    assert root_id in window and fresh_id in window
    assert any("decision-19" in r.getMessage() for r in caplog.records)


def test_retraction_refused_for_unknown_outbound_provenance(adapter_factory, caplog):
    """An id present in _retractable_ids with NO recorded outbound plaintext
    provenance (unknown) must be refused non-destructively (no stanza, id kept
    in _retractable_ids, decision-19 warning)."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=None)
    inst.client = _FakeClient()
    _enable_retraction(inst)
    _mark_session_ready(inst)

    unknown_id = "unknown-retract-id"
    inst._record_retractable_id(DM_BARE, unknown_id)
    sent_before = len(inst.client.sent)
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert _run(inst.delete_message(DM_BARE, unknown_id)) is False
    assert len(inst.client.sent) == sent_before
    assert unknown_id in inst._retractable_ids[DM_BARE]
    assert any("decision-19" in r.getMessage() for r in caplog.records)
