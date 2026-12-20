---
id: TASK-9
title: >-
  feat: OMEMO room policy per decision (plaintext rooms, DM-only OMEMO,
  XMPP_ROOM_OMEMO opt-in fail-closed)
status: Done
assignee: []
created_date: '2026-12-19T16:18:00Z'
updated_date: '2026-12-19T16:51:00Z'
labels:
  - backend
  - feature
dependencies:
  - TASK-7
priority: medium
type: feature
ordinal: 9000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implement decision-1 (backlog/decisions/decision-1 - OMEMO-policy-in-MUC-rooms-plaintext-by-default-DM-only-OMEMO.md): MUC rooms are plaintext by default with a warning logged once per room; DM behavior unchanged (OMEMO fail-closed); XMPP_ROOM_OMEMO=true opts a room into OMEMO MUC and fails closed on encryption failure (no silent plaintext fallback). Touches the OMEMO branches of _send_text/send (adapter.py ~811-1000, omemo_plugin.py) and the groupchat inbound path from TASK-7. Declare XMPP_ROOM_OMEMO in plugin.yaml optional_env.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A room send is plaintext by default and a warning is logged once per room
- [x] #2 With XMPP_ROOM_OMEMO=true and failing OMEMO, the send errors and nothing is sent in clear (fail-closed, no silent plaintext)
- [x] #3 DM behavior unchanged: all existing OMEMO DM tests pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Verification evidence (commit ac3baff on main: adapter.py +37/-5, plugin.yaml +8 declaring XMPP_ROOM_OMEMO and XMPP_ALLOW_BOTS, tests/test_muc_omemo.py with 5 new tests):
- .venv pytest: 87 passed; system pytest: 24 passed + 8 skipped; ruff clean; py_compile ok
- LOAD_OK 23 kwargs; hermes plugins validate exit 0 ok=true; hermes plugins doctor --ci exit 0; AUDIT_OK
- Functional ROOM_OMEMO_PROOF_OK: plaintext by default with exactly one warning per room; opt-in XMPP_ROOM_OMEMO=true fail-closed with zero stanzas on error; inbound accounting gated; DM fail-closed unchanged
- Docs note for TASK-10: the warning is emitted on first plaintext room send, not at join
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Implemented decision-1 OMEMO room policy in commit ac3baff (main): MUC rooms are plaintext by default with a single per-room warning; XMPP_ROOM_OMEMO=true opts a room into OMEMO MUC and fails closed on encryption failure (SendResult error, zero stanzas, no silent plaintext fallback); inbound encrypted groupchat decoded best-effort without marking the room as OMEMO unless opted in; DM OMEMO fail-closed behavior unchanged. All 3 acceptance criteria verified: 87 passed (.venv) / 24 passed + 8 skipped (system), ruff clean, validate and doctor --ci exit 0, functional proof ROOM_OMEMO_PROOF_OK.
<!-- SECTION:FINAL_SUMMARY:END -->
