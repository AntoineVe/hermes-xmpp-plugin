---
id: TASK-24
title: 'port(xep-0308): full message editing with OMEMO'
status: To Do
assignee: []
created_date: '2026-12-20T14:09:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: medium
type: feature
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), port B4 of 4 FROM fastfinge INTO our lineage. What: implement XEP-0308 full message editing with OMEMO in hermes-xmpp-plugin. Source: read-only reference clone at /home/antoine/tmp/fastfinge-hermes-xmpp-plugin; file:line anchors in the reconciliation matrix (doc-1 / decision-2). Why: feature parity with upstream for message editing. Constraint: must respect decision-1 OMEMO policy (plaintext in MUC rooms by default, DM-only OMEMO, fail-closed opt-in via XMPP_ROOM_OMEMO). DRAFT — do not publish without owner approval. Preparation only: local branch + commits on our lineage, ready to push; no PR is opened without explicit approval of AntoineVe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Local branch port/xep-0308-editing exists on our lineage with the XEP-0308 editing implementation and its tests
- [ ] #2 Test suite green on our lineage (hermes-xmpp-plugin)
- [ ] #3 Editing behavior respects the decision-1 OMEMO policy in MUC rooms and DMs
- [ ] #4 PR body drafted in the task notes
- [ ] #5 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->
