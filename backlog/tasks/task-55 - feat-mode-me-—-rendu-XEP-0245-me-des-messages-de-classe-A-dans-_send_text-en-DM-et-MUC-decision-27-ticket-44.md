---
id: TASK-55
title: >-
  feat: mode me — rendu XEP-0245 /me des messages de classe A dans _send_text()
  en DM et MUC (decision-27, ticket #44)
status: Done
assignee: []
created_date: '2026-12-26T19:01:50Z'
updated_date: '2026-12-27T17:56:48Z'
field_updated_at:
  status: '2026-12-27T17:56:48.874Z'
  content: '2026-12-27T17:56:48.875Z'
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
priority: high
type: feature
ordinal: 44000
workflow_history:
  - at: '2026-12-26T19:01:50Z'
    status: To Do
  - at: '2026-12-27T17:56:44Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T17:56:48Z'
    checked: {ac: [1, 2, 3, 4, 5, 6]}
  - at: '2026-12-27T17:56:48Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 points 5-7 (périmètre : toute la classe A ; portée DM et MUC, arbitrage propriétaire 2026-12-26 ; rendu implémenté dans le plugin via préfixe /me dans le body émis par _send_text, adapter.py:2275) et ticket Gitea #44. Quand le mode me est actif (variable tri-mode fixée par TASK-53) et que l'envoi est classé classe A (TASK-54), le body émis commence par /me (XEP-0245). Cadrage requis : (a) le préfixe /me doit être en position 0 du body AVANT le découpage en chunks de 2000 caractères (_WIRE_CHUNK_SIZE) pour que le premier chunk porte le préfixe ; (b) expliciter l'interaction avec XEP-0461 (reply threading sur le premier chunk, TASK-22) — le threading reste inchangé, le préfixe vit dans le body ; (c) mtype chat (DM) et groupchat (MUC) tous deux couverts. Repli documenté de decision-27 : les clients ne supportant pas XEP-0245 affichent le préfixe /me littéral dans le texte (risque accepté). Dépend de TASK-53 (variable tri-mode) et TASK-54 (classifieur classe A).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 En mode me, un message classe A émis en DM (mtype chat) a un body commençant par /me
- [x] #2 En mode me, un message classe A émis en MUC (mtype groupchat) a un body commençant par /me
- [x] #3 Le préfixe /me est en position 0 du body avant le chunking 2000 caractères (premier chunk préfixé)
- [x] #4 Le reply threading XEP-0461 sur le premier chunk est inchangé (préfixe dans le body, pas dans les attributs de threading)
- [x] #5 En mode normal (défaut), aucun body n'est préfixé — comportement actuel strictement inchangé
- [x] #6 Un message de classe C (réponse finale, notify=True) n'est jamais préfixé /me, même en mode me
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : livré par @coder — send() calcule render_me = (mode == me) ET _is_class_a_status_message(content, metadata), passé en keyword arg à _send_text(render_me: bool = False) qui préfixe « /me » en position 0 du body AVANT le chunking _WIRE_CHUNK_SIZE ; signature publique de send() inchangée ; préfixe appliqué dans _send_text donc le buffer TTS voice-reply garde le texte brut. Revu APPROVED par @reviewer (findings non bloquants uniquement). Vérifié VERIFIED par @verifier : suite complète 357 passed / 0 failed ; 10 behavior checks exécutés dont le cas de chunking 4502 caractères, l'invariant des attributs de reply, le no-drop en mode masked, et le buffer TTS brut ; les 6 AC exécutés green (DM/MUC, invariant préfixe de chunk, threading XEP-0461 inchangé, cas classe C/veto, masked intact, buffer TTS brut). HANDOFF (notes vivant ici, tasks dépendantes non éditées — single-writer rule) : TASK-57 — épingler les checks exécutés par le verifier comme tests de régression commités : matrice de modes (normal/me/masked/unset), invariant préfixe de chunk (premier chunk commence par « /me », réassemblage moins préfixe == original), invariant des attributs de reply (XEP-0461 inchangé), no-drop en masked (TASK-56 changera ceci — coordonner), buffer TTS texte brut, plus les invariants TASK-54 déjà notés (interim+emoji → pas A, veto notify, précédence). Optionnel : folded dans le commit de tests, le reorder de 3 lignes corrigeant le log debug len(text) (off by 4 en mode me). TASK-58 — documenter : (a) seul le PREMIER chunk porte « /me » (un statut classe A de plus de ~1996 caractères se rend en action + continuations en texte plain) ; (b) un body classe A commençant déjà par « /me » reçoit un double préfixe (risque accepté) ; (c) les bodies non flaggés commençant par une ponctuation (ex. « /help ») sont classés A (risque accepté (a)) ; (d) valeurs littérales sensibles à la casse ; (e) les exclusions à risque accepté (heartbeat fallback / stuck warning en texte normal dans tous les modes) ; (f) les clients non XEP-0245 voient le préfixe littéral « /me » (la MUC est plaintext par défaut).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-55 livrée par @coder (render_me calculé dans send() = mode me ET classifieur classe A, threadé en keyword arg vers _send_text(render_me: bool = False) qui préfixe « /me » en position 0 avant le chunking _WIRE_CHUNK_SIZE ; signature publique inchangée ; buffer TTS voice-reply en texte brut), revue APPROVED par @reviewer (findings non bloquants), vérifiée VERIFIED par @verifier (357 passed / 0 failed, 10 behavior checks dont chunking 4502 caractères, invariant reply-attrs, no-drop masked, TTS brut ; 6 AC green). Notes de handoff pour TASK-57 (tests de régression à épingler) et TASK-58 (points de documentation a–f) consignées dans les implementation notes.
<!-- SECTION:FINAL_SUMMARY:END -->
