"""RED regression tests for backlog TASK-9 (OMEMO room policy per decision-1).

Current defects (pre-fix adapter.py, post-TASK-7/8 state):
* ``_send_text`` (adapter.py ~1016) computes
  ``force_omemo = self.omemo_enabled and recipient_bare in self._omemo_chats``
  with no room carve-out, and attempts ``omemo.encrypt_message`` for EVERY
  recipient whenever the OMEMO plugin is present and ``omemo_enabled`` — so a
  room send is encrypted whenever encryption happens to succeed, even though
  the room never opted in.
* The inbound accounting (adapter.py ~2126) adds ``sender_bare`` to
  ``_omemo_chats`` when a stanza decrypts; for a groupchat stanza
  ``sender_bare`` is the ROOM bare JID, so one encrypted room stanza marks the
  whole room OMEMO-active and all subsequent room sends become force-OMEMO.
* ``XMPP_ROOM_OMEMO`` is never read anywhere: there is no opt-in and no
  fail-closed room path.
* No "room is plaintext" warning is ever logged.

Pinned EXPECTED contract (decision-1; the production fix is a separate
mission; adapter.py and plugin.yaml must NOT be modified here):

* Rooms (``chat_id`` in ``_muc_rooms``) are PLAINTEXT by default: an outbound
  room send NEVER force-encrypts unless ``XMPP_ROOM_OMEMO=true``, even when
  the OMEMO plugin is present and encryption would succeed. Inbound encrypted
  groupchat stanzas are still decrypted best-effort but do NOT mark the room
  in ``_omemo_chats`` by default (only when ``XMPP_ROOM_OMEMO=true``).
* On the first plaintext send to a room (per room), exactly ONE warning
  containing "plaintext" is logged (e.g. "room is plaintext"); repeat sends
  to the same room log no further warning.
* With ``XMPP_ROOM_OMEMO=true``: an outbound room send attempts OMEMO
  encryption; if encryption raises/fails or OMEMO is unavailable the send
  FAILS CLOSED — ``SendResult(success=False)`` with ``error`` set and ZERO
  stanzas emitted (never a silent plaintext fallback). On success the stanza
  carries an OMEMO ``<encrypted>`` element.
* DM behavior is byte-identical to today: a DM chat in ``_omemo_chats`` is
  fail-closed OMEMO (encryption failure -> ``success=False``, nothing sent).

RED/GREEN expectation on the current adapter: tests 1, 2 and 3 FAIL (room
encrypted despite no opt-in / room marked OMEMO by an inbound encrypted
stanza / no XMPP_ROOM_OMEMO fail-closed handling). Tests 4 and 5 are pins
that pass before and after the fix (opt-in success path; DM fail-closed
unchanged). All five must pass once the TASK-9 fix lands.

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

OMEMO2_ENCRYPTED = ".//{urn:xmpp:omemo:2}encrypted"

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


class _Recorder:
    """Async stand-in for ``handle_message`` recording every inbound event."""

    def __init__(self):
        self.events = []

    async def __call__(self, event):
        self.events.append(event)


class _FakeStanza:
    """Stand-in for an outbound slixmpp Message stanza: records fields/send().

    Unlike the TASK-7/8 harness stanza, this one also exposes ``set_to`` /
    ``set_from`` and an ``xml`` element, because the OMEMO branch of
    ``_send_text`` calls them before handing the stanza to the OMEMO plugin.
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

    def __setitem__(self, key, value):
        self.fields[key] = value

    def __getitem__(self, key):
        return self.fields[key]

    def set_to(self, jid):
        self.to = jid

    def set_from(self, jid):
        self.from_ = jid

    def send(self):
        self.sent = True
        self._client.sent.append(self)


class _FakeClient:
    """Offline stand-in for ClientXMPP for the send seams."""

    def __init__(self):
        self.sent = []
        self.make_calls = 0
        self._counter = 0
        self.boundjid = JID("bot@example.com/resource")
        self.plugin = {}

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
        # Mirror slixmpp 1.18 (TASK-13): join_muc_wait() is a coroutine the
        # adapter awaits directly; deprecated join_muc() is never called.
        # Resolve immediately so these tests keep passing (the awaiting and
        # timeout behavior itself is pinned with controllable fakes in
        # tests/test_muc_join_future.py).
        self.joins.append((str(room), nick))


