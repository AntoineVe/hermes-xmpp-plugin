---
id: TASK-57
title: >-
  tests: couverture pytest des trois modes, du défaut variable absente et des
  invariants de decision-27 (ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:56Z'
labels:
  - backend
  - test
dependencies:
  - TASK-55
  - TASK-56
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: medium
type: task
ordinal: 46000
workflow_history:
  - at: '2026-12-26T19:01:57Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 et ticket Gitea #44. Couverture pytest (répertoire tests/ du plugin, pytest.ini à la racine) du pilotage tri-mode des messages de statut classe A implémenté par TASK-53 (variable), TASK-54 (classifieur), TASK-55 (mode me) et TASK-56 (mode masqué) : les trois modes (normal / me / masqué), le défaut quand la variable est absente, la valeur invalide, et les cas invariants de decision-27. S'appuyer sur les patterns de tests existants du plugin. Dépend de TASK-55 et TASK-56.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Mode normal (variable absente) : comportement actuel inchangé, aucun préfixe /me, statuts envoyés
- [ ] #2 Mode me : préfixe /me en DM et en MUC pour la classe A uniquement
- [ ] #3 Mode masqué : aucune stanza émise pour la classe A
- [ ] #4 Invariant : une réponse finale commençant par un emoji (notify=True) reste un message normal dans les trois modes
- [ ] #5 Invariant : _interim_send seul ne déclenche jamais un rendu /me
- [ ] #6 Valeur invalide de la variable : repli sur le mode normal testé
<!-- AC:END -->
