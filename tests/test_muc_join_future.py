"""Regression tests for backlog TASK-12/TASK-13 (await the MUC join).

Production state (adapter.py ``_join_muc_rooms``): the join is performed
with slixmpp 1.18's ``join_muc_wait()`` — a coroutine the adapter awaits
DIRECTLY (TASK-13 replaced the deprecated ``join_muc()``, which returned
an ``asyncio.Future`` via ``ensure_future(join_muc_wait(...))`` and could
resurface ~300s later as "Task exception was never retrieved" when
dropped). Each room join is bounded by a per-room timeout read from
``XMPP_MUC_JOIN_TIMEOUT`` (default 300s, float; invalid values log a
warning and fall back to 300).

Pinned EXPECTED contract:

* AC1: ``muc.join_muc_wait()`` is awaited inside ``_join_muc_rooms``; a
  room enters ``self._muc_rooms`` only after its join resolved
  successfully, and the "joined MUC room" success log is emitted only
  after that resolution.
* AC2: on join failure (``asyncio.TimeoutError`` / ``PresenceError``) a
  warning is logged, the room is NOT added to ``_muc_rooms`` and no
  joined-MUC-room success log is emitted for it.
* AC3: the join exception is caught and logged inside
  ``_join_muc_rooms`` — it never propagates and, the coroutine being
  awaited directly, no Future is left dangling to resurface as
  "Task/Future exception was never retrieved".
* AC4: one room's join failure does not block the other configured rooms.
* AC5: this module covers success, failure, timeout and multi-room
  scenarios, plus the TASK-13 timeout pass-through and invalid-value
  fallback — unparseable ("abc"), non-positive ("-5") and non-finite
  ("nan"/"inf") values warn and fall back to 300, while empty/None and
  entirely absent ``XMPP_MUC_JOIN_TIMEOUT`` fall back silently.
* AC6: with no rooms configured, ``_join_muc_rooms`` returns before
  parsing the timeout, so an invalid ``XMPP_MUC_JOIN_TIMEOUT`` emits no
  warning; when the xep_0045 plugin lacks ``join_muc_wait``, the room is
  tracked for routing without any join call (plugin-unavailable
  fallback).

The fakes below mirror slixmpp 1.18: ``join_muc_wait()`` is an
``async def`` coroutine the adapter awaits; each call records the join
and then awaits a controllable ``asyncio.Future`` that the test resolves
(join succeeded) or fails (TimeoutError / PresenceError) explicitly.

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
from slixmpp.exceptions import PresenceError
from slixmpp.stanza import Presence as PresenceStanza

# The core Platform enum only resolves plugin platforms dynamically
# (Platform._missing_) for bundled or runtime-registered plugins; "xmpp" is
# neither inside the test process, so create the same pseudo-member the
# platform registry would create when the plugin is enabled at runtime.
if "xmpp" not in Platform._value2member_map_:
    Platform._add_pseudo_member("xmpp")

ROOM1 = "room1@conference.example.com"
ROOM2 = "room2@conference.example.com"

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


def _new_pending_future():
    """A not-yet-resolved Future on the currently running loop."""
    return asyncio.get_running_loop().create_future()


def _new_resolved_future():
    """An already-resolved Future (join succeeds immediately)."""
    fut = _new_pending_future()
    fut.set_result(None)
    return fut


def _presence_error(text):
    """A real slixmpp PresenceError built from an error Presence stanza
    (PresenceError takes the stanza, not a plain message string)."""
    pres = PresenceStanza()
    pres["type"] = "error"
    pres["error"]["condition"] = "item-not-found"
    pres["error"]["text"] = text
    pres["error"]["type"] = "cancel"
    return PresenceError(pres)


class _RecordingJoinFuture(asyncio.Future):
    """Future stand-in for the join wait that records whether it was ever
    awaited (``__await__`` entered) — proof the adapter awaited the whole
    ``join_muc_wait()`` coroutine chain."""

    def __init__(self):
        super().__init__()
        self.awaited = False

    def __await__(self):
        self.awaited = True
        return super().__await__()


class _FakeMucPlugin:
    """Stand-in for the slixmpp 1.18 xep_0045 (MUC) plugin:

    ``join_muc_wait()`` is an ``async def`` coroutine (the deprecated
    ``join_muc()`` is never called). Each call records the join attempt and
    the kwargs, then awaits a controllable asyncio.Future which the test
    resolves (join succeeded) or fails (TimeoutError/PresenceError)
    explicitly — exactly the seam the adapter must await.
    """

    def __init__(self, future_factory=None):
        self.joins = []    # (room, nick) recorded at call time
        self.calls = []    # kwargs recorded per join_muc_wait call, in order
        self.futures = []  # the Future awaited per join_muc_wait call, in order
        self._future_factory = future_factory or _new_pending_future

    async def join_muc_wait(self, room, nick=None, **kwargs):
        self.joins.append((str(room), nick))
        self.calls.append(kwargs)
        fut = self._future_factory()
        self.futures.append(fut)
        return await fut


class _FakeMucPluginNoWait:
    """xep_0045 stand-in WITHOUT ``join_muc_wait`` (TASK-15/F4): only the
    deprecated ``join_muc`` is present, so the adapter must take the
    TASK-7 plugin-unavailable fallback path (track the room, never call
    any join-capable method)."""

    def __init__(self):
        self.join_muc_calls = []  # (args, kwargs) per join_muc call

    def join_muc(self, *args, **kwargs):
        self.join_muc_calls.append((args, kwargs))


class _FakeMucClient:
    """Fake client exposing the controllable xep_0045 plugin."""

    def __init__(self, muc):
        self.muc = muc
        self.plugin = {"xep_0045": muc}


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
        created.append(inst)
        return inst

    yield _make
    for inst in created:
        _run(inst._http.aclose())


async def _drive_joins(inst, muc, outcomes):
    """Run ``_join_muc_rooms()`` as a task and resolve each join Future in
    call order according to ``outcomes`` (None = success, Exception = failure).

    Each Future is resolved as soon as ``join_muc_wait`` has been awaited
    for that room, so this works with the adapter awaiting joins
    sequentially.
    """
    task = asyncio.create_task(inst._join_muc_rooms())
    for index, outcome in enumerate(outcomes):
        for _ in range(100):
            await asyncio.sleep(0)
            if len(muc.futures) > index:
                break
        assert len(muc.futures) > index, (
            f"join_muc_wait was called {len(muc.futures)} time(s), expected at "
            f"least {index + 1} (every configured room must be attempted)"
        )
        fut = muc.futures[index]
        if outcome is None:
            fut.set_result(None)
        else:
            fut.set_exception(outcome)
    try:
        await task
    except Exception:
        # Failure handling (log + swallow vs propagate) is pinned by the
        # per-test assertions, not by this helper.
        pass


def _retrieve_all(muc):
    """Mark every join Future's exception as retrieved so a failure does not
    leak a 'Future exception was never retrieved' warning into unrelated
    tests (the no-propagation contract is pinned separately and deliberately
    in test_join_failure_caught_and_logged_no_propagation)."""
    for fut in muc.futures:
        if fut.done() and not fut.cancelled():
            fut.exception()


def _messages(caplog):
    return [record.getMessage() for record in caplog.records]


def _joined_logged(caplog, room):
    """True when a 'joined MUC room' success log mentions ``room``."""
    return any("joined MUC room" in m and room in m for m in _messages(caplog))


def _failure_logged(caplog, room):
    """True when a WARNING-or-higher log mentions ``room`` and a failure."""
    for record in caplog.records:
        if record.levelno < logging.WARNING:
            continue
        message = record.getMessage()
        if room in message and "fail" in message.lower():
            return True
    return False


def test_join_is_awaited_and_room_tracked_after_success(adapter_factory, caplog):
    """AC1 (success half): ``muc.join_muc_wait()`` must be awaited, and the
    room is tracked once its join resolved successfully.

    The fake's coroutine body only runs when the adapter awaits it, and the
    inner Future's ``__await__`` is only entered when the await chain
    reaches it — so ``fut.awaited`` proves the join was awaited end to end.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPlugin(future_factory=_RecordingJoinFuture)
    inst.client = _FakeMucClient(muc)

    async def _flow():
        task = asyncio.create_task(inst._join_muc_rooms())
        for _ in range(100):
            await asyncio.sleep(0)
            if muc.futures:
                break
        assert muc.futures, "join_muc_wait was never called"
        muc.futures[0].set_result(None)
        await task
        return muc.futures[0]

    with caplog.at_level(logging.INFO):
        fut = _run(_flow())

    assert fut.awaited, (
        "_join_muc_rooms never awaited the join_muc_wait() coroutine (the "
        "inner Future's __await__ was never entered); the join result is "
        "ignored, so a failed join would only resurface later as an "
        "unretrieved exception"
    )
    assert ROOM1 in inst._muc_rooms, (
        f"{ROOM1} must be tracked in _muc_rooms after its join succeeded"
    )
    assert _joined_logged(caplog, ROOM1), (
        "the 'joined MUC room' success log must be emitted once the join "
        "resolved successfully"
    )


