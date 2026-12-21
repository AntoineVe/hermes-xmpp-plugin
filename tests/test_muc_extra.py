"""GREEN pinning tests for backlog TASK-11 (remaining MUC coverage).

Behavior pinned here was implemented by TASK-7 (MUC plumbing), TASK-8
(mention gating / bot-loop prevention) and TASK-9 (OMEMO room policy),
all already committed; this module only adds tests, no production code.

Coverage added on top of tests/test_muc.py / tests/test_muc_mentions.py:
* ``_join_muc_rooms`` joins EXACTLY the XMPP_ALLOWED_ROOMS rooms and an
  untracked room's groupchat stanza still routes as a "group" event
  (TASK-7) without entering ``_muc_rooms``.
* ``get_chat_info`` reports "group" for a joined room vs "dm" for a DM JID.
* ``send_voice`` / ``send_image_file`` to a joined room emit mtype
  "groupchat" stanzas addressed to the room bare JID (TASK-7 media path).
* ``edit_message`` (XEP-0308) to a joined room emits a groupchat replace
  stanza when the target id is the room's last-sent id, and refuses any
  other id.
* ``plugin.yaml`` ``optional_env`` declares all four room env vars.
* ``_is_mentioned`` matches ``@nick`` case-insensitively, end to end
  through the ``_on_message`` mention gate.

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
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

from gateway.config import Platform
from slixmpp import JID
from slixmpp.stanza import Message

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

ROOM1 = "room1@conference.example.com"
ROOM2 = "room2@conference.example.com"
ROOM = ROOM1  # the room _make_joined() joins for the other tests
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
    """Stand-in for an outbound slixmpp Message stanza: records fields/send().

    ``__getitem__`` auto-vivifies missing keys as dicts so nested stanza
    plugin interfaces (e.g. ``msg["replace"]["id"]`` for XEP-0308) work the
    way they do on a real slixmpp Message.
    """

    def __init__(self, client, mto, mtype):
        self._client = client
        self.mto = mto
        self.mtype = mtype
        self.fields = {}
        self.sent = False
        self.xml = ET.Element("message")

    def __setitem__(self, key, value):
        self.fields[key] = value

    def __getitem__(self, key):
        return self.fields.setdefault(key, {})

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
    """Build an adapter that has joined ROOM through the TASK-7 plumbing."""
    merged = {"XMPP_ALLOWED_ROOMS": ROOM}
    merged.update(secrets or {})
    inst = adapter_factory(merged)
    inst.client = _FakeMucClient()
    _run(inst._join_muc_rooms())
    return inst


def test_join_only_allowed_rooms(adapter_factory, monkeypatch):
    """XMPP_ALLOWED_ROOMS="room1@..." -> _join_muc_rooms joins EXACTLY room1
    (nick "hermes" by default) and tracks only room1 in ``_muc_rooms``.

    Pin (TASK-7): a groupchat stanza from the UNTRACKED room2 is still
    routed as a "group" event (chat_id = room2 bare JID, user_id = nick) —
    the TASK-8 mention gate only applies to tracked rooms — but room2 must
    NOT enter ``_muc_rooms``.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    client = _FakeMucClient()
    inst.client = client

    _run(inst._join_muc_rooms())

    assert [room for room, _nick in client.muc.joins] == [ROOM1], (
        f"expected exactly one join for {ROOM1}, got {client.muc.joins}"
    )
    assert all(nick == "hermes" for _room, nick in client.muc.joins)
    assert inst._muc_rooms == {ROOM1}
    assert ROOM2 not in inst._muc_rooms

    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_groupchat("u1", nick="alice", body="hello room2", room=ROOM2)))

    assert len(recorder.events) == 1, (
        "a groupchat stanza from an untracked room must still be routed as a "
        f"group event (TASK-7), got {len(recorder.events)} event(s)"
    )
    source = recorder.events[0].source
    assert source.chat_type == "group"
    assert source.chat_id == ROOM2
    assert source.user_id == "alice"
    assert ROOM2 not in inst._muc_rooms, (
        "routing an untracked room's stanza must not add it to _muc_rooms"
    )


