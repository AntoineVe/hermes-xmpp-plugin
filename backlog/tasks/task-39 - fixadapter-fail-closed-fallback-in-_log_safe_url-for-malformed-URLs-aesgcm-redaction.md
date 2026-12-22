---
id: TASK-39
title: >-
  fix(adapter): fail-closed fallback in _log_safe_url for malformed URLs (aesgcm
  redaction)
status: To Do
assignee: []
created_date: '2026-12-22T14:51:31Z'
labels:
  - backend
  - bug
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
documentation:
  - doc-4
decisions:
  - decision-18
  - decision-20
priority: low
type: bug
ordinal: 30000
workflow_history:
  - at: '2026-12-22T14:51:32Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Réserve mineure relevée par @architect (arbitrage Q5, session du 2026-12-22, ticket #23) : _log_safe_url (adapter.py:~342-359) renvoie l'URL brute si urlparse lève une exception (ex. bracket IPv6 mal formé) — fail-open théorique pour une URL aesgcm malformée passée aux logs d'URL.

Recommandation @architect : fallback fail-closed (except → _redact_aesgcm_urls(url)) + pin de test P6b sur URL malformée, dans une tâche SÉPARÉE (ne pas l'inclure dans TASK-37/PR-2).

Contexte : decision-18 hardening r8 (logs via _log_safe_url/_redact_aesgcm_urls), decision-20 (whole-token aesgcm://\S+ pour le texte modèle) ; le testeur production (ticket #23 commentaire 1751) n'a trouvé aucune clé en clair.

Référence : ticket #23, arbitrage @architect Q5.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Une URL malformée (urlparse lève une exception) n'est jamais retournée brute — repli sur la redaction whole-token (_redact_aesgcm_urls)
- [ ] #2 Pin de test P6b sur URL aesgcm malformée (ex. bracket IPv6 mal formé)
- [ ] #3 Aucun changement de comportement pour les URL bien formées
- [ ] #4 Suite complète verte
<!-- AC:END -->