def test_no_tracking_or_joined_log_before_join_resolves(adapter_factory, caplog):
    """AC1 (ordering half): while the join is still PENDING,
    ``_join_muc_rooms`` must not have returned, the room must NOT yet be in
    ``_muc_rooms`` and no "joined MUC room" log may be emitted; all three
    happen only after the join resolves successfully.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPlugin()
    inst.client = _FakeMucClient(muc)

    async def _flow():
        task = asyncio.create_task(inst._join_muc_rooms())
        for _ in range(100):
            await asyncio.sleep(0)
            if muc.futures:
                break
        assert muc.futures, "join_muc_wait was never called"
        # --- while the join is still unresolved ---
        assert not task.done(), (
            "_join_muc_rooms() returned while the join was still pending; "
            "the join must be awaited before the room is treated as joined"
        )
        assert ROOM1 not in inst._muc_rooms, (
            f"{ROOM1} was added to _muc_rooms before the join resolved; a "
            "room must be tracked only after its join succeeded"
        )
        assert not _joined_logged(caplog, ROOM1), (
            "'joined MUC room' was logged before the join resolved; the "
            "success log must be emitted only after the join succeeded"
        )
        # --- resolve successfully: tracking and success log now appear ---
        muc.futures[0].set_result(None)
        await task
        assert ROOM1 in inst._muc_rooms
        assert _joined_logged(caplog, ROOM1)

    with caplog.at_level(logging.INFO):
        _run(_flow())


def test_failed_join_not_tracked_no_joined_log_warning_logged(adapter_factory, caplog):
    """AC2: when the join fails (``asyncio.TimeoutError`` — the failure
    slixmpp's ``join_muc_wait`` raises after its timeout; ``PresenceError``
    behaves the same), a warning is logged, the room is NOT added to
    ``_muc_rooms`` and no "joined MUC room" success log is emitted for it.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPlugin()
    inst.client = _FakeMucClient(muc)

    with caplog.at_level(logging.INFO):
        _run(_drive_joins(inst, muc, [asyncio.TimeoutError("join_muc_wait timed out")]))
    _retrieve_all(muc)

    assert ROOM1 not in inst._muc_rooms, (
        f"{ROOM1} is tracked in _muc_rooms even though its join failed "
        "with TimeoutError; only successfully joined rooms may be tracked"
    )
    assert not _joined_logged(caplog, ROOM1), (
        "'joined MUC room' was logged for a room whose join failed; the "
        "success log must only follow a successful join"
    )
    assert _failure_logged(caplog, ROOM1), (
        "no failure warning was logged for the failed join; the awaited "
        "join's exception must be caught and logged (WARNING)"
    )


