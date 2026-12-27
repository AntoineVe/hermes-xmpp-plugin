"""Regression tests for the tri-mode XMPP_STATUS_MODE feature (TASK-57).

Characterization tests pinning the behavior implemented by TASK-53 (the
``_get_status_mode()`` env helper), TASK-54 (the class-A classifier
``_is_class_a_status_message()``), TASK-55 (mode ``me``: XEP-0245 ``/me``
rendering) and TASK-56 (mode ``masked``: class-A sends dropped), per
decision-27 and Gitea ticket #44. They must pass GREEN against the existing
implementation; a failure reveals a real defect, not a test to fix.

Pinned behaviors (from the TASK-54/55/56 handoff notes):
* helper (TASK-53): unset/empty/whitespace -> "normal" silently; valid
  literals normal/me/masked returned as-is; invalid or case-variant values
  ("bogus", "ME", "MASKED") -> "normal" + WARNING, never raises; literal
  case-sensitive matching after stripping surrounding whitespace;
* classifier (TASK-54): frozen signal order — veto notify -> veto class B
  (is_approval_prompt) -> tool_progress flags -> veto _interim_send ->
  emoji fallback — including the main-trap regression (_interim_send +
  emoji-first is NOT class A) and tool_progress precedence over
  _interim_send;
* mode me (TASK-55): "/me " at body position 0 in DM and MUC, FIRST chunk
  only, chunk-reassembly invariant (reassembly minus prefix == original),
  XEP-0461 reply threading attributes unchanged (prefix lives in the body),
  class C (notify=True) / class B (is_approval_prompt) / _interim_send /
  plain text never prefixed, TTS voice-reply buffer keeps raw text;
* mode masked (TASK-56): class-A sends dropped with ZERO stanzas in DM and
  MUC, SendResult(success=True, message_id=None), debug log emitted, drop
  upstream of chunking/stanza building/stanza-id accounting (4502-char
  case), classes B/C still sent, _interim_send + emoji-first still SENT as
  normal text (accepted-risk exclusion), TTS buffer untouched;
* mode normal/unset: class-A content sent unprefixed, identical to the
  pre-feature behavior; a notify=True emoji-first final reply stays a
  normal message in ALL modes (decision-27 invariant, TASK-57 AC#4);
* OMEMO-active DM (TASK-60, PR #49 review architect invariant 3): in mode
  me a class-A status feeds omemo.encrypt_message() a body starting with
  "/me " (prefix applied before encryption, so it survives into the
  ciphertext) and the wire stanza carries NO outer plaintext status text
  or prefix (no leak); in mode masked there is NO encrypt_message() call,
  NO stanza built, and no log record contains the status content.

Per the TASK-56 handoff, NO spy test asserts the classifier is not called
in normal mode: it now runs on every send in all modes (pure staticmethod,
behavior unchanged).

Environment: run with the repo .venv python (tests/conftest.py bootstraps
the Hermes core source onto sys.path only for that interpreter). Under any
other interpreter (e.g. system python3) this module skips cleanly. Async
tests use ``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
import logging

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

DM_BARE = "alice@example.com"
ROOM_BARE = "room@conference.example.com"

# Emoji-first content with no metadata flags: class A by the emoji fallback
# (first char neither alphanumeric nor whitespace).
CLASS_A_TEXT = "🔧 Running tests..."
# 4502 chars, class A by the emoji fallback: 3 wire chunks in normal mode,
# 3 chunks with the "/me " prefix in mode me (4506 chars total).
LONG_CLASS_A_TEXT = "🔧" + "x" * 4501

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


def _secret_lut_for(secrets):
    """Dict-backed secret LUT over DEFAULT_SECRETS plus ``secrets``."""
    merged = dict(DEFAULT_SECRETS)
    merged.update(secrets or {})
    return _secret_lut(merged)


def _set_secrets(monkeypatch, secrets):
    """Re-point the dict-backed secret LUT (the mode is read on every send)."""
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut_for(secrets))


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

    def make_message(self, mto=None, mtype=None, mbody=None):
        self.make_calls += 1
        stanza = _FakeStanza(self, mto, mtype)
        if mbody is not None:
            stanza.fields["body"] = mbody
        return stanza

    def new_id(self):
        self._counter += 1
        return f"fake-id-{self._counter}"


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
        stanza = self._client.make_message(**msg_kwargs)
        stanza["reply"]["to"] = reply_to
        stanza["reply"]["id"] = reply_id
        return stanza


class _FakeOmemoEncrypt:
    """Stand-in for the slixmpp-omemo plugin whose encrypt_message SUCCEEDS.

    Mirrors the installed slixmpp-omemo (like tests/test_xep_0461_threads.py's
    ``_FakeOmemo``): records every call and returns an independent COPY of the
    stanza with the plaintext payload REPLACED by an OMEMO encrypted-payload
    marker — the outer stanza no longer carries the body, so a leak of the
    plaintext status text or prefix into any outer attribute is observable.
    """

    def __init__(self):
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        encrypted = _FakeStanza(msg._client, msg.mto, msg.mtype)
        encrypted.fields.update(msg.fields)
        encrypted.fields.pop("body", None)  # payload replaced by <encrypted/>
        encrypted.fields["omemo_payload"] = "ENCRYPTED"
        encrypted.to = msg.to
        encrypted.from_ = msg.from_
        return encrypted, []


@pytest.fixture
def make_adapter(monkeypatch):
    """Build XMPPAdapter instances offline: fake config, dict-driven secrets.

    Closes the httpx client each __init__ creates so tests do not leak them.
    """
    created = []

    def _make(secrets=None, omemo=None):
        _set_secrets(monkeypatch, secrets)
        inst = adapter.XMPPAdapter(FakeConfig())
        # ``omemo`` is installed as the adapter's ``_omemo_plugin()`` result
        # (None by default: no OMEMO work can happen in these tests either way).
        monkeypatch.setattr(inst, "_omemo_plugin", lambda: omemo)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


def _sending_adapter(make_adapter, secrets=None, omemo=None, with_threads=True):
    """Adapter + fake client for the outbound send() seams.

    Returns ``(inst, client, threads)``; ``threads`` is the recording xep_0461
    stand-in installed on the fake client (None when ``with_threads=False``);
    ``omemo`` is installed as the adapter's ``_omemo_plugin()`` result.
    """
    inst = make_adapter(secrets, omemo=omemo)
    client = _FakeClient()
    threads = _FakeXep0461(client)
    if with_threads:
        client.plugin["xep_0461"] = threads
    inst.client = client
    return inst, client, threads


def _adapter_warnings(caplog):
    """WARNING+ records emitted by the adapter logger."""
    return [
        r
        for r in caplog.records
        if r.name == "adapter" and r.levelno >= logging.WARNING
    ]


# ----------------------------------------------------------------------
# TASK-53: _get_status_mode() helper
# ----------------------------------------------------------------------


def test_status_mode_unset_defaults_to_normal_silently(monkeypatch, caplog):
    """No XMPP_STATUS_MODE -> "normal", no WARNING (current behavior unchanged)."""
    _set_secrets(monkeypatch, {})
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert adapter._get_status_mode() == "normal"
    assert _adapter_warnings(caplog) == []


@pytest.mark.parametrize("raw", ["", "   ", "\t\n "])
def test_status_mode_empty_or_whitespace_defaults_to_normal_silently(
    monkeypatch, caplog, raw
):
    """Empty/whitespace value -> "normal" silently (same fallback as unset)."""
    _set_secrets(monkeypatch, {"XMPP_STATUS_MODE": raw})
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert adapter._get_status_mode() == "normal"
    assert _adapter_warnings(caplog) == []


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("normal", "normal"),
        ("me", "me"),
        ("masked", "masked"),
        ("  me  ", "me"),  # surrounding whitespace is stripped
    ],
)
def test_status_mode_valid_literal_values(monkeypatch, raw, expected):
    """Valid literal values are returned as-is (whitespace-stripped)."""
    _set_secrets(monkeypatch, {"XMPP_STATUS_MODE": raw})
    assert adapter._get_status_mode() == expected


@pytest.mark.parametrize("raw", ["bogus", "ME", "MASKED", "Normal"])
def test_status_mode_invalid_value_falls_back_to_normal_with_warning(
    monkeypatch, caplog, raw
):
    """Invalid value -> "normal" + one WARNING, never raises; matching is
    case-sensitive ("ME"/"MASKED" are NOT valid literals)."""
    _set_secrets(monkeypatch, {"XMPP_STATUS_MODE": raw})
    with caplog.at_level(logging.WARNING, logger="adapter"):
        assert adapter._get_status_mode() == "normal"
    warnings = _adapter_warnings(caplog)
    assert len(warnings) == 1
    assert "XMPP_STATUS_MODE" in warnings[0].getMessage()


# ----------------------------------------------------------------------
# TASK-54: _is_class_a_status_message() classifier (pure staticmethod)
# ----------------------------------------------------------------------


def _classify(content, metadata=None):
    return adapter.XMPPAdapter._is_class_a_status_message(content, metadata)


def test_classifier_notify_vetoes_even_emoji_first():
    """AC#1 / decision-27 invariant: notify=True is never class A, even with
    an emoji prefix — and the notify veto outranks the tool_progress flags."""
    assert _classify("🔧 Done!", {"notify": True}) is False
    assert _classify("plain final reply", {"notify": True}) is False
    assert _classify("🔧 Done!", {"notify": True, "is_tool_progress": True}) is False


def test_classifier_interim_send_alone_is_not_class_a():
    """AC#2: _interim_send alone never classifies a message as class A."""
    assert _classify("fragment of the real answer", {"_interim_send": True}) is False


