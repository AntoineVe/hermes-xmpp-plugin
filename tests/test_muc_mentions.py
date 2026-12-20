"""RED regression tests for backlog TASK-8 (mention-gated MUC responses + bot
loop prevention), built on the TASK-7 MUC plumbing.

Current defects (pre-fix adapter.py, post-TASK-7 state):
* ``XMPPAdapter._on_message`` (adapter.py ~1945) accepts "groupchat" stanzas
  but processes EVERY one of them: there is no mention gate, so any room
  message reaches ``handle_message`` whether or not it mentions the bot.
* The self-message check (adapter.py ~1972) compares only bare JIDs
  (``sender_bare == JID(self.user_jid).bare``); for a groupchat stanza
  ``sender_bare`` is the ROOM bare JID, so the bot's own room echo
  (``room@conference.example.com/hermes``) is NOT filtered and is processed
  like any other message.
* There is no ``_is_mentioned`` helper, and neither ``XMPP_MUC_NICK`` nor
  ``XMPP_ALLOW_BOTS`` is ever consulted on the inbound path, so several bots
  sharing a room would answer each other forever (bot loop).

Pinned EXPECTED contract (the production fix is a separate mission; adapter.py
must NOT be modified here):

* A helper ``_is_mentioned(body, nick) -> bool`` (module-level function in
  adapter.py or an adapter method — the tests accept either): True when
  ``f"@{nick}"`` appears in ``body``, case-insensitive.
* In the ``_on_message`` groupchat branch, in this order:
  1. Self-echo filter FIRST: if the stanza nick (resource of ``msg["from"]``)
     equals our MUC nick (``XMPP_MUC_NICK`` via ``_get_scoped_secret``,
     default ``"hermes"``), drop the stanza.
  2. Mention gate: unless ``_get_scoped_secret("XMPP_ALLOW_BOTS")`` ==
     ``"all"``, require ``_is_mentioned(body, our_nick)``; when the body does
     not mention us, log and return (dropped, no event).
  With ``XMPP_ALLOW_BOTS=all`` every non-self room message is processed.
* The DM path (chat/normal) is unchanged: always processed, no mention gate.

RED/GREEN expectation: tests 1-5 FAIL on the current adapter (no gating:
unmentioned messages processed, self-echo processed, XMPP_ALLOW_BOTS never
consulted, bot loop not prevented). Test 2 additionally pins the missing
``_is_mentioned`` helper and test 4 pins the default-vs-``all`` contrast, so
the allow_bots branch cannot pass untested; test 6 passes as a pin. All six
must pass once the TASK-8 fix lands.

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
    """Stand-in for an outbound slixmpp Message stanza: records fields/send()."""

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
    """Offline stand-in for ClientXMPP for the send seams."""

    def __init__(self):
        self.sent = []
        self.make_calls = 0
        self._counter = 0
        # Deliberately NOT our MUC nick: the TASK-8 self-echo filter must key
        # on the MUC nick (XMPP_MUC_NICK), not on the bound JID resource.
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


def _make_groupchat(stanza_id, nick="alice", body="hello room", room=ROOM):
    """Build a real slixmpp groupchat Message stanza from a room nick."""
    msg = Message()
    msg["type"] = "groupchat"
    msg["from"] = f"{room}/{nick}"
    msg["body"] = body
    if stanza_id:
        msg["id"] = stanza_id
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

    Closes the httpx client each __init__ creates so tests do not leak them.
    """
    created = []

    def _make(secrets=None):
        merged = dict(DEFAULT_SECRETS)
        merged.update(secrets or {})
        monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(merged))
        inst = adapter.XMPPAdapter(FakeConfig())
        # No OMEMO work can happen in these tests either way.
        monkeypatch.setattr(inst, "_omemo_plugin", lambda: None)
        # Authorization is not what these tests pin: allow every sender so a
        # future auth gate on the groupchat path cannot mask the routing.
        monkeypatch.setattr(inst, "_sender_authorized", lambda bare: True)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


