"""Tests for ``omemo_plugin.py`` storage-path resolution (TASK-3) and the
TASK-38 / ticket #23 device-list reconcile + prune pins (decision-22, see the
section at the bottom of this file).

The path resolution is what these tests pin:
* an explicit ``{"storage_path": ...}`` config wins;
* an empty config falls back to ``plugin_data_dir("xmpp-platform")/"omemo.json"``
  under ``$HERMES_HOME`` (set to a tmp dir via monkeypatch before
  construction; the Hermes core ``get_hermes_home`` reads the env live);
* ``allow_untrusted`` config flag drives ``_allow_untrusted`` / ``_btbv_enabled``.

``JSONFileStorage`` is replaced with a recording stub so no real key store is
touched; the slixmpp ``BasePlugin.__init__`` accepts a falsy ``xmpp`` (it only
skips the ``api`` wrapper), so the plugin is constructed with ``xmpp=None``.

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3, or the CI lint-and-test job which installs
only pytest/ruff/pyyaml) this module skips cleanly.
"""

import asyncio
import json
import logging
from pathlib import Path

import pytest

pytest.importorskip("slixmpp")

try:
    import plugins.plugin_storage  # noqa: F401  (Hermes core, repo .venv only)

    import omemo_plugin
except ImportError as exc:
    pytest.skip(
        f"omemo_plugin/hermes core not importable in this interpreter ({exc}); "
        "run with the repo .venv python (see tests/conftest.py)",
        allow_module_level=True,
    )


class _StorageStub:
    """Recording stand-in for ``omemo_plugin.JSONFileStorage``."""

    instances = []

    def __init__(self, path):
        self.path = Path(path)
        self.sanitize_calls = 0
        _StorageStub.instances.append(self)

    def sanitize_device_lists(self):
        self.sanitize_calls += 1
        return 0


@pytest.fixture
def storage_stub(monkeypatch):
    _StorageStub.instances = []
    monkeypatch.setattr(omemo_plugin, "JSONFileStorage", _StorageStub)
    return _StorageStub


def test_storage_path_config_wins(tmp_path, storage_stub):
    custom = tmp_path / "custom" / "omemo.json"
    plugin = omemo_plugin.HermesOMEMO(None, {"storage_path": str(custom)})
    assert len(storage_stub.instances) == 1
    assert storage_stub.instances[0].path == custom
    assert plugin._storage_path == custom
    # The store is sanitized at construction (repairs dangling device lists).
    assert storage_stub.instances[0].sanitize_calls == 1


def test_storage_path_fallback_plugin_data_dir(tmp_path, monkeypatch, storage_stub):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    plugin = omemo_plugin.HermesOMEMO(None, {})
    expected = tmp_path / "plugin-data" / "xmpp-platform" / "omemo.json"
    assert len(storage_stub.instances) == 1
    assert storage_stub.instances[0].path == expected
    assert plugin._storage_path == expected


def test_allow_untrusted_default_and_config(tmp_path, storage_stub):
    default_plugin = omemo_plugin.HermesOMEMO(None, {"storage_path": str(tmp_path / "a.json")})
    assert default_plugin._allow_untrusted is True
    assert default_plugin._btbv_enabled is True

    strict_plugin = omemo_plugin.HermesOMEMO(
        None, {"storage_path": str(tmp_path / "b.json"), "allow_untrusted": False}
    )
    assert strict_plugin._allow_untrusted is False
    assert strict_plugin._btbv_enabled is False


# ---------------------------------------------------------------------------
# TASK-38 / Gitea ticket #23 — pins for the decision-22 fix ("deleted
# OMEMO device id resurfacing in startup logs"), GREEN on HEAD
# (provenance ticket #23 / decision-22): bugfix of the prune peer
# loop (device id at parts[3], both namespaces) +
# HermesOMEMO.reconcile_device_lists() called from adapter._finish_setup.
#
# Store key layouts (vendored library, read-only):
#   /own_device_id                                 int
#   /devices/{jid}/list                            list[int]
#   /devices/{jid}/{id}/namespaces                 list[str]
#   /devices/{jid}/{id}/active                     dict[str, bool]
#   /{ns}/{jid}/{id}/{attr}                        session keys, ns in
#       (_OLD_NS, _NEW_NS); the device id is parts[3] of the split key
#       (oldmemo/oldmemo.py:1002-1060)
#   /trust/{jid}/{identity_key_b64}                trust decisions
#
# No network: the store is a JSON file under tmp_path and the plugin is
# constructed with xmpp=None, exactly like the path tests above.
# ---------------------------------------------------------------------------

