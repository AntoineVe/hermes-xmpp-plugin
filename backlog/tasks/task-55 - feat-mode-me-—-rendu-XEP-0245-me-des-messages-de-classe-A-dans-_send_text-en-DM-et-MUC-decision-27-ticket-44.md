---
id: TASK-55
title: >-
  feat: mode me — rendu XEP-0245 /me des messages de classe A dans _send_text()
  en DM et MUC (decision-27, ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:50Z'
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
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 points 5-7 (périmètre : toute la classe A ; portée DM et MUC, arbitrage propriétaire 2026-12-26 ; rendu implémenté dans le plugin via préfixe /me dans le body émis par _send_text, adapter.py:2275) et ticket Gitea #44. Quand le mode me est actif (variable tri-mode fixée par TASK-53) et que l'envoi est classé classe A (TASK-54), le body émis commence par /me (XEP-0245). Cadrage requis : (a) le préfixe /me doit être en position 0 du body AVANT le découpage en chunks de 2000 caractères (_WIRE_CHUNK_SIZE) pour que le premier chunk porte le préfixe ; (b) expliciter l'interaction avec XEP-0461 (reply threading sur le premier chunk, TASK-22) — le threading reste inchangé, le préfixe vit dans le body ; (c) mtype chat (DM) et groupchat (MUC) tous deux couverts. Repli documenté de decision-27 : les clients ne supportant pas XEP-0245 affichent le préfixe /me littéral dans le texte (risque accepté). Dépend de TASK-53 (variable tri-mode) et TASK-54 (classifieur classe A).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 En mode me, un message classe A émis en DM (mtype chat) a un body commençant par /me
- [ ] #2 En mode me, un message classe A émis en MUC (mtype groupchat) a un body commençant par /me
- [ ] #3 Le préfixe /me est en position 0 du body avant le chunking 2000 caractères (premier chunk préfixé)
- [ ] #4 Le reply threading XEP-0461 sur le premier chunk est inchangé (préfixe dans le body, pas dans les attributs de threading)
- [ ] #5 En mode normal (défaut), aucun body n'est préfixé — comportement actuel strictement inchangé
- [ ] #6 Un message de classe C (réponse finale, notify=True) n'est jamais préfixé /me, même en mode me
<!-- AC:END -->
