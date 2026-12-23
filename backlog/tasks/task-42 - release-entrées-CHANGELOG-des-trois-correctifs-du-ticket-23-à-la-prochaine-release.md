---
id: TASK-42
title: >-
  release: entrées CHANGELOG des trois correctifs du ticket #23 à la prochaine
  release
status: Done
assignee: []
created_date: '2026-12-22T15:01:28Z'
updated_date: '2026-12-23T12:52:11Z'
field_updated_at:
  content: '2026-12-23T12:52:09.806Z'
  status: '2026-12-23T12:52:11.307Z'
labels:
  - docs
  - chore
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
priority: low
type: chore
ordinal: 33000
workflow_history:
  - at: '2026-12-22T15:01:29Z'
    status: To Do
  - at: '2026-12-23T12:52:09Z'
    checked: {ac: [1]}
  - at: '2026-12-23T12:52:11Z'
    from: To Do
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Constat reviewer PR-3 (P3.12) : CHANGELOG.md ne porte que des sections publiées ; les trois correctifs (docs-URL, gate OMEMO MUC decision-21, device-id decision-22) doivent être couverts à la prochaine release.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Section CHANGELOG ajoutée au moment de la release uniquement (pas maintenant)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Cloture release v2.1.1 (HEAD a4ac967) : section [2.1.1] - 2026-12-23 presente dans CHANGELOG.md avec les trois correctifs PR #25/#26/#27 (TASK-36/37/38, decision-21/22), doc-4 aligne v2.1.1. Preuves verifier-release-candidate tour 3 : 322 passed, ruff clean, git diff --check propre, versions 2.1.1 alignees (pyproject.toml, plugin.yaml, README, __init__.py). Tag signe, release Gitea et controles live restent manuels apres fusion de la PR de release.
<!-- SECTION:NOTES:END -->