def test_get_chat_info_room_vs_dm(adapter_factory):
    """get_chat_info reports type "group" for a joined room and "dm" for a
    plain DM JID (TASK-7)."""
    inst = _make_joined(adapter_factory)

    info_room = _run(inst.get_chat_info(ROOM))
    assert info_room == {"name": ROOM, "type": "group"}, (
        f"joined room must report type 'group', got {info_room}"
    )

    info_dm = _run(inst.get_chat_info(DM_BARE))
    assert info_dm == {"name": DM_BARE, "type": "dm"}, (
        f"DM JID must report type 'dm', got {info_dm}"
    )


def test_send_voice_and_image_to_room_use_groupchat(adapter_factory, monkeypatch, tmp_path):
    """send_voice / send_image_file to a joined room must emit mtype
    "groupchat" stanzas addressed to the room bare JID (TASK-7 media path),
    exactly like _send_text does for text replies."""
    inst = _make_joined(adapter_factory)
    client = inst.client

    async def _fake_upload(recipient, data, filename, content_type):
        return f"https://example.com/uploads/{filename}"

    # Fake the HTTP-upload slot: no network in tests.
    monkeypatch.setattr(inst, "_upload_media_for_chat", _fake_upload)

    voice = tmp_path / "voice.mp3"
    voice.write_bytes(b"\xff\xfb" + b"\x00" * 64)
    result = _run(inst.send_voice(ROOM, str(voice)))
    assert result.success is True, f"send_voice failed: {result.error}"
    stanza = client.sent[-1]
    assert stanza.mtype == "groupchat", (
        f"send_voice to room {ROOM} emitted mtype={stanza.mtype!r}; expected "
        "'groupchat' (MUC media must go out as groupchat stanzas)"
    )
    assert str(getattr(stanza.mto, "bare", stanza.mto)) == ROOM

    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    result = _run(inst.send_image_file(ROOM, str(image)))
    assert result.success is True, f"send_image_file failed: {result.error}"
    stanza = client.sent[-1]
    assert stanza.mtype == "groupchat", (
        f"send_image_file to room {ROOM} emitted mtype={stanza.mtype!r}; "
        "expected 'groupchat' (MUC media must go out as groupchat stanzas)"
    )
    assert str(getattr(stanza.mto, "bare", stanza.mto)) == ROOM


def test_edit_message_to_room(adapter_factory):
    """XEP-0308 edit to a joined room: when ``message_id`` is the room's
    last-sent id, edit_message succeeds and emits a groupchat stanza carrying
    the <replace/> correction addressed to the room; any other id is refused
    with success False and no stanza sent.

    Pins the TASK-7 outbound contract (replies to a tracked room go out as
    groupchat) on the edit seam, matching _send_text / send_voice /
    send_image_file.
    """
    inst = _make_joined(adapter_factory)
    # Establish a fully ready XMPP session (same normal setup as
    # test_retraction._mark_session_ready): decision-19 gates XEP-0308
    # corrections on session readiness, and the plaintext send() below records
    # the target as known-clear plaintext provenance.
    inst._running = True
    inst._session_started_event.set()
    inst.client._session_started = True
    client = inst.client

    # A prior send() to the room establishes the last-sent id for XEP-0308.
    result = _run(inst.send(ROOM, "still working"))
    assert result.success is True
    last_id = inst._last_sent_id[ROOM]

    result = _run(inst.edit_message(ROOM, last_id, "done"))
    assert result.success is True, f"edit_message failed: {result.error}"
    stanza = client.sent[-1]
    assert stanza.mtype == "groupchat", (
        f"edit_message to room {ROOM} emitted mtype={stanza.mtype!r}; expected "
        "'groupchat' (a XEP-0308 correction to a MUC room must go out as a "
        "groupchat stanza, like every other outbound room message)"
    )
    assert str(getattr(stanza.mto, "bare", stanza.mto)) == ROOM
    assert stanza.fields["replace"]["id"] == last_id, (
        "the correction stanza must carry <replace id=last_id> (XEP-0308)"
    )

    # Wrong id -> refused, no stanza emitted.
    sent_before = len(client.sent)
    result = _run(inst.edit_message(ROOM, "some-older-id", "nope"))
    assert result.success is False
    assert result.error == "not the last message"
    assert len(client.sent) == sent_before


