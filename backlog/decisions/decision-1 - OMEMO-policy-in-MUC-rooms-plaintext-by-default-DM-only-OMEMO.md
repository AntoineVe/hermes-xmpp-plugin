---
id: decision-1
title: OMEMO policy in MUC rooms - plaintext by default (DM-only OMEMO)
status: accepted
date: 2026-12-19
---
# Decision : salons MUC en clair par defaut (OMEMO reserve aux DM)

## Contexte
Le plugin xmpp-platform est DM-only. Objectif : supporter des salons MUC (XEP-0045) multi-agents. slixmpp-omemo a un support MUC partiel et la distribution des cles OMEMO vers tous les devices/agents d un salon est incertaine. Le plugin est fail-closed en DM (jamais de repli clair).

## Decision
Dans les salons (chat_type="group"), les messages sont envoyes en clair par defaut, avec un warning loggue une fois par salon. OMEMO reste actif et fail-closed en DM. Un opt-in XMPP_ROOM_OMEMO=true tente OMEMO MUC si slixmpp-omemo le supporte pour ce salon ; si le chiffrement echoue en room avec l opt-in, aucun repli clair silencieux : le message n est pas envoye et l erreur est logguee (fail-closed meme avec opt-in).

## Consequences
- adapter.py : les rooms sont traites comme chat_type="group", chat_id = JID bare du salon, user_id = nick (resource).
- Aucun changement du comportement DM (OMEMO fail-closed inchange).
- Un warning clair est emis a la connexion du salon si le salon est en clair.

## Alternatives rejetees
- Fail-closed strict (refuser le salon si OMEMO MUC indisponible) : rejete, rend les salons multi-agents impraticables.
- OMEMO MUC si dispo sinon repli clair silencieux : rejete, contraire a la posture fail-closed du plugin.

## Suivi
Decision prise par l utilisateur (Antoine) le 2026-12-19. Revoir si slixmpp-omemo gagne un support MUC fiable ou si MLS est adopte.
