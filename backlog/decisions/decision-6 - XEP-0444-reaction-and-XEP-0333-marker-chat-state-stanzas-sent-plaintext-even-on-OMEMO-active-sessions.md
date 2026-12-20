---
id: decision-6
title: >-
  XEP-0444 reaction and XEP-0333 marker/chat-state stanzas sent plaintext even
  on OMEMO-active sessions
date: '2026-12-20T15:28:00Z'
status: accepted
---
# Decision : les stanzas XEP-0444 (reactions) et XEP-0333 (markers/chat-state) sont envoyees en clair (plaintext) meme sur les DM actifs OMEMO et dans les rooms XMPP_ROOM_OMEMO=true

## Context
Ruling explicite d'AntoineVe le 2026-12-20, emis lors de la revue de la PR Gitea #1 (port XEP-0444, TASK-21). slixmpp-omemo ne peut pas chiffrer les stanzas sans body : `encrypt_message()` retourne None pour elles (l'enveloppe SCE de twomemo n'est pas implementee). C'est coherent avec decision-1, dont la porte de defaillance (fail-closed) ne couvre que les BODIES de message — les stanzas de signalisation sans body sont hors de son perimetre.

## Decision
1. Les stanzas XEP-0444 (reactions) et XEP-0333 (chat-state/markers) sont envoyees en PLAINTEXT meme sur les DM avec OMEMO actif et dans les rooms avec XMPP_ROOM_OMEMO=true, car slixmpp-omemo ne peut pas chiffrer les stanzas sans body (`encrypt_message()` retourne None ; SCE de twomemo non implemente).
2. C'est coherent avec decision-1 : le fail-closed de decision-1 couvre uniquement les BODIES de message ; les stanzas de signalisation sans body sont hors de son perimetre.
3. En reception, les stanzas de metadonnees sans body ne doivent pas alterer le suivi d'etat de chat OMEMO (chat-state tracking).
4. Documente dans les docstrings de `_send_reaction`/`_send_displayed_marker`, le README et les corps de commits.

## Consequences
- Les reactions et markers visibles en clair sur le reseau meme en session OMEMO ; pas de fail-closed possible pour ces stanzas tant que slixmpp-omemo ne chiffre pas les stanzas sans body.
- Le suivi d'etat de chat OMEMO en inbound reste inalter par les stanzas de metadonnees sans body.

## Alternatives rejetees
- Chiffrer ces stanzas via une enveloppe SCE (twomemo) : rejete, non implemente dans slixmpp-omemo (`encrypt_message()` retourne None pour les stanzas sans body).
- Bloquer l'envoi de ces stanzas en session OMEMO (fail-closed etendu) : rejete, hors du perimetre fail-closed de decision-1 et perte de fonctionnalite (reactions, accusés de lecture).

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (explicite), lors de la revue de la PR Gitea #1 (TASK-21). Revoir si slixmpp-omemo implemente le chiffrement des stanzas sans body (SCE/twomemo).
