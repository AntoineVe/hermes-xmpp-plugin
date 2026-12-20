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

    def join_muc(self, *args, **kwargs):
        room = args[0] if args else kwargs.get("jid") or kwargs.get("room")
        nick = args[1] if len(args) > 1 else kwargs.get("nick")
        self.joins.append((str(room), nick))
        # Mirror slixmpp (TASK-12): join_muc() returns an asyncio.Future.
        # Return one that is ALREADY RESOLVED so these tests keep passing
        # both before and after the adapter starts awaiting the join Future
        # (the awaiting behavior itself is pinned with controllable futures
        # in tests/test_muc_join_future.py).
        fut = asyncio.get_running_loop().create_future()
        fut.set_result(None)
        return fut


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