def test_join_failure_caught_and_logged_no_propagation(adapter_factory, caplog):
    """AC3 (adapted for TASK-13): ``join_muc_wait()`` is awaited directly,
    so there is no dropped Future whose exception could resurface as
    'Task/Future exception was never retrieved'. Pin instead that the join
    exception is caught inside ``_join_muc_rooms``, logged as a warning,
    and never propagates out of it.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPlugin()
    inst.client = _FakeMucClient(muc)

    async def _flow():
        loop = asyncio.get_running_loop()
        contexts = []
        loop.set_exception_handler(lambda _loop, context: contexts.append(context))
        task = asyncio.create_task(inst._join_muc_rooms())
        for _ in range(100):
            await asyncio.sleep(0)
            if muc.futures:
                break
        assert muc.futures, "join_muc_wait was never called"
        muc.futures[0].set_exception(asyncio.TimeoutError("join_muc_wait timed out"))
        error = None
        try:
            await task
        except Exception as exc:
            error = exc
        for _ in range(5):
            await asyncio.sleep(0)
        return error, contexts

    with caplog.at_level(logging.INFO):
        error, contexts = _run(_flow())

    assert error is None, (
        f"the join exception propagated out of _join_muc_rooms: {error!r}; "
        "it must be caught and logged instead"
    )
    leaked = [c for c in contexts if "never retrieved" in str(c.get("message", ""))]
    assert not leaked, (
        f"an exception resurfaced as 'never retrieved': {leaked}; the "
        "awaited join's failure must be caught and logged"
    )
    assert _failure_logged(caplog, ROOM1), (
        "no failure warning was logged for the failed join; the exception "
        "must be caught and logged (WARNING)"
    )
    assert ROOM1 not in inst._muc_rooms


def test_one_room_join_failure_does_not_block_other_rooms(adapter_factory, caplog):
    """AC4: with two configured rooms, room1's join failing (here with
    ``PresenceError`` — ``asyncio.TimeoutError`` behaves the same) must not
    prevent room2 from being attempted and tracked: room1 is not tracked
    and gets a failure warning, room2 is tracked and gets the success log.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": f"{ROOM1}, {ROOM2}"})
    muc = _FakeMucPlugin()
    inst.client = _FakeMucClient(muc)

    with caplog.at_level(logging.INFO):
        _run(_drive_joins(inst, muc, [_presence_error("room1 join rejected"), None]))
    _retrieve_all(muc)

    assert [room for room, _nick in muc.joins] == [ROOM1, ROOM2], (
        f"every configured room must be attempted, got joins={muc.joins}"
    )
    assert ROOM1 not in inst._muc_rooms, (
        f"{ROOM1} must not be tracked: its join failed"
    )
    assert ROOM2 in inst._muc_rooms, (
        f"{ROOM2} must be tracked: its join resolved successfully "
        "(one room's failure must not block the other rooms)"
    )
    assert _failure_logged(caplog, ROOM1), (
        "a failure warning must be logged for the room whose join failed"
    )
    assert not _joined_logged(caplog, ROOM1), (
        "no 'joined MUC room' success log may be emitted for the failed room"
    )
    assert _joined_logged(caplog, ROOM2), (
        "the 'joined MUC room' success log must be emitted for the room "
        "whose join succeeded"
    )


