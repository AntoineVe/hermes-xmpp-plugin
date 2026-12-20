---
id: TASK-28
title: 'fix: honor target no-store hints for reactions'
status: To Do
assignee: []
created_date: '2026-12-20T16:02:00Z'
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
ordinal: 20000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deferred non-blocking finding from Gitea PR #1: reaction handling must honor the target message no-store hint. This is follow-up work, not a blocker for TASK-21. Preserve plaintext signaling under decision-6.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A reaction to a target carrying an XEP-0334 no-store hint honors that hint in the outgoing reaction; tests assert the resulting stanza behavior.
- [ ] #2 A target without the hint retains the intended reaction behavior, covered by a regression test.
- [ ] #3 No guarantee is made that a server honors no-store, and decision-6 plaintext signaling remains unchanged.
<!-- AC:END -->
