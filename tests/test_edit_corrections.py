"""GREEN pinning tests for backlog TASK-24 (XEP-0308 editing with OMEMO).

Covers the reconciled ``edit_message`` (adapter.py) on the decision-1 OMEMO
policy, ported from fastfinge@314dde3 (port B4 of the reconciliation program,
decision-2). NOTE: fastfinge@eef531c (tests/test_first_class_features.py) was
the referenced test source, but it contains NO XEP-0308 cases (its tests cover
XEP-0444/0004/0050/0461/0394/0447 only), so these tests are written from the
TASK-24 acceptance list in this repository's own harness style
(tests/test_muc_omemo.py / tests/test_muc_extra.py).

Pinned contract:
* a correction in an OMEMO-active DM (chat in ``_omemo_chats``) is encrypted
  through the same ``omemo.encrypt_message`` path as a normal message, with the
  ``<replace/>`` element re-attached after encryption plus the XEP-0380 EME
  hint, and fails closed when encryption fails, produces no encrypted stanza,
  or the plugin is unavailable;
* when the stanza returned by ``encrypt_message`` exposes no ``xml`` attribute,
  the correction still re-attaches ``<replace/>`` and the EME hint through the
  ``replace`` / ``eme`` plugin interfaces and emits exactly one stanza;
* a correction in a plaintext MUC room stays plaintext (groupchat stanza, no
  OMEMO attempt) even when the OMEMO plugin is present and would succeed;
* a correction in a room opted in via ``XMPP_ROOM_OMEMO=true`` is encrypted and
  FAILS CLOSED on encryption error (no silent plaintext fallback);
* a correction whose target is not the last-sent stanza id is refused before
  any encryption or stanza emission;
* a successful correction returns its FRESH stanza id in
  ``SendResult.message_id`` and updates ``_last_sent_id``, so the gateway can
  chain the next edit (fastfinge@314dde3 behavior; hermes-agent
  run_turn_progress stores ``result.message_id`` as the next edit target).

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

OMEMO2_ENCRYPTED = ".//{urn:xmpp:omemo:2}encrypted"
CORRECT_REPLACE = ".//{urn:xmpp:message-correct:0}replace"
EME_ENCRYPTION = ".//{urn:xmpp:eme:0}encryption"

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


class _FakeStanza:
    """Stand-in for an outbound slixmpp Message stanza: records fields/send().

    Combines the two existing harness stanza fakes: ``__getitem__``
    auto-vivifies missing keys as dicts (tests/test_muc_extra.py) so nested
    plugin interfaces like ``msg["replace"]["id"]`` work, and it exposes
    ``set_to`` / ``set_from`` plus an ``xml`` element (tests/test_muc_omemo.py)
    because the OMEMO branch of ``_send_text`` / ``edit_message`` calls them.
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
        return self.fields.setdefault(key, {})

    def set_to(self, jid):
        self.to = jid

    def set_from(self, jid):
        self.from_ = jid

    def send(self):
        self.sent = True
        self._client.sent.append(self)


class _FakeStanzaNoXml:
    """Dict-like stanza stand-in WITHOUT an ``xml`` attribute.

    Covers the plugin-interface branch of ``edit_message`` (adapter.py): when
    the stanza returned by ``encrypt_message`` exposes no ``.xml`` element
    (``hasattr(encrypted, "xml")`` is False), the correction re-attaches
    ``<replace/>`` and the EME hint through the ``replace`` / ``eme`` plugin
    interfaces (``encrypted["replace"]["id"]``, ``encrypted["eme"]``) instead
    of appending XML elements.
    """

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
        return self.fields.setdefault(key, {})

    def set_to(self, jid):
        self.to = jid

    def set_from(self, jid):
        self.from_ = jid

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
        self.joins.append((str(room), nick))


class _FakeMucClient(_FakeClient):
    """Fake client exposing a recording xep_0045 plugin."""

    def __init__(self):
        super().__init__()
        self.muc = _FakeMucPlugin()
        self.plugin = {"xep_0045": self.muc}