def test_join_timeout_passed_to_join_muc_wait(adapter_factory):
    """TASK-13: ``XMPP_MUC_JOIN_TIMEOUT=12.5`` (set through the same
    scoped-secret stubbing as the other tests) must reach
    ``join_muc_wait`` as ``timeout=12.5`` (with ``maxstanzas=0``)."""
    inst = adapter_factory(
        {"XMPP_ALLOWED_ROOMS": ROOM1, "XMPP_MUC_JOIN_TIMEOUT": "12.5"}
    )
    muc = _FakeMucPlugin(future_factory=_new_resolved_future)
    inst.client = _FakeMucClient(muc)

    _run(inst._join_muc_rooms())

    assert muc.calls, "join_muc_wait was never called"
    assert muc.calls[0].get("timeout") == 12.5, (
        f"join_muc_wait must receive timeout=12.5, got kwargs={muc.calls[0]}"
    )
    assert muc.calls[0].get("maxstanzas") == 0, (
        f"join_muc_wait must receive maxstanzas=0, got kwargs={muc.calls[0]}"
    )


@pytest.mark.parametrize(
    "raw, expect_warning",
    [
        ("abc", True),   # unparseable
        ("-5", True),    # non-positive
        ("nan", True),   # non-finite
        ("inf", True),   # non-finite
        ("", False),     # empty -> silent default (helper contract)
        (None, False),   # None -> silent default (helper contract)
    ],
)
def test_invalid_join_timeout_falls_back_to_default(
    adapter_factory, caplog, raw, expect_warning
):
    """TASK-13/TASK-15 (F2): invalid ``XMPP_MUC_JOIN_TIMEOUT`` values must
    fall back to the 300s default passed to ``join_muc_wait``. Unparseable,
    non-positive and non-finite ("abc", "-5", "nan", "inf") values log a
    warning; empty/None values fall back silently per the helper contract
    (no warning required for those)."""
    inst = adapter_factory(
        {"XMPP_ALLOWED_ROOMS": ROOM1, "XMPP_MUC_JOIN_TIMEOUT": raw}
    )
    muc = _FakeMucPlugin(future_factory=_new_resolved_future)
    inst.client = _FakeMucClient(muc)

    with caplog.at_level(logging.WARNING):
        _run(inst._join_muc_rooms())

    assert muc.calls, f"join_muc_wait was never called for value {raw!r}"
    assert muc.calls[0].get("timeout") == 300.0, (
        f"invalid XMPP_MUC_JOIN_TIMEOUT={raw!r} must fall back to "
        f"timeout=300.0, got kwargs={muc.calls[0]}"
    )
    warned = any(
        "invalid XMPP_MUC_JOIN_TIMEOUT" in m for m in _messages(caplog)
    )
    if expect_warning:
        assert warned, (
            f"a warning must be logged for invalid XMPP_MUC_JOIN_TIMEOUT="
            f"{raw!r}, got logs={_messages(caplog)}"
        )
    else:
        assert not warned, (
            f"empty/None XMPP_MUC_JOIN_TIMEOUT={raw!r} must fall back "
            f"silently, got logs={_messages(caplog)}"
        )


