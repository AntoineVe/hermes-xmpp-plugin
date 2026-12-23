---
id: TASK-37
title: >-
  fix(adapter): evaluate MUC mention gate on OMEMO-decrypted body,
  decrypt-before-gate scoped to tracked rooms (ticket #23 comment 1753)
status: In Progress
assignee: []
created_date: '2026-12-22T13:36:30Z'
updated_date: '2026-12-22T14:51:41Z'
field_updated_at:
  status: '2026-12-22T14:51:41.571Z'
  content: '2026-12-22T14:51:41.571Z'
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
  - decision-19
  - decision-20
priority: high
type: bug
ordinal: 28000
workflow_history:
  - at: '2026-12-22T13:36:31Z'
    status: To Do
  - at: '2026-12-22T14:51:41Z'
    from: To Do
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket Gitea #23 commentaire 1753. Réordonnancement de _on_message selon l'arbitrage @architect : self-echo → self-message → has_encrypted + known_protected → dedup → déchiffrement OMEMO → gate de mention → suite inchangée. Le gate de mention évalue le body déchiffré AEAD pour les stanzas à payload OMEMO, le body wire pour les stanzas réellement en clair ; jamais de repli wire sur une stanza OMEMO.

Invariants I1-I8 de l'arbitrage : known_protected avant tout return ; dedup avant tout travail OMEMO ; reply_to_text nul sur payload OMEMO (decision-20) ; échec de déchiffrement = drop fail-closed, notice de recovery uniquement post-gate ; XMPP_ALLOW_BOTS=all inchangé, jamais global ; voie DM et salons non trackés inchangés ; logs redacted (_redact_aesgcm_urls).

Référence code : adapter.py:4000-4035 (gate actuel) vs 4083-4085 (decrypt actuel). ADR decision-21 à enregistrer séparément par @tech-writer (statut proposed).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Les 304 tests existants sont verts
- [ ] #2 7 nouveaux pins : stanza OMEMO en salon dont le déchiffré mentionne @nick → dispatch ; déchiffré non mentionné → drop + known_protected sans dispatch sans allow_bots ; stanza mixte (wire @nick, déchiffré non mentionné) → drop ; échec decrypt non mentionné → drop silencieux sans notice ; échec + allow_bots=all → notice recovery ; aucun body déchiffré brut dans les logs ; replay OMEMO dédupliqué → pas de second decrypt_message
- [ ] #3 doc-4 : ajout d'une étape de smoke « mention OMEMO en salon → réponse »
- [ ] #4 ADR decision-21 enregistrée (par @tech-writer, statut proposed)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implémenté sur fix/issue-23-muc-omemo-gate (PR OMEMO MUC gate : decision-21 + pins + fix adapter.py + doc-4), revues en cours, fusion propriétaire requise
<!-- SECTION:NOTES:END -->
