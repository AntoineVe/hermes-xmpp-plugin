---
id: TASK-48
title: >-
  fix: fiabiliser la classification salon/DM du chemin d'envoi autonome — suivi
  revue PR #37 (constat A-5)
status: To Do
assignee: []
created_date: '2026-12-23T21:57:04Z'
updated_date: '2026-12-27T16:31:06Z'
field_updated_at:
  content: '2026-12-27T16:31:06.245Z'
labels:
  - backend
  - bug
dependencies:
  - TASK-59
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/28
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/37
decisions:
  - decision-23
priority: low
type: bug
ordinal: 37000
workflow_history:
  - at: '2026-12-23T21:57:05Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Suivi de la revue ciblée de la PR #37, constat A-5 (ticket #28, TASK-26). L'heuristique _standalone_is_room classe comme salon un DM dont le domaine a pour premier label conference/muc → downgrade plaintext TLS (journalisé, cohérent avec le repli accepté, mais évitable). Même domaine produit que TASK-59 (opt-in XMPP_ROOM_OMEMO côté autonome).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 L'approche de classification est revue (ex. basée sur du disco ou une config explicite) et une décision est enregistrée.
- [ ] #2 Un DM dont le premier label de domaine est conference/muc n'est plus classé comme salon, ou le risque résiduel est explicitement accepté dans la décision enregistrée.
- [ ] #3 Les tests sont mis à jour pour couvrir la classification revue.
<!-- AC:END -->