def test_missing_join_timeout_uses_default(adapter_factory):
    """TASK-15 (F2): when ``XMPP_MUC_JOIN_TIMEOUT`` is entirely absent from
    the scoped secrets, ``join_muc_wait`` must receive the 300.0 default."""
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPlugin(future_factory=_new_resolved_future)
    inst.client = _FakeMucClient(muc)

    _run(inst._join_muc_rooms())

    assert muc.calls, "join_muc_wait was never called"
    assert muc.calls[0].get("timeout") == 300.0, (
        f"absent XMPP_MUC_JOIN_TIMEOUT must yield timeout=300.0, "
        f"got kwargs={muc.calls[0]}"
    )


def test_no_rooms_does_not_parse_join_timeout(adapter_factory, caplog):
    """TASK-16 (F2): with an empty ``XMPP_ALLOWED_ROOMS``,
    ``_join_muc_rooms`` returns before parsing ``XMPP_MUC_JOIN_TIMEOUT``,
    so an invalid value ("abc") must NOT emit any
    "invalid XMPP_MUC_JOIN_TIMEOUT" warning."""
    inst = adapter_factory(
        {"XMPP_ALLOWED_ROOMS": "", "XMPP_MUC_JOIN_TIMEOUT": "abc"}
    )

    with caplog.at_level(logging.WARNING):
        _run(inst._join_muc_rooms())

    assert not any(
        "invalid XMPP_MUC_JOIN_TIMEOUT" in m for m in _messages(caplog)
    ), (
        "no 'invalid XMPP_MUC_JOIN_TIMEOUT' warning may be emitted when no "
        f"room is configured, got logs={_messages(caplog)}"
    )


def test_plugin_without_join_muc_wait_tracks_room_without_join(
    adapter_factory, caplog
):
    """TASK-15 (F4) / TASK-7 fallback: when the xep_0045 plugin has NO
    ``join_muc_wait`` attribute, the room IS added to ``_muc_rooms`` (tracked
    for routing), no join call is recorded on any join-capable method, and
    the plugin-unavailable warning path is logged."""
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPluginNoWait()
    inst.client = _FakeMucClient(muc)

    with caplog.at_level(logging.WARNING):
        _run(inst._join_muc_rooms())

    assert ROOM1 in inst._muc_rooms, (
        f"{ROOM1} must be tracked in _muc_rooms via the TASK-7 "
        "plugin-unavailable fallback even without join_muc_wait"
    )
    assert muc.join_muc_calls == [], (
        f"no join-capable method may be called when join_muc_wait is "
        f"absent, got join_muc calls={muc.join_muc_calls}"
    )
    assert any(
        "plugin unavailable" in m for m in _messages(caplog)
    ), (
        "the plugin-unavailable warning must be logged when the xep_0045 "
        f"plugin lacks join_muc_wait, got logs={_messages(caplog)}"
    )
