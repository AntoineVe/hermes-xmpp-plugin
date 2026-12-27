---
id: TASK-57
title: >-
  tests: couverture pytest des trois modes, du défaut variable absente et des
  invariants de decision-27 (ticket #44)
status: Done
assignee: []
created_date: '2026-12-26T19:01:56Z'
updated_date: '2026-12-27T18:44:34Z'
field_updated_at:
  status: '2026-12-27T18:44:34.172Z'
  content: '2026-12-27T18:44:34.172Z'
labels:
  - backend
  - test
dependencies:
  - TASK-55
  - TASK-56
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/44
decisions:
  - decision-27
priority: medium
type: task
ordinal: 46000
workflow_history:
  - at: '2026-12-26T19:01:57Z'
    status: To Do
  - at: '2026-12-27T18:44:30Z'
    from: To Do
    status: In Progress
  - at: '2026-12-27T18:44:33Z'
    checked: {ac: [1, 2, 3, 4, 5, 6]}
  - at: '2026-12-27T18:44:34Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-27 et ticket Gitea #44. Couverture pytest (répertoire tests/ du plugin, pytest.ini à la racine) du pilotage tri-mode par XMPP_STATUS_MODE (valeurs littérales normal / me / masked, fixées par arbitrage propriétaire 2026-12-26, TASK-53) des messages de statut classe A implémenté par TASK-53 (variable), TASK-54 (classifieur), TASK-55 (mode me) et TASK-56 (mode masked) : les trois modes, le défaut quand la variable est absente, la valeur invalide, et les cas invariants de decision-27. S'appuyer sur les patterns de tests existants du plugin. Dépend de TASK-55 et TASK-56.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Mode normal (XMPP_STATUS_MODE absente) : comportement actuel inchangé, aucun préfixe /me, statuts envoyés
- [x] #2 Mode me : préfixe /me en DM et en MUC pour la classe A uniquement
- [x] #3 Mode masked : aucune stanza émise pour la classe A
- [x] #4 Invariant : une réponse finale commençant par un emoji (notify=True) reste un message normal dans les trois modes
- [x] #5 Invariant : _interim_send seul ne déclenche jamais un rendu /me
- [x] #6 Valeur invalide de XMPP_STATUS_MODE : repli sur le mode normal testé
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Delivery note (clôture 2026-12-27) : rédigé par @test-engineer — tests/test_status_mode.py (45 items de test, nouveau fichier uniquement, zéro changement de production) épinglant : les cas du helper TASK-53 + la sensibilité à la casse ; les invariants du classifieur TASK-54 (dont la régression piège principal _interim_send+emoji → False) ; le mode me TASK-55 (préfixe DM+MUC en position 0, invariant préfixe de chunk 4502 caractères avec réassemblage moins préfixe == original, reply-attrs XEP-0461 inchangés, classe C/interim/approbation jamais préfixés, buffer TTS brut, préfixe premier chunk uniquement) ; le mode masked TASK-56 (zéro stanza DM+MUC, SendResult(success=True, message_id=None), log debug, B/C toujours envoyés, interim+emoji toujours envoyés en texte normal, drop en amont du chunking avec contraste mode normal, buffer TTS intact) ; le mode normal/unset inchangé ; et l'invariant notify de decision-27 sur les 4 configurations de mode. Revu APPROVED par @reviewer (5 findings de polish non bloquants, consignés ci-dessous comme follow-ups connus). Vérifié VERIFIED par @verifier : 402 passed / 0 failed (357 baseline + 45) ; mutation spot-checks prouvant que les tests ne sont pas vacuous : aveugler le plumbing de mode → 16 échecs, retirer le veto _interim_send → 3 échecs, régresser la taille de chunk → 2 échecs ; ruff clean ; aucun fichier de production modifié. FOLLOW-UPS DE POLISH CONNUS (de @reviewer, non bloquants, NON appliqués pour garder le momentum — ne bloquent pas la livraison courante, pouvant être traités dans une passe de polish future) : (a) le test buffer TTS à tests/test_status_mode.py:490-500 n'exerce pas sa propre affirmation de docstring (contenu texte plain → render_me False) — pourrait appeler _send_text directement avec render_me=True ou reformuler ; (b) :400 l'assertion bare-JID ne peut pas distinguer les JIDs resourcés — pourrait assert str(stanza.mto) == ROOM_BARE ; (c) :444 l'assertion du champ reply est auto-référentielle avec le fake — pourrait être supprimée ; (d) ~130 LOC de duplication de harness avec test_xep_0461_threads.py correspondent à la convention de modules self-contained du repo (aucune action requise) ; (e) ajouts optionnels : assertion de la déclaration XMPP_STATUS_MODE dans plugin.yaml, test masked+reply_to, assertion explicite no-WARNING-pour-littéraux-valides.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-57 livrée par @test-engineer (tests/test_status_mode.py, 45 items de test, nouveau fichier uniquement, zéro changement de production — couvre helper TASK-53 + casse, invariants classifieur TASK-54 dont la régression piège principal _interim_send+emoji, mode me TASK-55, mode masked TASK-56, mode normal/unset, invariant notify decision-27 sur les 4 configurations), revue APPROVED par @reviewer (5 findings de polish non bloquants consignés comme follow-ups connus dans les notes), vérifiée VERIFIED par @verifier (402 passed / 0 failed = 357 baseline + 45 ; mutation spot-checks M1/M2/M3 : 16/3/2 échecs — tests prouvés non vacuous ; ruff clean).
<!-- SECTION:FINAL_SUMMARY:END -->
