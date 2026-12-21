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
* successive corrections of the same message ALL target the ORIGINAL id in
  ``<replace/>`` (XEP-0308 §4 rules; PR #9 review comment 1622, blocking 1):
  the caller may pass the original id — what the hermes-agent gateway keeps
  across edits — or the previous correction's fresh id
  (``SendResult.message_id`` chaining), both resolving to the original while
  the message is still the chat's last-sent stanza; each correction stanza
  carries a FRESH id returned in ``SendResult.message_id``;
* the last-message check is re-validated after the OMEMO encryption await and
  before any emission or state update, so a send interleaved in the same chat
  during encryption makes the correction abort with "not the last message"
  and nothing obsolete is emitted (PR #9 review comment 1622, blocking 2);
* an OMEMO-encrypted correction never leaks the correction text into the
  outer plaintext body: the real slixmpp-omemo ``encrypt_message`` clears the
  stanza payload and sets a generic fallback body, and the test fake mirrors
  that behavior (PR #9 review comment 1622, non-blocking);
* a fragmented send records EACH chunk's stanza id in ``_last_sent_id`` (and
  invalidates any open correction chain) only AFTER the chunk is successfully
  enqueued (send() returned), never at creation — a chunk that is never sent
  never overwrites the previous last-sent id, a mid-loop failure leaves the
  id of the last chunk actually enqueued, and concurrent sends are ordered by
  enqueue, not creation (PR #9 last blocking finding, round 5, superseding
  the eager-at-creation recording of review comment 1625);
* a media send (``_send_media_stanza``) records its stanza id in
  ``_last_sent_id`` (and invalidates any open correction chain) only AFTER
  the stanza is successfully enqueued, never at creation — a media send that
  fails before enqueueing preserves the previous last-sent id (PR #9 round 5,
  superseding the eager recording of reviewer r5 N1);
* the OMEMO requirement is re-evaluated immediately before emission: a DM
  that becomes OMEMO-required while the correction's encryption await is
  parked never receives a plaintext correction — the fallback is refused
  fail-closed when encryption failed or produced no stanza, while a
  successful encryption still emits the correction encrypted (PR #9 review
  comment 1625, blocking 2).

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
import logging
import math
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

# Generic outer body the real slixmpp-omemo encrypt_message sets on the
# encrypted stanza (xep_0384.py: ``encrypted_message["body"] =
# self.fallback_message`` after ``.clear()``ing the payload): the plaintext
# content never survives encryption in the outer body.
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


class _FakeStanza:
    """Stand-in for an outbound slixmpp Message stanza: records fields/send().

    Combines the two existing harness stanza fakes: ``__getitem__``
    auto-vivifies missing keys as dicts (tests/test_muc_extra.py) so nested
    plugin interfaces like ``msg["replace"]["id"]`` work, and it exposes
    ``set_to`` / ``set_from`` plus an ``xml`` element (tests/test_muc_omemo.py)
    because the OMEMO branch of ``_send_text`` / ``edit_message`` calls them.
    Root ``id``, ``<body/>``, and namespaced ``<replace/>`` are mirrored onto
    ``self.xml`` so pre-encryption XML matches what slixmpp builds.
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

    def __setitem__(self, key, value):
        if key == "replace" and isinstance(value, dict):
            value = _ReplaceField(self, value)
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

    def __getitem__(self, key):
        if key == "replace":
            current = self.fields.get("replace")
            if not isinstance(current, _ReplaceField):
                current = _ReplaceField(self, current if isinstance(current, dict) else None)
                self.fields["replace"] = current
            return current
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
    * ``"encrypted"`` (default): mirror the real slixmpp-omemo
      ``encrypt_message`` (xep_0384.py) — clear the stanza payload (wiping
      ``<body/>`` and any ``<replace/>``), set the generic fallback body, and
      append an OMEMO-2 ``<encrypted/>`` element; the stanza id (an
      attribute, not payload) survives, like the real library copying the
      message id. The plaintext content must NOT remain in the outer body.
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
        # Mirror the real slixmpp-omemo encrypt_message (xep_0384.py): it
        # returns an independent COPY of the stanza with its payload cleared
        # (wiping <body/> and any <replace/>) while keeping the root envelope
        # attributes (such as id), sets a GENERIC fallback body, and appends
        # the OMEMO <encrypted/> element. The input ``msg`` is left untouched.
        encrypted = type(msg)(msg._client, msg.mto, msg.mtype)
        encrypted.to = msg.to
        encrypted.from_ = msg.from_
        encrypted.xml = ET.Element(msg.xml.tag, dict(msg.xml.attrib))
        if "id" in msg.fields:
            encrypted["id"] = msg.fields["id"]
        encrypted["body"] = OMEMO_FALLBACK_BODY
        encrypted.xml.append(ET.Element("{urn:xmpp:omemo:2}encrypted"))
        return encrypted, []


class _GatedOmemo(_FakeOmemo):
    """OMEMO fake whose encryption of a CORRECTION stanza parks on an
    ``asyncio.Event`` gate (PR #9 review comment 1622, blocking 2 concurrency
    test). Fresh sends (no ``replace`` field on the stanza) encrypt
    immediately, so an interleaved send can complete while the correction is
    parked inside the encryption await."""

    def __init__(self):
        super().__init__(encrypt_result="encrypted")
        self.gate = asyncio.Event()
        self.correction_entered = asyncio.Event()

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        if msg.fields.get("replace"):
            # Park the correction's encryption until the test opens the gate.
            self.correction_entered.set()
            await self.gate.wait()
        return await super().encrypt_message(
            msg, recipient_jids=recipient_jids, identifier=identifier
        )


class _ChunkGateOmemo(_FakeOmemo):
    """OMEMO fake parking the encryption of FRESH send chunks (stanzas WITHOUT
    a ``replace`` field) on an ``asyncio.Event`` gate, while corrections
    (which carry ``replace``) encrypt immediately — the inverse of
    ``_GatedOmemo``. Lets a test park a fragmented ``_send_text`` mid-loop
    (chunk created, NOT yet enqueued, encryption awaited) and attempt a
    correction while the send is still in flight (PR #9 round 5 enqueue-time
    semantics test). The gate starts OPEN so initial sends pass through.
    """

    def __init__(self):
        super().__init__(encrypt_result="encrypted")
        self.gate = asyncio.Event()
        self.gate.set()
        self.chunk_entered = asyncio.Event()

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        if not msg.fields.get("replace"):
            self.chunk_entered.set()
            await self.gate.wait()
        return await super().encrypt_message(
            msg, recipient_jids=recipient_jids, identifier=identifier
        )


class _MediaGateOmemo(_FakeOmemo):
    """OMEMO fake parking the encryption of MEDIA stanzas (stanzas carrying a
    XEP-0066 ``jabber:x:oob`` element, attached by ``_attach_oob_url``) on an
    ``asyncio.Event`` gate, while text sends and corrections (no OOB element)
    encrypt immediately. Lets a test park a media send mid-flow (stanza
    created, NOT yet enqueued, encryption awaited) and attempt a correction
    while the send is still in flight (PR #9 round 5 enqueue-time semantics
    test). The gate starts OPEN so initial sends pass through.
    """

    def __init__(self):
        super().__init__(encrypt_result="encrypted")
        self.gate = asyncio.Event()
        self.gate.set()
        self.media_entered = asyncio.Event()

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        if msg.xml.find("{jabber:x:oob}x") is not None:
            self.media_entered.set()
            await self.gate.wait()
        return await super().encrypt_message(
            msg, recipient_jids=recipient_jids, identifier=identifier
        )


class _FirstSendGateOmemo(_FakeOmemo):
    """OMEMO fake that, once ARMED, parks the encryption of the NEXT fresh
    send stanza (no ``replace`` field) on an ``asyncio.Event`` gate; everything
    else encrypts immediately. Lets a test create stanza A (parked, not yet
    enqueued), then create and fully enqueue stanza B, then release A — so the
    ENQUEUE order is the inverse of the CREATION order (PR #9 round 5
    concurrency test: the recorded ``_last_sent_id`` must follow the enqueue
    order, not the creation order). The gate starts OPEN so initial sends pass
    through.
    """

    def __init__(self):
        super().__init__(encrypt_result="encrypted")
        self.gate = asyncio.Event()
        self.gate.set()
        self.armed = False
        self.first_entered = asyncio.Event()

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        if self.armed and not msg.fields.get("replace"):
            self.armed = False
            self.first_entered.set()
            await self.gate.wait()
        return await super().encrypt_message(
            msg, recipient_jids=recipient_jids, identifier=identifier
        )


class _MidLoopFailOmemo(_FakeOmemo):
    """OMEMO fake that, once ARMED, lets the NEXT fresh-chunk encryption
    (stanza WITHOUT a ``replace`` field) through and raises on the one AFTER
    it. Injects a mid-loop failure into a fragmented ``_send_text``: the first
    chunk is already enqueued, the failing chunk never is (PR #9 round 5
    failure-preservation test).
    """

    def __init__(self):
        super().__init__(encrypt_result="encrypted")
        self.armed = False
        self._fresh_seen = 0

    async def encrypt_message(self, msg, recipient_jids=None, identifier=None):
        if self.armed and not msg.fields.get("replace"):
            self._fresh_seen += 1
            if self._fresh_seen >= 2:
                self.armed = False
                raise RuntimeError("mid-loop encryption boom")
        return await super().encrypt_message(
            msg, recipient_jids=recipient_jids, identifier=identifier
        )


class _SendBoomStanza(_FakeStanza):
    """Stanza stand-in whose ``send()`` raises: the stanza is created but never
    enqueued (PR #9 round 5 failure-preservation test)."""

    def send(self):
        raise RuntimeError("send boom")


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


def _assert_encrypted_correction(stanza, expected_target_id, clear_text, *, label="correction"):
    """Assert common wire invariants on an OMEMO-encrypted XEP-0308 correction."""
    assert stanza.xml.find(OMEMO2_ENCRYPTED) is not None, (
        f"the encrypted {label} must carry an <encrypted> payload"
    )
    replaces = stanza.xml.findall(CORRECT_REPLACE)
    assert len(replaces) == 1, (
        f"the encrypted {label} must carry exactly one namespaced <replace/> "
        f"element, got {len(replaces)}"
    )
    direct_replaces = stanza.xml.findall("{urn:xmpp:message-correct:0}replace")
    assert direct_replaces == replaces, (
        f"the encrypted {label} <replace/> must be a direct child of <message>, "
        f"got {len(direct_replaces)} direct vs {len(replaces)} total"
    )
    assert replaces[0].get("id") == expected_target_id, (
        f"the encrypted {label} <replace/> must target the original id "
        f"{expected_target_id}, got {replaces[0].get('id')!r}"
    )
    root_id = stanza.xml.get("id")
    assert root_id and root_id == stanza.fields.get("id"), (
        f"the encrypted {label} must carry matching root XML id and field id, "
        f"got xml id={root_id!r}, field id={stanza.fields.get('id')!r}"
    )
    assert root_id != expected_target_id, (
        f"the encrypted {label} must carry a fresh root id distinct from "
        f"{expected_target_id!r}"
    )
    outer_body = stanza.fields.get("body") or ""
    assert clear_text not in outer_body, (
        f"the outer body of the encrypted {label} leaked the correction text: "
        f"{outer_body!r}"
    )
    xml_text = ET.tostring(stanza.xml, encoding="unicode")
    assert clear_text not in xml_text, (
        f"the serialized XML of the encrypted {label} leaked the correction text: "
        f"{xml_text!r}"
    )


def test_correction_in_omemo_dm_is_encrypted(adapter_factory):
    """A XEP-0308 correction in an OMEMO-active DM goes out through the OMEMO
    path (decision-1: same outgoing path as normal messages): the emitted
    stanza carries an OMEMO ``<encrypted/>`` payload, the ``<replace/>``
    element re-attached after encryption (encrypt_message clears it) targeting
    the original id, and the XEP-0380 EME hint. The correction returns its
    FRESH stanza id in ``SendResult.message_id``; successive corrections keep
    targeting the ORIGINAL id (XEP-0308 §4, PR #9 review comment 1622), and
    the outer plaintext body never contains the correction text."""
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
    _assert_encrypted_correction(stanza, last_id, "done", label="DM correction")
    assert stanza.xml.find(EME_ENCRYPTION) is not None, (
        "the encrypted correction must carry the XEP-0380 EME hint (same as "
        "_send_text)"
    )
    # The correction returns its FRESH stanza id in SendResult.message_id and
    # becomes the new last-sent stanza; every <replace/> keeps targeting the
    # ORIGINAL id (XEP-0308 §4).
    new_id = stanza.fields["id"]
    assert result.message_id == new_id, (
        f"edit_message must return the correction's own stanza id {new_id}, "
        f"got {result.message_id!r}"
    )
    assert result.message_id != last_id
    assert inst._last_sent_id[DM_BARE] == new_id
    # Copy independence: encrypt_message returns a distinct stanza copy with
    # its payload cleared, leaving the pre-encryption input message untouched.
    pre_encrypt_msg = omemo.encrypt_calls[-1]["msg"]
    assert stanza is not pre_encrypt_msg, (
        "encrypt_message must return an independent stanza copy"
    )
    assert stanza.xml is not pre_encrypt_msg.xml, (
        "the encrypted stanza must not share .xml with the pre-encryption input"
    )
    assert stanza.fields is not pre_encrypt_msg.fields, (
        "the encrypted stanza must not share .fields with the pre-encryption input"
    )
    assert pre_encrypt_msg.sent is False, (
        "the pre-encryption input stanza must not be marked sent"
    )
    assert pre_encrypt_msg.xml.get("id") == new_id, (
        "the fresh root id must be retained on both the input and encrypted copy"
    )
    assert pre_encrypt_msg.xml.find(OMEMO2_ENCRYPTED) is None, (
        "the pre-encryption input stanza must not gain <encrypted/>"
    )
    pre_replaces = pre_encrypt_msg.xml.findall(CORRECT_REPLACE)
    assert len(pre_replaces) == 1 and pre_replaces[0].get("id") == last_id, (
        "the pre-encryption input stanza must retain its original <replace/> XML"
    )
    pre_body = pre_encrypt_msg.xml.find("body")
    assert pre_body is not None and pre_body.text == "done", (
        "the pre-encryption input stanza must retain its original body XML, "
        f"got {pre_body.text if pre_body is not None else None!r}"
    )
    # Double-emission guard: the correction must emit EXACTLY ONE stanza —
    # a msg.send() after encrypted.send() would append a second one here.
    assert len(inst.client.sent) == 2, (
        "the encrypted DM correction must emit exactly one stanza, got "
        f"{len(inst.client.sent)}"
    )

    # Successive corrections keep targeting the ORIGINAL id (XEP-0308 §4; PR #9
    # review comment 1622, blocking 1). The hermes-agent gateway keeps the
    # original id across edits, so a chained edit passes last_id again.
    chained = _run(inst.edit_message(DM_BARE, last_id, "final answer"))
    assert chained.success is True, f"chained edit failed: {chained.error}"
    chained_stanza = inst.client.sent[-1]
    _assert_encrypted_correction(
        chained_stanza, last_id, "final answer", label="chained DM correction"
    )
    assert chained_stanza.fields["id"] != new_id, (
        "each correction stanza must carry a FRESH id"
    )
    assert chained.message_id == chained_stanza.fields["id"]
    assert len(inst.client.sent) == 3, (
        "the chained correction must emit exactly one additional stanza, got "
        f"{len(inst.client.sent)}"
    )

    # A caller chaining on the previous correction's FRESH id
    # (SendResult.message_id) resolves to the same original target.
    chained2 = _run(inst.edit_message(DM_BARE, chained.message_id, "final answer v2"))
    assert chained2.success is True, f"second chained edit failed: {chained2.error}"
    _assert_encrypted_correction(
        inst.client.sent[-1],
        last_id,
        "final answer v2",
        label="second chained DM correction",
    )
    assert len(inst.client.sent) == 4, (
        "the second chained correction must emit exactly one additional stanza, "
        f"got {len(inst.client.sent)}"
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
    _assert_encrypted_correction(stanza, last_id, "done", label="opt-in room correction")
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


def test_successive_corrections_target_original_id(adapter_factory):
    """XEP-0308 §4 rules (PR #9 review comment 1622, blocking 1): successive
    corrections of the same message ALL target the ORIGINAL id in
    ``<replace/>``, while each correction stanza carries a FRESH id. The
    hermes-agent gateway keeps the original id across edits, so three
    ``edit_message`` calls with the same original id must all succeed, each
    emitting exactly one stanza whose ``<replace/>`` points at the original
    id, with ``_last_sent_id`` tracking the latest correction's fresh id."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)

    result = _run(inst.send(DM_BARE, "still working"))
    assert result.success is True, f"initial send failed: {result.error}"
    original_id = inst._last_sent_id[DM_BARE]

    fresh_ids = []
    for i, text in enumerate(["edit 1", "edit 2", "edit 3"], start=1):
        result = _run(inst.edit_message(DM_BARE, original_id, text))
        assert result.success is True, f"correction {i} failed: {result.error}"
        stanza = inst.client.sent[-1]
        _assert_encrypted_correction(stanza, original_id, text, label=f"correction {i}")
        fresh_id = stanza.fields["id"]
        assert fresh_id not in fresh_ids, f"correction {i} reused a stanza id"
        assert result.message_id == fresh_id
        # _last_sent_id tracks the fresh id of the latest correction stanza.
        assert inst._last_sent_id[DM_BARE] == fresh_id
        fresh_ids.append(fresh_id)

    # Exactly one stanza per correction, on top of the initial send.
    assert len(inst.client.sent) == 4, (
        f"expected 1 send + 3 corrections, got {len(inst.client.sent)} stanzas"
    )
    # The chain is still alive: a 4th correction with the original id succeeds.
    result = _run(inst.edit_message(DM_BARE, original_id, "edit 4"))
    assert result.success is True, f"4th correction failed: {result.error}"
    _assert_encrypted_correction(
        inst.client.sent[-1], original_id, "edit 4", label="4th correction"
    )


def test_correction_aborted_when_send_interleaves_during_encryption(adapter_factory):
    """PR #9 review comment 1622, blocking 2: the last-message check must be
    re-validated AFTER the OMEMO encryption await and before any emission or
    state update. While the correction's encryption is parked on a gate, a
    fresh send in the SAME chat completes; when the gate opens the correction
    must be REFUSED ("not the last message"), nothing obsolete may be emitted,
    and ``_last_sent_id`` must reflect the newest message."""
    omemo = _GatedOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)

    async def scenario():
        result = await inst.send(DM_BARE, "still working")
        assert result.success is True, f"initial send failed: {result.error}"
        original_id = inst._last_sent_id[DM_BARE]
        assert len(inst.client.sent) == 1

        correction = asyncio.create_task(
            inst.edit_message(DM_BARE, original_id, "done")
        )
        # Wait until the correction's encryption is parked on the gate.
        await asyncio.wait_for(omemo.correction_entered.wait(), timeout=5)

        # Interleave a fresh send in the SAME chat while the correction is
        # parked: it encrypts immediately (no replace field) and completes.
        newer = await inst.send(DM_BARE, "a newer message")
        assert newer.success is True, f"interleaved send failed: {newer.error}"
        newer_id = inst._last_sent_id[DM_BARE]
        assert newer_id != original_id
        assert len(inst.client.sent) == 2

        # Release the correction's encryption: the post-encryption
        # re-validation must now refuse it — the target is no longer last.
        omemo.gate.set()
        result = await correction
        return result, newer_id

    result, newer_id = _run(scenario())

    assert result.success is False, (
        f"the obsolete correction must be refused, got success=True "
        f"(message_id={result.message_id!r})"
    )
    assert result.error == "not the last message"
    # Nothing obsolete was emitted: only the initial send and the interleaved
    # fresh send are on the wire.
    assert len(inst.client.sent) == 2, (
        "an obsolete correction stanza was emitted: "
        f"{len(inst.client.sent)} stanzas on the wire"
    )
    # State reflects the newest message, not the aborted correction.
    assert inst._last_sent_id[DM_BARE] == newer_id


def test_fragmented_send_records_id_at_enqueue_not_creation(adapter_factory):
    """PR #9 last blocking finding (round 5): ``_send_text`` must record EACH
    chunk's stanza id in ``_last_sent_id`` (and invalidate any open correction
    chain) only AFTER the chunk is successfully ENQUEUED (send() returned),
    not at stanza creation. While a fragmented send is parked mid-loop (first
    chunk created but not yet enqueued), the pre-fragmentation message is
    still the last ENQUEUED stanza: ``_last_sent_id`` is unchanged and a
    correction targeting it is still ALLOWED. Once the chunks are enqueued,
    the recorded id is the last chunk actually enqueued and the correction
    chain is invalidated."""
    omemo = _ChunkGateOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    # Fragmented-send length; the expected wire-stanza count below derives
    # from it via adapter._WIRE_CHUNK_SIZE (reviewer r7 F5: no hard-coded
    # stanza count coupled to the current chunk size).
    frag_len = 4500

    async def scenario():
        result = await inst.send(DM_BARE, "still working")
        assert result.success is True, f"initial send failed: {result.error}"
        original_id = inst._last_sent_id[DM_BARE]
        assert len(inst.client.sent) == 1

        # Close the gate: fresh chunks now park inside their encryption await.
        omemo.gate.clear()
        omemo.chunk_entered.clear()
        fragmented = asyncio.create_task(inst.send(DM_BARE, "y" * frag_len))
        # Chunk 1 is created and parked in encryption: the fragmented send is
        # mid-loop and chunk 1 is NOT yet enqueued.
        await asyncio.wait_for(omemo.chunk_entered.wait(), timeout=5)
        mid_loop_last_id = inst._last_sent_id[DM_BARE]
        sent_mid_loop = len(inst.client.sent)

        # The correction targets the pre-fragmentation message, which is still
        # the last ENQUEUED stanza: it must be ALLOWED now (creation alone does
        # not invalidate it).
        correction = await inst.edit_message(DM_BARE, original_id, "done")

        # Release the fragmented send so it can complete.
        omemo.gate.set()
        frag_result = await fragmented
        return correction, mid_loop_last_id, sent_mid_loop, original_id, frag_result

    correction, mid_loop_last_id, sent_mid_loop, original_id, frag_result = _run(scenario())

    # Enqueue-time recording: while chunk 1 was only created (parked in
    # encryption), the recorded id still pointed at the previous message.
    assert mid_loop_last_id == original_id, (
        "a chunk that is created but not yet enqueued must NOT overwrite "
        f"_last_sent_id, got {mid_loop_last_id!r} (expected {original_id!r})"
    )
    assert sent_mid_loop == 1, (
        f"chunk 1 must not be on the wire yet while parked, got {sent_mid_loop} stanzas"
    )
    # The correction of the still-last-enqueued message is allowed and emitted.
    assert correction.success is True, (
        "the correction must be allowed while no newer stanza is enqueued, "
        f"got refused: {correction.error!r}"
    )
    # The fragmented send then completes normally: initial send + correction +
    # one stanza per wire chunk (chunk count derived from
    # adapter._WIRE_CHUNK_SIZE, reviewer r7 F5).
    assert frag_result.success is True, f"fragmented send failed: {frag_result.error}"
    expected_chunks = math.ceil(frag_len / adapter._WIRE_CHUNK_SIZE)
    assert len(inst.client.sent) == 2 + expected_chunks, (
        f"expected 1 initial + 1 correction + {expected_chunks} chunk stanzas, "
        f"got {len(inst.client.sent)}"
    )
    # The recorded id is the LAST chunk actually enqueued, and the correction
    # chain opened by the mid-loop correction was invalidated at enqueue time.
    assert inst._last_sent_id[DM_BARE] == inst.client.sent[-1].fields["id"]
    assert DM_BARE not in inst._correction_root
    assert DM_BARE not in inst._correction_fresh_id

    # A further correction of the pre-fragmentation message is now refused:
    # newer chunks have been enqueued since.
    refused = _run(inst.edit_message(DM_BARE, original_id, "again"))
    assert refused.success is False
    assert refused.error == "not the last message"


def test_fragmented_send_failure_preserves_last_enqueued_id(adapter_factory):
    """PR #9 last blocking finding (round 5, error case): a fragmented send
    that FAILS must never overwrite ``_last_sent_id`` with the id of a stanza
    that was never enqueued. (1) If the first chunk's encryption raises
    (fail-closed DM), nothing is enqueued and the previous id is PRESERVED —
    the previous message stays correctable. (2) If the loop fails after
    chunk 1 was enqueued, the recorded id is chunk 1's — the last chunk
    ACTUALLY enqueued — not the failed chunk's."""
    # (1) Failure BEFORE any enqueue: previous id preserved.
    omemo = _FakeOmemo(encrypt_result="raise")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)
    # Pin the last-sent id directly: with failing OMEMO a fresh send() would
    # itself fail closed, so simulate a message sent before the key problem.
    inst._last_sent_id[DM_BARE] = "prior-id"

    result = _run(inst.send(DM_BARE, "z" * 4500))
    assert result.success is False, "the failing-OMEMO send must fail closed"
    assert inst.client.sent == [], (
        "no chunk may reach the wire when the first chunk's encryption fails"
    )
    assert inst._last_sent_id[DM_BARE] == "prior-id", (
        "a send that fails before enqueueing must PRESERVE the previous "
        f"_last_sent_id, got {inst._last_sent_id[DM_BARE]!r}"
    )

    # The previous message is still the last ENQUEUED stanza: a correction
    # targeting it is still allowed.
    omemo.encrypt_result = "encrypted"
    correction = _run(inst.edit_message(DM_BARE, "prior-id", "done"))
    assert correction.success is True, (
        "the correction of the preserved last-enqueued id must be allowed, "
        f"got {correction.error!r}"
    )
    assert len(inst.client.sent) == 1, (
        "the allowed correction must emit exactly one stanza"
    )

    # (2) Mid-loop failure AFTER chunk 1 was enqueued: the recorded id is the
    # last chunk actually enqueued.
    omemo2 = _MidLoopFailOmemo()
    inst2 = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo2)
    inst2.client = _FakeClient()
    inst2._omemo_chats.add(DM_BARE)

    baseline = _run(inst2.send(DM_BARE, "baseline"))
    assert baseline.success is True, f"baseline send failed: {baseline.error}"
    baseline_id = inst2._last_sent_id[DM_BARE]

    omemo2.armed = True  # chunk 1 encrypts through, chunk 2 raises
    frag = _run(inst2.send(DM_BARE, "y" * 4500))
    assert frag.success is False, "the mid-loop-failing send must fail closed"
    # Chunk 1 WAS enqueued before the failure; chunks 2+ never were.
    assert len(inst2.client.sent) == 2, (
        f"expected baseline + chunk 1 on the wire, got {len(inst2.client.sent)} stanzas"
    )
    chunk1_id = inst2.client.sent[-1].fields["id"]
    assert chunk1_id != baseline_id
    assert inst2._last_sent_id[DM_BARE] == chunk1_id, (
        "the recorded id must be the last chunk ACTUALLY enqueued (chunk 1), "
        f"got {inst2._last_sent_id[DM_BARE]!r}"
    )

    # The pre-send message is no longer correctable...
    refused = _run(inst2.edit_message(DM_BARE, baseline_id, "done"))
    assert refused.success is False
    assert refused.error == "not the last message"
    # ...but chunk 1, still the last enqueued stanza, is.
    allowed = _run(inst2.edit_message(DM_BARE, chunk1_id, "done"))
    assert allowed.success is True, (
        f"the correction of the last enqueued chunk must be allowed, got {allowed.error!r}"
    )


def test_correction_refused_when_dm_becomes_omemo_required_during_encryption(adapter_factory):
    """PR #9 review comment 1625, blocking 2 (decision-1 fail-closed): the OMEMO
    requirement decided at entry may be STALE at emission time. A DM that
    becomes OMEMO-required while the correction's encryption await is parked
    must NEVER receive a plaintext correction: when encryption produces no
    stanza, the correction is REFUSED (SendResult(success=False), error set,
    nothing on the wire) instead of falling back to plaintext."""
    omemo = _GatedOmemo()
    omemo.encrypt_result = "none"  # no encrypted stanza once the gate opens
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    # The DM is NOT OMEMO-active at entry.

    async def scenario():
        # Initial send: opportunistic OMEMO produces no stanza -> plaintext
        # fallback, allowed because OMEMO is not required for this DM yet.
        result = await inst.send(DM_BARE, "still working")
        assert result.success is True, f"initial send failed: {result.error}"
        original_id = inst._last_sent_id[DM_BARE]
        assert len(inst.client.sent) == 1

        correction = asyncio.create_task(
            inst.edit_message(DM_BARE, original_id, "done")
        )
        await asyncio.wait_for(omemo.correction_entered.wait(), timeout=5)

        # During the parked encryption await the chat becomes OMEMO-active.
        inst._omemo_chats.add(DM_BARE)
        omemo.gate.set()
        return await correction

    result = _run(scenario())

    assert result.success is False, (
        "a correction must be refused when the DM became OMEMO-required during "
        "the encryption await and encryption produced no stanza, got "
        f"success=True (message_id={result.message_id!r})"
    )
    assert result.error and "OMEMO" in result.error, (
        f"the refusal must set an OMEMO error, got {result.error!r}"
    )
    # Nothing plaintext on the wire: only the initial send was emitted.
    assert len(inst.client.sent) == 1, (
        "fail-closed violation: a plaintext correction reached the wire after "
        "the DM became OMEMO-required: "
        f"{[(s.mtype, s.fields.get('body')) for s in inst.client.sent]}"
    )


def test_correction_encrypted_when_dm_becomes_omemo_required_during_encryption(adapter_factory):
    """PR #9 review comment 1625, blocking 2 (inverse safe case): the DM becomes
    OMEMO-required during the parked encryption await but encryption SUCCEEDS
    -> the correction is emitted ENCRYPTED (never plaintext, never
    over-refused). Together with the required-at-entry + encryption-success
    case pinned by test_correction_in_omemo_dm_is_encrypted, this pins that
    the fail-closed revalidation only refuses the PLAINTEXT fallback."""
    omemo = _GatedOmemo()  # encrypt_result="encrypted"
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()

    async def scenario():
        result = await inst.send(DM_BARE, "still working")
        assert result.success is True, f"initial send failed: {result.error}"
        original_id = inst._last_sent_id[DM_BARE]
        correction = asyncio.create_task(
            inst.edit_message(DM_BARE, original_id, "done")
        )
        await asyncio.wait_for(omemo.correction_entered.wait(), timeout=5)
        inst._omemo_chats.add(DM_BARE)
        omemo.gate.set()
        return await correction, original_id

    result, original_id = _run(scenario())

    assert result.success is True, (
        f"an encrypted correction must not be over-refused: {result.error!r}"
    )
    stanza = inst.client.sent[-1]
    _assert_encrypted_correction(
        stanza, original_id, "done", label="late-required DM correction"
    )
    assert len(inst.client.sent) == 2, (
        f"expected 1 initial send + 1 correction, got {len(inst.client.sent)}"
    )


def test_media_send_records_id_at_enqueue_not_creation(adapter_factory, monkeypatch, tmp_path):
    """PR #9 last blocking finding (round 5): ``_send_media_stanza`` must
    record the media stanza's id in ``_last_sent_id`` (and invalidate any open
    correction chain) only AFTER the stanza is successfully ENQUEUED, not at
    creation. While a media send is parked mid-flow (stanza created but not
    yet enqueued), the pre-media message is still the last ENQUEUED stanza:
    ``_last_sent_id`` is unchanged and a correction targeting it is still
    ALLOWED. Once the media stanza is enqueued, the recorded id is the media
    stanza's and the chain is invalidated."""
    omemo = _MediaGateOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)

    async def _fake_upload(recipient, data, filename, content_type):
        return f"https://example.com/uploads/{filename}"

    # Fake the HTTP-upload slot: no network in tests.
    monkeypatch.setattr(inst, "_upload_media_for_chat", _fake_upload)

    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

    async def scenario():
        result = await inst.send(DM_BARE, "still working")
        assert result.success is True, f"initial send failed: {result.error}"
        original_id = inst._last_sent_id[DM_BARE]
        assert len(inst.client.sent) == 1

        # Close the gate: the media stanza now parks inside its encryption
        # await.
        omemo.gate.clear()
        omemo.media_entered.clear()
        media = asyncio.create_task(inst.send_image_file(DM_BARE, str(image)))
        # The media stanza is created and parked in encryption: the send is
        # mid-flow and the stanza is NOT yet enqueued.
        await asyncio.wait_for(omemo.media_entered.wait(), timeout=5)
        mid_flow_last_id = inst._last_sent_id[DM_BARE]
        sent_mid_flow = len(inst.client.sent)

        # The correction targets the pre-media message, still the last
        # ENQUEUED stanza: it must be ALLOWED now.
        correction = await inst.edit_message(DM_BARE, original_id, "done")

        # Release the media send so it can complete.
        omemo.gate.set()
        media_result = await media
        return correction, mid_flow_last_id, sent_mid_flow, original_id, media_result

    correction, mid_flow_last_id, sent_mid_flow, original_id, media_result = _run(scenario())

    # Enqueue-time recording: while the media stanza was only created (parked
    # in encryption), the recorded id still pointed at the previous message.
    assert mid_flow_last_id == original_id, (
        "a media stanza that is created but not yet enqueued must NOT overwrite "
        f"_last_sent_id, got {mid_flow_last_id!r} (expected {original_id!r})"
    )
    assert sent_mid_flow == 1, (
        f"the media stanza must not be on the wire yet while parked, got {sent_mid_flow} stanzas"
    )
    # The correction of the still-last-enqueued message is allowed and emitted.
    assert correction.success is True, (
        "the correction must be allowed while no newer stanza is enqueued, "
        f"got refused: {correction.error!r}"
    )
    # The media send then completes normally: initial send + correction +
    # media stanza.
    assert media_result.success is True, f"media send failed: {media_result.error}"
    assert len(inst.client.sent) == 3, (
        f"expected 1 initial send + 1 correction + 1 media stanza, got {len(inst.client.sent)}"
    )
    # The recorded id is the media stanza's (enqueued last) and the correction
    # chain opened by the mid-flow correction was invalidated at enqueue time.
    assert inst._last_sent_id[DM_BARE] == inst.client.sent[-1].fields["id"]
    assert DM_BARE not in inst._correction_root
    assert DM_BARE not in inst._correction_fresh_id

    # A further correction of the pre-media message is now refused: the media
    # stanza has been enqueued since.
    refused = _run(inst.edit_message(DM_BARE, original_id, "again"))
    assert refused.success is False
    assert refused.error == "not the last message"


