---
id: decision-17
title: >-
  XEP-0424 retraction is a body-less stanza: plaintext even on OMEMO sessions —
  addendum to decision-6
date: '2026-12-20T23:45:00Z'
status: accepted
---
# Decision : les stanzas XEP-0424 (retraction <retract/>) sont des stanzas de signalisation sans body, envoyees en PLAINTEXT meme sur les sessions OMEMO actives — addendum a decision-6

## Context
decision-6 enumere nommément XEP-0444 (reactions) et XEP-0333 (markers/chat-state), mais son item 2 enonce la regle generale : le fail-closed de decision-1 ne couvre que les BODIES de message, et les stanzas de signalisation sans body sont hors de son perimetre. Cette regle s'applique telle quelle a la retraction XEP-0424. Le port TASK-23 (branche port/xep-0424-retraction) l'a appliquee : la retraction est envoyee en clair sur les DM OMEMO (zero appel a encrypt_message, `encrypt_message()` retourne None pour les stanzas sans body), pine par le test test_retraction_in_omemo_dm_is_plaintext_zero_encrypt_calls ; la retraction en MUC est refusee (fastfinge@c04530e, XEP-0424 section 5.1 exige le stanza-id attribue par la room). Le revue de TASK-23 (finding F1) demande que cela soit rendu explicite plutot que derive.

## Decision
1. Les stanzas XEP-0424 <retract/> sont des stanzas de signalisation sans body : elles sont envoyees en PLAINTEXT meme sur les sessions OMEMO actives, conformement a l'item 2 de decision-6.
2. Sites de documentation concernes : le docstring de adapter.delete_message, la section OMEMO du README et les notes de TASK-23.
3. decision-6 elle-meme reste inchangee (decision acceptee, jamais reecrite) ; le present addendum etend seulement son enumeration.
4. SUPERSEDE : aucun.

## Consequences
- Troisieme application de la regle desormais explicite : apres XEP-0444 et XEP-0333, XEP-0424 rejoint les stanzas sans body envoyees en clair sur le reseau meme en session OMEMO.
- Aucun changement de comportement du code merge/porte ; le test existant pince deja ce comportement.

## Alternatives rejetees
- Etendre le fail-closed de decision-1 aux stanzas sans body : rejete, hors du perimetre fail-closed de decision-1 et rendrait la retraction impossible en DM OMEMO (`encrypt_message()` retourne None pour ces stanzas).
- Chiffrer la retraction via une enveloppe SCE (twomemo) : rejete, non implemente dans slixmpp-omemo.

## Suivi
Propose par le reviewer de TASK-23 (finding F1) le 2026-12-20. En attente d'acceptation par AntoineVe. Revoir si slixmpp-omemo implemente le chiffrement des stanzas sans body (SCE/twomemo).
