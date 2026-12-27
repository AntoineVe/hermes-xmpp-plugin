---
id: TASK-54
title: >-
  feat: classification plugin-side des messages de classe A
  (paraverbaux/statuts) réutilisant le mécanisme _is_tool_progress_message
  (decision-27, ticket #44)
status: Done
assignee: []
created_date: '2026-12-26T19:01:45Z'
updated_date: '2026-12-27T16:52:30Z'
field_updated_at:
  status: '2026-12-27T16:52:30.686Z'
  content: '2026-12-27T16:52:30.686Z'
labels:
  - backend
  - feature
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: high
type: feature
ordinal: 43000
workflow_history:
  - at: '2026-12-26T19:01:46Z'
    status: To Do
  - at: '2026-12-27T16:52:27Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T16:52:30Z'
    checked: {ac: [1, 2, 3, 4, 5, 6]}
  - at: '2026-12-27T16:52:30Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 (arbitrage propriétaire 2026-12-26 : marquage côté plugin uniquement, aucun changement du core hermes-agent) et ticket Gitea #44. La classification des messages de classe A (paraverbal pur, candidat /me : progression d'outils, heartbeats still working, avertissement stuck, rappels mémoire/Hindsight, compression de contexte, notices de background, fallback provider, lifecycle, session/startup/shutdown) réutilise le mécanisme existant _is_tool_progress_message() (adapter.py:1393) : flags metadata en priorité, heuristique préfixe emoji en repli. Invariants de decision-27 à respecter impérativement : (1) un envoi notify=True issu du chemin turn-final (finish(final_text)) est TOUJOURS réel, jamais classé A même s'il commence par un emoji ; (2) le flag _interim_send seul ne doit JAMAIS suffire à classifier un message en classe A — il conflated fragments de stream et statuts (piège principal documenté dans decision-27, la voie de statut principale gateway/run_turn_progress.py ne porte aucun flag) ; (3) la classe B (approbations, clarifications, warnings classifiés, usage_limit, raisonnement show_reasoning) n'est jamais candidate /me. Livrer un classifieur dédié distinct de _is_tool_progress_message() (le partage de source de vérité avec la gate voice-reply est un point ouvert de decision-27, hors périmètre).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Un envoi avec metadata notify=True n'est jamais classé classe A, même avec un préfixe emoji
- [x] #2 _interim_send=True seul (sans autre flag metadata) ne classe pas le message en classe A
- [x] #3 Les flags metadata is_tool_progress/tool_progress priment sur l'heuristique emoji
- [x] #4 L'heuristique emoji en repli classe les statuts typiques (emoji en début de message) en classe A
- [x] #5 La classe B (approbations, clarifications, raisonnement) n'est jamais classée A
- [x] #6 Aucun changement dans le core hermes-agent (périmètre plugin uniquement, arbitrage 2026-12-26)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : livré par @coder, revue APPROVED par @reviewer (après un round de correction docstring), vérifié VERIFIED par @verifier (suite complète 357 passed / 0 failed). ARBITRAGE D'IMPLÉMENTATION (orchestrator + @architect, 2026-12-27) : la lecture VETO de _interim_send est retenue — la présence de _interim_send INTERDIT la classification classe A, y compris le repli emoji, car le core stampe _interim_send sur TOUS les envois mid-turn y compris les fragments de stream de la vraie réponse (gateway/stream_consumer_fallback.py:518,551) ; la lecture inclusive rouvrirait le piège principal de decision-27. Ordre des signaux figé : veto notify → veto classe B (is_approval_prompt) → flags tool_progress → veto _interim_send → repli emoji. non_conversational délibérément NON honoré (Discord-only, gateway/run.py:465-473). EXCLUSIONS À RISQUE ACCEPTÉ : le heartbeat fallback send (gateway/run_turn.py:1937-1941) et le stuck warning (gateway/run_turn.py:1286-1292) portent _interim_send → exclus de la classe A → rendus en texte normal dans TOUS les modes (y compris masked) jusqu'à ce que le core stampe un flag de rôle public ; révisable alors. Fragilité résiduelle (risque (a) de decision-27) : un contenu réel non-final non-interim commençant par un emoji sans flag serait mal classé A. HANDOFF (notes vivant ici, tasks dépendantes non éditées — single-writer rule) : TASK-55 — _send_text(self, recipient, text, reply_to=None) ne reçoit AUCUN metadata : classifier dans send() (voisinage adapter.py:1408) et passer un booléen down, ou threadder les metadata ; note de câblage consommateur de @reviewer. TASK-57 — doit inclure le test de régression « _interim_send=True + contenu emoji-first → PAS classe A » (cas du piège principal) et les tests de précédence des AC (veto notify, tool_progress prime sur _interim_send, veto is_approval_prompt). TASK-58 — documenter que les valeurs littérales sont sensibles à la casse (ME → normal + WARNING) ET les exclusions à risque accepté (heartbeat fallback / stuck warning rendus en texte normal dans tous les modes).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-54 livrée par @coder, revue APPROVED par @reviewer (après un round de correction docstring), vérifiée VERIFIED par @verifier (suite complète 357 passed / 0 failed). Arbitrage d'implémentation (orchestrator + @architect, 2026-12-27) : lecture VETO de _interim_send retenue (présence du flag interdit la classe A, repli emoji inclus), ordre des signaux figé — veto notify → veto classe B (is_approval_prompt) → flags tool_progress → veto _interim_send → repli emoji —, non_conversational délibérément non honoré (Discord-only). Exclusions à risque accepté (heartbeat fallback gateway/run_turn.py:1937-1941, stuck warning gateway/run_turn.py:1286-1292 : _interim_send → texte normal dans tous les modes jusqu'à un flag de rôle public du core) et notes de handoff pour TASK-55/57/58 consignées dans les implementation notes.
<!-- SECTION:FINAL_SUMMARY:END -->