_OLD_NS = "eu.siacs.conversations.axolotl"
_NEW_NS = "urn:xmpp:omemo:2"
OWN_JID = "bot@example.com"
PEER_JID = "peer@example.com"

from slixmpp import JID  # noqa: E402  (after the importorskip guard above)


def _run(coro):
    """Run a coroutine on a fresh event loop (no pytest-asyncio in the .venv)."""
    return asyncio.run(coro)


class _FakeXmpp:
    """Minimal client stand-in: only ``boundjid`` is ever read by the pins."""

    def __init__(self):
        self.boundjid = JID(f"{OWN_JID}/resource")

    def is_connected(self):
        return False


def _make_plugin(tmp_path, data):
    """Construct HermesOMEMO (xmpp=None, no network) over a seeded JSON store.

    Construction runs ``JSONFileStorage.sanitize_device_lists()`` exactly
    like production, so seeds are well-formed (every listed id carries its
    /namespaces key) except in the C1 pin where sanitize is the behavior
    under test. ``plugin.xmpp`` is then pointed at a minimal fake whose
    boundjid is the bot's own JID, so the pins hold whether the own JID is
    detected from the storage (/own_device_id, like prune_stale_sessions'
    own branch) or from the client.
    """
    path = tmp_path / "omemo.json"
    path.write_text(json.dumps(data))
    plugin = omemo_plugin.HermesOMEMO(None, {"storage_path": str(path)})
    plugin.xmpp = _FakeXmpp()
    return plugin


def test_sanitize_device_lists_keeps_namespaced_ids_and_drops_orphans(tmp_path):
    """C1 (TASK-38): sanitize_device_lists behavioral pin — existing
    behavior, never tested before.

    A listed id WITH /devices/{jid}/{id}/namespaces is kept; a listed id
    WITHOUT namespaces is removed from the list and its orphaned per-device
    keys are deleted; per-device keys of ids absent from every list are
    dropped as orphans. Runs at plugin construction, as in production.
    """
    plugin = _make_plugin(tmp_path, {
        f"/devices/{PEER_JID}/list": [111, 222],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True},
        # 222 is listed but has no /namespaces key -> dangling entry.
        f"/devices/{PEER_JID}/222/label": "stale",
        # 333 is in no list -> orphaned per-device keys.
        f"/devices/{PEER_JID}/333/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/333/active": {_OLD_NS: False},
        # Malformed key with len(parts) < 5 (no <attr> component): the
        # orphan sweep must SKIP it without raising (review P3.9b, ticket #23).
        f"/devices/{PEER_JID}/999": "malformed",
    })
    store = plugin._storage._data
    assert store[f"/devices/{PEER_JID}/list"] == [111]
    assert f"/devices/{PEER_JID}/111/namespaces" in store
    assert f"/devices/{PEER_JID}/111/active" in store
    assert f"/devices/{PEER_JID}/222/label" not in store
    assert f"/devices/{PEER_JID}/333/namespaces" not in store
    assert f"/devices/{PEER_JID}/333/active" not in store
    # P3.9b: the malformed len(parts)<5 key is skipped (left untouched)
    # and construction did not raise.
    assert store[f"/devices/{PEER_JID}/999"] == "malformed"


