---
id: TASK-53
title: >-
  feat: variable d'environnement tri-mode XMPP_STATUS_MODE (normal/me/masked) —
  déclaration plugin.yaml et helper de lecture (decision-27, ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:39Z'
updated_date: '2026-12-27T16:26:36Z'
field_updated_at:
  content: '2026-12-27T16:26:36.667Z'
labels:
  - backend
  - chore
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: high
type: task
ordinal: 42000
workflow_history:
  - at: '2026-12-26T19:01:40Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 (accepted 2026-12-26) et ticket Gitea #44 : le traitement des messages de statut (classe A, paraverbaux) est piloté par une variable d'environnement à TROIS modes — normal (défaut, comportement actuel inchangé), me (rendu XEP-0245 /me), masked (statuts non envoyés du tout) — et non par un booléen. Arbitrage propriétaire du 2026-12-26 (relayé par l'orchestrator) : le point ouvert de decision-27 est FIXÉ — nom XMPP_STATUS_MODE, valeurs littérales anglaises normal / me / masked (choix enregistré dans les Q&A de ce task). Conventions du plugin : préfixe XMPP_ (XMPP_REACTIONS, XMPP_ROOM_OMEMO, XMPP_MUC_JOIN_TIMEOUT, XMPP_ALLOW_BOTS), lecture via _get_scoped_secret() dans adapter.py, déclaration dans plugin.yaml (name/description/prompt), repli documenté avec WARNING log sur valeur invalide (pattern XMPP_MUC_JOIN_TIMEOUT, adapter.py:182). Ce task déclarée XMPP_STATUS_MODE dans plugin.yaml et livre le helper de lecture réutilisable par les tasks de rendu, avec défaut normal quand la variable est absente ou vide.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 La variable est nommée XMPP_STATUS_MODE (arbitrage propriétaire 2026-12-26) et déclarée dans plugin.yaml (description + prompt)
- [ ] #2 Les valeurs littérales sont normal (défaut) / me / masked (arbitrage propriétaire 2026-12-26), enregistrées dans les Q&A du task
- [ ] #3 Variable absente ou vide : mode normal, comportement actuel strictement inchangé
- [ ] #4 Valeur invalide : repli sur normal avec WARNING log (pattern XMPP_MUC_JOIN_TIMEOUT), jamais de crash
- [ ] #5 Le helper de lecture de XMPP_STATUS_MODE est réutilisable par les tasks d'implémentation des modes me et masked
<!-- AC:END -->

## Questions & answers

<!-- SECTION:QUESTIONS:BEGIN -->
### Q1

Asked 2026-12-27T16:26:32Z by @planner

> Point ouvert de decision-27 : quel est le nom exact de la variable tri-mode et quelles sont ses valeurs littérales ?

Answered 2026-12-27T16:26:32Z by @owner

> Arbitrage propriétaire du 2026-12-26 (relayé par l'orchestrator) : la variable est XMPP_STATUS_MODE ; valeurs littérales anglaises normal (défaut) / me / masked. Ce choix fixe le point ouvert que decision-27 avait explicitement différé à l'implémentation.
<!-- SECTION:QUESTIONS:END -->
