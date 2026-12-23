---
id: TASK-41
title: 'tests(omemo): pin du cas dégradé INV-own + évaluation d''une troisième garde'
status: To Do
assignee: []
created_date: '2026-12-22T15:01:27Z'
labels:
  - backend
  - test
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
decisions:
  - decision-22
priority: low
type: task
ordinal: 32000
workflow_history:
  - at: '2026-12-22T15:01:28Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Constat reviewer PR-3 (P3.7) : INV-own (decision-22) repose sur deux heuristiques (own id dans la liste propre ; xmpp.boundjid), aucune garantie contractuelle, aucun test du cas dégradé.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Test pinning own id absent de la liste propre
- [ ] #2 Test pinning boundjid indisponible → aucun retrait de la liste propre
- [ ] #3 Décision enregistrée (fiche ou note de tâche) sur l'adoption éventuelle d'une troisième garde indépendante du storage
<!-- AC:END -->
