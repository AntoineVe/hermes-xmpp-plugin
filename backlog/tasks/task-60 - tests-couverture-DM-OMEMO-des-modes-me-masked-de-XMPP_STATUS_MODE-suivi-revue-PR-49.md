---
id: TASK-60
title: >-
  tests: couverture DM OMEMO des modes me/masked de XMPP_STATUS_MODE (suivi
  revue PR #49)
status: Done
assignee: []
created_date: '2026-12-27T18:59:29Z'
updated_date: '2026-12-27T21:05:58Z'
field_updated_at:
  status: '2026-12-27T21:05:58.724Z'
  content: '2026-12-27T21:05:53.583Z'
labels:
  - test
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/49
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
documentation:
  - doc-3
decisions:
  - decision-27
priority: medium
type: task
ordinal: 42000
workflow_history:
  - at: '2026-12-27T18:59:30Z'
    status: To Do
  - at: '2026-12-27T21:05:46Z'
    from: To Do
    status: In Progress
    checked: {ac: [1, 2, 3]}
  - at: '2026-12-27T21:05:58Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Suivi de la revue Gitea PR #49 (doc-3 étape 6), avis @architect (invariant 3) : aucun test ne couvre le chemin DM OMEMO des modes me et masked de XMPP_STATUS_MODE (decision-27). TASK-57 couvre les modes DM/MUC sans le cas OMEMO actif ; les autres follow-ups restent dans TASK-57/TASK-58.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 AC1: en mode me sur DM avec OMEMO actif, un statut de classe A appelle omemo.encrypt_message() avec msg["body"] commençant par "/me " ; aucun body outer en clair ne contient le texte du statut ni le préfixe (aucune fuite).
- [x] #2 AC2: en mode masked sur DM avec OMEMO actif, aucun appel à omemo.encrypt_message(), aucune stanza construite, et les logs ne contiennent pas le contenu du statut.
- [x] #3 AC3: les tests passent avec la suite existante (pytest) et ruff reste propre.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Livraison 2026-12-27 (PR #49, branche feat/xmpp-status-mode) : 3 nouveaux tests dans tests/test_status_mode.py épinglant AC1 (mode me OMEMO DM classe A : omemo.encrypt_message() appelé avec msg['body'] commençant par « /me », aucune fuite outer plaintext du texte de statut ni du préfixe, la stanza wire est la copie chiffrée), la variante chunking AC1 (4502 caractères → 3 appels encrypt, seul le premier body alimenté préfixé, invariants de réassemblage), AC2 (mode masked OMEMO DM → zéro appel encrypt, zéro stanza, SendResult(success=True, message_id=None), aucun contenu de statut dans les logs avec contrôle positif), AC3 (suite + ruff verts).

Revue APPROVED @reviewer-7, vérifié VERIFIED @verifier-7 et @verifier-8 (405 passed / 0 failed ; mutation spot-checks : préfixe neutralisé → les tests AC1 échouent ; masked non-droppant → le test AC2 échoue ; mutation de fuite indépendante dans une copie isolée /tmp → les sondes renforcées attrapent la fuite là où l'ancienne sonde l'avait manquée).

NOTE POLISH (instruction propriétaire) : le test test_mode_me_tts_voice_reply_buffer_receives_raw_text a été renommé en test_mode_me_plain_text_voice_reply_buffer_stays_raw avec un docstring exact (assertions inchangées) — finding du reviewer sur le fichier de TASK-57, corrigé dans le diff de TASK-60.

NOTE DE PROCESSUS : cette fiche vit sur main (créée par la session de revue OpenCode, fichier non suivi dans git) ; clôture effectuée dans le checkout main le 2026-12-27. Le commit de cette clôture reste à faire sur main après la fusion de la PR #49 et la mise à jour du checkout (voir note croisée dans TASK-61).
<!-- SECTION:NOTES:END -->