class _FakeMucClient(_FakeClient):
    """Fake client exposing a recording xep_0045 plugin."""

    def __init__(self):
        super().__init__()
        self.muc = _FakeMucPlugin()
        self.plugin = {"xep_0045": self.muc}


class _Decrypted:
    """Minimal stand-in for the decrypted Message returned by decrypt_message."""

    def __init__(self, body):
        self._body = body

    def get(self, key, default=None):
        return self._body if key == "body" else default


class _FakeOmemo:
    """Stand-in for the slixmpp-omemo plugin (xep_0384).

    ``encrypt_result`` selects the outbound behavior:
    * ``"encrypted"`` (default): append an OMEMO-2 ``<encrypted/>`` element to
      the stanza and return it (encryption succeeded).
    * ``"raise"``: raise, simulating an encryption failure.
    * ``"none"``: return ``(None, errors)``, simulating "no encrypted stanza
      produced".
    ``decrypt_body`` is the plaintext returned by ``decrypt_message``.
    """

    def __init__(self, encrypt_result="encrypted", decrypt_body="secret hello"):
        self.encrypt_result = encrypt_result
        self.decrypt_body = decrypt_body
        self.encrypt_calls = []
        self.decrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        if self.encrypt_result == "raise":
            raise RuntimeError("omemo encryption boom")
        if self.encrypt_result == "none":
            return None, ["no devices"]
        msg.xml.append(ET.Element("{urn:xmpp:omemo:2}encrypted"))
        return msg, []

    async def decrypt_message(self, msg):
        self.decrypt_calls.append(msg)
        return _Decrypted(self.decrypt_body), {"sid": 12345}


def _make_groupchat(stanza_id, nick="alice", body="hello room", room=ROOM):
    """Build a real slixmpp groupchat Message stanza from a room nick."""
    msg = Message()
    msg["type"] = "groupchat"
    msg["from"] = f"{room}/{nick}"
    msg["body"] = body
    if stanza_id:
        msg["id"] = stanza_id
    return msg


def _make_encrypted_groupchat(stanza_id, nick="alice", room=ROOM):
    """Build a groupchat stanza carrying an OMEMO-2 ``<encrypted/>`` payload.

    No plaintext ``body`` is set: an encrypted room stanza cannot mention the
    bot nick, so tests delivering it must bypass the TASK-8 mention gate with
    ``XMPP_ALLOW_BOTS=all``.
    """
    msg = Message()
    msg["type"] = "groupchat"
    msg["from"] = f"{room}/{nick}"
    if stanza_id:
        msg["id"] = stanza_id
    msg.xml.append(ET.Element("{urn:xmpp:omemo:2}encrypted"))
    return msg


def _make_dm(stanza_id, body="hello", sender=DM_FULL):
    """Build a real slixmpp chat Message stanza (plaintext, no OMEMO payload)."""
    msg = Message()
    msg["type"] = "chat"
    msg["from"] = sender
    msg["body"] = body
    if stanza_id:
        msg["id"] = stanza_id
    return msg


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
        # future auth gate on the groupchat path cannot mask the routing.
        monkeypatch.setattr(inst, "_sender_authorized", lambda bare: True)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


def _make_joined(adapter_factory, secrets=None, omemo=None):
    """Build an adapter that has joined ROOM through the TASK-7 plumbing.

    Joining exercises the real ``_join_muc_rooms()`` path so room tracking
    (``_muc_rooms``) is established exactly as in production.
    """
    merged = {"XMPP_ALLOWED_ROOMS": ROOM}
    merged.update(secrets or {})
    inst = adapter_factory(merged, omemo=omemo)
    inst.client = _FakeMucClient()
    _run(inst._join_muc_rooms())
    return inst


def _plaintext_warnings(caplog):
    """WARNING-and-above records whose message mentions plaintext."""
    return [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING and "plaintext" in record.getMessage().lower()
    ]