def test_media_send_failure_preserves_last_enqueued_id(adapter_factory, monkeypatch, tmp_path):
    """PR #9 last blocking finding (round 5, error case): a media send whose
    encryption raises (fail-closed DM) fails BEFORE the stanza is enqueued —
    the previous ``_last_sent_id`` must be PRESERVED (a stanza that was never
    sent must not overwrite it), and the previous message stays correctable."""
    omemo = _FakeOmemo(encrypt_result="raise")
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)

    async def _fake_upload(recipient, data, filename, content_type):
        return f"https://example.com/uploads/{filename}"

    monkeypatch.setattr(inst, "_upload_media_for_chat", _fake_upload)
    # Pin the last-sent id directly: with failing OMEMO a fresh send() would
    # itself fail closed, so simulate a message sent before the key problem.
    inst._last_sent_id[DM_BARE] = "prior-id"

    image = tmp_path / "image.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

    # Media send: the stanza is created but its encryption raises -> the send
    # fails closed mid-flow, nothing on the wire.
    result = _run(inst.send_image_file(DM_BARE, str(image)))
    assert result.success is False, "the failing-OMEMO media send must fail closed"
    assert inst.client.sent == [], (
        "no media stanza may reach the wire when its encryption fails"
    )
    assert inst._last_sent_id[DM_BARE] == "prior-id", (
        "a media send that fails before enqueueing must PRESERVE the previous "
        f"_last_sent_id, got {inst._last_sent_id[DM_BARE]!r}"
    )

    # The previous message is still the last ENQUEUED stanza: a correction
    # targeting it is still allowed.
    omemo.encrypt_result = "encrypted"
    correction = _run(inst.edit_message(DM_BARE, "prior-id", "done"))
    assert correction.success is True, (
        "the correction of the preserved last-enqueued id must be allowed, "
        f"got {correction.error!r}"
    )
    assert len(inst.client.sent) == 1, (
        "the allowed correction must emit exactly one stanza"
    )


