---
id: TASK-31
title: 'ci: execute reaction tests with Hermes and Slixmpp available'
status: To Do
assignee: []
created_date: '2026-12-20T16:03:00Z'
labels:
  - infra
  - test
dependencies:
  - TASK-21
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1
documentation:
  - >-
    backlog/docs/doc-1 -
    Diagnostic-conformite-plugin-XMPP-vs-Hermes-Agent-v1.0.7.md
priority: medium
type: task
ordinal: 23000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deferred non-blocking Gitea PR #1 finding: CI needs to execute tests/test_reactions.py with Hermes and Slixmpp available rather than silently skip the reaction module. TASK-27 separately investigates plugin-guard-v107 Hermes installation failure; coordinate with it without assuming that task already covers reaction-test execution.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A CI run collects and executes tests/test_reactions.py with the required Hermes and Slixmpp dependencies available; its results show actual tests run rather than a dependency-based module skip.
- [ ] #2 The CI check fails when reaction tests fail and does not pass silently if the required dependencies are unavailable.
- [ ] #3 Any installation work shared with TASK-27 is reused where applicable rather than duplicated.
<!-- AC:END -->