class _FakeOmemo:
    """Stand-in for the slixmpp-omemo plugin (xep_0384).

    ``encrypt_result`` selects the outbound behavior:
    * ``"encrypted"`` (default): append an OMEMO-2 ``<encrypted/>`` element to
      the stanza and return it (encryption succeeded).
    * ``"raise"``: raise, simulating an encryption failure.
    * ``"none"``: return ``(None, errors)``, simulating "no encrypted stanza
      produced".
    * ``"noxml"``: return a dict-like stanza WITHOUT an ``xml`` attribute,
      covering the plugin-interface branch of ``edit_message``
      (``encrypted["replace"]`` / ``encrypted["eme"]``).
    """

    def __init__(self, encrypt_result="encrypted"):
        self.encrypt_result = encrypt_result
        self.encrypt_calls = []

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        self.encrypt_calls.append(
            {"msg": msg, "recipient_jids": recipient_jids, "identifier": identifier}
        )
        if self.encrypt_result == "raise":
            raise RuntimeError("omemo encryption boom")
        if self.encrypt_result == "none":
            return None, ["no devices"]
        if self.encrypt_result == "noxml":
            # The returned stanza keeps the fresh id but exposes no .xml
            # element: edit_message must fall back to the plugin interfaces.
            stanza = _FakeStanzaNoXml(msg._client, msg.mto, msg.mtype)
            stanza.fields["id"] = msg.fields.get("id")
            return stanza, []
        msg.xml.append(ET.Element("{urn:xmpp:omemo:2}encrypted"))
        return msg, []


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


def _plaintext_warnings(caplog):
    """WARNING-and-above records whose message mentions plaintext."""
    return [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING and "plaintext" in record.getMessage().lower()
    ]


