---
id: TASK-58
title: >-
  docs: documenter XMPP_STATUS_MODE (normal/me/masked) et le repli clients non
  XEP-0245 dans README.md et README.fr.md (decision-27, ticket #44)
status: Done
assignee: []
created_date: '2026-12-26T19:01:59Z'
updated_date: '2026-12-27T18:49:42Z'
field_updated_at:
  status: '2026-12-27T18:49:42.146Z'
  content: '2026-12-27T18:49:42.146Z'
labels:
  - docs
  - chore
dependencies:
  - TASK-53
  - TASK-55
  - TASK-56
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: low
type: docs
ordinal: 47000
workflow_history:
  - at: '2026-12-26T19:02:00Z'
    status: To Do
  - at: '2026-12-27T18:49:39Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T18:49:41Z'
    checked: {ac: [1, 2, 3, 4]}
  - at: '2026-12-27T18:49:42Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 (conséquences : repli des clients ne supportant pas XEP-0245 — le préfixe /me littéral reste visible dans le texte ; la variable tri-mode garantit aucun changement de comportement pour les installations existantes tant qu'elle n'est pas positionnée, défaut normal) et ticket Gitea #44. Documenter dans le README utilisateur du plugin (README.md canonique anglais + miroir français README.fr.md, convention bilingue de TASK-47) : la variable XMPP_STATUS_MODE (nom et valeurs littérales normal / me / masked fixés par arbitrage propriétaire 2026-12-26, TASK-53), ses trois modes (normal défaut / me / masked), et le comportement de repli des clients non XEP-0245 (préfixe /me littéral visible). Dépend de TASK-53, TASK-55 et TASK-56 (comportement final à décrire).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 README.md (anglais canonique) documente XMPP_STATUS_MODE, ses trois modes et les valeurs littérales exactes normal / me / masked
- [x] #2 README.fr.md (miroir français) documente la même information
- [x] #3 Le repli des clients non XEP-0245 (préfixe /me littéral visible dans le texte) est explicité
- [x] #4 Le défaut normal quand XMPP_STATUS_MODE est absente est documenté (aucun changement pour les installations existantes)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : rédigé par @tech-writer — ligne de tableau env-vars + sous-section « Status messages (XMPP_STATUS_MODE) » / « Messages de statut (XMPP_STATUS_MODE) » (lignes ~202-232) dans les deux READMEs, contenu miroir, couvrant tous les items de handoff : variable + déclaration plugin.yaml + setting ; trois modes normal (défaut) / me / masked ; absent/vide → normal, invalide → normal + WARNING, sensible à la casse (ME/MASKED) ; classe A en termes utilisateur + vraies réponses jamais affectées + approbations/clarifications toujours envoyées ; exclusions à risque accepté heartbeat/stuck ; détails mode me dont préfixe premier chunk uniquement (~1996 caractères), DM+MUC, préfixe littéral pour clients non XEP-0245, risques acceptés double préfixe et ponctuation-initiale ; détails mode masked dont drop retournant success, mode lu par send (pas de rétractation), éditions non mode-gated, métriques comptant les drops ; recommandation de laisser non positionné. Revu APPROVED par @reviewer (5 findings non bloquants). Vérifié VERIFIED par @verifier : 402 passed / 0 failed ; toutes les affirmations documentées exécutées contre le vrai adapter.py ; markdown bien formé ; parité EN/FR 11 bullets chacun. FOLLOW-UPS CONNUS (de @reviewer, non bloquants, NON appliqués) : (a) README.md:222 — le risque de faux positif ponctuation-initiale est divulgué dans les détails mode me mais sa conséquence est plus sévère en masked (suppression) — une clause pourrait noter qu'il s'applique aussi en masked ; (b) README.md:226 — les détails masked pourraient énoncer « in DMs and MUC rooms alike » comme le font les détails me ; (c) README.md:204 — la formulation « scoped secret in .env » pourrait être alignée sur le « .env » plus simple des variables sœurs ; (d) CHANGELOG.md n'a pas d'entrée XMPP_STATUS_MODE — à incorporer dans la passe changelog de la prochaine release ; (e) decision-27 (accepted, immuable) liste encore heartbeats/stuck en classe A alors que l'implémentation + le README les excluent — l'exclusion est enregistrée dans les notes TASK-54 + le README by design ; un addendum formel nécessiterait une NOUVELLE décision (choix du propriétaire), ne pas modifier decision-27.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-58 livrée par @tech-writer (README.md EN + README.fr.md FR, +62 insertions, docs-only : ligne env-vars + sous-section « Status messages (XMPP_STATUS_MODE) » / « Messages de statut (XMPP_STATUS_MODE) » lignes ~202-232, contenu miroir couvrant tous les items de handoff des notes TASK-53/54/55/56), revue APPROVED par @reviewer (5 findings non bloquants consignés comme follow-ups connus dans les notes), vérifiée VERIFIED par @verifier (402 passed / 0 failed ; affirmations documentées exécutées contre le vrai adapter.py ; markdown bien formé ; parité EN/FR 11 bullets chacun).
<!-- SECTION:FINAL_SUMMARY:END -->
