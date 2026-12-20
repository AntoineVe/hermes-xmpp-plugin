"""RED regression tests for backlog TASK-7 (MUC plumbing: groupchat rooms).

Current defects (pre-fix adapter.py / plugin.yaml):
* ``XMPPAdapter._on_message`` (~line 1876) returns early unless the stanza
  type is "chat"/"normal", so "groupchat" stanzas from MUC rooms are DROPPED.
* ``_send_text`` (~line 963) always builds ``mtype="chat"``, so replies to a
  room JID go out as direct chats instead of groupchat stanzas.
* ``register()`` (~line 2368) exposes no ``group_allowed_chats_env`` /
  ``allow_bots_env`` kwargs.
* ``plugin.yaml`` ``optional_env`` declares no ``XMPP_ALLOWED_ROOMS`` /
  ``XMPP_MUC_NICK``.
* There is no room tracking (``_muc_rooms`` / ``_is_room``) and no MUC join
  helper.

Pinned EXPECTED contract (the production fix is a separate mission; adapter.py
and plugin.yaml must NOT be modified here):

* The adapter tracks joined rooms in ``self._muc_rooms`` (set of room bare
  JIDs parsed from ``XMPP_ALLOWED_ROOMS``, comma-separated) and exposes
  ``_is_room(chat_id)`` = ``chat_id in self._muc_rooms``.
* ``_on_message`` accepts type "groupchat": chat_id = bare JID of the ROOM
  (the bare form of ``msg["from"]``), user_id = resource (nick); the event
  source is built with ``chat_type="group"``, ``chat_id=chat_name=room
  bare``, ``user_id=user_name=nick``. The groupchat dedup key includes the
  nick (room|nick|stanza-id) so two users in the same room sending the same
  stanza id are distinct, while a replay from the same nick is dropped.
* ``send()``/``_send_text`` to a room JID (in ``_muc_rooms``) emits
  ``mtype="groupchat"`` addressed to the room; a non-room JID stays "chat".
* ``register()`` passes ``group_allowed_chats_env="XMPP_ALLOWED_ROOMS"`` and
  ``allow_bots_env="XMPP_ALLOW_BOTS"`` to ``ctx.register_platform``.
* ``plugin.yaml`` ``optional_env`` gains ``XMPP_ALLOWED_ROOMS`` and
  ``XMPP_MUC_NICK`` (``XMPP_ALLOW_BOTS`` / ``XMPP_ROOM_OMEMO`` are later
  tasks).
* A no-arg room-join helper ``_join_muc_rooms()`` reads ``XMPP_ALLOWED_ROOMS``
  / ``XMPP_MUC_NICK`` via ``_get_scoped_secret`` and joins every configured
  room through the client's ``xep_0045`` plugin (``join_muc(room, nick)``),
  with default nick "hermes" when ``XMPP_MUC_NICK`` is unset.

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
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


def test_groupchat_stanza_routed_as_group_event(adapter_factory, monkeypatch):
    """A MUC groupchat stanza must reach handle_message exactly ONCE as a
    "group" event: chat_id = room bare JID, user_id = nick (resource).

    RED today: _on_message returns early for any type not in
    ("chat", "normal"), so the groupchat stanza is dropped (0 events).
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_groupchat("g1")))

    assert len(recorder.events) == 1, (
        "groupchat stanza from a MUC room was dropped "
        f"({len(recorder.events)} events recorded); expected exactly 1 event "
        "routed with chat_type='group'"
    )
    source = recorder.events[0].source
    assert source.chat_type == "group"
    assert source.chat_id == ROOM
    assert source.user_id == "alice"


def test_dm_stanza_still_dm(adapter_factory, monkeypatch):
    """Pin no regression: a plain "chat" stanza still routes as a "dm" event
    with chat_id = sender bare JID. (GREEN before and after the TASK-7 fix.)"""
    inst = adapter_factory()
    inst.client = _FakeClient()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_dm("d1")))

    assert len(recorder.events) == 1
    source = recorder.events[0].source
    assert source.chat_type == "dm"
    assert source.chat_id == DM_BARE


def test_groupchat_dedup_key_includes_nick(adapter_factory, monkeypatch):
    """Two different nicknames in the same room sending the SAME stanza id
    must BOTH be delivered (the groupchat dedup key includes the nick:
    room|nick|stanza-id), while a replay from the same nick is dropped.

    RED today: groupchat stanzas are dropped before any dedup (0 events).
    """
    inst = adapter_factory()
    inst.client = _FakeClient()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    async def _flow():
        await inst._on_message(_make_groupchat("g1", nick="alice", body="from alice"))
        await inst._on_message(_make_groupchat("g1", nick="bob", body="from bob"))
        await inst._on_message(_make_groupchat("g1", nick="alice", body="from alice"))

    _run(_flow())

    assert len(recorder.events) == 2, (
        "expected 2 events (alice and bob share the stanza id but are distinct "
        "nicknames; the second alice stanza is a replay and must be dropped), "
        f"got {len(recorder.events)}; the groupchat dedup key must include the nick"
    )
    texts = sorted(event.text for event in recorder.events)
    assert texts == ["from alice", "from bob"]


