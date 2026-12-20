---
id: TASK-17
title: 'pr-draft(fastfinge): await MUC join with configurable timeout'
status: To Do
assignee: []
created_date: '2026-12-20T14:09:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: high
type: task
ordinal: 1000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), PR A1 of 4 toward fastfinge/hermes-xmpp-plugin. What: package the await-MUC-join fix with configurable timeout join_muc_wait + env var XMPP_MUC_JOIN_TIMEOUT as a targeted PR to fastfinge. Where: lands near fastfinge adapter.py:1585-1589 (reconciliation matrix anchor in doc-1 / decision-2); the source implementation is already Done in our lineage as TASK-13 (join_muc_wait default 300s) with review follow-ups TASK-15 and TASK-16. Why: critical non-structural improvement from our lineage; upstream can log joined prematurely and raise an unretrieved TimeoutError. DRAFT — do not publish without owner approval. Preparation only: local branch + commits, ready to push; no PR is opened without explicit approval of AntoineVe. Jingle calls package explicitly EXCLUDED.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Local branch pr-draft/muc-join-timeout exists in the working clone targeting fastfinge/hermes-xmpp-plugin, carrying the join_muc_wait + XMPP_MUC_JOIN_TIMEOUT change and its tests
- [ ] #2 Test suite green on the fastfinge target lineage
- [ ] #3 PR body drafted in the task notes
- [ ] #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->