def test_correction_in_omemo_dm_is_encrypted(adapter_factory):
    """A XEP-0308 correction in an OMEMO-active DM goes out through the OMEMO
    path (decision-1: same outgoing path as normal messages): the emitted
    stanza carries an OMEMO ``<encrypted/>`` payload, the ``<replace/>``
    element re-attached after encryption (encrypt_message clears it) targeting
    the original id, and the XEP-0380 EME hint. The correction returns its
    FRESH stanza id, which becomes the new last-sent id so the next edit can
    chain on it."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    # Simulate an OMEMO-active DM chat (populated in production by the inbound
    # accounting when a DM stanza decrypts).
    inst._omemo_chats.add(DM_BARE)

    # A prior send() establishes the last-sent id for XEP-0308.
    result = _run(inst.send(DM_BARE, "still working"))
    assert result.success is True, f"initial send failed: {result.error}"
    last_id = inst._last_sent_id[DM_BARE]
    encrypt_calls_after_send = len(omemo.encrypt_calls)
    assert len(inst.client.sent) == 1, (
        "the initial send must emit exactly one stanza"
    )

    result = _run(inst.edit_message(DM_BARE, last_id, "done"))

    assert result.success is True, f"edit_message failed: {result.error}"
    # The correction went through the OMEMO encrypt path.
    assert len(omemo.encrypt_calls) == encrypt_calls_after_send + 1, (
        "the DM correction must be encrypted via omemo.encrypt_message"
    )
    assert omemo.encrypt_calls[-1]["identifier"] == DM_BARE
    stanza = inst.client.sent[-1]
    assert stanza.mtype == "chat"
    assert stanza.xml.find(OMEMO2_ENCRYPTED) is not None, (
        "the OMEMO DM correction must carry an <encrypted> payload"
    )
    replace_el = stanza.xml.find(CORRECT_REPLACE)
    assert replace_el is not None, (
        "encrypt_message() clears the stanza: the <replace/> correction element "
        "must be re-attached after encryption"
    )
    assert replace_el.get("id") == last_id, (
        f"<replace/> must target the original stanza id {last_id}, "
        f"got {replace_el.get('id')!r}"
    )
    assert stanza.xml.find(EME_ENCRYPTION) is not None, (
        "the encrypted correction must carry the XEP-0380 EME hint (same as "
        "_send_text)"
    )
    # The correction returns its FRESH stanza id and becomes the new last-sent
    # id, so the gateway can chain the next edit on it.
    new_id = stanza.fields["id"]
    assert result.message_id == new_id, (
        f"edit_message must return the correction's own stanza id {new_id}, "
        f"got {result.message_id!r}"
    )
    assert result.message_id != last_id
    assert inst._last_sent_id[DM_BARE] == new_id
    # Double-emission guard: the correction must emit EXACTLY ONE stanza —
    # a msg.send() after encrypted.send() would append a second one here.
    assert len(inst.client.sent) == 2, (
        "the encrypted DM correction must emit exactly one stanza, got "
        f"{len(inst.client.sent)}"
    )

    # Chained edit on the returned id succeeds (fastfinge@314dde3 behavior;
    # hermes-agent run_turn_progress stores result.message_id as the next
    # edit target).
    chained = _run(inst.edit_message(DM_BARE, result.message_id, "final answer"))
    assert chained.success is True, f"chained edit failed: {chained.error}"
    assert inst.client.sent[-1].xml.find(CORRECT_REPLACE).get("id") == new_id
    assert len(inst.client.sent) == 3, (
        "the chained correction must emit exactly one additional stanza, got "
        f"{len(inst.client.sent)}"
    )


def test_correction_in_omemo_dm_fails_closed_on_encryption_error(adapter_factory):
    """decision-1 fail-closed DM: when OMEMO encryption raises, the correction
    is NOT sent in plaintext — SendResult(success=False) with an error and zero
    stanzas emitted."""
    inst = adapter_factory(
        {"XMPP_OMEMO_ENABLED": "true"}, omemo=_FakeOmemo(encrypt_result="raise")
    )
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    inst._last_sent_id[DM_BARE] = "prior-id"

    result = _run(inst.edit_message(DM_BARE, "prior-id", "corrected"))

    assert result.success is False, (
        "an OMEMO DM correction must fail closed when encryption raises, got "
        f"success=True (error={result.error!r})"
    )
    assert result.error, "fail-closed DM correction must set SendResult.error"
    assert inst.client.sent == [], (
        "fail-closed violation: a correction stanza was emitted in clear after "
        f"the OMEMO failure: {[(s.mtype, s.fields.get('body')) for s in inst.client.sent]}"
    )


def test_correction_in_omemo_dm_fails_closed_without_plugin(adapter_factory):
    """decision-1 fail-closed DM: with the chat in ``_omemo_chats`` but the
    OMEMO plugin unavailable, the correction must be withheld (never a silent
    plaintext fallback)."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=None)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    inst._last_sent_id[DM_BARE] = "prior-id"

    result = _run(inst.edit_message(DM_BARE, "prior-id", "corrected"))

    assert result.success is False, (
        "an OMEMO DM correction must fail closed when the OMEMO plugin is "
        f"unavailable, got success=True (error={result.error!r})"
    )
    assert result.error
    assert inst.client.sent == [], (
        "fail-closed violation: a correction stanza was emitted in clear "
        "although OMEMO was required"
    )


def test_correction_in_omemo_dm_fails_closed_without_encrypted_stanza(adapter_factory):
    """decision-1 fail-closed DM: when the OMEMO plugin produces NO encrypted
    stanza (encrypt_message returns ``(None, errors)``), the correction is
    withheld — SendResult(success=False) with an error set and zero stanzas
    emitted, never a silent plaintext fallback."""
    omemo = _FakeOmemo(encrypt_result="none")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    # Pin the last-sent id directly: with a "none" OMEMO a fresh send() would
    # itself fail closed, so simulate a message sent before the key problem
    # (same pattern as the opt-in room fail-closed test).
    inst._last_sent_id[DM_BARE] = "prior-id"

    result = _run(inst.edit_message(DM_BARE, "prior-id", "corrected"))

    assert result.success is False, (
        "an OMEMO DM correction must fail closed when encryption produces no "
        f"stanza, got success=True (error={result.error!r})"
    )
    assert result.error, "fail-closed DM correction must set SendResult.error"
    assert len(omemo.encrypt_calls) == 1, (
        "the DM correction must attempt OMEMO encryption"
    )
    assert inst.client.sent == [], (
        "fail-closed violation: a correction stanza was emitted in clear "
        "although OMEMO was required"
    )


