---
id: TASK-11
title: >-
  test: MUC coverage (join, groupchat routing, mention gating, room authz,
  plaintext policy)
status: Done
assignee: []
created_date: '2026-12-19T16:19:00Z'
updated_date: '2026-12-19T16:59:00Z'
labels:
  - backend
  - test
dependencies:
  - TASK-7
  - TASK-8
  - TASK-9
priority: medium
type: task
ordinal: 11000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Extend the venv-guarded test suite (tests/ use FakeConfig + monkeypatched _get_scoped_secret + Platform._add_pseudo_member("xmpp") + asyncio.run; venv-guarded modules skip under system python) with MUC coverage for TASK-7 (join, groupchat routing), TASK-8 (mention gating, bot loop) and TASK-9 (room authz, plaintext policy). The system-python suite must stay green with only skips added. Type is task (backlog config has no test type); nature carried by the test label.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 New MUC tests pass under .venv pytest (join, groupchat routing, mention gating, room authz, plaintext policy)
- [x] #2 System-python pytest run stays green and shows only skips added
- [x] #3 ruff is clean
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Evidence: commit 0216f89 on main (test: MUC extra coverage + fix edit_message mtype for rooms). tests/test_muc_extra.py adds 6 tests (join only allowed rooms, get_chat_info room vs DM, voice/image to room use groupchat, edit_message to room, plugin.yaml declares all room env, mention case-insensitive). adapter.py fix: edit_message now uses mtype=groupchat for tracked rooms - the failing test exposed a real misrouting of XEP-0308 corrections to MUC bare JIDs. Verification re-run by planner: .venv pytest 93 passed; system python3 24 passed + 9 skipped; ruff check clean (All checks passed).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed after 0216f89 landed on main; all 3 ACs verified: new MUC tests pass under .venv pytest (93 passed), system-python suite green with only skips added (24 passed, 9 skipped), ruff clean.
<!-- SECTION:FINAL_SUMMARY:END -->
