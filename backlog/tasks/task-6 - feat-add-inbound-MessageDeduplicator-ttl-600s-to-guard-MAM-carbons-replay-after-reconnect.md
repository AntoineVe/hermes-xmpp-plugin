---
id: TASK-6
title: >-
  feat: add inbound MessageDeduplicator (ttl 600s) to guard MAM/carbons replay
  after reconnect
status: Done
assignee: []
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T15:29:00Z'
labels:
  - backend
  - feature
dependencies:
  - TASK-1
priority: medium
type: feature
ordinal: 6000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up from conformance diagnostic against Hermes Agent v1.0.7 (see backlog/docs doc titled 'Diagnostic conformite'). After reconnect, MAM/carbons replay can deliver duplicate messages; add an inbound deduplicator with 600s TTL. Depends on TASK-1 (plugin must load first).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 duplicate message IDs are dropped in _on_message
- [x] #2 test simulates replay
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Fix committed as 3b9efd5 on main (adapter.py + tests/test_dedup.py): self._dedup = MessageDeduplicator(ttl_seconds=600) in __init__ (attribute name _dedup so the gateway runner carry_inbound_dedup absorbs it on reconnect: gateway/run_adapters.py:873, run_adapters_recovery.py:565); in _on_message the dedup check runs BEFORE OMEMO/auth/media (line 1891 vs has_encrypted at 1904), key = sender_bare|stanza_id with XEP-0359 origin-id fallback, empty key never deduped.
Verified: .venv/bin/python -m pytest -> 30 passed (5 new dedup tests incl. replay-dropped and carry_inbound_dedup handover); system python3 -m pytest -> 20 passed + 2 skipped; py_compile ok; LOAD_OK; hermes plugins validate <repo> --json exit 0 ok=true, capability probe "register() ran in isolation", security scan safe. Functional replay proof: same stanza handled once (HANDLE_CALLS 1); after carry_inbound_dedup to a rebuilt adapter the replayed stanza is NOT handled (HANDLE_CALLS2 0) - DEDUP_PROOF_OK.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Inbound MessageDeduplicator (ttl 600s) added and verified against Hermes Agent v1.0.7. Fix commit 3b9efd5 on main. All acceptance criteria checked; runtime evidence in implementation notes (30 passed venv / 20 passed + 2 skipped system, LOAD_OK, hermes plugins validate ok=true, DEDUP_PROOF_OK).
<!-- SECTION:FINAL_SUMMARY:END -->