def test_concurrent_sends_record_last_enqueued_id(adapter_factory):
    """PR #9 last blocking finding (round 5, concurrency): two concurrent
    sends in the SAME chat must leave ``_last_sent_id`` equal to the id of the
    stanza enqueued LAST — ordering by ENQUEUE, not by creation. Stanza A is
    created FIRST but parked inside its encryption await; stanza B is created
    AFTER A yet enqueued FIRST; when A is released it is enqueued LAST and its
    id must be the recorded one (the old creation-time recording left B's id,
    which was never the last enqueued)."""
    omemo = _FirstSendGateOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    inst._omemo_chats.add(DM_BARE)

    async def scenario():
        baseline = await inst.send(DM_BARE, "baseline")
        assert baseline.success is True, f"baseline send failed: {baseline.error}"
        baseline_id = inst._last_sent_id[DM_BARE]

        # Arm the gate and start send A: stanza A is CREATED first but parks
        # inside its encryption await before being enqueued.
        omemo.gate.clear()
        omemo.armed = True
        send_a = asyncio.create_task(inst.send(DM_BARE, "message A"))
        await asyncio.wait_for(omemo.first_entered.wait(), timeout=5)
        # Stanza A exists but is NOT enqueued: the recorded id is unchanged.
        assert inst._last_sent_id[DM_BARE] == baseline_id

        # Send B is created AFTER stanza A but encrypts immediately and is
        # enqueued FIRST.
        result_b = await inst.send(DM_BARE, "message B")
        assert result_b.success is True, f"send B failed: {result_b.error}"
        id_b = inst._last_sent_id[DM_BARE]
        assert id_b != baseline_id

        # Release A: stanza A is enqueued LAST.
        omemo.gate.set()
        result_a = await send_a
        assert result_a.success is True, f"send A failed: {result_a.error}"
        return baseline_id, id_b, result_a.message_id

    baseline_id, id_b, id_a = _run(scenario())

    # Creation order was A then B; enqueue order was B then A. The recorded id
    # must follow the ENQUEUE order: A (enqueued last) wins.
    assert id_a != id_b
    assert id_a != baseline_id
    assert inst._last_sent_id[DM_BARE] == id_a, (
        "the recorded _last_sent_id must be the id of the stanza enqueued "
        f"LAST ({id_a!r}), got {inst._last_sent_id[DM_BARE]!r}"
    )
    assert inst._last_sent_id[DM_BARE] == inst.client.sent[-1].fields["id"]