def test_prune_stale_sessions_prunes_unlisted_device_in_both_namespaces(tmp_path):
    """C2 (TASK-38): peer-loop regression pin for the parts[4] bug.

    Session keys live under /{ns}/{jid}/{device_id}/{attr} (vendored
    oldmemo/oldmemo.py:1002-1060), so the device id is parts[3] of the
    split key. The current peer loop reads parts[4] (the attr) ->
    int("session") ValueError -> no-op, and only iterates the oldmemo
    namespace. After the decision-22 fix, sessions of a device NOT in the
    current list are deleted under BOTH namespaces while sessions of a
    LISTED device are kept. Pin GREEN on HEAD (provenance ticket #23 /
    decision-22).
    """
    plugin = _make_plugin(tmp_path, {
        f"/devices/{PEER_JID}/list": [111],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True, _NEW_NS: True},
        # listed device 111: sessions must be kept
        f"/{_OLD_NS}/{PEER_JID}/111/session": {"ratchet": "old-111"},
        f"/{_NEW_NS}/{PEER_JID}/111/session": {"ratchet": "new-111"},
        # unlisted device 222: sessions must be pruned in both namespaces
        f"/{_OLD_NS}/{PEER_JID}/222/session": {"ratchet": "old-222"},
        f"/{_OLD_NS}/{PEER_JID}/222/double_ratchet": {"ratchet": "old-222-dr"},
        f"/{_NEW_NS}/{PEER_JID}/222/session": {"ratchet": "new-222"},
        f"/{_NEW_NS}/{PEER_JID}/222/double_ratchet": {"ratchet": "new-222-dr"},
    })
    _run(plugin.prune_stale_sessions())
    store = plugin._storage._data
    assert f"/{_OLD_NS}/{PEER_JID}/111/session" in store
    assert f"/{_NEW_NS}/{PEER_JID}/111/session" in store
    for key in (
        f"/{_OLD_NS}/{PEER_JID}/222/session",
        f"/{_OLD_NS}/{PEER_JID}/222/double_ratchet",
        f"/{_NEW_NS}/{PEER_JID}/222/session",
        f"/{_NEW_NS}/{PEER_JID}/222/double_ratchet",
    ):
        assert key not in store, f"stale session key survived prune: {key}"


def test_reconcile_device_lists_removes_fully_inactive_peer_device(tmp_path, caplog):
    """C3a (TASK-38): reconcile_device_lists (NEW, decision-22) removes a
    peer device whose explicit /devices/{jid}/{id}/active record is a dict
    with ALL its namespaces False: the id leaves /devices/{jid}/list and
    its per-device keys /devices/{jid}/{id}/* are deleted. Pin GREEN on
    HEAD (provenance ticket #23 / decision-22).
    """
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999],
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{OWN_JID}/999/active": {_OLD_NS: True},
        f"/devices/{PEER_JID}/list": [111, 222],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True, _NEW_NS: True},
        f"/devices/{PEER_JID}/222/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/222/active": {_OLD_NS: False, _NEW_NS: False},
        f"/devices/{PEER_JID}/222/label": "gone from server",
    })
    with caplog.at_level(logging.INFO, logger="omemo_plugin"):
        removed = _run(plugin.reconcile_device_lists())
    store = plugin._storage._data
    # P3.9a (ticket #23): the returned count is the number of device IDs
    # removed from peer lists (1 id here), NOT the number of deleted keys
    # (3 keys here: namespaces, active, label).
    assert removed == 1
    # P3.11 (ticket #23): the routine removal is logged at INFO, never at
    # WARNING (WARNING is reserved for the fail-closed keep on a malformed
    # active record).
    assert any(
        record.levelno == logging.INFO
        and "reconcile removed device" in record.getMessage()
        for record in caplog.records
    )
    assert not any(
        record.levelno == logging.WARNING
        and "reconcile removed device" in record.getMessage()
        for record in caplog.records
    )
    assert store[f"/devices/{PEER_JID}/list"] == [111]
    assert not any(key.startswith(f"/devices/{PEER_JID}/222/") for key in store)
    assert f"/devices/{PEER_JID}/111/namespaces" in store
    assert f"/devices/{PEER_JID}/111/active" in store
    # own JID list untouched
    assert store[f"/devices/{OWN_JID}/list"] == [999]


def test_reconcile_device_lists_keeps_device_with_one_active_namespace(tmp_path):
    """C3b (TASK-38): a multi-namespace peer device with one namespace
    still active is KEPT (fail-closed on any doubt). Pin GREEN on HEAD
    (provenance ticket #23 / decision-22).
    """
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999],
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/list": [111, 222],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True},
        f"/devices/{PEER_JID}/222/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/222/active": {_OLD_NS: False, _NEW_NS: True},
        f"/devices/{PEER_JID}/222/label": "still active on newmemo",
    })
    _run(plugin.reconcile_device_lists())
    store = plugin._storage._data
    assert store[f"/devices/{PEER_JID}/list"] == [111, 222]
    assert f"/devices/{PEER_JID}/222/namespaces" in store
    assert f"/devices/{PEER_JID}/222/active" in store
    assert f"/devices/{PEER_JID}/222/label" in store