def _make_joined(adapter_factory, secrets=None):
    """Build an adapter that has joined ROOM through the TASK-7 plumbing.

    Joining exercises the real ``_join_muc_rooms()`` path so the adapter's MUC
    nick (XMPP_MUC_NICK, default "hermes") and room tracking are established
    exactly as in production, whichever seam the TASK-8 fix reads them from
    (lazy per-message secret read, __init__ cache, or join-time cache).
    """
    merged = {"XMPP_ALLOWED_ROOMS": ROOM}
    merged.update(secrets or {})
    inst = adapter_factory(merged)
    inst.client = _FakeMucClient()
    _run(inst._join_muc_rooms())
    return inst


def _mention_helper(inst):
    """Resolve the pinned ``_is_mentioned(body, nick)`` helper.

    The contract allows a module-level function in adapter.py or an adapter
    method; either location satisfies the pin.
    """
    fn = getattr(adapter, "_is_mentioned", None)
    if fn is None:
        fn = getattr(inst, "_is_mentioned", None)
    return fn


def test_unmentioned_room_message_dropped(adapter_factory, monkeypatch):
    """A groupchat message that does NOT mention the bot nick must be dropped
    (no event reaches handle_message) unless XMPP_ALLOW_BOTS=all.

    RED today: _on_message processes every groupchat stanza (no mention gate),
    so the unmentioned message is delivered (1 event instead of 0).
    """
    inst = _make_joined(adapter_factory)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_groupchat("u1", nick="alice", body="hello all")))

    assert len(recorder.events) == 0, (
        "unmentioned room message 'hello all' reached handle_message "
        f"({len(recorder.events)} event(s)); the groupchat branch must drop "
        "messages that do not mention the bot nick (XMPP_MUC_NICK, default "
        "'hermes') unless XMPP_ALLOW_BOTS=all"
    )


def test_mentioned_room_message_processed(adapter_factory, monkeypatch):
    """A groupchat message mentioning the bot nick must be processed as a
    "group" event (chat_id = room bare JID, user_id = sender nick), and the
    pinned ``_is_mentioned(body, nick)`` helper must exist and match
    ``f"@{nick}"`` case-insensitively.

    RED today: the helper does not exist and there is no mention gate.
    """
    inst = _make_joined(adapter_factory)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    helper = _mention_helper(inst)
    assert helper is not None, (
        "no _is_mentioned(body, nick) helper found on the adapter module or "
        "instance; TASK-8 pins a helper returning True when f'@{nick}' "
        "appears in body (case-insensitive)"
    )
    assert helper("hey @hermes look", "hermes") is True
    assert helper("hey @HERMES look", "hermes") is True, (
        "the mention match must be case-insensitive"
    )
    assert helper("hello all", "hermes") is False

    _run(inst._on_message(_make_groupchat("m1", nick="alice", body="hey @hermes look")))

    assert len(recorder.events) == 1, (
        "room message mentioning @hermes must be processed (1 event), got "
        f"{len(recorder.events)}"
    )
    source = recorder.events[0].source
    assert source.chat_type == "group"
    assert source.chat_id == ROOM
    assert source.user_id == "alice"


def test_self_echo_dropped_even_if_mentioned(adapter_factory, monkeypatch):
    """The bot's own room echo must be dropped BEFORE the mention gate, even
    when the body mentions the bot nick: a groupchat stanza from ROOM/hermes
    (our own MUC nick; XMPP_MUC_NICK unset -> default "hermes") must produce
    0 events.

    RED today: the self-check compares only bare JIDs (room bare JID != user
    bare JID), so our own echo passes through and is processed.
    """
    inst = _make_joined(adapter_factory)  # XMPP_MUC_NICK unset -> nick "hermes"
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_groupchat("s1", nick="hermes", body="@hermes")))

    assert len(recorder.events) == 0, (
        "our own groupchat echo (room/hermes) reached handle_message "
        f"({len(recorder.events)} event(s)); the self-echo filter (stanza nick "
        "== our MUC nick) must run BEFORE the mention gate and drop it even "
        "though the body mentions @hermes"
    )


