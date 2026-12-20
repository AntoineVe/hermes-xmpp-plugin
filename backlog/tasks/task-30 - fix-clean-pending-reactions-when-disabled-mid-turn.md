---
id: TASK-30
title: 'fix: clean pending reactions when disabled mid-turn'
status: To Do
assignee: []
created_date: '2026-12-20T16:03:00Z'
labels:
  - backend
  - bug
dependencies:
  - TASK-21
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1
documentation:
  - >-
    backlog/docs/doc-1 -
    Diagnostic-conformite-plugin-XMPP-vs-Hermes-Agent-v1.0.7.md
priority: medium
type: bug
ordinal: 22000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deferred non-blocking finding from Gitea PR #1: a reaction may be pending when XMPP_REACTIONS becomes disabled during the same turn, leaving its lifecycle unresolved. Keep this separate from the original port.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 When XMPP_REACTIONS is disabled after a reaction becomes pending, turn completion or cancellation clears the corresponding pending state without sending a disabled reaction.
- [ ] #2 Regression tests cover disabling mid-turn, completion and cancellation, and verify later turns do not reuse stale pending state.
- [ ] #3 The existing enabled-reaction behavior and decision-6 plaintext signaling are preserved.
<!-- AC:END -->
