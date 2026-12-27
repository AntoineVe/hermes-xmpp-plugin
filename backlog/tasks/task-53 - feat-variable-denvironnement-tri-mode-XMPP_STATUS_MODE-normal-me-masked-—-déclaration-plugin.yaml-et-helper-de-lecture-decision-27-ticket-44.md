---
id: TASK-53
title: >-
  feat: variable d'environnement tri-mode XMPP_STATUS_MODE (normal/me/masked) —
  déclaration plugin.yaml et helper de lecture (decision-27, ticket #44)
status: Done
assignee: []
created_date: '2026-12-26T19:01:39Z'
updated_date: '2026-12-27T16:40:11Z'
field_updated_at:
  status: '2026-12-27T16:40:11.973Z'
  content: '2026-12-27T16:40:11.973Z'
labels:
  - backend
  - chore
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: high
type: task
ordinal: 42000
workflow_history:
  - at: '2026-12-26T19:01:40Z'
    status: To Do
  - at: '2026-12-27T16:40:08Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T16:40:11Z'
    checked: {ac: [1, 2, 3, 4, 5]}
  - at: '2026-12-27T16:40:11Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 (accepted 2026-12-26) et ticket Gitea #44 : le traitement des messages de statut (classe A, paraverbaux) est piloté par une variable d'environnement à TROIS modes — normal (défaut, comportement actuel inchangé), me (rendu XEP-0245 /me), masked (statuts non envoyés du tout) — et non par un booléen. Arbitrage propriétaire du 2026-12-26 (relayé par l'orchestrator) : le point ouvert de decision-27 est FIXÉ — nom XMPP_STATUS_MODE, valeurs littérales anglaises normal / me / masked (choix enregistré dans les Q&A de ce task). Conventions du plugin : préfixe XMPP_ (XMPP_REACTIONS, XMPP_ROOM_OMEMO, XMPP_MUC_JOIN_TIMEOUT, XMPP_ALLOW_BOTS), lecture via _get_scoped_secret() dans adapter.py, déclaration dans plugin.yaml (name/description/prompt), repli documenté avec WARNING log sur valeur invalide (pattern XMPP_MUC_JOIN_TIMEOUT, adapter.py:182). Ce task déclarée XMPP_STATUS_MODE dans plugin.yaml et livre le helper de lecture réutilisable par les tasks de rendu, avec défaut normal quand la variable est absente ou vide.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 La variable est nommée XMPP_STATUS_MODE (arbitrage propriétaire 2026-12-26) et déclarée dans plugin.yaml (description + prompt)
- [x] #2 Les valeurs littérales sont normal (défaut) / me / masked (arbitrage propriétaire 2026-12-26), enregistrées dans les Q&A du task
- [x] #3 Variable absente ou vide : mode normal, comportement actuel strictement inchangé
- [x] #4 Valeur invalide : repli sur normal avec WARNING log (pattern XMPP_MUC_JOIN_TIMEOUT), jamais de crash
- [x] #5 Le helper de lecture de XMPP_STATUS_MODE est réutilisable par les tasks d'implémentation des modes me et masked
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : livré par @coder — adapter.py : constante _STATUS_MODES + helper _get_status_mode() lisant XMPP_STATUS_MODE via _get_scoped_secret(), repli WARNING sur valeur invalide, matching littéral sensible à la casse ; plugin.yaml : déclaration optional_env. Revu APPROVED par @reviewer (5 findings cosmétiques non bloquants, diff kept minimal). Vérifié VERIFIED par @verifier : suite complète 357 passed / 0 failed avec HERMES_SRC=/home/antoine/.hermes/installs/ffad2f5543956651/environments/3535335f3cf540a1904971a470aaf27d/workspace ; 4 cas du helper exécutés ; plugin.yaml parse ; ruff clean ; audit d'imports clean. Note pour TASK-58 (docs, à reporter lors de son exécution) : documenter que les valeurs littérales sont sensibles à la casse — une valeur en majuscules comme ME tombe en repli sur le mode normal avec WARNING log.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-53 livrée par @coder, revue APPROVED par @reviewer (5 findings cosmétiques non bloquants) et vérifiée VERIFIED par @verifier (suite complète 357 passed / 0 failed, 4 cas du helper exécutés, plugin.yaml parse, ruff clean, audit d'imports clean) — détail dans les implementation notes. XMPP_STATUS_MODE (normal/me/masked, sensible à la casse) déclaré dans plugin.yaml et lu via _get_status_mode() dans adapter.py avec repli WARNING sur valeur invalide.
<!-- SECTION:FINAL_SUMMARY:END -->

## Questions & answers

<!-- SECTION:QUESTIONS:BEGIN -->
### Q1

Asked 2026-12-27T16:26:32Z by @planner

> Point ouvert de decision-27 : quel est le nom exact de la variable tri-mode et quelles sont ses valeurs littérales ?

Answered 2026-12-27T16:26:32Z by @owner

> Arbitrage propriétaire du 2026-12-26 (relayé par l'orchestrator) : la variable est XMPP_STATUS_MODE ; valeurs littérales anglaises normal (défaut) / me / masked. Ce choix fixe le point ouvert que decision-27 avait explicitement différé à l'implémentation.
<!-- SECTION:QUESTIONS:END -->
