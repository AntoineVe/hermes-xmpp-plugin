---
id: TASK-47
title: >-
  feat: honorer XMPP_ROOM_OMEMO côté envois autonomes (cron/CLI) — suivi revue
  PR #37
status: To Do
assignee: []
created_date: '2026-12-23T21:57:00Z'
labels:
  - backend
  - feature
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/28
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/37
decisions:
  - decision-23
priority: low
type: feature
ordinal: 36000
workflow_history:
  - at: '2026-12-23T21:57:01Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Suivi de la revue ciblée de la PR #37 (ticket #28, TASK-26). Le propriétaire a décidé le 2026-12-23 de documenter la limite pour l'instant (README mis à jour dans bfe896e) : le chemin d'envoi autonome ignore l'opt-in fail-closed XMPP_ROOM_OMEMO que le gateway honore (refus des envois salon en clair quand il est défini). Cette tâche suit l'alignement possible. PRECONDITION : une décision produit + un addendum à decision-23 (sa clause 5 « Politique MUC inchangée » est incomplète — la politique MUC du gateway est du clair par défaut AVEC un opt-in fail-closed).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Une décision produit est enregistrée (addendum à decision-23 ou nouvelle décision) sur l'honorement de l'opt-in XMPP_ROOM_OMEMO par le chemin d'envoi autonome.
- [ ] #2 Le comportement décidé est implémenté avec des tests dédiés (envoi salon refusé en fail-closed quand XMPP_ROOM_OMEMO=true, ou non-honorement explicitement assumé et documenté).
- [ ] #3 Le README est mis à jour pour refléter le comportement décidé.
<!-- AC:END -->
