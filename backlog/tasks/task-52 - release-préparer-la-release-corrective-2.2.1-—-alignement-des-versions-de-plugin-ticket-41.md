---
id: TASK-52
title: >-
  release: préparer la release corrective 2.2.1 — alignement des versions de
  plugin (ticket #41)
status: In Progress
assignee: []
created_date: '2026-12-23T23:57:43Z'
updated_date: '2026-12-23T23:59:40Z'
field_updated_at:
  content: '2026-12-23T23:59:40.322Z'
labels:
  - chore
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/41
decisions:
  - decision-5
priority: high
type: chore
ordinal: 41000
workflow_history:
  - at: '2026-12-23T23:57:43Z'
    status: In Progress
  - at: '2026-12-23T23:59:40Z'
    checked: {ac: [1, 2, 3]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Préparer la release corrective 2.2.1 (patch) suite au ticket #41 : la release v2.2.0 annonce 2.2.0 dans pyproject.toml mais plugin.yaml et __init__.py exposent encore 2.1.1, et Hermes affiche la mauvaise version de plugin après installation. Aligner les trois sources de version (pyproject.toml, plugin.yaml, __init__.py) sur 2.2.1 et ajouter une entrée [2.2.1] dans CHANGELOG.md dans le style existant, décrivant le correctif d'alignement des versions. Exécuter la suite pytest complète et ruff. Seul le propriétaire (Antoine) signe le tag de release GPG et publie la release, après approbation explicite (decision-5). Après publication, vérifier hermes plugins list sur l'artifact publié (demande du ticket #41).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The three version sources (pyproject.toml, plugin.yaml, __init__.py) all read 2.2.1
- [x] #2 CHANGELOG.md has a [2.2.1] entry in the existing style describing the version alignment fix (ticket #41)
- [x] #3 Full pytest suite and ruff are green on the release commit
- [ ] #4 Release tag created and signed by the owner only, after explicit owner approval (decision-5)
- [ ] #5 hermes plugins list verified on the published artifact, showing version 2.2.1 (ticket #41 request)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation update (2026-12-23): fix implemented by @coder — pyproject.toml, plugin.yaml and __init__.py all read 2.2.1; CHANGELOG.md has a [2.2.1] - 2026-12-23 section (Fixed entry, ticket #41 reference). Static review by @reviewer: APPROVED, no blocking finding. Verified by @verifier: full pytest suite 36 passed / 14 skipped / 0 failed, ruff check clean, runtime __version__ = 2.2.1 (after the orchestrator installed the missing PyYAML test dependency in the worktree venv). Commit pending on branch fix/align-versions-ticket-41. Remaining (owner actions, AC #4 and #5 left unchecked): owner GPG tag sign + release publication after explicit approval (decision-5), then hermes plugins list check on the published artifact.
<!-- SECTION:NOTES:END -->