def test_send_failure_before_enqueue_preserves_last_id(adapter_factory, monkeypatch):
    """PR #9 last blocking finding (round 5, failure preservation): a send
    whose stanza FAILS BEFORE ENQUEUE (here: ``send()`` itself raises on the
    plaintext path) must leave the previous valid ``_last_sent_id`` untouched,
    and a correction of that previous message must still be allowed — it is
    still the last ENQUEUED stanza. The old creation-time recording overwrote
    the valid id with the id of a stanza that was never sent."""
    inst = adapter_factory()  # no OMEMO plugin: plaintext path
    inst.client = _FakeClient()

    result = _run(inst.send(DM_BARE, "still working"))
    assert result.success is True, f"initial send failed: {result.error}"
    original_id = inst._last_sent_id[DM_BARE]
    assert len(inst.client.sent) == 1

    # Make every new stanza's send() raise: created but never enqueued.
    original_make_message = inst.client.make_message
    monkeypatch.setattr(
        inst.client,
        "make_message",
        lambda mto=None, mtype=None: _SendBoomStanza(inst.client, mto, mtype),
    )
    failed = _run(inst.send(DM_BARE, "never enqueued"))
    monkeypatch.setattr(inst.client, "make_message", original_make_message)

    assert failed.success is False, "the booming send must fail"
    assert len(inst.client.sent) == 1, "the failed send must not emit a stanza"
    assert inst._last_sent_id[DM_BARE] == original_id, (
        "a send that fails before enqueueing must PRESERVE the previous valid "
        f"_last_sent_id, got {inst._last_sent_id[DM_BARE]!r} (expected {original_id!r})"
    )

    # The previous message is still the last ENQUEUED stanza: a correction of
    # it must still be allowed.
    correction = _run(inst.edit_message(DM_BARE, original_id, "done"))
    assert correction.success is True, (
        "the correction of the preserved last-enqueued id must be allowed, "
        f"got {correction.error!r}"
    )
    assert len(inst.client.sent) == 2