def test_classifier_interim_send_plus_emoji_first_is_not_class_a():
    """MAIN-TRAP regression (decision-27): _interim_send VETOES class-A
    classification including the emoji fallback — a stream fragment of the
    real answer starting with an emoji must never be rendered /me."""
    assert _classify("🔧 fragment of the real answer", {"_interim_send": True}) is False


@pytest.mark.parametrize("flag", ["is_tool_progress", "tool_progress"])
def test_classifier_tool_progress_flags_are_class_a(flag):
    """AC#3: explicit tool_progress flags mark class A regardless of content."""
    assert _classify("plain alnum content", {flag: True}) is True


def test_classifier_tool_progress_flag_precedes_interim_send():
    """AC#3 precedence: tool_progress flags are checked BEFORE the
    _interim_send veto (a core stamping both keys must still classify A)."""
    metadata = {"is_tool_progress": True, "_interim_send": True}
    assert _classify("plain alnum content", metadata) is True
    assert _classify("🔧 emoji content", metadata) is True


def test_classifier_approval_prompt_vetoes_class_a():
    """AC#5: class B (approvals/clarifications) is never class A, even
    emoji-first; the class-B veto outranks the tool_progress flags."""
    assert _classify("🔧 Approve this action?", {"is_approval_prompt": True}) is False
    assert _classify(
        "🔧 Approve?", {"is_approval_prompt": True, "is_tool_progress": True}
    ) is False