def test_room_send_plaintext_by_default(adapter_factory, caplog):
    """A room send is plaintext by default even when the OMEMO plugin is
    present and encryption would succeed, and exactly ONE "plaintext" warning
    is logged per room across repeated sends.

    RED today: _send_text attempts OMEMO encryption for every recipient when
    the plugin is present, so the room stanza goes out with an <encrypted>
    element (and no once-per-room plaintext warning exists).
    """
    # Fake OMEMO plugin present and ENCRYPTION SUCCEEDS — the room still must
    # not be encrypted because it never opted in (XMPP_ROOM_OMEMO unset).
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=_FakeOmemo())
    client = inst.client

    with caplog.at_level(logging.WARNING):
        first = _run(inst.send(ROOM, "hello room"))
        second = _run(inst.send(ROOM, "second message"))

    assert first.success is True
    assert second.success is True
    assert len(client.sent) == 2
    for stanza in client.sent:
        assert stanza.xml.find(OMEMO2_ENCRYPTED) is None, (
            "room send was OMEMO-encrypted although the room never opted in "
            "(XMPP_ROOM_OMEMO unset); rooms are plaintext by default"
        )
        assert stanza.fields.get("body") in ("hello room", "second message"), (
            f"room stanza body is not the plaintext text: {stanza.fields.get('body')!r}"
        )
    warnings = _plaintext_warnings(caplog)
    assert len(warnings) == 1, (
        "expected exactly ONE plaintext warning for the room across two "
        f"sends (once per room), got {len(warnings)}: "
        f"{[r.getMessage() for r in warnings]}"
    )


def test_encrypted_groupchat_does_not_mark_room_omemo_by_default(adapter_factory, monkeypatch):
    """An inbound encrypted groupchat stanza must NOT add the room to
    ``_omemo_chats`` by default; the subsequent room send stays plaintext.

    RED today: the inbound accounting adds ``sender_bare`` — the ROOM bare JID
    for a groupchat stanza — to ``_omemo_chats`` when decryption succeeds, so
    the room becomes force-OMEMO after one encrypted stanza.
    """
    inst = _make_joined(
        adapter_factory,
        {
            "XMPP_OMEMO_ENABLED": "true",
            # The encrypted stanza has no plaintext body and therefore cannot
            # mention the bot nick; bypass the TASK-8 mention gate.
            "XMPP_ALLOW_BOTS": "all",
        },
        omemo=_FakeOmemo(),
    )
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_encrypted_groupchat("e1", nick="alice")))

    assert recorder.events, "the encrypted room stanza was not processed at all"
    assert ROOM not in inst._omemo_chats, (
        f"an inbound encrypted groupchat stanza marked the room {ROOM} as an "
        "OMEMO chat (_omemo_chats); by default rooms must NOT be marked "
        "(only with XMPP_ROOM_OMEMO=true)"
    )

    # Subsequent room send must stay plaintext.
    result = _run(inst.send(ROOM, "reply to room"))
    assert result.success is True
    assert inst.client.sent, "the room reply was not emitted"
    stanza = inst.client.sent[-1]
    assert stanza.xml.find(OMEMO2_ENCRYPTED) is None, (
        "room reply was OMEMO-encrypted after an inbound encrypted stanza; "
        "rooms are plaintext by default (XMPP_ROOM_OMEMO unset)"
    )


