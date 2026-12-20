---
id: TASK-20
title: 'pr-draft(fastfinge): avatar publish 200 KiB cap'
status: To Do
assignee: []
created_date: '2026-12-20T14:09:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: high
type: task
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), PR A4 of 4 toward fastfinge/hermes-xmpp-plugin. What: cap outgoing avatar publish at 200 KiB per XEP-0084 / XEP-0153, as a targeted PR to fastfinge. Where: fastfinge avatar publish path (file:line anchors in the reconciliation matrix, doc-1 / decision-2). Why: oversized avatars break peers and waste bandwidth; critical non-structural improvement. DRAFT — do not publish without owner approval. Preparation only: local branch + commits, ready to push; no PR is opened without explicit approval of AntoineVe. Jingle calls package explicitly EXCLUDED.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Local branch pr-draft/avatar-200kib-cap exists in the working clone targeting fastfinge/hermes-xmpp-plugin, carrying the 200 KiB avatar publish cap and its tests
- [ ] #2 Test suite green on the fastfinge target lineage
- [ ] #3 PR body drafted in the task notes
- [ ] #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->
