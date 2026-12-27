---
id: TASK-56
title: >-
  feat: mode masked — les envois de statut de classe A ne sont pas émis (aucune
  stanza, decision-27, ticket #44)
status: Done
assignee: []
created_date: '2026-12-26T19:01:53Z'
updated_date: '2026-12-27T18:37:37Z'
field_updated_at:
  status: '2026-12-27T18:37:37.530Z'
  content: '2026-12-27T18:37:37.530Z'
labels:
  - backend
  - feature
dependencies:
  - TASK-53
  - TASK-54
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: medium
type: feature
ordinal: 45000
workflow_history:
  - at: '2026-12-26T19:01:54Z'
    status: To Do
  - at: '2026-12-27T18:37:34Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T18:37:37Z'
    checked: {ac: [1, 2, 3, 4, 5]}
  - at: '2026-12-27T18:37:37Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 point 8 (tri-mode, arbitrage propriétaire 2026-12-26 : le mode masked permet de désactiver totalement l'envoi des messages de statut — ce n'est PAS un booléen on/off de rendu) et ticket Gitea #44. Quand XMPP_STATUS_MODE=masked (variable fixée par TASK-53, arbitrage propriétaire 2026-12-26 : normal / me / masked) et que l'envoi est classé classe A (TASK-54), l'envoi est abandonné côté plugin : aucune stanza n'est émise (ni chat, ni groupchat, ni chemin OMEMO), avec un log debug traçable. Seule la classe A est dans le périmètre (arbitrage propriétaire) : les classes B et C ne sont pas affectées. L'abandon se fait en amont de _send_text() (adapter.py:2275) pour éviter tout effet de bord (chunking 2000 caractères, reply threading XEP-0461, OMEMO, comptabilisation de stanza ids). Dépend de TASK-53 et TASK-54.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 En mode masked (XMPP_STATUS_MODE=masked), un envoi classe A ne produit aucune stanza sortante (DM et MUC)
- [x] #2 En mode masked, les classes B et C sont envoyées normalement
- [x] #3 L'abandon est journalisé en debug avec la raison (mode masked)
- [x] #4 L'abandon a lieu en amont de _send_text() : aucun chunking, threading XEP-0461 ou tentative OMEMO pour un statut de classe A
- [x] #5 En modes normal et me, le comportement est inchangé par ce task
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : livré par @coder — drop placé dans send() immédiatement après le calcul partagé mode/classification, AVANT la branche voice-reply et tout appel à _send_text() : aucun effet de bord chunking/XEP-0461/OMEMO/stanza-id ; mtype-agnostic donc DM+MUC ; status_mode et is_class_a désormais calculés une seule fois et partagés avec le render_me de TASK-55 ; le drop retourne SendResult(success=True, message_id=None) — choix de contrat délibéré : success=False déclencherait les retries _send_with_retry du core + notifications d'échec user-facing + ré-émission fallback en texte plain ; tous les consommateurs d'id gardent sur la truthiness de message_id ; log debug sur drop. Revu APPROVED par @reviewer. Vérifié VERIFIED par @verifier : suite complète 357 passed / 0 failed ; behavior checks (a)-(o) exécutés dont masked DM/MUC zéro stanza, B/C envoyés, interim+emoji envoyés en texte normal, normal/me byte-identical, drop en amont du chunking, buffer TTS intact, valeur sensible à la casse MASKED → repli normal. TENSIONS ACCEPTÉES / LIMITES CONNUES (pour la documentation TASK-58, qui n'est pas éditée ici) : (a) les métriques du core comptent les drops masked comme des livraisons (cosmétique, côté core) ; (b) le mode est lu à chaque appel send() — un changement d'env en mid-turn laisse les stanzas déjà émises sur le wire, et les chemins core edit_message/send_file ne sont PAS mode-gated (hors scope send()-only ; vérifié : try_reply_file ne se déclenche jamais pour cet adaptateur) ; (c) success=True pour un message non livré est un choix de contrat documenté (les consommateurs échouent safe en gardant sur la truthiness de message_id) ; (d) le classifieur tourne désormais sur chaque send dans tous les modes (staticmethod pure, O(1), sans effet de bord — comportement inchangé, mais ne PAS écrire de spy test affirmant qu'il n'est pas appelé en mode normal) ; (e) raffinement optionnel plugin-local suggéré par @reviewer (non appliqué, diff minimal) : marqueur SendResult raw_response={dropped: status_mode=masked} pour l'observabilité. HANDOFF TASK-57 (notes vivant ici, TASK-57 non éditée — single-writer rule) : épingler les checks (a)-(o) du verifier comme tests de régression commités — masked DM/MUC zéro stanza + success=True/message_id=None + log debug ; masked B/C toujours envoyés ; masked interim+emoji envoyés en texte normal (exclusion à risque accepté) ; normal/unset non préfixés ; me préfixé (TASK-55 préservé) ; drop en amont du chunking/threading/OMEMO/stanza-id (cas 4502 caractères) ; buffer TTS intact ; valeur invalide sensible à la casse (MASKED) → normal + WARNING ; plus les invariants TASK-54 (interim+emoji → pas A, veto notify, précédence tool_progress, veto is_approval_prompt) et TASK-55 (préfixe de chunk, reply-attrs, préfixe premier chunk uniquement). Optionnel fold-in : le reorder de 3 lignes corrigeant le log debug len(text) off-by-4 en mode me.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-56 livrée par @coder (drop dans send() juste après le calcul partagé mode/classification, avant la branche voice-reply et tout _send_text() — aucun effet de bord chunking/XEP-0461/OMEMO/stanza-id, mtype-agnostic DM+MUC ; SendResult(success=True, message_id=None) comme choix de contrat délibéré pour éviter retries core + notices d'échec + ré-émission fallback ; log debug sur drop), revue APPROVED par @reviewer, vérifiée VERIFIED par @verifier (357 passed / 0 failed, behavior checks (a)-(o) green). Tensions acceptées/limites connues (a)-(e) et handoff TASK-57 (checks (a)-(o) à épingler comme tests de régression) consignés dans les implementation notes.
<!-- SECTION:FINAL_SUMMARY:END -->