def test_room_omemo_optin_fails_closed(adapter_factory):
    """With XMPP_ROOM_OMEMO=true and OMEMO encryption failing, the room send
    must FAIL CLOSED: SendResult(success=False) with an error set and ZERO
    stanzas emitted — never a silent plaintext fallback.

    RED today: XMPP_ROOM_OMEMO is never read; the room is not in
    ``_omemo_chats`` so ``force_omemo`` is False and the encryption failure
    falls back to plaintext (success=True, one clear stanza sent).
    """
    inst = _make_joined(
        adapter_factory,
        {"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
        omemo=_FakeOmemo(encrypt_result="raise"),
    )

    result = _run(inst.send(ROOM, "hello room"))

    assert result.success is False, (
        "with XMPP_ROOM_OMEMO=true and failing OMEMO the room send must fail "
        f"closed, got success=True (error={result.error!r})"
    )
    assert result.error, "fail-closed room send must set SendResult.error"
    assert inst.client.sent == [], (
        "fail-closed violation: stanzas were emitted in clear after the OMEMO "
        f"failure: {[(s.mtype, s.fields.get('body')) for s in inst.client.sent]}"
    )


def test_room_omemo_optin_success_encrypts(adapter_factory):
    """With XMPP_ROOM_OMEMO=true and working OMEMO, the room send is
    encrypted: the emitted stanza carries an OMEMO <encrypted> element and the
    send succeeds.

    Pin: passes before and after the TASK-9 fix (today the plugin encrypts
    every recipient indiscriminately; after the fix this is the opt-in path).
    """
    inst = _make_joined(
        adapter_factory,
        {"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
        omemo=_FakeOmemo(),
    )

    result = _run(inst.send(ROOM, "hello room"))

    assert result.success is True
    assert len(inst.client.sent) == 1
    stanza = inst.client.sent[0]
    assert stanza.xml.find(OMEMO2_ENCRYPTED) is not None, (
        "with XMPP_ROOM_OMEMO=true and working OMEMO the room stanza must "
        "carry an <encrypted> element"
    )


def test_dm_omemo_fail_closed_unchanged(adapter_factory):
    """Pin of current DM behavior (decision-1: DM unchanged): a DM chat in
    ``_omemo_chats`` is fail-closed OMEMO — when encryption raises, the send
    fails with success=False and nothing is sent in clear.

    GREEN before and after the TASK-9 fix.
    """
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=_FakeOmemo(encrypt_result="raise"))
    inst.client = _FakeClient()
    # Simulate an OMEMO-active DM chat (today this set is populated by the
    # inbound accounting when a DM stanza decrypts).
    inst._omemo_chats.add(DM_BARE)

    result = _run(inst.send(DM_BARE, "hello alice"))

    assert result.success is False, (
        "DM OMEMO send must fail closed when encryption raises, got "
        f"success=True (error={result.error!r})"
    )
    assert result.error, "fail-closed DM send must set SendResult.error"
    assert inst.client.sent == [], (
        "fail-closed violation: a DM stanza was emitted in clear after the "
        f"OMEMO failure: {[(s.mtype, s.fields.get('body')) for s in inst.client.sent]}"
    )


# ----------------------------------------------------------------------
# TASK-37 / decision-21 (Gitea ticket #23, comment 1753): decrypt-before-gate
# pins for the MUC mention gate on OMEMO room stanzas.
#
# Normative spec: backlog/decisions/decision-21 — required reordering of
# _on_message: self-echo -> self-message -> has_encrypted + known_protected
# recording -> dedup -> OMEMO decrypt -> mention gate -> rest. The gate
# evaluates _is_mentioned on the DECRYPTED authenticated body for
# OMEMO-payload stanzas, on the wire body for genuinely cleartext stanzas,
# and NEVER falls back to the wire body of an OMEMO stanza (decision-19/20:
# no cleartext/OMEMO mixing). The recovery notice and recover_stale_session
# run only POST-gate (never an XMPP message to an unmentioned occupant).
# XMPP_ALLOW_BOTS=all remains the single bypass and is used ONLY by P5.
#
# Pin provenance: P1-P4 were RED on the pre-fix baseline 4cc3064 (ticket
# #23 comment 1753) and are GREEN on the current HEAD; P5-P7 were already
# GREEN on 4cc3064 (non-regression pins):
# * P1 — on 4cc3064 an OMEMO stanza mentioned in the DECRYPTED body was
#   dropped at the gate (wire body "" -> no mention) before any decryption:
#   the ticket-1753 bug (adapter.py:4000-4003 gate vs 4083-4085 first
#   decrypt). On HEAD it passes the gate on the decrypted body.
# * P2 — on 4cc3064 a stanza NOT mentioned in the decrypted body was
#   dropped at the gate with ZERO decrypt attempts (decrypt-before-gate
#   violated). On HEAD the decrypt attempt runs before the gate.
# * P3 — on 4cc3064 a mixed stanza (wire body mentions @hermes, decrypted
#   body does not) was DISPATCHED: the unauthenticated wire body wrongly
#   authorized. On HEAD it is dropped at the gate (fail-closed).
# * P4 — on 4cc3064 a decrypt-failing unmentioned stanza was dropped at
#   the gate with ZERO decrypt attempts (recovery flow never reached).
#   On HEAD the recovery flow runs post-gate.
# * P5 — decrypt failure with XMPP_ALLOW_BOTS=all runs the recovery
#   notice flow; non-regression pin (GREEN on 4cc3064 and on HEAD).
# * P6 — log hygiene on the dispatch path: pins that no raw decrypted
#   body / aesgcm key reaches the logs and that the model-facing text is
#   whole-token redacted (decision-20).
# * P7 — dedup runs before decrypt for a stanza that passes the gate;
#   pins that an OMEMO replay is not decrypted a second time.
#
# All pins avoid XMPP_ALLOW_BOTS=all except P5 (architect rule). The 304
# pre-existing tests are untouched.
# ----------------------------------------------------------------------


class _FakeOmemoDecryptFail(_FakeOmemo):
    """``_FakeOmemo`` whose ``decrypt_message`` RAISES (undecryptable stanza).

    Adds recording seams for the recovery flow (``recover_stale_session`` /
    ``build_recovery_message``) so the pins can assert whether that flow ran
    at all. Outbound ``encrypt_message`` keeps the parent behavior (success)
    so the recovery notice emission path is exercised for real.
    """

    def __init__(self, encrypt_result="encrypted"):
        super().__init__(encrypt_result=encrypt_result)
        self.recover_calls = []
        self.recovery_message_calls = []

    async def decrypt_message(self, msg):
        self.decrypt_calls.append(msg)
        raise RuntimeError("omemo decrypt boom (simulated undecryptable stanza)")

    async def recover_stale_session(self, sender_bare, device_id):
        self.recover_calls.append((str(sender_bare), device_id))

    async def build_recovery_message(self, sender_bare, text):
        self.recovery_message_calls.append((str(sender_bare), text))


def _make_mixed_groupchat(stanza_id, wire_body, nick="alice", room=ROOM):
    """Groupchat stanza carrying BOTH an OMEMO-2 ``<encrypted/>`` payload AND
    a wire cleartext body — the "mixed" stanza of decision-19/20: the wire
    body is unauthenticated and must never authorize anything for an
    OMEMO-payload stanza."""
    msg = _make_encrypted_groupchat(stanza_id, nick=nick, room=room)
    msg["body"] = wire_body
    return msg


def _make_encrypted_groupchat_with_sid(stanza_id, sid="123", nick="alice", room=ROOM):
    """OMEMO groupchat stanza whose ``<encrypted/>`` carries a
    ``<header sid="..."/>`` — the element the adapter reads to target
    ``recover_stale_session`` on decryption failure."""
    msg = _make_encrypted_groupchat(stanza_id, nick=nick, room=room)
    encrypted = msg.xml.find("{urn:xmpp:omemo:2}encrypted")
    header = ET.SubElement(encrypted, "{urn:xmpp:omemo:2}header")
    header.set("sid", sid)
    return msg


def _is_known_protected(inst, stanza_id):
    """True when ``stanza_id`` was recorded as known_protected for ROOM."""
    return (
        inst._get_inbound_reply_target_state(ROOM, stanza_id)
        == adapter._REPLY_TARGET_PROTECTED
    )


def test_decrypt_before_gate_p1_omemo_mention_in_decrypted_body_dispatched(
    adapter_factory, monkeypatch
):
    """P1 (decision-21, ticket #23 comment 1753) — BUG PIN.

    An OMEMO groupchat stanza in a tracked room whose DECRYPTED body mentions
    @hermes must be dispatched (the event reaches handle_message): the mention
    gate runs on the authenticated decrypted body, not on the wire body.

    RED on current code: the gate reads the wire body ("" -> no mention)
    BEFORE the first decrypt_message, so the stanza is dropped with no
    decryption attempt and no dispatch.
    """
    omemo = _FakeOmemo(decrypt_body="hey @hermes look")
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_encrypted_groupchat("p1", nick="alice")))

    assert len(recorder.events) == 1, (
        "OMEMO room stanza whose decrypted body mentions @hermes was not "
        "dispatched (ticket #23 comment 1753): the mention gate must run on "
        "the DECRYPTED body (decrypt-before-gate, decision-21), got "
        f"{len(recorder.events)} event(s)"
    )
    assert len(omemo.decrypt_calls) == 1, (
        "decrypt_message must be called exactly once for the stanza, got "
        f"{len(omemo.decrypt_calls)}"
    )
    event = recorder.events[0]
    assert "hey @hermes look" in event.text, (
        f"the dispatched event must carry the decrypted body, got {event.text!r}"
    )
    assert event.source.chat_type == "group"
    assert event.source.chat_id == ROOM
    assert event.source.user_id == "alice"
    assert _is_known_protected(inst, "p1"), (
        "the OMEMO stanza id must be recorded as known_protected"
    )


