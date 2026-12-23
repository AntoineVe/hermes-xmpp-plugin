---
id: TASK-40
title: >-
  tests: nettoyer les formulations obsolètes du contournement
  XMPP_ALLOW_BOTS=all hors diff
status: To Do
assignee: []
created_date: '2026-12-22T15:01:26Z'
updated_date: '2026-12-22T15:18:28Z'
field_updated_at:
  content: '2026-12-22T15:18:28.543Z'
labels:
  - backend
  - test
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/23
priority: low
type: task
ordinal: 31000
workflow_history:
  - at: '2026-12-22T15:01:27Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Constat reviewer PR-2 (P2.4) : affirmations pré-existantes obsolètes hors diff — tests/test_muc_omemo.py:257-261 et :382-384, tests/test_muc_mentions.py:27-30 affirment qu'une stanza chiffrée de salon ne peut pas mentionner le bot et doit contourner le gate via XMPP_ALLOW_BOTS=all ; les 7 pins decrypt_before_gate (branche fix/issue-23-muc-omemo-gate) disprouvent cela. Hors diff = non éligible decision-8. Réf : ticket #23.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Les trois passages reformulés (tests/test_muc_omemo.py:257-261 et :382-384, tests/test_muc_mentions.py:27-30)
- [ ] #2 Suite complète verte
<!-- AC:END -->
