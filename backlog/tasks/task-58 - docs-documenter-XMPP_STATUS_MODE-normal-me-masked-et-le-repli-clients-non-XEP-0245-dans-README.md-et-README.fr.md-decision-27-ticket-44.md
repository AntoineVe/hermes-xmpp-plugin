---
id: TASK-58
title: >-
  docs: documenter XMPP_STATUS_MODE (normal/me/masked) et le repli clients non
  XEP-0245 dans README.md et README.fr.md (decision-27, ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:59Z'
updated_date: '2026-12-27T16:26:46Z'
field_updated_at:
  content: '2026-12-27T16:26:46.591Z'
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
Decision-27 (conséquences : repli des clients ne supportant pas XEP-0245 — le préfixe /me littéral reste visible dans le texte ; la variable tri-mode garantit aucun changement de comportement pour les installations existantes tant qu'elle n'est pas positionnée, défaut normal) et ticket Gitea #44. Documenter dans le README utilisateur du plugin (README.md canonique anglais + miroir français README.fr.md, convention bilingue de TASK-47) : la variable XMPP_STATUS_MODE (nom et valeurs littérales normal / me / masked fixés par arbitrage propriétaire 2026-12-26, TASK-53), ses trois modes (normal défaut / me / masked), et le comportement de repli des clients non XEP-0245 (préfixe /me littéral visible). Dépend de TASK-53, TASK-55 et TASK-56 (comportement final à décrire).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 README.md (anglais canonique) documente XMPP_STATUS_MODE, ses trois modes et les valeurs littérales exactes normal / me / masked
- [ ] #2 README.fr.md (miroir français) documente la même information
- [ ] #3 Le repli des clients non XEP-0245 (préfixe /me littéral visible dans le texte) est explicité
- [ ] #4 Le défaut normal quand XMPP_STATUS_MODE est absente est documenté (aucun changement pour les installations existantes)
<!-- AC:END -->
