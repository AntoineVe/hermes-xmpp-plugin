---
id: TASK-61
title: >-
  chore(release): préparer la release 2.3.0 — XMPP_STATUS_MODE (PR #49, ticket
  #44)
status: Done
assignee: []
created_date: '2026-12-27T19:08:31Z'
updated_date: '2026-12-27T19:18:01Z'
field_updated_at:
  status: '2026-12-27T19:17:19.399Z'
  content: '2026-12-27T19:18:01.876Z'
labels:
  - chore
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/49
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: medium
type: chore
ordinal: 48000
workflow_history:
  - at: '2026-12-27T19:08:32Z'
    status: To Do
  - at: '2026-12-27T19:17:08Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T19:17:19Z'
    checked: {ac: [1, 2, 3, 4]}
  - at: '2026-12-27T19:17:19Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Instruction propriétaire 2026-12-27 : lever les items de revue non bloquants sur la PR #49 en préparant la prochaine release dans la branche. Bump des trois sources de version de 2.2.1 vers 2.3.0 (pyproject.toml [project] version, plugin.yaml version top-level, __init__.py __version__) — semver mineur pour une fonctionnalité, précédent du repo : features = bumps mineurs — et ajout d'une section [2.3.0] dans CHANGELOG.md avec une entrée Added pour la fonctionnalité XMPP_STATUS_MODE (tri-mode normal/me/masked des messages de statut, decision-27, ticket #44, TASK-53 à TASK-58). Le tag signé reste réservé au propriétaire (précédent decision-5 de TASK-51) : non créé dans la branche.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Les trois sources de version sont alignées sur 2.3.0 (gardé par tests/test_version_sync.py)
- [x] #2 CHANGELOG.md a une section [2.3.0] avec une entrée Added référençant PR #49, ticket #44, TASK-53 à TASK-58 et decision-27
- [x] #3 Suite pytest complète verte et ruff clean sur le commit de release
- [x] #4 Tag signé réservé au propriétaire (decision-5) — non fait dans la branche
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : livré par @coder — trois sources de version bumpées 2.2.1 → 2.3.0 (pyproject.toml [project] version, plugin.yaml version: top-level, __init__.py __version__, formats préservés) ; section CHANGELOG.md [2.3.0] - 2026-12-27 avec entrée Added (réfs PR #49, ticket #44, TASK-53 à TASK-58, decision-27 ; décrit le tri-mode, la sensibilité à la casse + repli WARNING, l'exclusion à risque accepté heartbeat/stuck, le risque accepté masked-drop ponctuation-initiale, refs docs + tests) ; badges de version README.md/README.fr.md alignés sur version-2.3.0-blue (famille de défaut ticket #41, finding reviewer corrigé avant tag) ; aucun tag créé (decision-4/decision-5 : tag signé réservé au propriétaire). Revu APPROVED par @reviewer-7 (5 findings non bloquants, TOUS corrigés : badges, sonde no-leak, contrôle positif de log, assertion triviale, refs+clause CHANGELOG), vérifié VERIFIED par @verifier-7/@verifier-8 (405 passed / 0 failed, test_version_sync vert, ruff clean, pas de tag v2.3.0). AC#4 : tag signé réservé au propriétaire (decision-5) — constaté comme tel, non fait dans la branche.

NOTE CROISÉE TASK-60 : TASK-60 (tests: couverture DM OMEMO des modes me/masked de XMPP_STATUS_MODE — suivi revue PR #49) est livrée dans cette branche mais son fichier de tâche vit sur main (créée là par la session de revue, read-only depuis cette branche via check_active_branches). Livraison : 3 nouveaux tests dans tests/test_status_mode.py épinglant AC1 (mode me OMEMO DM classe A → omemo.encrypt_message() appelé avec msg['body'] commençant par « /me », aucune fuite outer plaintext, la stanza wire est la copie chiffrée), la variante chunking AC1 (4502 caractères → 3 appels encrypt, seul le premier body alimenté préfixé), AC2 (mode masked OMEMO DM → zéro appel encrypt, zéro stanza, SendResult(success=True, message_id=None), aucun contenu de statut dans les logs avec contrôle positif), AC3 (suite + ruff verts). Revue APPROVED @reviewer-7, vérifié VERIFIED @verifier-7/@verifier-8 (405 passed / 0 failed ; mutation spot-checks probants). NOTE POLISH (instruction propriétaire) : test renommé test_mode_me_tts_voice_reply_buffer_receives_raw_text → test_mode_me_plain_text_voice_reply_buffer_stays_raw avec docstring exact, assertions inchangées. ACTION PROPRIÉTAIRE : clôturer TASK-60 sur main au moment de la fusion de la PR #49 (backlog task edit TASK-60 -s Done --check-ac 1,2,3 depuis le checkout main).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-61 livrée par @coder (trois sources de version 2.2.1 → 2.3.0 : pyproject.toml, plugin.yaml, __init__.py, formats préservés ; CHANGELOG.md [2.3.0] - 2026-12-27 avec entrée Added référençant PR #49, ticket #44, TASK-53 à TASK-58, decision-27 ; badges README.md/README.fr.md alignés version-2.3.0-blue ; aucun tag créé — decision-4/decision-5, tag signé réservé au propriétaire), revue APPROVED par @reviewer-7 (5 findings non bloquants tous corrigés), vérifiée VERIFIED par @verifier-7/@verifier-8 (405 passed / 0 failed, test_version_sync vert, ruff clean, pas de tag v2.3.0). AC#4 constaté : tag réservé au propriétaire, non fait dans la branche.
<!-- SECTION:FINAL_SUMMARY:END -->
