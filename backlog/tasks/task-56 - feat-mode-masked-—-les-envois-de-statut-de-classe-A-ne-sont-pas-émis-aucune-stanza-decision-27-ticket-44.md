---
id: TASK-56
title: >-
  feat: mode masked — les envois de statut de classe A ne sont pas émis (aucune
  stanza, decision-27, ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:53Z'
updated_date: '2026-12-27T16:26:39Z'
field_updated_at:
  content: '2026-12-27T16:26:39.994Z'
labels:
  - backend
  - feature
dependencies:
  - TASK-53
  - TASK-54
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: medium
type: feature
ordinal: 45000
workflow_history:
  - at: '2026-12-26T19:01:54Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 point 8 (tri-mode, arbitrage propriétaire 2026-12-26 : le mode masked permet de désactiver totalement l'envoi des messages de statut — ce n'est PAS un booléen on/off de rendu) et ticket Gitea #44. Quand XMPP_STATUS_MODE=masked (variable fixée par TASK-53, arbitrage propriétaire 2026-12-26 : normal / me / masked) et que l'envoi est classé classe A (TASK-54), l'envoi est abandonné côté plugin : aucune stanza n'est émise (ni chat, ni groupchat, ni chemin OMEMO), avec un log debug traçable. Seule la classe A est dans le périmètre (arbitrage propriétaire) : les classes B et C ne sont pas affectées. L'abandon se fait en amont de _send_text() (adapter.py:2275) pour éviter tout effet de bord (chunking 2000 caractères, reply threading XEP-0461, OMEMO, comptabilisation de stanza ids). Dépend de TASK-53 et TASK-54.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 En mode masked (XMPP_STATUS_MODE=masked), un envoi classe A ne produit aucune stanza sortante (DM et MUC)
- [ ] #2 En mode masked, les classes B et C sont envoyées normalement
- [ ] #3 L'abandon est journalisé en debug avec la raison (mode masked)
- [ ] #4 L'abandon a lieu en amont de _send_text() : aucun chunking, threading XEP-0461 ou tentative OMEMO pour un statut de classe A
- [ ] #5 En modes normal et me, le comportement est inchangé par ce task
<!-- AC:END -->
