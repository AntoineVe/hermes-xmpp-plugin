---
id: TASK-58
title: >-
  docs: documenter la variable tri-mode de traitement des statuts (trois modes,
  repli clients non XEP-0245) dans README.md et README.fr.md (decision-27,
  ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:59Z'
labels:
  - docs
  - chore
dependencies:
  - TASK-53
  - TASK-55
  - TASK-56
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: low
type: docs
ordinal: 47000
workflow_history:
  - at: '2026-12-26T19:02:00Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 (conséquences : repli des clients ne supportant pas XEP-0245 — le préfixe /me littéral reste visible dans le texte ; la variable tri-mode garantit aucun changement de comportement pour les installations existantes tant qu'elle n'est pas positionnée, défaut normal) et ticket Gitea #44. Documenter dans le README utilisateur du plugin (README.md canonique anglais + miroir français README.fr.md, convention bilingue de TASK-47) : le nom exact de la variable fixée par TASK-53, ses trois modes (normal défaut / me / masqué) avec leurs valeurs littérales exactes, et le comportement de repli des clients non XEP-0245 (préfixe /me littéral visible). Dépend de TASK-53, TASK-55 et TASK-56 (comportement final à décrire).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 README.md (anglais canonique) documente la variable, ses trois modes et les valeurs littérales exactes
- [ ] #2 README.fr.md (miroir français) documente la même information
- [ ] #3 Le repli des clients non XEP-0245 (préfixe /me littéral visible dans le texte) est explicité
- [ ] #4 Le défaut normal quand la variable est absente est documenté (aucun changement pour les installations existantes)
<!-- AC:END -->