# ----------------------------------------------------------------------
# OpenCode PR #15 comments 1701/1703 (W2): the edit control bears on the
# TARGETED message, including after a correction — when the target itself
# or any member of its correction chain went out OMEMO-encrypted
# (_omemo_sent_ids), the correction is OMEMO-required even in a chat that
# is NOT in _omemo_chats: encrypted when possible, REFUSED fail-closed
# (no plaintext correction of an OMEMO-protected message) when encryption
# is unavailable or fails.
# ----------------------------------------------------------------------


def test_edit_of_omemo_sent_message_in_plaintext_chat_is_encrypted(adapter_factory):
    """W2 positive: a message that went out OMEMO-encrypted (opportunistic
    DM send, recorded in _omemo_sent_ids) in a chat NOT in _omemo_chats
    requires an ENCRYPTED correction — the target-message protection
    extends the OMEMO requirement beyond the chat-level policy."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    assert DM_BARE not in inst._omemo_chats, "chat-level policy would allow plaintext"

    result = _run(inst.send(DM_BARE, "secret preview"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert target_id in inst._omemo_sent_ids[DM_BARE], (
        "the opportunistic DM send must record its id as OMEMO-protected"
    )
    encrypt_calls_before = len(omemo.encrypt_calls)

    result = _run(inst.edit_message(DM_BARE, target_id, "secret done"))

    assert result.success is True, f"edit_message failed: {result.error}"
    assert len(omemo.encrypt_calls) == encrypt_calls_before + 1, (
        "the correction of an OMEMO-protected target must be encrypted"
    )
    stanza = inst.client.sent[-1]
    _assert_encrypted_correction(
        stanza, target_id, "secret done", label="target-protected correction"
    )


def test_edit_of_omemo_sent_message_fails_closed_without_plugin(
    adapter_factory, monkeypatch
):
    """W2 fail-closed: the OMEMO plugin becomes UNAVAILABLE after the
    target was sent encrypted — the correction of that OMEMO-protected
    message is REFUSED (SendResult(success=False)) and NOTHING is emitted
    in cleartext, even though the chat is not in _omemo_chats. Before W2
    the correction went out plaintext (force_omemo was chat-scoped only)."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    result = _run(inst.send(DM_BARE, "secret preview"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert target_id in inst._omemo_sent_ids[DM_BARE]
    assert DM_BARE not in inst._omemo_chats

    # The OMEMO plugin becomes unavailable (uninstalled / failed to load).
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: None)
    sent_before = len(inst.client.sent)

    result = _run(inst.edit_message(DM_BARE, target_id, "secret done"))

    assert result.success is False, (
        "a correction of an OMEMO-protected target must fail closed when"
        f" encryption is unavailable, got success=True (error={result.error!r})"
    )
    assert result.error
    assert len(inst.client.sent) == sent_before, (
        "fail-closed violation: a plaintext correction of an OMEMO-protected"
        " message was emitted"
    )