def test_plugin_yaml_declares_all_room_env():
    """plugin.yaml optional_env must declare every room-related env var so
    the gateway collects them at setup time (TASK-7/8/9)."""
    import yaml

    plugin_yaml = Path(__file__).resolve().parent.parent / "plugin.yaml"
    data = yaml.safe_load(plugin_yaml.read_text(encoding="utf-8"))
    names = {entry.get("name") for entry in data.get("optional_env") or []}
    for var in (
        "XMPP_ALLOWED_ROOMS",
        "XMPP_MUC_NICK",
        "XMPP_ALLOW_BOTS",
        "XMPP_ROOM_OMEMO",
    ):
        assert var in names, (
            f"plugin.yaml optional_env does not declare {var} "
            f"(declared: {sorted(n for n in names if n)})"
        )


def test_mention_case_insensitive(adapter_factory, monkeypatch):
    """_is_mentioned matches f"@{nick}" case-insensitively, and the
    _on_message mention gate honors it: a room body 'HEY @HERMES !' (upper
    case) must be processed as a group event (TASK-8)."""
    inst = _make_joined(adapter_factory)

    helper = getattr(adapter, "_is_mentioned", None) or getattr(inst, "_is_mentioned", None)
    assert helper is not None, "no _is_mentioned(body, nick) helper found"
    assert helper("HEY @HERMES !", "hermes") is True
    assert helper("hey @Hermes !", "hermes") is True
    assert helper("hello all", "hermes") is False

    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    _run(inst._on_message(_make_groupchat("c1", nick="alice", body="HEY @HERMES !")))

    assert len(recorder.events) == 1, (
        "room message 'HEY @HERMES !' must pass the mention gate "
        f"(case-insensitive @nick match), got {len(recorder.events)} event(s)"
    )
    source = recorder.events[0].source
    assert source.chat_type == "group"
    assert source.chat_id == ROOM
    assert source.user_id == "alice"


class _FakeOmemo:
    """Minimal OMEMO plugin stand-in for the media guard tests."""

    def __init__(self, result="raise", on_encrypt=None):
        self.result = result
        self.on_encrypt = on_encrypt
        self.calls = 0

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.calls += 1
        if self.on_encrypt is not None:
            self.on_encrypt()
        if self.result == "raise":
            raise RuntimeError("omemo encryption boom")
        if self.result == "none":
            return None, ["no devices"]
        msg.xml.append(ET.Element("{urn:xmpp:omemo:2}encrypted"))
        return msg, []


class _FakeEncryptedUpload:
    """xep_0363 stand-in: encrypted (octet-stream) upload fails, plain succeeds."""

    def __init__(self):
        self.calls = []

    async def upload_file(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("content_type") == "application/octet-stream":
            raise RuntimeError("encrypted upload failed")
        return "https://example.com/uploads/plain.bin"


def _plain_upload(monkeypatch, inst, url):
    async def _fake_upload(recipient, data, filename, content_type):
        return url

    monkeypatch.setattr(inst, "_upload_media_for_chat", _fake_upload)


def test_media_upload_opted_in_room_requires_encrypted_no_plain_fallback(adapter_factory):
    """An opted-in room with a failing encrypted upload returns None and never
    falls back to the plain (raw) upload path."""
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
    )
    upload = _FakeEncryptedUpload()
    inst.client.plugin["xep_0363"] = upload

    url = _run(inst._upload_media_for_chat(JID(ROOM), b"data", "x.mp3", "audio/mpeg"))

    assert url is None, "required OMEMO chat must not fall back to a plain upload"
    assert len(upload.calls) == 1, (
        f"expected exactly one encrypted upload attempt, got {len(upload.calls)}"
    )


def test_media_opted_in_room_encrypted_path_works(adapter_factory, monkeypatch, tmp_path):
    """The accepted encrypted media path stays functional for an opted-in room."""
    omemo = _FakeOmemo(result="encrypted")
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
    )
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: omemo)
    _plain_upload(
        monkeypatch,
        inst,
        "AESGCM://example.com/uploads/media#placeholder",
    )
    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)

    result = _run(inst.send_image_file(ROOM, str(image)))

    assert result.success is True, f"encrypted media send failed: {result.error}"
    assert len(inst.client.sent) == 1
    stanza = inst.client.sent[0]
    assert stanza.xml.find("{urn:xmpp:omemo:2}encrypted") is not None
    assert stanza.mtype == "groupchat"