def test_decrypt_before_gate_p2_decrypted_unmentioned_dropped_after_decrypt(
    adapter_factory, monkeypatch
):
    """P2 (decision-21) — an OMEMO room stanza whose decrypted body does NOT
    mention @hermes is dropped, known_protected is still recorded, and NO
    event is dispatched — WITHOUT XMPP_ALLOW_BOTS=all. Because the gate runs
    on the decrypted body, decryption MUST happen first (decrypt-before-gate):
    decrypt_message is called exactly once even though the stanza is
    ultimately dropped.

    RED on current code: the stanza is dropped at the gate on the empty wire
    body before any decryption attempt (0 decrypt_calls).
    """
    omemo = _FakeOmemo(decrypt_body="hello all")
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_encrypted_groupchat("p2", nick="alice")))

    assert len(omemo.decrypt_calls) == 1, (
        "decrypt-before-gate (decision-21): the mention gate must be evaluated "
        "on the DECRYPTED body, so decrypt_message must run before the gate "
        "even for a stanza that is ultimately dropped; got "
        f"{len(omemo.decrypt_calls)} decrypt call(s) — the stanza was dropped "
        "at the gate on the wire body before any decryption attempt"
    )
    assert len(recorder.events) == 0, (
        "a decrypted body that does not mention @hermes must not be dispatched "
        "(without XMPP_ALLOW_BOTS=all), got "
        f"{len(recorder.events)} event(s)"
    )
    assert _is_known_protected(inst, "p2"), (
        "known_protected must still be recorded for the dropped OMEMO stanza"
    )


