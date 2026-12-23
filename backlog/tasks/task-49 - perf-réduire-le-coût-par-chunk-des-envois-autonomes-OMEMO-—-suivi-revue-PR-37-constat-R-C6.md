---
id: TASK-49
title: >-
  perf: réduire le coût par chunk des envois autonomes OMEMO — suivi revue PR
  #37 (constat R-C6)
status: To Do
assignee: []
created_date: '2026-12-23T21:57:09Z'
labels:
  - backend
  - feature
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/28
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/37
decisions:
  - decision-23
priority: medium
type: enhancement
ordinal: 38000
workflow_history:
  - at: '2026-12-23T21:57:09Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Suivi de la revue ciblée de la PR #37, constat R-C6 (ticket #28, TASK-26). Le core appelle le sender une fois par chunk : un message de N chunks paie N × (flock + connect + init device OMEMO, pire cas 30 s + 30 s chacun) plus N réécritures du store JSON, alors qu'il ne payait auparavant que N connects.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Une proposition de design (batching/cache) est enregistrée.
- [ ] #2 Une amélioration mesurée est démontrée sur un message multi-chunks (preuve chiffrée consignée).
- [ ] #3 Aucun changement du contrat de retour (decision-23 §5) et portée du verrou decision-23 §2 respectée ; tests et ruff verts.
<!-- AC:END -->