def test_edit_of_omemo_sent_message_fails_closed_on_encryption_error(
    adapter_factory, monkeypatch
):
    """W2 fail-closed: encryption FAILS for the correction of an
    OMEMO-protected target in a chat not in _omemo_chats — refused, nothing
    in cleartext (before W2 the failed opportunistic attempt fell back to
    a plaintext correction)."""
    omemo = _FakeOmemo()
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=omemo)
    inst.client = _FakeClient()
    result = _run(inst.send(DM_BARE, "secret preview"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert target_id in inst._omemo_sent_ids[DM_BARE]
    assert DM_BARE not in inst._omemo_chats

    # Encryption now fails (no devices / broken session).
    monkeypatch.setattr(
        inst, "_omemo_plugin", lambda: _FakeOmemo(encrypt_result="raise")
    )
    sent_before = len(inst.client.sent)

    result = _run(inst.edit_message(DM_BARE, target_id, "secret done"))

    assert result.success is False, (
        "a correction of an OMEMO-protected target must fail closed when"
        f" encryption fails, got success=True (error={result.error!r})"
    )
    assert result.error
    assert len(inst.client.sent) == sent_before, (
        "fail-closed violation: a plaintext correction of an OMEMO-protected"
        " message was emitted after the encryption failure"
    )


def test_edit_after_encrypted_correction_fails_closed_without_plugin(
    adapter_factory, monkeypatch
):
    """W2 "including after a correction": a PLAINTEXT root R corrected by
    an ENCRYPTED correction (fresh F) makes the whole chain OMEMO-protected
    — a further edit of R is OMEMO-required and REFUSED fail-closed when
    the plugin is unavailable, even though R itself went out plaintext."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=None)
    inst.client = _FakeClient()
    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    root_id = inst._last_sent_id[DM_BARE]
    assert DM_BARE not in inst._omemo_sent_ids, "the plaintext send records no protection"

    # The plugin becomes available: the first correction encrypts.
    omemo = _FakeOmemo()
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: omemo)
    corrected = _run(inst.edit_message(DM_BARE, root_id, "edited"))
    assert corrected.success is True, f"correction failed: {corrected.error}"
    fresh_id = corrected.message_id
    assert fresh_id in inst._omemo_sent_ids[DM_BARE]
    assert inst._correction_root_of[fresh_id] == root_id

    # The plugin becomes unavailable again: a further edit of the chain
    # must be refused — the chain protection comes from F, not from R.
    monkeypatch.setattr(inst, "_omemo_plugin", lambda: None)
    sent_before = len(inst.client.sent)

    result = _run(inst.edit_message(DM_BARE, root_id, "edited again"))

    assert result.success is False, (
        "an edit of a chain with an encrypted correction must fail closed"
        f" when encryption is unavailable, got success=True (error={result.error!r})"
    )
    assert len(inst.client.sent) == sent_before, (
        "fail-closed violation: a plaintext correction was emitted for a"
        " chain with an OMEMO-encrypted correction"
    )


def test_edit_of_plaintext_sent_message_in_plaintext_chat_still_works(adapter_factory):
    """W2 positive counterpart: a genuinely PLAINTEXT-sent message in a
    plaintext chat (no OMEMO protection recorded) still corrects plaintext
    — the target-message protection must not over-refuse genuine
    cleartext (decision-1 / decision-7)."""
    inst = adapter_factory({"XMPP_OMEMO_ENABLED": "true"}, omemo=None)
    inst.client = _FakeClient()
    result = _run(inst.send(DM_BARE, "hello"))
    assert result.success is True, f"initial send failed: {result.error}"
    target_id = inst._last_sent_id[DM_BARE]
    assert DM_BARE not in inst._omemo_sent_ids
    assert DM_BARE not in inst._omemo_chats

    result = _run(inst.edit_message(DM_BARE, target_id, "edited"))

    assert result.success is True, f"edit_message failed: {result.error}"
    stanza = inst.client.sent[-1]
    replaces = stanza.xml.findall(CORRECT_REPLACE)
    assert len(replaces) == 1 and replaces[0].get("id") == target_id
    assert stanza.fields.get("body") == "edited"