def test_decrypt_before_gate_p3_wire_body_of_omemo_stanza_never_authorizes(
    adapter_factory, monkeypatch
):
    """P3 (decision-19/20 + decision-21) — MIXED stanza: OMEMO payload AND a
    wire cleartext body containing « @hermes », while the decrypted body does
    NOT mention. The stanza must be DROPPED: the wire body of an OMEMO-payload
    stanza is unauthenticated and must never authorize dispatch.

    RED on current code: the mention gate reads the wire body, sees the
    mention, and dispatches the stanza (1 event) after decryption replaced
    the body with the decrypted text.
    """
    omemo = _FakeOmemo(decrypt_body="hello all")
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(
        inst._on_message(
            _make_mixed_groupchat("p3", wire_body="hey @hermes look", nick="alice")
        )
    )

    assert len(recorder.events) == 0, (
        "the wire cleartext body of an OMEMO-payload stanza must never "
        "authorize dispatch (decision-19/20: no cleartext/OMEMO mixing; "
        "decision-21: never fall back to the wire body of an OMEMO stanza); "
        f"got {len(recorder.events)} dispatched event(s)"
    )
    assert len(omemo.decrypt_calls) == 1, (
        "decrypt_message must be called exactly once, got "
        f"{len(omemo.decrypt_calls)}"
    )
    assert _is_known_protected(inst, "p3"), (
        "known_protected must still be recorded for the dropped mixed stanza"
    )


