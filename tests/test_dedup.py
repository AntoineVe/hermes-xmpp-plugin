"""RED regression tests for backlog TASK-6 (inbound stanza dedup on XMPP replay).

Current defect (adapter.py ``XMPPAdapter._on_message``, ~line 1858): the handler
has NO deduplication. A replayed inbound stanza — same sender + same stanza id,
e.g. a MAM replay after reconnect or a carbon copy — is processed twice:
``await self.handle_message(event)`` (~line 2145) runs once per delivery, so the
agent answers the same message twice.

These tests pin the EXPECTED fixed behavior against the planned fix (the
production change is a separate mission; adapter.py must NOT be modified here):

* ``XMPPAdapter.__init__`` sets ``self._dedup = MessageDeduplicator(ttl_seconds=600)``
  (attribute name MUST be exactly ``_dedup``: the gateway runner's reconnect path
  calls ``carry_inbound_dedup(predecessor, adapter)``
  (gateway/run_adapters.py:873, run_adapters_recovery.py:565), which absorbs every
  same-named ``MessageDeduplicator`` attribute from the replaced instance);
* in ``_on_message``, right after the self-message check, the stanza id
  (``msg.get("id")`` or XEP-0359 origin-id) is combined with the sender bare JID
  into ``dedup_key = f"{sender_bare}|{stanza_id}"`` and
  ``if self._dedup.is_duplicate(dedup_key): log + return`` runs BEFORE any
  OMEMO/auth/media work;
* a stanza without any id yields an empty dedup key, and
  ``MessageDeduplicator.is_duplicate("")`` is always False, so id-less messages
  are never deduplicated.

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
from gateway.platforms.helpers import MessageDeduplicator, carry_inbound_dedup
from slixmpp.stanza import Message

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

SENDER_FULL = "alice@example.com/home"
SENDER_BARE = "alice@example.com"


def _run(coro):
    """Run a coroutine on a fresh event loop (no pytest-asyncio in the .venv)."""
    return asyncio.run(coro)


class FakeConfig:
    """Minimal stand-in for the gateway PlatformConfig (only ``extra`` is read)."""

    extra = {}


def _secret_lut():
    """Replacement for ``adapter._get_scoped_secret``: no secrets configured,
    allow-all-users on, OMEMO off (the instance ``_omemo_plugin`` is also
    stubbed to None, so no OMEMO work can happen either way)."""

    def _fake(name, *args, **kwargs):
        if name == "XMPP_ALLOW_ALL_USERS":
            return "true"
        if name == "XMPP_OMEMO_ENABLED":
            return "false"
        return None

    return _fake


class _Recorder:
    """Async stand-in for ``handle_message`` recording every inbound event."""

    def __init__(self):
        self.events = []

    async def __call__(self, event):
        self.events.append(event)


def _make_message(stanza_id, body="hello", sender=SENDER_FULL):
    """Build a real slixmpp Message stanza (plaintext chat, no OMEMO payload)."""
    msg = Message()
    msg["type"] = "chat"
    msg["from"] = sender
    msg["body"] = body
    if stanza_id:
        msg["id"] = stanza_id
    return msg


@pytest.fixture
def adapter_factory(monkeypatch):
    """Build XMPPAdapter instances offline: fake config, no secrets, no OMEMO.

    Closes the httpx client each __init__ creates so tests do not leak them.
    """
    created = []

    def _make():
        monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut())
        inst = adapter.XMPPAdapter(FakeConfig())
        monkeypatch.setattr(inst, "_omemo_plugin", lambda: None)
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


def test_duplicate_stanza_id_dropped(adapter_factory, monkeypatch):
    """A replayed stanza (same sender + same stanza id, e.g. MAM replay after
    reconnect or a carbon copy) must be processed exactly ONCE.

    RED today: _on_message has no dedup, so handle_message runs twice.
    """
    inst = adapter_factory()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)
    msg = _make_message("m1")

    async def _replay():
        await inst._on_message(msg)
        await inst._on_message(msg)  # identical replay: same sender, same id

    _run(_replay())
    assert len(recorder.events) == 1, (
        "replayed stanza (same sender + same stanza id) was processed "
        f"{len(recorder.events)} times; expected exactly 1 (inbound dedup missing)"
    )


def test_distinct_ids_both_processed(adapter_factory, monkeypatch):
    """Pin: two messages with DIFFERENT stanza ids from the same sender must
    both be processed (dedup must not over-drop)."""
    inst = adapter_factory()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    async def _two():
        await inst._on_message(_make_message("m1"))
        await inst._on_message(_make_message("m2"))

    _run(_two())
    assert len(recorder.events) == 2


def test_dedup_ttl_is_600(adapter_factory):
    """The adapter must expose ``self._dedup`` (exact name: the runner's
    carry_inbound_dedup absorbs same-named MessageDeduplicator attributes on
    reconnect) with a 600-second TTL."""
    inst = adapter_factory()
    dedup = getattr(inst, "_dedup", None)
    assert dedup is not None, (
        "XMPPAdapter has no _dedup attribute; expected "
        "self._dedup = MessageDeduplicator(ttl_seconds=600) in __init__"
    )
    assert isinstance(dedup, MessageDeduplicator)
    assert getattr(dedup, "_ttl", None) == 600, (
        f"expected dedup TTL of 600s, got {getattr(dedup, '_ttl', None)!r}"
    )


def test_carry_inbound_dedup_absorbs_predecessor(adapter_factory):
    """Pin the reconnect handover: the gateway runner rebuilds the adapter on
    reconnect and calls carry_inbound_dedup(predecessor, new_adapter), which
    absorbs every same-named MessageDeduplicator attribute. A stanza id seen
    by the OLD instance must therefore already be known to the NEW instance,
    so a post-reconnect MAM replay is dropped instead of answered twice."""
    old = adapter_factory()
    new = adapter_factory()
    old_dedup = getattr(old, "_dedup", None)
    new_dedup = getattr(new, "_dedup", None)
    assert old_dedup is not None and new_dedup is not None, (
        "both adapters must expose _dedup for the reconnect handover"
    )
    key = f"{SENDER_BARE}|m1"
    assert old_dedup.is_duplicate(key) is False  # first sighting: admitted + cached

    carry_inbound_dedup(old, new)

    assert new_dedup.contains(key) is True, (
        "carry_inbound_dedup did not absorb the predecessor's _dedup cache "
        "(attribute name must be exactly _dedup)"
    )
    assert new_dedup.is_duplicate(key) is True


def test_no_id_not_deduped(adapter_factory, monkeypatch):
    """Pin: a stanza with no id (and no XEP-0359 origin-id) yields an empty
    dedup key, and MessageDeduplicator.is_duplicate("") is always False —
    id-less messages must never be dropped as duplicates."""
    inst = adapter_factory()
    recorder = _Recorder()
    monkeypatch.setattr(inst, "handle_message", recorder)

    async def _two_idless():
        await inst._on_message(_make_message(None))
        await inst._on_message(_make_message(None))

    _run(_two_idless())
    assert len(recorder.events) == 2