def test_allow_bots_all_processes_unmentioned(adapter_factory, monkeypatch):
    """XMPP_ALLOW_BOTS gates the mention requirement: with the variable unset
    an unmentioned room message is dropped; with XMPP_ALLOW_BOTS=all (read via
    ``_get_scoped_secret``) the same unmentioned message is processed.

    RED today: XMPP_ALLOW_BOTS is never consulted and there is no gate, so the
    default-config phase already delivers the unmentioned message (1 event
    instead of 0).
    """
    # Phase 1: default config (no XMPP_ALLOW_BOTS) -> mention gate active.
    inst_default = _make_joined(adapter_factory)
    rec_default = _Recorder()
    monkeypatch.setattr(inst_default, "handle_message", rec_default)

    _run(inst_default._on_message(_make_groupchat("a1", nick="alice", body="hello all")))

    assert len(rec_default.events) == 0, (
        "without XMPP_ALLOW_BOTS=all an unmentioned room message must be "
        f"dropped (0 events), got {len(rec_default.events)}; the mention gate "
        "must be active by default"
    )

    # Phase 2: XMPP_ALLOW_BOTS=all -> every non-self room message is processed.
    inst_all = _make_joined(adapter_factory, {"XMPP_ALLOW_BOTS": "all"})
    rec_all = _Recorder()
    monkeypatch.setattr(inst_all, "handle_message", rec_all)

    _run(inst_all._on_message(_make_groupchat("a2", nick="alice", body="hello all")))

    assert len(rec_all.events) == 1, (
        "with XMPP_ALLOW_BOTS=all an unmentioned room message must be "
        f"processed (1 event), got {len(rec_all.events)}"
    )
    source = rec_all.events[0].source
    assert source.chat_type == "group"
    assert source.chat_id == ROOM
    assert source.user_id == "alice"


def test_other_bot_unmentioned_dropped_loop_prevention(adapter_factory, monkeypatch):
    """Bot-loop prevention: two adapters share ROOM — A as "hermes" (default
    nick) and B as "hermes2" (XMPP_MUC_NICK). When A replies into the room,
    the room echoes A's groupchat stanza to every occupant; B must NOT react
    to it because it comes from another nick and does not mention B.

    RED today: B processes A's unmentioned reply (1 event), so two bots in one
    room would answer each other in an infinite loop.
    """
    inst_a = _make_joined(adapter_factory)  # nick "hermes" (default)
    inst_b = _make_joined(adapter_factory, {"XMPP_MUC_NICK": "hermes2"})
    recorder_b = _Recorder()
    monkeypatch.setattr(inst_b, "handle_message", recorder_b)

    # A answers into the room; the TASK-7 send path emits a groupchat stanza.
    result = _run(inst_a.send(ROOM, "task complete"))
    assert result.success is True
    assert inst_a.client.sent, "A's reply to the room was not emitted"
    assert inst_a.client.sent[-1].mtype == "groupchat", (
        "A's reply to the room must go out as a groupchat stanza (TASK-7)"
    )

    # The room echoes A's reply back to all occupants, including B.
    _run(inst_b._on_message(_make_groupchat("loop-1", nick="hermes", body="task complete")))

    assert len(recorder_b.events) == 0, (
        "adapter B (nick hermes2) processed adapter A's unmentioned room reply "
        f"({len(recorder_b.events)} event(s)); a message from another nick that "
        "does not mention B must be dropped or two bots in one room loop forever"
    )


def test_dm_unaffected_by_mention_gate(adapter_factory, monkeypatch):
    """Pin: the DM path (chat/normal) is unchanged by the mention gate — a
    direct message without any mention is always processed.

    GREEN before and after the TASK-8 fix.
    """
    inst = _make_joined(adapter_factory)
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_dm("d1", body="hello there")))

    assert len(recorder.events) == 1, (
        "a DM without any mention must still be processed (1 event), got "
        f"{len(recorder.events)}; the mention gate must not apply to DMs"
    )
    source = recorder.events[0].source
    assert source.chat_type == "dm"
    assert source.chat_id == DM_BARE
