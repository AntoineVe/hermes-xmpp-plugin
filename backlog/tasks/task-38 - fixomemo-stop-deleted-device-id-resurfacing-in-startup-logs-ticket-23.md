---
id: TASK-38
title: 'fix(omemo): stop deleted device id resurfacing in startup logs (ticket #23)'
status: To Do
assignee: []
created_date: '2026-12-22T13:36:34Z'
labels:
  - backend
  - bug
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
priority: high
type: bug
ordinal: 29000
workflow_history:
  - at: '2026-12-22T13:36:35Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket Gitea #23. RCA @debugger terminé (ROOT_CAUSE_FOUND) : un device id supprimé réapparaît dans les logs de démarrage. En attendant l'arbitrage @architect sur le locus exact (Q4 en cours), les critères d'acceptation sont provisoires. Pistes identifiées : correction parts[4]→parts[3] + gestion de deux namespaces dans prune_stale_sessions (omemo_plugin.py:227) ; réconciliation au startup des ids inactifs de la liste des devices du JID.

Note : locus définitif = arbitrage @architect Q4 ; l'orchestrateur mettra à jour cette tâche si besoin (via @tech-writer, mandat tasks).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Reproduire le symptôme avec un store synthétique avant/après
- [ ] #2 Le correctif retient l'option arbitrée par @architect (pistes : correction parts[4]→parts[3] + deux namespaces dans prune_stale_sessions omemo_plugin.py:227 ; réconciliation startup des ids inactifs de la liste des devices du JID)
- [ ] #3 Invariants : ne jamais retirer le device propre du bot, gérer le multi-namespace, fail-closed
- [ ] #4 Tests comportementaux sanitize/prune ajoutés (aucun test existant ne couvre ces chemins)
- [ ] #5 Les 304 tests existants sont verts
<!-- AC:END -->
