"""RED regression tests for backlog TASK-12 (await the MUC join Future).

Current defect (adapter.py ``_join_muc_rooms``, ~lines 634-676 — UNMODIFIED
here; the production fix is a separate mission, this module only adds tests):

* ``muc.join_muc(room_bare, nick)`` (line 669) is called WITHOUT ``await``.
  slixmpp's ``join_muc()`` returns ``asyncio.ensure_future(join_muc_wait(...))``
  (default timeout 300s); the ignored Future resurfaces ~300s later as
  "Task exception was never retrieved" (coro=XEP_0045.join_muc_wait,
  exception=TimeoutError). Source report:
  /home/antoine/tmp/BUG_XMPP_MUC_JOIN_FUTURE_20261220.md
* ``self._muc_rooms.add(room_bare)`` (line 665) runs BEFORE the join result
  is known, so a room whose join will fail is tracked anyway.
* ``logger.info("XMPP: joined MUC room %s as %s", ...)`` (line 070) is
  emitted immediately, before the join actually succeeded (false positive).

Pinned EXPECTED contract (TASK-12 acceptance criteria):

* AC1: the Future returned by ``muc.join_muc()`` is awaited inside
  ``_join_muc_rooms``; a room enters ``self._muc_rooms`` only after its join
  Future resolved successfully, and the "joined MUC room" success log is
  emitted only after that resolution.
* AC2: on join failure (``asyncio.TimeoutError`` / ``PresenceError``) a
  warning is logged, the room is NOT added to ``_muc_rooms`` and no
  joined-MUC-room success log is emitted for it.
* AC3: no "Task/Future exception was never retrieved" for the join Future.
* AC4: one room's join failure does not block the other configured rooms.
* AC5: this module covers success, failure, timeout and multi-room scenarios.

The fakes below mirror slixmpp 1.17/1.18: ``join_muc()`` is a plain
synchronous call, but it RETURNS an ``asyncio.Future`` that only resolves
later (room joined) or fails (TimeoutError / PresenceError). Each test
drives that Future explicitly.

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
import gc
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


class _RecordingJoinFuture(asyncio.Future):
    """Future stand-in for slixmpp's join_muc() result that records whether
    it was ever awaited (``__await__`` entered)."""

    def __init__(self):
        super().__init__()
        self.awaited = False

    def __await__(self):
        self.awaited = True
        return super().__await__()


class _FakeMucPlugin:
    """Stand-in for the slixmpp xep_0045 (MUC) plugin mirroring 1.17/1.18:

    ``join_muc()`` is a synchronous call that records the join attempt and
    RETURNS an asyncio.Future (``ensure_future(join_muc_wait(...))``) which
    the test resolves (join succeeded) or fails (TimeoutError/PresenceError)
    explicitly — exactly the seam the adapter mishandles today.
    """

    def __init__(self, future_factory=None):
        self.joins = []    # (room, nick) recorded at call time
        self.futures = []  # the Future returned per join_muc call, in order
        self._future_factory = future_factory or _new_pending_future

    def join_muc(self, room, nick=None, **kwargs):
        self.joins.append((str(room), nick))
        fut = self._future_factory()
        self.futures.append(fut)
        return fut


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

    Works whether the adapter awaits joins sequentially (fixed behavior) or
    fires them all without awaiting (current defect): each Future is resolved
    as soon as ``join_muc`` has been called for that room.
    """
    task = asyncio.create_task(inst._join_muc_rooms())
    for index, outcome in enumerate(outcomes):
        for _ in range(100):
            await asyncio.sleep(0)
            if len(muc.futures) > index:
                break
        assert len(muc.futures) > index, (
            f"join_muc was called {len(muc.futures)} time(s), expected at "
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
    """Mark every join Future's exception as retrieved so a never-awaited
    Future does not leak a 'Future exception was never retrieved' warning
    into unrelated tests (that leak is pinned separately and deliberately in
    test_no_unretrieved_join_future_exception)."""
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


def test_join_future_is_awaited_and_room_tracked_after_success(adapter_factory, caplog):
    """AC1 (success half): the Future returned by ``muc.join_muc()`` must be
    awaited, and the room is tracked once its join resolved successfully.

    RED today: adapter.py:669 calls ``muc.join_muc(room_bare, nick)`` without
    ``await`` — the returned Future is dropped, so ``fut.awaited`` stays
    False and a real slixmpp join failure would surface only ~300s later as
    "Task exception was never retrieved".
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
        assert muc.futures, "join_muc was never called"
        muc.futures[0].set_result(None)
        await task
        return muc.futures[0]

    with caplog.at_level(logging.INFO):
        fut = _run(_flow())

    assert fut.awaited, (
        "_join_muc_rooms never awaited the Future returned by muc.join_muc() "
        "(adapter.py calls join_muc() without await); the join result is "
        "ignored, so a failed join only resurfaces ~300s later as 'Task "
        "exception was never retrieved'"
    )
    assert ROOM1 in inst._muc_rooms, (
        f"{ROOM1} must be tracked in _muc_rooms after its join succeeded"
    )
    assert _joined_logged(caplog, ROOM1), (
        "the 'joined MUC room' success log must be emitted once the join "
        "Future resolved successfully"
    )


def test_no_tracking_or_joined_log_before_join_future_resolves(adapter_factory, caplog):
    """AC1 (ordering half): while the join Future is still PENDING,
    ``_join_muc_rooms`` must not have returned, the room must NOT yet be in
    ``_muc_rooms`` and no "joined MUC room" log may be emitted; all three
    happen only after the Future resolves successfully.

    RED today: adapter.py adds the room to ``_muc_rooms`` (line 665) and logs
    "joined MUC room" (line 670) synchronously, independent of the join
    result.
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
        assert muc.futures, "join_muc was never called"
        # --- while the join is still unresolved ---
        assert not task.done(), (
            "_join_muc_rooms() returned while the join_muc() Future was still "
            "pending; the join Future must be awaited before the room is "
            "treated as joined"
        )
        assert ROOM1 not in inst._muc_rooms, (
            f"{ROOM1} was added to _muc_rooms before the join Future "
            "resolved; a room must be tracked only after its join succeeded"
        )
        assert not _joined_logged(caplog, ROOM1), (
            "'joined MUC room' was logged before the join Future resolved; "
            "the success log must be emitted only after the join succeeded"
        )
        # --- resolve successfully: tracking and success log now appear ---
        muc.futures[0].set_result(None)
        await task
        assert ROOM1 in inst._muc_rooms
        assert _joined_logged(caplog, ROOM1)

    with caplog.at_level(logging.INFO):
        _run(_flow())


def test_failed_join_not_tracked_no_joined_log_warning_logged(adapter_factory, caplog):
    """AC2: when the join Future fails (``asyncio.TimeoutError`` — the
    failure slixmpp's ``join_muc_wait`` raises after its default 300s
    timeout; ``PresenceError`` behaves the same), a warning is logged, the
    room is NOT added to ``_muc_rooms`` and no "joined MUC room" success log
    is emitted for it.

    RED today: the room is tracked (line 665) and "joined" is logged
    (line 670) regardless of the join result, and no failure warning is
    emitted because the Future is never awaited.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": ROOM1})
    muc = _FakeMucPlugin()
    inst.client = _FakeMucClient(muc)

    with caplog.at_level(logging.INFO):
        _run(_drive_joins(inst, muc, [asyncio.TimeoutError("join_muc_wait timed out")]))
    _retrieve_all(muc)

    assert ROOM1 not in inst._muc_rooms, (
        f"{ROOM1} is tracked in _muc_rooms even though its join Future failed "
        "with TimeoutError; only successfully joined rooms may be tracked"
    )
    assert not _joined_logged(caplog, ROOM1), (
        "'joined MUC room' was logged for a room whose join Future failed; "
        "the success log must only follow a successful join"
    )
    assert _failure_logged(caplog, ROOM1), (
        "no failure warning was logged for the failed join; the awaited "
        "Future's exception must be caught and logged (WARNING)"
    )


def test_no_unretrieved_join_future_exception(adapter_factory):
    """AC3: a failed join Future must not end up reported as 'Future/Task
    exception was never retrieved' — the adapter must await it (thereby
    retrieving the exception) instead of dropping it.

    RED today: adapter.py drops the Future returned by ``join_muc()``; once
    garbage collected, the event loop reports 'Future exception was never
    retrieved' (in production slixmpp wraps ``join_muc_wait`` in a Task,
    hence the 'Task exception was never retrieved' seen ~300s after startup
    in the bug report).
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
        assert muc.futures, "join_muc was never called"
        fut = muc.futures[0]
        fut.set_exception(asyncio.TimeoutError("join_muc_wait timed out"))
        try:
            await task
        except Exception:
            pass
        # Drop every reference so a never-awaited Future is collected inside
        # this loop and its __del__ reports the unretrieved exception.
        muc.futures.clear()
        del fut
        gc.collect()
        for _ in range(5):
            await asyncio.sleep(0)
        return contexts

    contexts = _run(_flow())
    leaked = [c for c in contexts if "never retrieved" in str(c.get("message", ""))]
    assert not leaked, (
        "the join Future's exception was never retrieved: "
        f"{leaked}; _join_muc_rooms must await the Future returned by "
        "muc.join_muc() so failures are caught and logged instead of "
        "resurfacing as 'Task exception was never retrieved'"
    )


def test_one_room_join_failure_does_not_block_other_rooms(adapter_factory, caplog):
    """AC4: with two configured rooms, room1's join Future failing must not
    prevent room2 from being attempted and tracked: room1 is not tracked and
    gets a failure warning, room2 is tracked and gets the success log.

    RED today: both rooms are tracked and both get a 'joined MUC room' log
    regardless of the (ignored) join results, and no failure warning is
    emitted for room1.
    """
    inst = adapter_factory({"XMPP_ALLOWED_ROOMS": f"{ROOM1}, {ROOM2}"})
    muc = _FakeMucPlugin()
    inst.client = _FakeMucClient(muc)

    with caplog.at_level(logging.INFO):
        _run(_drive_joins(inst, muc, [asyncio.TimeoutError("room1 join timeout"), None]))
    _retrieve_all(muc)

    assert [room for room, _nick in muc.joins] == [ROOM1, ROOM2], (
        f"every configured room must be attempted, got joins={muc.joins}"
    )
    assert ROOM1 not in inst._muc_rooms, (
        f"{ROOM1} must not be tracked: its join Future failed"
    )
    assert ROOM2 in inst._muc_rooms, (
        f"{ROOM2} must be tracked: its join Future resolved successfully "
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
