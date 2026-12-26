---
id: TASK-53
title: >-
  feat: fixer la variable d'environnement tri-mode du traitement des statuts de
  classe A — nom, valeurs littérales et helper de lecture (decision-27, ticket
  #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:39Z'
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
Decision-27 (accepted 2026-12-26) et ticket Gitea #44 : le traitement des messages de statut (classe A, paraverbaux) est piloté par une variable d'environnement à TROIS modes — normal (défaut, comportement actuel inchangé), me (rendu XEP-0245 /me), masqué (statuts non envoyés du tout) — et non par un booléen. Point ouvert explicite de decision-27 : le nom exact de la variable et ses valeurs littérales sont à fixer à l'implémentation. Conventions relevées dans le plugin : préfixe XMPP_ (XMPP_REACTIONS, XMPP_ROOM_OMEMO, XMPP_MUC_JOIN_TIMEOUT, XMPP_ALLOW_BOTS), lecture via _get_scoped_secret() dans adapter.py, déclaration dans plugin.yaml (name/description/prompt), repli documenté avec WARNING log sur valeur invalide (pattern XMPP_MUC_JOIN_TIMEOUT, adapter.py:182). Ce task fixe le nom et les valeurs littérales (candidate : XMPP_STATUS_MODE avec normal/me/masqué ou équivalent ASCII à arbitrer), enregistre le choix dans les Q&A du task, déclarée la variable dans plugin.yaml et livre le helper de lecture réutilisable par les tasks de rendu, avec défaut normal quand la variable est absente ou vide.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Le nom de la variable suit la convention XMPP_ du plugin et est déclaré dans plugin.yaml (description + prompt)
- [ ] #2 Les trois valeurs littérales sont fixées et enregistrées dans les Q&A du task (point ouvert de decision-27)
- [ ] #3 Variable absente ou vide : mode normal, comportement actuel strictement inchangé
- [ ] #4 Valeur invalide : repli sur normal avec WARNING log (pattern XMPP_MUC_JOIN_TIMEOUT), jamais de crash
- [ ] #5 Le helper de lecture est réutilisable par les tasks d'implémentation des modes me et masqué
<!-- AC:END -->
