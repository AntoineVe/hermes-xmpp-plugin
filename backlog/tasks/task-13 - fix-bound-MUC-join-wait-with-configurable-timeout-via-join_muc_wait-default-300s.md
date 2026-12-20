---
id: TASK-13
title: >-
  fix: bound MUC join wait with configurable timeout via join_muc_wait (default
  300s)
status: Done
assignee: []
created_date: '2026-12-20T12:38:00Z'
updated_date: '2026-12-20T12:48:00Z'
labels:
  - bug
  - backend
dependencies: []
priority: high
type: bug
ordinal: 13000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY: after TASK-12 (Done, commit 0a89ad5) made _join_muc_rooms await the MUC join future, _join_muc_rooms is awaited inside connect() and the slixmpp join_muc()/join_muc_wait() default timeout is 300s, so one silent room can stall connect() up to 300s per room. Also join_muc is deprecated since slixmpp 1.8.0 in favour of join_muc_wait(timeout=...). User constraint: keep 300 seconds as the DEFAULT connect/join delay, but make it configurable via a NEW environment variable (name FIXED by architect decision: XMPP_MUC_JOIN_TIMEOUT, in seconds, float accepted, default 300.0; see Implementation Notes). Scope: adapter.py + tests + README env var documentation (the README has documented MUC env vars since TASK-10). Non-blocking finding from the static review of the TASK-12 fix. Refs: doc-1, decision-1, TASK-12. Source report: /home/antoine/tmp/BUG_XMPP_MUC_JOIN_FUTURE_20261220.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The MUC join uses slixmpp join_muc_wait with an explicit timeout instead of the deprecated join_muc
- [x] #2 The default join timeout is 300 seconds when the environment variable is unset
- [x] #3 The environment variable value is honored when set (e.g. 30 results in join_muc_wait receiving timeout=30)
- [x] #4 An invalid environment variable value logs a warning and falls back to 300 seconds without crashing at startup
- [x] #5 Tests cover default, explicit, and invalid values, and the full test suite passes
- [x] #6 The README documents the new environment variable alongside the existing MUC env vars (TASK-10 section)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architect decision (binding) for TASK-13: env var name is FIXED as XMPP_MUC_JOIN_TIMEOUT. Unit seconds, float accepted, default 300.0. Read via _get_scoped_secret inside _join_muc_rooms, re-read on each connect like XMPP_ALLOWED_ROOMS and XMPP_MUC_NICK. Invalid value (unparsable, NaN or inf, or non-positive) means logger.warning plus fallback to 300.0, never a startup exception. New helper _parse_positive_float(value, default=300.0) next to _parse_bool (around line 60). Call becomes await muc.join_muc_wait(room_bare, nick, maxstanzas=0, timeout set to the parsed value), keeping the existing except for asyncio.TimeoutError and PresenceError. hasattr guards switch from join_muc to join_muc_wait. Per-room timeout, no global budget. Tests: migrate the fakes in 5 test files to async def join_muc_wait, add 2 tests (env 12.5 honored; invalid value means warning plus 300.0 fallback). README env table plus MUC section line. TASK-12 semantics preserved (track and log only after success). No formal ADR: architect judged it a reversible operational knob.

Delivery (commit b05f227, VERIFIED by orchestrator):
- adapter.py: new helper _parse_positive_float(value, default=300.0) at line 72 next to _parse_bool; invalid, NaN, inf or non-positive values log a warning (lines 87/92) and fall back to 300.0, never raise.
- _join_muc_rooms reads XMPP_MUC_JOIN_TIMEOUT via _get_scoped_secret on each connect (lines 679-680); call is await muc.join_muc_wait(room_bare, nick, maxstanzas=0, timeout=join_timeout) at lines 713-715; except (asyncio.TimeoutError, PresenceError) unchanged; hasattr guards now check join_muc_wait (lines 692, 702); no bare join_muc( call sites remain. TASK-12 semantics preserved (room tracked and joined log only after success).
- 5 test files migrated to async join_muc_wait fakes; tests/test_muc_join_future.py now has 7 tests (5 behavioral + timeout pass-through + invalid fallback).
- README.md documents XMPP_MUC_JOIN_TIMEOUT in the env table (line 150) and the MUC section (line 186).
Verification (re-run during finalization):
- Full suite: 100 passed in 11.73s.
- tests/test_muc_join_future.py: 7 passed, including test_join_timeout_passed_to_join_muc_wait (env 12.5 gives timeout=12.5 asserted) and test_invalid_join_timeout_falls_back_to_default (warning captured via caplog plus timeout=300.0 asserted).
- Scope: exactly 7 files changed; git diff --check clean.
- Static review: APPROVED, 0 blocking findings; 5 non-blocking findings reported to orchestrator, not applied.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Bounded the MUC join wait with a configurable per-room timeout. _join_muc_rooms now awaits slixmpp join_muc_wait with an explicit timeout parsed from the new XMPP_MUC_JOIN_TIMEOUT env var (seconds, float, default 300.0) via the new _parse_positive_float helper; invalid, NaN, inf or non-positive values log a warning and fall back to 300.0 without raising, so one silent room can no longer stall connect() up to 300s per room and the deprecated join_muc is no longer called. TASK-12 semantics preserved (track and log only after join success). Verified at finalization: full suite 100 passed, tests/test_muc_join_future.py 7 passed (12.5 pass-through and invalid-value 300.0 fallback included), README env table and MUC section document the new variable. Delivered as commit b05f227, scope exactly 7 files, git diff --check clean. Follow-up: 5 non-blocking static-review findings reported to the orchestrator, not applied.
<!-- SECTION:FINAL_SUMMARY:END -->