def test_reconcile_device_lists_fail_closed_on_missing_or_malformed_active(tmp_path):
    """C3c (TASK-38): fail-closed — a peer id whose active record is absent,
    not a dict, or an EMPTY dict is KEPT, and no exception propagates out of
    reconcile_device_lists. Pin GREEN on HEAD (provenance ticket #23 /
    decision-22).
    """
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999],
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/list": [111, 222, 223, 224],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True},
        # 222: no active record at all -> doubt -> keep
        f"/devices/{PEER_JID}/222/namespaces": [_OLD_NS],
        # 223: active record is not a dict -> doubt -> keep
        f"/devices/{PEER_JID}/223/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/223/active": "yes",
        # 224: active record is an EMPTY dict -> doubt -> keep (P3.9c,
        # ticket #23: the all-False check requires a non-empty dict)
        f"/devices/{PEER_JID}/224/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/224/active": {},
    })
    _run(plugin.reconcile_device_lists())  # must not raise
    store = plugin._storage._data
    assert store[f"/devices/{PEER_JID}/list"] == [111, 222, 223, 224]
    assert f"/devices/{PEER_JID}/222/namespaces" in store
    assert f"/devices/{PEER_JID}/223/namespaces" in store
    assert f"/devices/{PEER_JID}/223/active" in store
    # P3.9c: active == {} (empty dict) -> keep fail-closed.
    assert f"/devices/{PEER_JID}/224/namespaces" in store
    assert f"/devices/{PEER_JID}/224/active" in store


def test_reconcile_device_lists_save_failure_returns_zero_and_warns(
    tmp_path, monkeypatch, caplog
):
    """P3.5 (review, ticket #23): when ``storage._save()`` raises, reconcile
    logs a distinct WARNING (N removals computed but not persisted) and
    returns 0, so callers do not log a false success.
    """
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999],
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/list": [111, 222],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True},
        f"/devices/{PEER_JID}/222/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/222/active": {_OLD_NS: False},
    })

    async def _raising_save():
        raise RuntimeError("disk full")

    monkeypatch.setattr(plugin._storage, "_save", _raising_save)
    with caplog.at_level(logging.WARNING, logger="omemo_plugin"):
        removed = _run(plugin.reconcile_device_lists())
    assert removed == 0
    assert any(
        record.levelno == logging.WARNING
        and "not persisted" in record.getMessage()
        for record in caplog.records
    )


def test_prune_stale_sessions_own_branch_keeps_only_active_own_device(tmp_path):
    """C4a (TASK-38): existing own branch of prune_stale_sessions — the own
    list keeps only the active own id and stale own per-device keys are
    deleted. Pins existing behavior (green on current code).
    """
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999, 888],
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{OWN_JID}/999/active": {_OLD_NS: True},
        f"/devices/{OWN_JID}/888/namespaces": [_OLD_NS],
        f"/devices/{OWN_JID}/888/active": {_OLD_NS: False},
    })
    _run(plugin.prune_stale_sessions())
    store = plugin._storage._data
    assert store[f"/devices/{OWN_JID}/list"] == [999]
    assert f"/devices/{OWN_JID}/999/namespaces" in store
    assert f"/devices/{OWN_JID}/999/active" in store
    assert f"/devices/{OWN_JID}/888/namespaces" not in store
    assert f"/devices/{OWN_JID}/888/active" not in store


def test_reconcile_device_lists_never_touches_own_jid_list(tmp_path):
    """C4b (TASK-38): reconcile NEVER touches the bot's own JID list — not
    even a fully-inactive own id, and not the own active id even when it
    carries an inactive flag. Peer lists are still reconciled in the same
    run. Pin GREEN on HEAD (provenance ticket #23 / decision-22).
    """
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999, 888],
        # own ACTIVE id carrying an inactive flag: must never be deleted
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{OWN_JID}/999/active": {_OLD_NS: False},
        # fully inactive own id: reconcile still must not touch the own list
        f"/devices/{OWN_JID}/888/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{OWN_JID}/888/active": {_OLD_NS: False, _NEW_NS: False},
        f"/devices/{PEER_JID}/list": [111, 222],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True},
        f"/devices/{PEER_JID}/222/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/222/active": {_OLD_NS: False, _NEW_NS: False},
    })
    _run(plugin.reconcile_device_lists())
    store = plugin._storage._data
    # own list and own per-device keys untouched
    assert store[f"/devices/{OWN_JID}/list"] == [999, 888]
    assert f"/devices/{OWN_JID}/999/namespaces" in store
    assert f"/devices/{OWN_JID}/999/active" in store
    assert f"/devices/{OWN_JID}/888/namespaces" in store
    assert f"/devices/{OWN_JID}/888/active" in store
    # peer list reconciled in the same run
    assert store[f"/devices/{PEER_JID}/list"] == [111]
    assert not any(key.startswith(f"/devices/{PEER_JID}/222/") for key in store)


