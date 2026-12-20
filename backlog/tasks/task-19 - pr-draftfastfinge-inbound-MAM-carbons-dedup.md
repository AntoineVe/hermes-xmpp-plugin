---
id: TASK-19
title: 'pr-draft(fastfinge): inbound MAM/carbons dedup'
status: To Do
assignee: []
created_date: '2026-12-20T14:09:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: high
type: task
ordinal: 3000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), PR A3 of 4 toward fastfinge/hermes-xmpp-plugin. What: port the inbound MessageDeduplicator guarding against MAM/carbons replay after reconnect, as a targeted PR to fastfinge. Where: fastfinge inbound message path (file:line anchors in the reconciliation matrix, doc-1 / decision-2); the source implementation is already Done in our lineage as TASK-6 (ttl 600s). Why: without dedup, MAM catch-up and carbons replay deliver duplicate messages after a reconnect; critical non-structural improvement from our lineage. DRAFT — do not publish without owner approval. Preparation only: local branch + commits, ready to push; no PR is opened without explicit approval of AntoineVe. Jingle calls package explicitly EXCLUDED.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Local branch pr-draft/inbound-dedup exists in the working clone targeting fastfinge/hermes-xmpp-plugin, carrying the MessageDeduplicator change and its tests
- [ ] #2 Test suite green on the fastfinge target lineage
- [ ] #3 PR body drafted in the task notes
- [ ] #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->