def test_correction_in_omemo_dm_uses_plugin_interface_without_xml(adapter_factory):
    """The stanza returned by ``encrypt_message`` is not guaranteed to expose
    an ``xml`` element: when ``hasattr(encrypted, "xml")`` is False,
    ``edit_message`` must re-attach ``<replace/>`` and the EME hint through
    the ``replace`` / ``eme`` plugin interfaces
    (``encrypted["replace"]["id"]`` / ``encrypted["eme"]``) and still emit
    exactly one stanza returning its fresh id."""
    omemo = _FakeOmemo(encrypt_result="noxml")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    # Pin the last-sent id directly: the "noxml" fake cannot serve a prior
    # send() through _send_text — only the correction path is under test.
    inst._last_sent_id[DM_BARE] = "prior-id"

    result = _run(inst.edit_message(DM_BARE, "prior-id", "corrected"))

    assert result.success is True, f"edit_message failed: {result.error}"
    assert len(omemo.encrypt_calls) == 1, (
        "the DM correction must be encrypted via omemo.encrypt_message"
    )
    # Double-emission guard: exactly one stanza emitted for the correction.
    assert len(inst.client.sent) == 1, (
        f"the correction must emit exactly one stanza, got {len(inst.client.sent)}"
    )
    stanza = inst.client.sent[-1]
    assert not hasattr(stanza, "xml"), "the fake stanza must NOT expose .xml"
    assert stanza.fields["replace"]["id"] == "prior-id", (
        "the plugin-interface path must set the <replace/> target via "
        f"encrypted[\"replace\"][\"id\"], got {stanza.fields.get('replace')!r}"
    )
    assert stanza.fields["eme"]["namespace"] == "eu.siacs.conversations.axolotl", (
        f"the EME hint namespace must be set via encrypted[\"eme\"], got "
        f"{stanza.fields.get('eme')!r}"
    )
    assert stanza.fields["eme"]["name"] == "OMEMO"
    # The correction still returns its FRESH stanza id and becomes the new
    # last-sent id.
    assert result.message_id == stanza.fields["id"]
    assert result.message_id != "prior-id"
    assert inst._last_sent_id[DM_BARE] == result.message_id