def test_decrypt_before_gate_p4_decrypt_failure_unmentioned_silent_drop(
    adapter_factory, monkeypatch
):
    """P4 (decision-21 point 3) — an OMEMO room stanza that FAILS decryption
    and is not mentioned (no XMPP_ALLOW_BOTS=all) is dropped SILENTLY: no
    recovery notice XMPP message is sent, no session is deleted
    (recover_stale_session not called), known_protected is still recorded,
    and no event is dispatched. Decryption is still ATTEMPTED first
    (decrypt-before-gate).

    RED on current code: the stanza is dropped at the mention gate on the
    empty wire body before any decryption attempt (0 decrypt_calls).
    """
    omemo = _FakeOmemoDecryptFail()
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(
        inst._on_message(_make_encrypted_groupchat_with_sid("p4", sid="123", nick="alice"))
    )

    assert len(omemo.decrypt_calls) == 1, (
        "decrypt-before-gate (decision-21): decryption must be attempted before "
        "the mention gate even when it fails; got "
        f"{len(omemo.decrypt_calls)} decrypt call(s) — the stanza was dropped "
        "at the gate before any decryption attempt"
    )
    assert len(recorder.events) == 0, (
        "an undecryptable unmentioned stanza must not be dispatched, got "
        f"{len(recorder.events)} event(s)"
    )
    assert inst.client.sent == [], (
        "no recovery notice XMPP message may be sent to an unmentioned occupant "
        "(decision-21 point 3); sent: "
        f"{[(s.mto, s.fields.get('body')) for s in inst.client.sent]}"
    )
    assert omemo.recover_calls == [], (
        "recover_stale_session must not run for a stanza that does not pass "
        f"the gate, got {omemo.recover_calls}"
    )
    assert omemo.recovery_message_calls == [], (
        "build_recovery_message must not run for a stanza that does not pass "
        f"the gate, got {omemo.recovery_message_calls}"
    )
    assert _is_known_protected(inst, "p4"), (
        "known_protected must still be recorded for the dropped stanza"
    )


def test_decrypt_before_gate_p5_decrypt_failure_allow_bots_all_notice_preserved(
    adapter_factory, monkeypatch
):
    """P5 (decision-21 points 3/5) — NON-REGRESSION PIN: decryption failure
    WITH XMPP_ALLOW_BOTS=all keeps the recovery notice behavior — the stanza
    passes the gate via the single allowed bypass, the stale session recovery
    runs (recover_stale_session with the header sid) and exactly ONE recovery
    notice XMPP message is sent; no event is dispatched (the undecryptable
    stanza is never delivered to the agent).

    GREEN on current code (the notice flow already runs once the gate is
    bypassed); must stay green after the decrypt-before-gate reordering.
    """
    omemo = _FakeOmemoDecryptFail()
    inst = _make_joined(
        adapter_factory,
        {"XMPP_OMEMO_ENABLED": "true", "XMPP_ALLOW_BOTS": "all"},
        omemo=omemo,
    )
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(
        inst._on_message(_make_encrypted_groupchat_with_sid("p5", sid="123", nick="alice"))
    )

    assert len(omemo.decrypt_calls) == 1, (
        f"decrypt_message must be called exactly once, got {len(omemo.decrypt_calls)}"
    )
    assert len(recorder.events) == 0, (
        "an undecryptable stanza must never be dispatched, got "
        f"{len(recorder.events)} event(s)"
    )
    assert omemo.recover_calls == [(ROOM, 123)], (
        "the stale-session recovery must target the sender with the header sid, "
        f"got {omemo.recover_calls}"
    )
    assert len(inst.client.sent) == 1, (
        "exactly one recovery notice must be sent with XMPP_ALLOW_BOTS=all, got "
        f"{len(inst.client.sent)} stanza(s)"
    )
    notice_body = inst.client.sent[0].fields.get("body") or ""
    assert "outdated encryption session" in notice_body and "please resend" in notice_body, (
        f"the recovery notice text changed: {notice_body!r}"
    )
    assert _is_known_protected(inst, "p5"), (
        "known_protected must be recorded for the OMEMO stanza"
    )


