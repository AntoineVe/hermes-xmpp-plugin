---
id: TASK-50
title: >-
  refactor: factoriser le marquage EME OMEMO entre gateway et chemin autonome —
  suivi revue PR #37 (constat R-C6)
status: To Do
assignee: []
created_date: '2026-12-23T21:57:12Z'
labels:
  - backend
  - refactor
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/28
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/37
decisions:
  - decision-23
priority: low
type: chore
ordinal: 39000
workflow_history:
  - at: '2026-12-23T21:57:13Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Suivi de la revue ciblée de la PR #37, constat R-C6 (ticket #28, TASK-26). _tag_omemo_eme duplique le bloc EME inline du gateway. NOTE : touche du code gateway préexistant — garder le refactor minimal.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Un helper partagé de marquage EME OMEMO est utilisé par le gateway et le chemin autonome.
- [ ] #2 Le comportement du gateway est strictement inchangé (tests gateway existants verts).
- [ ] #3 Suite de tests complète et ruff verts.
<!-- AC:END -->