@pytest.mark.parametrize("metadata", [None, {}])
def test_classifier_emoji_fallback_without_flags(metadata):
    """AC#4: no flags + emoji-first (first char neither alnum nor whitespace)
    -> class A via the fallback heuristic."""
    assert _classify(CLASS_A_TEXT, metadata) is True


def test_classifier_alnum_first_without_flags_is_not_class_a():
    """No flags + alphanumeric-first content -> not class A."""
    assert _classify("hello there", None) is False
    assert _classify(" hello", None) is False  # whitespace-first is not emoji-first


def test_classifier_empty_content_is_not_class_a():
    """Empty content -> not class A (no flags)."""
    assert _classify("", None) is False
    assert _classify("", {}) is False


# ----------------------------------------------------------------------
# TASK-55: mode "me" — XEP-0245 /me rendering of class-A sends
# ----------------------------------------------------------------------


def test_mode_me_prefixes_class_a_dm(make_adapter):
    """AC#1: mode me, class-A send in DM (mtype chat) -> body starts with
    "/me " at position 0."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert len(client.sent) == 1
    stanza = client.sent[0]
    assert stanza.mtype == "chat"
    assert stanza.fields["body"] == "/me " + CLASS_A_TEXT
    assert stanza.fields["body"].startswith("/me ")


def test_mode_me_prefixes_class_a_muc(make_adapter):
    """AC#2: mode me, class-A send in MUC (mtype groupchat) -> body starts
    with "/me " at position 0, addressed to the room bare JID."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    inst._muc_rooms = {ROOM_BARE}
    result = _run(inst.send(ROOM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert len(client.sent) == 1
    stanza = client.sent[0]
    assert stanza.mtype == "groupchat"
    assert str(getattr(stanza.mto, "bare", stanza.mto)) == ROOM_BARE
    assert stanza.fields["body"] == "/me " + CLASS_A_TEXT


def test_mode_me_chunk_prefix_invariant_4502_chars(make_adapter):
    """AC#3 + handoff: the "/me " prefix sits at position 0 BEFORE the 2000
    char chunking — a 4502-char class-A text goes out as 3 chunks, ONLY the
    first carries the prefix, and reassembly minus the prefix == original."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    result = _run(inst.send(DM_BARE, LONG_CLASS_A_TEXT))
    assert result.success is True
    assert len(client.sent) == 3
    bodies = [stanza.fields["body"] for stanza in client.sent]
    assert [len(b) for b in bodies] == [2000, 2000, 506]
    assert bodies[0].startswith("/me ")
    # Only the FIRST chunk carries the prefix.
    assert not bodies[1].startswith("/me ")
    assert not bodies[2].startswith("/me ")
    # Chunk-prefix invariant: reassembly minus the prefix == original text.
    assert "".join(bodies) == "/me " + LONG_CLASS_A_TEXT
    assert "".join(bodies)[len("/me "):] == LONG_CLASS_A_TEXT


def test_mode_me_reply_threading_attributes_unchanged(make_adapter):
    """AC#4 (XEP-0461): in mode me the reply threading attributes are
    unchanged — the "/me " prefix lives in the body (mbody), never in the
    <reply/> to/id attributes or the stanza addressing."""
    inst, client, threads = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    inst._record_inbound_reply_target(DM_BARE, "orig-123", adapter._REPLY_TARGET_PLAINTEXT)
    result = _run(inst.send(DM_BARE, CLASS_A_TEXT, reply_to="orig-123"))
    assert result.success is True

    assert len(threads.calls) == 1
    call = threads.calls[0]
    # Threading attributes identical to a normal-mode reply send.
    assert call["reply_to"] == DM_BARE
    assert call["reply_id"] == "orig-123"
    assert call["kwargs"]["mto"] == DM_BARE
    assert call["kwargs"]["mtype"] == "chat"
    # The prefix is in the body only.
    assert call["kwargs"]["mbody"] == "/me " + CLASS_A_TEXT

    assert len(client.sent) == 1
    stanza = client.sent[0]
    assert stanza.fields["reply"] == {"to": DM_BARE, "id": "orig-123"}
    assert stanza.fields["body"] == "/me " + CLASS_A_TEXT


def test_mode_me_class_c_notify_never_prefixed(make_adapter):
    """AC#6 / decision-27 invariant: a turn-final reply (notify=True) is
    never prefixed /me, even emoji-first, in mode me."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    result = _run(inst.send(DM_BARE, "🔧 Done!", metadata={"notify": True}))
    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "🔧 Done!"


def test_mode_me_interim_send_never_prefixed(make_adapter):
    """_interim_send content (stream fragments, heartbeat fallback, stuck
    warning) is never class A -> never prefixed in mode me."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    result = _run(
        inst.send(DM_BARE, CLASS_A_TEXT, metadata={"_interim_send": True})
    )
    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == CLASS_A_TEXT


def test_mode_me_approval_prompt_never_prefixed(make_adapter):
    """Class B (is_approval_prompt) is never prefixed in mode me."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    result = _run(
        inst.send(DM_BARE, "🔧 Approve?", metadata={"is_approval_prompt": True})
    )
    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "🔧 Approve?"


def test_mode_me_plain_text_never_prefixed(make_adapter):
    """Non-class-A plain text is never prefixed in mode me."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    result = _run(inst.send(DM_BARE, "hello there"))
    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello there"


def test_mode_me_plain_text_voice_reply_buffer_stays_raw(make_adapter):
    """A PLAIN-TEXT (non-class-A) send in mode me is not rendered /me: the
    TTS voice-reply buffer receives the text unchanged and the stanza body
    is unprefixed. (Label polished per PR #49 review: this test does not
    exercise the render_me prefix path — the class-A buffer case is pinned
    by test_mode_me_class_a_send_leaves_tts_buffer_untouched.)"""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    inst._voice_reply_chats[DM_BARE] = {"text": ""}
    result = _run(inst.send(DM_BARE, "hello there"))
    assert result.success is True
    assert inst._voice_reply_chats[DM_BARE]["text"] == "hello there"
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "hello there"


def test_mode_me_class_a_send_leaves_tts_buffer_untouched(make_adapter):
    """A class-A send always classifies as tool-progress too, so with a
    pending voice reply it takes the immediate-send branch: the buffer is
    NOT written and the stanza still goes out prefixed."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "me"})
    inst._voice_reply_chats[DM_BARE] = {"text": "keep me"}
    result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert inst._voice_reply_chats[DM_BARE]["text"] == "keep me"
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "/me " + CLASS_A_TEXT


# ----------------------------------------------------------------------
# TASK-56: mode "masked" — class-A sends are dropped (zero stanzas)
# ----------------------------------------------------------------------


def test_mode_masked_drops_class_a_dm(make_adapter, caplog):
    """AC#1/#3: mode masked, class-A send in DM -> ZERO stanzas,
    SendResult(success=True, message_id=None) (deliberate contract: no core
    retries, no user-facing failure notice), debug log with the reason."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "masked"})
    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert result.message_id is None
    assert client.sent == []
    assert client.make_calls == 0  # dropped before any stanza is built
    assert DM_BARE not in inst._last_sent_id  # no stanza-id accounting
    dropped = [r for r in caplog.records if "dropped class-A" in r.getMessage()]
    assert len(dropped) == 1
    assert dropped[0].levelno == logging.DEBUG
    assert "XMPP_STATUS_MODE=masked" in dropped[0].getMessage()


def test_mode_masked_drops_class_a_muc(make_adapter):
    """AC#1: mode masked, class-A send in MUC -> ZERO stanzas (the drop is
    mtype-agnostic), SendResult(success=True, message_id=None)."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "masked"})
    inst._muc_rooms = {ROOM_BARE}
    result = _run(inst.send(ROOM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert result.message_id is None
    assert client.sent == []
    assert client.make_calls == 0
    assert ROOM_BARE not in inst._last_sent_id


def test_mode_masked_classes_b_and_c_still_sent(make_adapter):
    """AC#2: mode masked affects ONLY class A — class C (notify=True) and
    class B (is_approval_prompt) are sent normally, unprefixed."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "masked"})
    result = _run(inst.send(DM_BARE, "🔧 Done!", metadata={"notify": True}))
    assert result.success is True
    result = _run(
        inst.send(DM_BARE, "🔧 Approve?", metadata={"is_approval_prompt": True})
    )
    assert result.success is True
    assert len(client.sent) == 2
    assert client.sent[0].fields["body"] == "🔧 Done!"
    assert client.sent[1].fields["body"] == "🔧 Approve?"


def test_mode_masked_interim_send_emoji_first_still_sent(make_adapter):
    """Accepted-risk exclusion (TASK-54 arbitration): _interim_send +
    emoji-first (heartbeat fallback / stuck warning shape) is NOT class A ->
    still SENT as normal text in mode masked (not dropped, not prefixed)."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "masked"})
    result = _run(
        inst.send(DM_BARE, CLASS_A_TEXT, metadata={"_interim_send": True})
    )
    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == CLASS_A_TEXT


def test_mode_masked_drop_upstream_of_chunking_4502_chars(monkeypatch, make_adapter):
    """AC#4: the drop sits upstream of _send_text() — a 4502-char class-A
    send in mode masked produces ZERO stanzas (no chunking, no stanza
    building, no stanza-id accounting); the SAME text in mode normal goes
    out as 3 unprefixed wire chunks."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "masked"})
    result = _run(inst.send(DM_BARE, LONG_CLASS_A_TEXT))
    assert result.success is True
    assert result.message_id is None
    assert client.sent == []
    assert client.make_calls == 0
    assert DM_BARE not in inst._last_sent_id

    # Contrast pin: same text, mode normal (the mode is read on every send).
    _set_secrets(monkeypatch, {"XMPP_STATUS_MODE": "normal"})
    result = _run(inst.send(DM_BARE, LONG_CLASS_A_TEXT))
    assert result.success is True
    assert len(client.sent) == 3
    bodies = [stanza.fields["body"] for stanza in client.sent]
    assert [len(b) for b in bodies] == [2000, 2000, 502]
    assert "".join(bodies) == LONG_CLASS_A_TEXT
    assert all(not b.startswith("/me ") for b in bodies)


def test_mode_masked_tts_voice_reply_buffer_untouched(make_adapter):
    """Handoff: the drop sits upstream of the voice-reply branch — a dropped
    class-A send leaves the TTS voice-reply buffer untouched."""
    inst, client, _ = _sending_adapter(make_adapter, {"XMPP_STATUS_MODE": "masked"})
    inst._voice_reply_chats[DM_BARE] = {"text": "keep me"}
    result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert result.message_id is None
    assert inst._voice_reply_chats[DM_BARE]["text"] == "keep me"
    assert client.sent == []


# ----------------------------------------------------------------------
# Mode normal / unset — pre-feature behavior strictly unchanged
# ----------------------------------------------------------------------


@pytest.mark.parametrize("secrets", [{}, {"XMPP_STATUS_MODE": "normal"}])
def test_mode_normal_or_unset_sends_class_a_unprefixed(make_adapter, secrets):
    """AC#5 / TASK-57 AC#1: without the variable (or with "normal"), a
    class-A send goes out exactly like pre-feature: one unprefixed stanza."""
    inst, client, _ = _sending_adapter(make_adapter, secrets)
    result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert len(client.sent) == 1
    stanza = client.sent[0]
    assert stanza.mtype == "chat"
    assert stanza.fields["body"] == CLASS_A_TEXT


@pytest.mark.parametrize(
    "secrets",
    [
        {},
        {"XMPP_STATUS_MODE": "normal"},
        {"XMPP_STATUS_MODE": "me"},
        {"XMPP_STATUS_MODE": "masked"},
    ],
)
def test_notify_emoji_first_final_reply_stays_normal_in_all_modes(make_adapter, secrets):
    """TASK-57 AC#4 / decision-27 invariant: a turn-final reply starting
    with an emoji (notify=True) remains a normal message in ALL modes —
    sent, unprefixed, never dropped."""
    inst, client, _ = _sending_adapter(make_adapter, secrets)
    result = _run(inst.send(DM_BARE, "🔧 Done!", metadata={"notify": True}))
    assert result.success is True
    assert len(client.sent) == 1
    assert client.sent[0].fields["body"] == "🔧 Done!"


# ----------------------------------------------------------------------
# TASK-60 (PR #49 review, architect invariant 3): OMEMO-active DM path
# ----------------------------------------------------------------------

OMEMO_SECRETS_ME = {"XMPP_STATUS_MODE": "me", "XMPP_OMEMO_ENABLED": "true"}
OMEMO_SECRETS_MASKED = {"XMPP_STATUS_MODE": "masked", "XMPP_OMEMO_ENABLED": "true"}


def _omemo_dm_adapter(make_adapter, secrets):
    """Adapter with an OMEMO-active DM: OMEMO enabled, recording fake omemo
    plugin installed, and the DM tracked in ``_omemo_chats`` (forced-OMEMO
    DM, so the send takes the OMEMO branch of ``_send_text``)."""
    omemo = _FakeOmemoEncrypt()
    inst, client, _ = _sending_adapter(make_adapter, secrets, omemo=omemo)
    inst._omemo_chats.add(DM_BARE)
    return inst, client, omemo


def _assert_no_plaintext_leak(sent, probes):
    """No-leak pin: the wire stanza carries an encrypted payload, NO outer
    plaintext body, and no observable outer attribute contains any of the
    ``probes`` (the actual fed bodies / distinctive markers of the status
    text) or the "/me " prefix."""
    assert sent.fields.get("omemo_payload") == "ENCRYPTED"
    assert "body" not in sent.fields
    for value in list(sent.fields.values()) + [sent.mto, sent.mtype, sent.to, sent.from_]:
        for probe in probes:
            assert probe not in str(value)
        assert "/me " not in str(value)


def test_mode_me_omemo_dm_encrypts_prefixed_body_without_plaintext_leak(make_adapter):
    """TASK-60 AC1: in mode me on an OMEMO-active DM, a class-A status calls
    omemo.encrypt_message() with msg["body"] starting with "/me " (the prefix
    is applied BEFORE encryption, so it survives into the ciphertext), and
    the stanza that goes out carries NO outer plaintext body containing the
    status text or the prefix (no leak)."""
    inst, client, omemo = _omemo_dm_adapter(make_adapter, OMEMO_SECRETS_ME)
    result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True

    # AC1 first half: encrypt_message() is called with the PREFIXED body.
    assert len(omemo.encrypt_calls) == 1
    call = omemo.encrypt_calls[0]
    assert call["msg"].fields["body"] == "/me " + CLASS_A_TEXT
    assert call["msg"].fields["body"].startswith("/me ")
    assert call["identifier"] == DM_BARE

    # No-leak: exactly one stanza goes out — the ENCRYPTED copy returned by
    # encrypt_message(); the adapter built exactly ONE stanza (make_calls
    # counts only adapter-driven builds: the plaintext stanza that fed
    # encrypt_message()), so the wire stanza is not a plaintext build.
    assert len(client.sent) == 1
    assert client.make_calls == 1
    sent = client.sent[0]
    _assert_no_plaintext_leak(sent, [CLASS_A_TEXT])


def test_mode_me_omemo_dm_long_status_prefix_only_on_first_chunk(make_adapter):
    """TASK-60 AC1 (chunking variant): on the OMEMO path too, the "/me "
    prefix is applied BEFORE chunking — a 4502-char class-A status feeds
    encrypt_message() 3 times, ONLY the first fed body starts with "/me ",
    reassembly of the fed bodies minus the prefix == the original text, and
    no sent stanza leaks any plaintext."""
    inst, client, omemo = _omemo_dm_adapter(make_adapter, OMEMO_SECRETS_ME)
    result = _run(inst.send(DM_BARE, LONG_CLASS_A_TEXT))
    assert result.success is True

    assert len(omemo.encrypt_calls) == 3
    fed = [call["msg"].fields["body"] for call in omemo.encrypt_calls]
    assert fed[0].startswith("/me ")
    assert not fed[1].startswith("/me ")
    assert not fed[2].startswith("/me ")
    assert "".join(fed) == "/me " + LONG_CLASS_A_TEXT
    assert "".join(fed)[len("/me "):] == LONG_CLASS_A_TEXT

    assert len(client.sent) == 3
    for sent, fed_body in zip(client.sent, fed):
        # Probe with the ACTUAL fed body (a full-text probe could never match
        # inside a <=2000-char chunk value) plus the distinctive emoji marker
        # of the text, so a real chunk leak into any outer attribute is caught.
        _assert_no_plaintext_leak(sent, [fed_body, "🔧"])


def test_mode_masked_omemo_dm_no_encrypt_no_stanza_no_content_in_logs(
    make_adapter, caplog
):
    """TASK-60 AC2: in mode masked on an OMEMO-active DM, a class-A status
    triggers NO omemo.encrypt_message() call, NO stanza is built, and no log
    record contains the status content."""
    inst, client, omemo = _omemo_dm_adapter(make_adapter, OMEMO_SECRETS_MASKED)
    with caplog.at_level(logging.DEBUG, logger="adapter"):
        result = _run(inst.send(DM_BARE, CLASS_A_TEXT))
    assert result.success is True
    assert result.message_id is None
    assert omemo.encrypt_calls == []
    assert client.sent == []
    assert client.make_calls == 0
    assert DM_BARE not in inst._last_sent_id
    # Positive control: caplog actually captured records, including the drop
    # DEBUG message (the content assertion below would pass vacuously on zero
    # captured records).
    assert caplog.records
    drop_records = [r for r in caplog.records if "XMPP_STATUS_MODE=masked" in r.getMessage()]
    assert len(drop_records) == 1
    assert drop_records[0].levelno == logging.DEBUG
    # No-leak in the logs: the status content appears in NO log record.
    for record in caplog.records:
        assert CLASS_A_TEXT not in record.getMessage()