def test_correction_in_plaintext_room_stays_plaintext(adapter_factory, caplog):
    """decision-1: a correction in a MUC room that did NOT opt in stays
    plaintext — a groupchat stanza with the plaintext body and the <replace/>
    target, no OMEMO encryption attempted at all, even though the OMEMO plugin
    is present and would succeed. The once-per-room plaintext warning is not
    repeated by the correction."""
    omemo = _FakeOmemo()
    inst = _make_joined(adapter_factory, {"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    client = inst.client

    with caplog.at_level(logging.WARNING):
        result = _run(inst.send(ROOM, "still working"))
        assert result.success is True, f"initial room send failed: {result.error}"
        last_id = inst._last_sent_id[ROOM]

        result = _run(inst.edit_message(ROOM, last_id, "done"))

    assert result.success is True, f"edit_message failed: {result.error}"
    stanza = client.sent[-1]
    assert stanza.mtype == "groupchat", (
        f"room correction emitted mtype={stanza.mtype!r}; expected 'groupchat'"
    )
    assert str(getattr(stanza.mto, "bare", stanza.mto)) == ROOM
    assert stanza.xml.find(OMEMO2_ENCRYPTED) is None, (
        "room correction was OMEMO-encrypted although the room never opted in "
        "(XMPP_ROOM_OMEMO unset); rooms are plaintext by default"
    )
    assert stanza.fields.get("body") == "done", (
        f"room correction body is not the plaintext text: {stanza.fields.get('body')!r}"
    )
    assert stanza.fields["replace"]["id"] == last_id, (
        "the plaintext correction stanza must carry <replace id=last_id> (XEP-0308)"
    )
    assert omemo.encrypt_calls == [], (
        "no OMEMO encryption may be attempted for a room that did not opt in"
    )
    warnings = _plaintext_warnings(caplog)
    assert len(warnings) == 1, (
        "expected exactly ONE plaintext warning for the room across the send "
        f"and the correction (once per room), got {len(warnings)}: "
        f"{[r.getMessage() for r in warnings]}"
    )


def test_correction_in_optin_room_is_encrypted(adapter_factory):
    """decision-1 opt-in: with XMPP_ROOM_OMEMO=true and working OMEMO, the room
    correction is encrypted — the stanza carries an OMEMO <encrypted> payload
    with the <replace/> element re-attached after encryption."""
    omemo = _FakeOmemo()
    inst = _make_joined(
        adapter_factory,
        {"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
        omemo=omemo,
    )
    client = inst.client

    result = _run(inst.send(ROOM, "still working"))
    assert result.success is True, f"initial opt-in room send failed: {result.error}"
    last_id = inst._last_sent_id[ROOM]
    assert len(client.sent) == 1, (
        "the initial opt-in room send must emit exactly one stanza"
    )

    result = _run(inst.edit_message(ROOM, last_id, "done"))

    assert result.success is True, f"edit_message failed: {result.error}"
    stanza = client.sent[-1]
    assert stanza.mtype == "groupchat"
    assert stanza.xml.find(OMEMO2_ENCRYPTED) is not None, (
        "with XMPP_ROOM_OMEMO=true and working OMEMO the room correction must "
        "carry an <encrypted> element"
    )
    replace_el = stanza.xml.find(CORRECT_REPLACE)
    assert replace_el is not None and replace_el.get("id") == last_id, (
        "the encrypted room correction must re-attach <replace/> targeting the "
        f"original id {last_id}"
    )
    # Double-emission guard: the correction must emit EXACTLY ONE stanza —
    # a msg.send() after encrypted.send() would append a second one here.
    assert len(client.sent) == 2, (
        "the encrypted opt-in room correction must emit exactly one stanza, "
        f"got {len(client.sent)}"
    )


def test_correction_in_optin_room_fails_closed(adapter_factory):
    """decision-1 opt-in fail-closed: with XMPP_ROOM_OMEMO=true and OMEMO
    encryption failing, the room correction is WITHHELD — SendResult(
    success=False) with an error set and zero stanzas emitted, never a silent
    plaintext fallback."""
    omemo = _FakeOmemo(encrypt_result="raise")
    inst = _make_joined(
        adapter_factory,
        {"XMPP_OMEMO_ENABLED": "true", "XMPP_ROOM_OMEMO": "true"},
        omemo=omemo,
    )
    client = inst.client
    # Pin the last-sent id directly: with failing OMEMO a fresh send() would
    # itself fail closed, so simulate a message sent before the key problem.
    inst._last_sent_id[ROOM] = "prior-id"

    result = _run(inst.edit_message(ROOM, "prior-id", "corrected"))

    assert result.success is False, (
        "with XMPP_ROOM_OMEMO=true and failing OMEMO the room correction must "
        f"fail closed, got success=True (error={result.error!r})"
    )
    assert result.error, "fail-closed room correction must set SendResult.error"
    assert len(omemo.encrypt_calls) == 1, (
        "the opted-in room correction must attempt OMEMO encryption"
    )
    assert client.sent == [], (
        "fail-closed violation: stanzas were emitted in clear after the OMEMO "
        f"failure: {[(s.mtype, s.fields.get('body')) for s in client.sent]}"
    )


def test_correction_refuses_non_last_id_before_encryption(adapter_factory):
    """XEP-0308 only corrects the immediately previous message: a target that
    is not the chat's last-sent id is refused BEFORE any OMEMO encryption or
    stanza emission (the gateway falls back to a fresh send)."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    inst._last_sent_id[DM_BARE] = "last-sent-id"

    result = _run(inst.edit_message(DM_BARE, "some-older-id", "corrected text"))

    assert result.success is False
    assert result.error == "not the last message"
    assert omemo.encrypt_calls == [], (
        "a refused correction must not attempt OMEMO encryption"
    )
    assert inst.client.sent == [], "a refused correction must not emit a stanza"