def test_send_to_room_uses_groupchat(adapter_factory):
    """send() to a tracked room JID must emit mtype="groupchat" addressed to
    the room; send() to a plain DM JID stays mtype="chat".

    RED today: _send_text always builds mtype="chat".
    """
    inst = adapter_factory()
    client = _FakeClient()
    inst.client = client
    # Pin the room-tracking attribute from the contract: _muc_rooms is the
    # set of joined room bare JIDs and _is_room(chat_id) is membership.
    inst._muc_rooms = {ROOM}

    result = _run(inst.send(ROOM, "hi room"))
    assert result.success is True
    assert len(client.sent) == 1
    stanza = client.sent[0]
    assert stanza.mtype == "groupchat", (
        f"send() to room {ROOM} emitted mtype={stanza.mtype!r}; expected "
        "'groupchat' (MUC replies must go out as groupchat stanzas)"
    )
    assert str(getattr(stanza.mto, "bare", stanza.mto)) == ROOM

    result = _run(inst.send(DM_BARE, "hi alice"))
    assert result.success is True
    assert client.sent[-1].mtype == "chat", (
        f"send() to DM {DM_BARE} emitted mtype={client.sent[-1].mtype!r}; "
        "DM sends must stay mtype='chat'"
    )


def test_is_room_helper_tracks_muc_rooms(adapter_factory):
    """Pin the room-tracking contract: ``_muc_rooms`` holds room bare JIDs and
    ``_is_room(chat_id)`` is plain membership.

    RED today: neither attribute exists on the adapter.
    """
    inst = adapter_factory()
    inst._muc_rooms = {ROOM}
    assert inst._is_room(ROOM) is True
    assert inst._is_room(DM_BARE) is False


def test_register_exposes_group_authz_kwargs():
    """register() must hand the gateway the group-authorization env var names.

    RED today: register() passes no group_allowed_chats_env/allow_bots_env.
    """

    class _RecordingCtx:
        def __init__(self):
            self.kwargs = {}

        def register_platform(self, **kwargs):
            self.kwargs.update(kwargs)

    ctx = _RecordingCtx()
    adapter.register(ctx)

    assert ctx.kwargs.get("group_allowed_chats_env") == "XMPP_ALLOWED_ROOMS", (
        "register() must pass group_allowed_chats_env='XMPP_ALLOWED_ROOMS' to "
        f"ctx.register_platform, got {ctx.kwargs.get('group_allowed_chats_env')!r}"
    )
    assert ctx.kwargs.get("allow_bots_env") == "XMPP_ALLOW_BOTS", (
        "register() must pass allow_bots_env='XMPP_ALLOW_BOTS' to "
        f"ctx.register_platform, got {ctx.kwargs.get('allow_bots_env')!r}"
    )


def test_plugin_yaml_declares_room_env():
    """plugin.yaml optional_env must declare XMPP_ALLOWED_ROOMS and
    XMPP_MUC_NICK so the gateway collects them at setup time.

    RED today: neither name is declared.
    """
    import yaml

    plugin_yaml = Path(__file__).resolve().parent.parent / "plugin.yaml"
    data = yaml.safe_load(plugin_yaml.read_text(encoding="utf-8"))
    names = {entry.get("name") for entry in data.get("optional_env") or []}
    assert "XMPP_ALLOWED_ROOMS" in names, (
        "plugin.yaml optional_env does not declare XMPP_ALLOWED_ROOMS "
        f"(declared: {sorted(n for n in names if n)})"
    )
    assert "XMPP_MUC_NICK" in names, (
        "plugin.yaml optional_env does not declare XMPP_MUC_NICK "
        f"(declared: {sorted(n for n in names if n)})"
    )


def test_connect_joins_configured_rooms(adapter_factory):
    """The MUC join helper must join every room from XMPP_ALLOWED_ROOMS
    (comma-separated) via the client's xep_0045 plugin, with nick "hermes"
    when XMPP_MUC_NICK is unset.

    RED today: no such helper exists (getattr returns None).
    Pinned contract: a no-arg ``_join_muc_rooms()`` coroutine on the adapter
    that reads XMPP_ALLOWED_ROOMS / XMPP_MUC_NICK through
    ``_get_scoped_secret`` and calls ``join_muc(room, nick)`` per room.
    """
    inst = adapter_factory(
        {"XMPP_ALLOWED_ROOMS": "room1@conference.example.com, room2@conference.example.com"}
    )
    client = _FakeMucClient()
    inst.client = client

    join = getattr(inst, "_join_muc_rooms", None)
    assert join is not None, (
        "XMPPAdapter has no _join_muc_rooms() helper; expected a no-arg "
        "coroutine joining every XMPP_ALLOWED_ROOMS room via the xep_0045 plugin"
    )
    _run(join())

    joined_rooms = {room for room, _nick in client.muc.joins}
    assert joined_rooms == {
        "room1@conference.example.com",
        "room2@conference.example.com",
    }, f"expected both configured rooms to be joined, got {client.muc.joins}"
    assert all(nick == "hermes" for _room, nick in client.muc.joins), (
        "expected default MUC nick 'hermes' when XMPP_MUC_NICK is unset, "
        f"got {client.muc.joins}"
    )
