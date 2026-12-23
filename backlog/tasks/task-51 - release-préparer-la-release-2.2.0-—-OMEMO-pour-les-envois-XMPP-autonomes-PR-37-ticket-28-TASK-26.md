---
id: TASK-51
title: >-
  release: préparer la release 2.2.0 — OMEMO pour les envois XMPP autonomes (PR
  #37, ticket #28, TASK-26)
status: To Do
assignee: []
created_date: '2026-12-23T22:25:12Z'
updated_date: '2026-12-23T22:25:23Z'
field_updated_at:
  content: '2026-12-23T22:25:23.848Z'
labels:
  - chore
dependencies:
  - TASK-26
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/37
priority: medium
type: chore
ordinal: 40000
workflow_history:
  - at: '2026-12-23T22:25:13Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Préparer la release mineure 2.2.0 après la fusion de la PR #37 et l'approbation explicite du propriétaire. Bump pyproject.toml de 2.1.1 vers 2.2.0 (feat). Ajouter dans CHANGELOG.md, dans le style existant, les entrées OMEMO opportuniste pour les envois autonomes, repli TLS journalisé, room_plaintext et correctifs de sécurité 0o600 + allow_untrusted. Exécuter la suite pytest complète et ruff. Ne publier la release qu'après fusion de la PR #37 sur le Gitea canonique, avec approbation explicite du propriétaire ; seul Antoine signe le tag de release GPG (decision-5).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 PR #37 merged on Gitea canonical
- [ ] #2 Version bumped to 2.2.0 and CHANGELOG.md entries added in the existing style
- [ ] #3 Full pytest suite and ruff are green on the release commit
- [ ] #4 Release tag created and signed by the owner only, after explicit owner approval
<!-- AC:END -->
