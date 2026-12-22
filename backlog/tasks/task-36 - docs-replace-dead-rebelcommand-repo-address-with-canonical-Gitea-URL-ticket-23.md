---
id: TASK-36
title: >-
  docs: replace dead rebelcommand repo address with canonical Gitea URL (ticket
  #23)
status: To Do
assignee: []
created_date: '2026-12-22T13:36:25Z'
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
- [ ] #1 Plus aucune occurrence de rebelcommand dans README.md hors section License/copyright, et aucune dans doc-4
- [ ] #2 pyproject.toml Repository/Issues (lignes 41/42) pointent vers l'URL canonique https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin
- [ ] #3 Aucune occurrence d'attribution modifiée : LICENSE:3, README.md:296, pyproject.toml:12/15, plugin.yaml:10 inchangés
- [ ] #4 grep rebelcommand ne renvoie plus que les occurrences hors périmètre listées (CHANGELOG.md:194/235/346, attribution, backlog/decisions/decision-2 et decision-3)
<!-- AC:END -->
