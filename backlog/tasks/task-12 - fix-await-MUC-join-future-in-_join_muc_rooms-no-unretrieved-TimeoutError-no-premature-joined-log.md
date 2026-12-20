---
id: TASK-12
title: >-
  fix: await MUC join future in _join_muc_rooms (no unretrieved TimeoutError, no
  premature joined log)
status: Done
assignee: []
created_date: '2026-12-20T11:56:00Z'
updated_date: '2026-12-20T12:08:00Z'
labels:
  - bug
dependencies: []
priority: high
type: bug
ordinal: 12000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In adapter.py _join_muc_rooms (~lines 634-677), muc.join_muc(room_bare, nick) at line 669 is called WITHOUT await. slixmpp 1.17.0 join_muc() returns asyncio.ensure_future(join_muc_wait(...)) with default timeout=300s. WHY this is a bug: (1) each configured room raises an unretrieved TimeoutError (Task exception was never retrieved, coro=XEP_0045.join_muc_wait) exactly 300s after startup; (2) the room is added to self._muc_rooms before the join result is known; (3) the log joined MUC room is emitted before the join actually succeeded (false positive). Fix direction: await the future inside try/except (asyncio.TimeoutError, PresenceError), only add to _muc_rooms and log success after resolution, continue on failure so other rooms are still attempted. Single atomic fix+test PR. Source report: /home/antoine/tmp/BUG_XMPP_MUC_JOIN_FUTURE_20261220.md. Refs: doc-1 (Diagnostic conformite plugin XMPP vs Hermes Agent v1.0.7), decision-1 (OMEMO policy in MUC rooms).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The join_muc future is awaited inside _join_muc_rooms before a room is marked as joined: self._muc_rooms only contains rooms whose join actually resolved successfully.
- [x] #2 On join failure (asyncio.TimeoutError or PresenceError), a warning is logged, the room is NOT added to self._muc_rooms, and no joined-MUC-room success log is emitted for it.
- [x] #3 No Task exception was never retrieved error appears for coro=XEP_0045.join_muc_wait in logs (verified with configured rooms well past the 300s default timeout).
- [x] #4 One room join failure does not block other rooms: every room in XMPP_ALLOWED_ROOMS is still attempted.
- [x] #5 Tests added for _join_muc_rooms covering success, failure, timeout, and multi-room scenarios; the full test suite passes.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation notes (finalization 2026-12-20):
- adapter.py _join_muc_rooms now awaits muc.join_muc(room_bare, nick) per room inside try/except handling asyncio.TimeoutError and slixmpp.exceptions.PresenceError.
- On failure: warning logged, room NOT added to self._muc_rooms, no joined success log emitted, loop continues with remaining rooms.
- On success only: self._muc_rooms.add(room_bare) plus info log joined.
- New file tests/test_muc_join_future.py with 5 tests pinning: awaited future and tracking after success; no tracking or joined log before resolution; failure not tracked with warning; no unretrieved Future exception (pins AC3); per-room failure isolation (pins AC4).
- The 4 existing MUC test files had their join_muc stubs changed to return an immediately-resolved asyncio.Future.
- Verification evidence: full suite .venv/bin/python -m pytest tests -q: 98 passed; git diff --check clean; static review APPROVED with 5 non-blocking findings, none applied.
- Source bug report: /home/antoine/tmp/BUG_XMPP_MUC_JOIN_FUTURE_20261220.md.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fix: _join_muc_rooms in adapter.py now awaits the slixmpp join_muc future per room; a room is added to self._muc_rooms and logged as joined only after the join actually resolves, and a failed join (asyncio.TimeoutError or PresenceError) logs a warning and is skipped without blocking other rooms. Tests: new tests/test_muc_join_future.py with 5 tests covering success tracking, no premature tracking or log, failure warning without tracking, no unretrieved Future exception, and per-room isolation; 4 existing MUC test files updated to stub join_muc with an immediately-resolved Future. Verification: full suite 98 passed, git diff --check clean, static review APPROVED (5 non-blocking findings, none applied). Risks or follow-ups: none known.
<!-- SECTION:FINAL_SUMMARY:END -->