def test_media_opted_in_room_encryption_failure_refuses_plaintext(
    adapter_factory, monkeypatch, tmp_path
):
    """An opted-in room whose OMEMO encryption fails emits nothing (fail-closed)."""
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
    )
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _FakeOmemo(result="raise"))
    _plain_upload(monkeypatch, inst, "https://example.com/uploads/voice.mp3")
    voice = tmp_path / "voice.mp3"
    voice.write_bytes(b"\xff\xfb" + b"\x00" * 16)

    result = _run(inst.send_voice(ROOM, str(voice)))

    assert result.success is False
    assert inst.client.sent == [], "no plaintext stanza may be emitted on failure"


def test_media_encrypted_scheme_body_never_cleared(
    adapter_factory, monkeypatch, tmp_path, caplog
):
    """A clear DM with a failing OMEMO plugin must not emit an AESGCM body."""
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true"},
    )
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _FakeOmemo(result="raise"))
    _plain_upload(
        monkeypatch,
        inst,
        "AESGCM://example.com/uploads/media#placeholder",
    )
    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)

    with caplog.at_level("WARNING", logger="adapter"):
        result = _run(inst.send_image_file(DM_BARE, str(image)))

    assert result.success is False
    assert inst.client.sent == []
    joined = " ".join(r.getMessage() for r in caplog.records)
    assert "AESGCM" not in joined and "placeholder" not in joined, (
        "refusal logs must never contain the URL/key"
    )


def test_media_encrypted_scheme_file_url_never_cleared(
    adapter_factory, monkeypatch, tmp_path
):
    """Scheme only in the attached file-sharing URL (benign caption body) is
    still detected as an encrypted-media scheme, case-insensitively."""
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true"},
    )
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: _FakeOmemo(result="none"))
    _plain_upload(
        monkeypatch,
        inst,
        "AESGCM://example.com/uploads/media#placeholder",
    )
    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)

    result = _run(inst.send_image_file(DM_BARE, str(image), caption="see attached"))

    assert result.success is False
    assert inst.client.sent == []


def test_media_scope_change_during_encryption_refuses_plaintext(
    adapter_factory, monkeypatch, tmp_path
):
    """A DM that becomes OMEMO-required during the encryption await must not
    receive plaintext media (recheck immediately before send)."""
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true"},
    )

    def _make_required():
        inst._omemo_chats.add(DM_BARE)

    monkeypatch.setattr(
        inst,
        "_omemo_plugin",
        lambda: _FakeOmemo(result="none", on_encrypt=_make_required),
    )
    _plain_upload(monkeypatch, inst, "https://example.com/uploads/plain.png")
    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)

    result = _run(inst.send_image_file(DM_BARE, str(image)))

    assert result.success is False
    assert inst.client.sent == []


def test_media_genuine_clear_unchanged(adapter_factory, monkeypatch, tmp_path):
    """Genuinely clear media stays plaintext: a non-OMEMO DM, and an ordinary
    room (plaintext default even when the OMEMO plugin is present)."""
    inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "false"},
    )
    _plain_upload(monkeypatch, inst, "https://example.com/uploads/clear.png")
    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)

    dm_result = _run(inst.send_image_file(DM_BARE, str(image)))
    assert dm_result.success is True, f"clear DM media failed: {dm_result.error}"
    assert inst.client.sent[-1].mtype == "chat"

    omemo = _FakeOmemo(result="raise")
    room_inst = _make_joined(
        adapter_factory,
        secrets={"XMPP_OMEMO_ENABLED": "true"},
    )
    monkeypatch.setattr(room_inst, "_omemo_plugin", lambda: omemo)
    _plain_upload(monkeypatch, room_inst, "https://example.com/uploads/clear.png")

    room_result = _run(room_inst.send_voice(ROOM, str(image)))
    assert room_result.success is True, f"clear room media failed: {room_result.error}"
    assert omemo.calls == 0, "ordinary room media must not attempt OMEMO"
    assert room_inst.client.sent[-1].mtype == "groupchat"
    assert room_inst.client.sent[-1].xml.find("{urn:xmpp:omemo:2}encrypted") is None
