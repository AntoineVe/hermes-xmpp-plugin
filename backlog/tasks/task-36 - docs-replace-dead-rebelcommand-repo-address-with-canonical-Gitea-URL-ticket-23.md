---
id: TASK-36
title: >-
  docs: replace dead rebelcommand repo address with canonical Gitea URL (ticket
  #23)
status: Done
assignee: []
created_date: '2026-12-22T13:36:25Z'
updated_date: '2026-12-23T12:35:06Z'
field_updated_at:
  status: '2026-12-23T12:35:06.919Z'
  content: '2026-12-23T12:35:06.919Z'
labels:
  - docs
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
documentation:
  - doc-4
decisions:
  - decision-2
priority: high
type: docs
ordinal: 27000
workflow_history:
  - at: '2026-12-22T13:36:26Z'
    status: To Do
  - at: '2026-12-22T14:51:37Z'
    from: To Do
    status: In Progress
  - at: '2026-12-23T12:35:06Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket Gitea #23 (essais en production v2.1.0) : des adresses du dépôt rebelcommand/hermes-xmpp-plugin (désactivé) subsistent dans les commandes d'installation et les URLs du projet. Décision propriétaire : « commandes + URLs seulement », vers l'URL canonique https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin (forme déjà utilisée dans .gitea/workflows/ci.yml), conformément à decision-2 (URL canonique).

Périmètre :
- README.md:60 et :89 (commandes d'installation)
- backlog/docs/guides/doc-4 lignes 18/24/55 (commandes install/rollback du runbook)
- pyproject.toml:41/42 (Repository/Issues) vers l'URL canonique Gitea

Hors périmètre explicite (ne pas modifier) : LICENSE:3, README.md:296, pyproject.toml:12/15, plugin.yaml:10 (attribution — décision propriétaire ultérieure), CHANGELOG.md:194/235/346 (historique), backlog/decisions/decision-2 et decision-3.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Plus aucune occurrence de rebelcommand dans README.md hors section License/copyright, et aucune dans doc-4
- [x] #2 pyproject.toml Repository/Issues (lignes 41/42) pointent vers l'URL canonique https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin
- [x] #3 Aucune occurrence d'attribution modifiée : LICENSE:3, README.md:296, pyproject.toml:12/15, plugin.yaml:10 inchangés
- [x] #4 grep rebelcommand ne renvoie plus que les occurrences hors périmètre listées (CHANGELOG.md:194/235/346, attribution — licence, copyright, auteurs, manifeste, backlog/decisions/decision-2 et decision-3, et les occurrences de la présente fiche dans son titre, sa description et ses critères d'acceptation)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implémenté sur fix/issue-23-docs-url (PR docs-URL), revues en cours, fusion propriétaire requise (fusions interdites pour l'agent)

Cloture apres fusion de la PR #25 dans main par eba87f1c91b75ec70a85bc256c238339dc6e8c57. Preuves : revue OpenCode 1806, CI run48 success sur 3320da9, 304 tests et ruff locaux verts sur arbre identique, puis CI main run53 success apres PR #26. URL canoniques presentes dans README/pyproject/doc-4, attribution et historique preserves. Aucun controle live invente.
<!-- SECTION:NOTES:END -->
