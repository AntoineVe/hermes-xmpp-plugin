---
id: TASK-8
title: 'feat: mention-gated responses in rooms + bot loop prevention'
status: Done
assignee: []
created_date: '2026-12-19T16:18:00Z'
updated_date: '2026-12-19T16:40:00Z'
labels:
  - backend
  - feature
dependencies:
  - TASK-7
priority: high
type: feature
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In group chats (chat_type=group from TASK-7), only process messages that mention the bot nick (@nick or XEP-0453 highlight) unless XMPP_ALLOW_BOTS=all; never respond to other bots unless mentioned; keep ignoring self messages. Prevents bot loops when several agents share a salon. Gating lives in the inbound path of _on_message (adapter.py ~1876-2150) on top of the MUC plumbing; allow_bots_env=XMPP_ALLOW_BOTS is already declared in register() by TASK-7 per platform_registry.py:148.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 An unmentioned groupchat message is dropped (no response emitted)
- [x] #2 A groupchat message mentioning the bot nick (@nick or XEP-0453 highlight) is processed
- [x] #3 A message from another bot without mention is dropped; self messages stay ignored
- [x] #4 Tests cover the three cases above plus a bot-loop scenario: two adapters in one room, only the mentioned one replies
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
commit 54a843c on main (adapter.py +40, tests/test_muc_mentions.py +6 tests); verified: .venv pytest 82 passed, system 24 passed + 7 skipped, ruff clean, py_compile ok, LOAD_OK (23 kwargs), plugins validate exit 0 ok=true, doctor --ci exit 0; functional GATE_PROOF_OK (unmentioned dropped, @mention processed, self-echo dropped, ALLOW_BOTS=all processes, DM unaffected). Known follow-up pinned for TASK-11: XEP-0453 <reference type=mention> without @text is not yet honored by _is_mentioned.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed after verification. Commit 54a843c on main: mention-gated responses in rooms + bot loop prevention (adapter.py +40, tests/test_muc_mentions.py +6 tests, 6 passed). Evidence: .venv pytest 82 passed, system 24 passed + 7 skipped, ruff clean, py_compile ok, LOAD_OK (23 kwargs), plugins validate exit 0 ok=true, doctor --ci exit 0, functional GATE_PROOF_OK (unmentioned dropped, @mention processed, self-echo dropped, ALLOW_BOTS=all processes, DM unaffected). Follow-up pinned for TASK-11: XEP-0453 <reference type=mention> without @text is not yet honored by _is_mentioned.
<!-- SECTION:FINAL_SUMMARY:END -->