def test_startup_union_resurfaced_device_is_reconciled_then_pruned(tmp_path):
    """C5 (TASK-38): startup union simulation (documented library
    semantics).

    The library stores /devices/{jid}/list = new ∪ old (append-only,
    omemo/session_manager.py:1115) and only marks active[ns]=False
    (:1093-1115) for a server-deleted id, so the deleted id keeps
    resurfacing in the startup WARNINGs of get_device_information().
    Simulate that post-union state, run reconcile + prune, and pin the end
    state: id absent from the list, per-device keys deleted, session keys
    of BOTH namespaces pruned by the fixed prune (the id is no longer
    listed), trust keys untouched, and a re-simulated union
    new ∪ cleaned-list no longer contains the id — so
    get_device_information never sees it at the next boot.

    Note: the adapter calls prune THEN reconcile at boot N (pinned in
    tests/test_adapter_behaviors.py); the fully pruned session state
    pinned here is reached once the fixed prune runs with the id no
    longer listed (this test composes reconcile -> prune; at the real
    second boot the same end state is reached).
    Pin GREEN on HEAD (provenance ticket #23 / decision-22):
    reconcile_device_lists exists and the prune peer loop is fixed.
    """
    deleted_id = 222
    plugin = _make_plugin(tmp_path, {
        "/own_device_id": 999,
        f"/devices/{OWN_JID}/list": [999],
        f"/devices/{OWN_JID}/999/namespaces": [_OLD_NS],
        f"/devices/{OWN_JID}/999/active": {_OLD_NS: True},
        # library union new ∪ old: the server list is [111] but the stored
        # list still contains the server-deleted 222
        f"/devices/{PEER_JID}/list": [111, deleted_id],
        f"/devices/{PEER_JID}/111/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/111/active": {_OLD_NS: True, _NEW_NS: True},
        f"/devices/{PEER_JID}/{deleted_id}/namespaces": [_OLD_NS, _NEW_NS],
        f"/devices/{PEER_JID}/{deleted_id}/active": {_OLD_NS: False, _NEW_NS: False},
        f"/devices/{PEER_JID}/{deleted_id}/label": "deleted on server",
        # stale sessions of the deleted id under both namespaces
        f"/{_OLD_NS}/{PEER_JID}/{deleted_id}/session": {"ratchet": "old-222"},
        f"/{_NEW_NS}/{PEER_JID}/{deleted_id}/session": {"ratchet": "new-222"},
        # sessions of the still-listed device
        f"/{_OLD_NS}/{PEER_JID}/111/session": {"ratchet": "old-111"},
        f"/{_NEW_NS}/{PEER_JID}/111/session": {"ratchet": "new-111"},
        # trust entries must never be touched
        f"/trust/{PEER_JID}/a2V5LWRlbGV0ZWQ": 1,
    })

    async def _startup_passes():
        await plugin.reconcile_device_lists()
        await plugin.prune_stale_sessions()

    _run(_startup_passes())
    store = plugin._storage._data
    # id absent from the list + per-device keys deleted
    assert store[f"/devices/{PEER_JID}/list"] == [111]
    assert not any(
        key.startswith(f"/devices/{PEER_JID}/{deleted_id}/") for key in store
    )
    # session keys of BOTH namespaces pruned
    assert f"/{_OLD_NS}/{PEER_JID}/{deleted_id}/session" not in store
    assert f"/{_NEW_NS}/{PEER_JID}/{deleted_id}/session" not in store
    # listed device untouched
    assert f"/{_OLD_NS}/{PEER_JID}/111/session" in store
    assert f"/{_NEW_NS}/{PEER_JID}/111/session" in store
    assert f"/devices/{PEER_JID}/111/namespaces" in store
    # own list untouched, trust untouched
    assert store[f"/devices/{OWN_JID}/list"] == [999]
    assert f"/trust/{PEER_JID}/a2V5LWRlbGV0ZWQ" in store
    # re-simulate the library union new ∪ cleaned-list: the deleted id can
    # no longer resurface at the next boot
    server_new_list = [111]
    union = set(server_new_list) | set(store[f"/devices/{PEER_JID}/list"])
    assert deleted_id not in union