def test_decrypt_before_gate_p6_dispatch_path_logs_redacted_no_raw_decrypted_body(
    adapter_factory, monkeypatch, caplog
):
    """P6 (decision-20/21) — on the dispatch path of P1, NO raw decrypted body
    appears in the logs and aesgcm:// URLs are redacted whole-token: neither
    the raw URL token nor its key fragment may appear in any log record, and
    the model-facing event text carries the « [media chiffre] » placeholder
    instead of the URL (decision-20 dedicated whole-token pattern).

    The stanza is mixed (wire body mentions @hermes AND the decrypted body
    mentions @hermes) so the dispatch path is exercised both before the fix
    (gate on the wire body) and after it (gate on the decrypted body); the
    aesgcm download is stubbed to fail offline. Log-side URL masking is
    fragment-level (_log_safe_url); this pin asserts that no key material and
    no raw decrypted body reaches any log record.
    """
    fragment = "TOPSECRETKEY123"
    url = f"aesgcm://example.com/f#{fragment}"
    decrypted_body = f"hey @hermes fetch {url} please"
    omemo = _FakeOmemo(decrypt_body=decrypted_body)
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    async def _fake_download(_url):
        return None

    monkeypatch.setattr(inst, "_download_aesgcm", _fake_download)

    with caplog.at_level(logging.DEBUG, logger="adapter"):
        _run(
            inst._on_message(
                _make_mixed_groupchat("p6", wire_body="hey @hermes look", nick="alice")
            )
        )

    assert len(recorder.events) == 1, (
        "the dispatch path must be exercised (mentioned OMEMO stanza), got "
        f"{len(recorder.events)} event(s)"
    )
    combined = "\n".join(r.getMessage() for r in caplog.records)
    assert decrypted_body not in combined, (
        "the raw decrypted body must never appear in logs on the dispatch path"
    )
    assert url not in combined, (
        "the raw aesgcm:// URL token must never appear in logs (whole-token "
        "redaction, decision-20)"
    )
    assert fragment not in combined, (
        "the aesgcm key fragment must never appear in logs (XEP-0454)"
    )
    event = recorder.events[0]
    assert "[media chiffre]" in event.text, (
        f"the model-facing text must carry the redaction placeholder, got {event.text!r}"
    )
    assert fragment not in event.text
    assert "aesgcm://" not in event.text


def test_decrypt_before_gate_p7_replay_dedup_before_second_decrypt(
    adapter_factory, monkeypatch
):
    """P7 (decision-21 point 2) — DEDUP BEFORE ANY OMEMO WORK: an OMEMO room
    stanza replayed with the same stanza id is caught by the inbound dedup and
    decrypt_message is NOT called a second time for the duplicate.

    The stanza is mixed (wire body mentions @hermes, decrypted body mentions
    @hermes) so the first delivery reaches decryption both before the fix
    (gate on the wire body) and after it (gate on the decrypted body);
    XMPP_ALLOW_BOTS is NOT used. GREEN before and after the fix.
    """
    omemo = _FakeOmemo(decrypt_body="hey @hermes again")
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    first = _make_mixed_groupchat("p7", wire_body="hey @hermes look", nick="alice")
    replay = _make_mixed_groupchat("p7", wire_body="hey @hermes look", nick="alice")
    _run(inst._on_message(first))
    _run(inst._on_message(replay))

    assert len(omemo.decrypt_calls) == 1, (
        "the replayed OMEMO stanza must be caught by dedup BEFORE any OMEMO "
        "work (decision-21 point 2): decrypt_message must not be called a "
        f"second time for the duplicate, got {len(omemo.decrypt_calls)} call(s)"
    )
    assert len(recorder.events) == 1, (
        "only the first delivery may be dispatched, got "
        f"{len(recorder.events)} event(s)"
    )
