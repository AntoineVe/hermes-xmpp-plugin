---
updated_date: '2026-12-22T15:55:41Z'
id: decision-21
title: >-
  MUC mention gate evaluated on OMEMO-decrypted body (decrypt-before-gate,
  scoped to tracked rooms); dedup before any OMEMO work; recovery notice only
  post-gate — addendum to decision-1/18/19/20 (ticket #23, commentaire 1753)
date: '2026-12-22T13:36:40Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
Défaut confirmé en production sur v2.1.0 (ticket #23, commentaire 1753) : dans _on_message, le gate de mention TASK-8 lit le body wire (msg.get("body",""), adapter.py:4000-4003) avant le premier decrypt_message (adapter.py:4083-4085) ; _is_mentioned("") → False, donc toute stanza OMEMO de salon sans body clair est écartée sans tentative de déchiffrement, même si le payload déchiffré mentionne @nick. known_protected est correctement enregistré avant le return (adapter.py:4019-4028). Forces en présence : routage par mention (TASK-8, anti-boucles entre bots) vs contenu réel véhiculé uniquement par le payload OMEMO (decision-1/7 : salons en clair par défaut ; decision-19/20 : aucun mélange, fail-closed).
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
1. Réordonnancement de _on_message : self-echo → self-message → détection has_encrypted + enregistrement known_protected → dedup → déchiffrement OMEMO → gate de mention → suite inchangée. Le gate évalue _is_mentioned sur le body déchiffré authentifié pour les stanzas à payload OMEMO, sur le body wire pour les stanzas réellement en clair ; jamais de repli sur le body wire d'une stanza OMEMO (decision-19/20). 2. Dedup avant tout travail OMEMO : un replay n'est jamais déchiffré. 3. Échec de déchiffrement : stanza supprimée fail-closed ; la notice de recovery (et recover_stale_session) n'est exécutée que si la stanza passe le gate (mention ou XMPP_ALLOW_BOTS=all) — jamais de message XMPP à un occupant non mentionné. 4. known_protected reste enregistré avant tout return post self-echo/self-message ; known_plaintext reste post-gate. 5. XMPP_ALLOW_BOTS=all inchangé, contournement unique, jamais activé globalement. 6. reply_to_text reste nul pour toute stanza à payload OMEMO (decision-20 non modifié). 7. Aucun changement de la voie DM, des salons non trackés, ni de l'accounting _omemo_chats (decision-1).
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Le bot répond désormais aux messages OMEMO de salon qui le mentionnent dans le payload chiffré (bug 1753 corrigé) ; le gate gagne en intégrité (texte AEAD authentifié au lieu du body wire non authentifié des stanzas mixtes) ; coût : un déchiffrement par stanza OMEMO de salon tracké (borné par dedup) et des WARNING de déchiffrement possibles pour des stanzas non mentionnées. Devient plus difficile : distinguer « non mentionné » de « indéchiffrable » côté logs (documenté) ; revenir en arrière casserait la réponse OMEMO en salon. 304 tests verts requis + 7 nouveaux pins (stanza OMEMO mentionnée dans le déchiffré → dispatch ; déchiffré non mentionné → drop + known_protected sans dispatch sans allow_bots ; stanza mixte wire mentionné/déchiffré non mentionné → drop ; échec decrypt non mentionné → drop silencieux sans notice ; échec + allow_bots=all → notice recovery ; aucun body déchiffré brut dans les logs ; replay OMEMO dedup → pas de second decrypt_message). doc-4 : nouvelle étape de smoke (mention OMEMO en salon → réponse).
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
- Gate inchangé (statut quo) : rejeté, défaut confirmé en production. - « Toute stanza OMEMO de salon passe le gate » : rejeté, dispatch systématique vers le LLM, boucles entre bots possibles, contraire à TASK-8. - Gate sur body wire des stanzas mixtes en plus du déchiffré : rejeté, decision-19/20 (body wire non authentifié). - Activer XMPP_ALLOW_BOTS=all : rejeté, supprime l'anti-boucles. SUPERSEDE : aucun (decision-1/6/7/17/18/19/20 non modifiées).
<!-- SECTION:ALTERNATIVES:END -->

