---
id: TASK-54
title: >-
  feat: classification plugin-side des messages de classe A
  (paraverbaux/statuts) réutilisant le mécanisme _is_tool_progress_message
  (decision-27, ticket #44)
status: To Do
assignee: []
created_date: '2026-12-26T19:01:45Z'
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
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 (arbitrage propriétaire 2026-12-26 : marquage côté plugin uniquement, aucun changement du core hermes-agent) et ticket Gitea #44. La classification des messages de classe A (paraverbal pur, candidat /me : progression d'outils, heartbeats still working, avertissement stuck, rappels mémoire/Hindsight, compression de contexte, notices de background, fallback provider, lifecycle, session/startup/shutdown) réutilise le mécanisme existant _is_tool_progress_message() (adapter.py:1393) : flags metadata en priorité, heuristique préfixe emoji en repli. Invariants de decision-27 à respecter impérativement : (1) un envoi notify=True issu du chemin turn-final (finish(final_text)) est TOUJOURS réel, jamais classé A même s'il commence par un emoji ; (2) le flag _interim_send seul ne doit JAMAIS suffire à classifier un message en classe A — il conflated fragments de stream et statuts (piège principal documenté dans decision-27, la voie de statut principale gateway/run_turn_progress.py ne porte aucun flag) ; (3) la classe B (approbations, clarifications, warnings classifiés, usage_limit, raisonnement show_reasoning) n'est jamais candidate /me. Livrer un classifieur dédié distinct de _is_tool_progress_message() (le partage de source de vérité avec la gate voice-reply est un point ouvert de decision-27, hors périmètre).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Un envoi avec metadata notify=True n'est jamais classé classe A, même avec un préfixe emoji
- [ ] #2 _interim_send=True seul (sans autre flag metadata) ne classe pas le message en classe A
- [ ] #3 Les flags metadata is_tool_progress/tool_progress priment sur l'heuristique emoji
- [ ] #4 L'heuristique emoji en repli classe les statuts typiques (emoji en début de message) en classe A
- [ ] #5 La classe B (approbations, clarifications, raisonnement) n'est jamais classée A
- [ ] #6 Aucun changement dans le core hermes-agent (périmètre plugin uniquement, arbitrage 2026-12-26)
<!-- AC:END -->
