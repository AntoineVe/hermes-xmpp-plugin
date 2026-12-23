---
id: TASK-38
title: 'fix(omemo): stop deleted device id resurfacing in startup logs (ticket #23)'
status: Done
assignee: []
created_date: '2026-12-22T13:36:34Z'
updated_date: '2026-12-23T12:39:11Z'
field_updated_at:
  status: '2026-12-23T12:39:11.399Z'
  content: '2026-12-23T12:39:11.399Z'
labels:
  - backend
  - bug
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
decisions:
  - decision-22
priority: high
type: bug
ordinal: 29000
workflow_history:
  - at: '2026-12-22T13:36:35Z'
    status: To Do
  - at: '2026-12-22T14:51:41Z'
    from: To Do
    status: In Progress
  - at: '2026-12-23T12:39:08Z'
    checked: {ac: [1, 2, 3, 4, 5, 6]}
  - at: '2026-12-23T12:39:11Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket Gitea #23. RCA @debugger terminé (ROOT_CAUSE_FOUND) : un device id supprimé réapparaît dans les logs de démarrage. En attendant l'arbitrage @architect sur le locus exact (Q4 en cours), les critères d'acceptation sont provisoires. Pistes identifiées : correction parts[4]→parts[3] + gestion de deux namespaces dans prune_stale_sessions (omemo_plugin.py:227) ; réconciliation au startup des ids inactifs de la liste des devices du JID.

Note : locus définitif = arbitrage @architect Q4 ; l'orchestrateur mettra à jour cette tâche si besoin (via @tech-writer, mandat tasks).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Reproduire le symptôme avec un store synthétique avant/après
- [x] #2 Le correctif retient l'option arbitrée par @architect (pistes : correction parts[4]→parts[3] + deux namespaces dans prune_stale_sessions omemo_plugin.py:227 ; réconciliation startup des ids inactifs de la liste des devices du JID)
- [x] #3 Invariants : ne jamais retirer le device propre du bot, gérer le multi-namespace, fail-closed
- [x] #4 Tests comportementaux sanitize/prune ajoutés (aucun test existant ne couvre ces chemins)
- [x] #5 Les 304 tests existants sont verts
- [x] #6 ADR decision-22 enregistrée (statut accepted)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implémenté sur fix/issue-23-device-id-logs (PR device-id : decision-22 + pins + fix omemo_plugin.py/adapter.py + doc-4), revues en cours, fusion propriétaire requise

Clôture 2026-12-23 : PR #27 fusionnée dans main par 2fd6cc9f0145aef7a82f24b4c896a1d6bde6c07f (head fusionné 45b9465d182c30c815515063cd3d24d58d764910) ; reviewer APPROVED, verifier VERIFIED avec 322 tests combinés et ruff ; CI run55 success (jobs 135/136/137) ; decision-22 accepted par 5d680e7 ; preuves dans doc-4 (URL canoniques, decision-21 étape 11, note decision-22 sur le second redémarrage).

Les résidus EOF decision-21:34 et decision-22:35 sont documentés non bloquants et laissés tels quels ; cette clôture ne revendique aucun contrôle live du second redémarrage.
<!-- SECTION:NOTES:END -->
