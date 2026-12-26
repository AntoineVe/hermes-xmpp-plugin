---
updated_date: '2026-12-26T18:59:56Z'
id: decision-27
title: >-
  Taxonomie des messages non réels (paraverbaux) et rendu XEP-0245 des statuts
  dans le plugin XMPP
date: '2026-12-26T18:50:55Z'
status: accepted
---
# Taxonomie des « messages non réels » (paraverbaux) et rendu XEP-0245 des statuts dans le plugin XMPP

## Contexte

- Ticket Gitea #44 (dépôt canonique git.antoineve.me/AntoineVe/hermes-xmpp-plugin) : rendre les messages paraverbaux/statuts du bot sous forme d'actions XEP-0245 (« /me ») plutôt que de messages texte ordinaires.
- Le core hermes-agent (dépôt externe NousResearch/hermes-agent) distingue la réponse turn-final (payload authoritative de `stream_consumer.finish(final_text)`, metadata `notify=True`) des envois mid-turn, mais : (a) le flag `_interim_send` conflated deux sémantiques — « fragment de la réponse en cours de stream » et « statut mid-turn » ; (b) la voie de statut principale (`gateway/run_turn_progress.py`) n'est marquée d'AUCUN flag ; (c) aucun vocabulaire « paraverbal » n'existe dans le core.
- Aucun adaptateur existant ne rend les statuts sortants visuellement distincts : Slack et Telegram éditent une bulle unique en place (`send_or_update_status`) et ont des notices éphémères ; Discord exclut les statuts de l'historique conversationnel (flag `non_conversational`) ; Relay strippe `_interim_send` avant le wire. IRC rend du « /me » entrant uniquement (CTCP ACTION). Le ticket #44 serait donc une première pour un rendu sortant.
- Sur XMPP aujourd'hui, `_interim_send=True` correspond approximativement à « fragment de la vraie réponse » : rendre du /me sur ce flag transformerait des morceaux de réponse réelle en actions. C'est le piège principal à éviter.

## Décision

1. **Taxonomie en trois états opérationnels** : (a) `final` — la réponse turn-final, réelle ; (b) `interim-fragment` — un chunk de la réponse finale en cours de stream, réel lui aussi, jamais rendu /me ; (c) `paraverbal/statut` — tout envoi qui n'est ni (a) ni (b), non réel.
2. **Définition opérationnelle** : un message est « non réel » si et seulement s'il n'est ni la payload turn-final ni un fragment de celle-ci (critère structurel D1, nécessaire et suffisant). Trois critères affinent le traitement sans jamais suffire seuls : D2 (le contenu décrit le processus plutôt que la réponse), D3 (cycle de vie éditable/éphémère/révocable par nature), D4 (action utilisateur requise).
3. **Trois classes de traitement** :
   - **Classe A — paraverbal pur, candidat /me** : progression d'outils, heartbeats « still working », avertissement « stuck », rappels mémoire/Hindsight, compression de contexte, notices de background, fallback provider, lifecycle, session/startup/shutdown.
   - **Classe B — non réel mais jamais /me** : approbations et clarifications (action requise), warnings classifiés, `usage_limit`, raisonnement du modèle (`show_reasoning` — un /me serait sémantiquement faux).
   - **Classe C — réel** : réponse finale, ses fragments streamés, corrections XEP-0308 portant sur la réponse finale.
4. **Marquage côté plugin uniquement** (arbitrage propriétaire du 2026-12-26) : la classification repose sur le mécanisme existant du plugin (`_is_tool_progress_message` : flags metadata en priorité, puis heuristique emoji en repli). Aucun changement du core hermes-agent dans le périmètre de cette décision ; un marquage core (clé de rôle publique dans le metadata de `send()`) reste une option future documentée.
5. **Périmètre du rendu /me : toute la classe A** (arbitrage propriétaire du 2026-12-26), pas seulement les familles citées dans le ticket #44.
6. **Portée : DM et salons (MUC)** — le rendu /me s'applique partout (arbitrage propriétaire du 2026-12-26), le bruit de groupe en salon étant assumé.
7. Le rendu XEP-0245 est implémenté dans le plugin (préfixe « /me » dans le body émis par `_send_text`), choix réversible couvert par le ticket #44, hors périmètre de changement de contrat.
8. **Le traitement des messages de statut (classe A) est piloté par une variable d'environnement à TROIS MODES** (arbitrage propriétaire du 2026-12-26) : `normal` (défaut — comportement actuel, statuts en messages texte ordinaires), `me` (rendu XEP-0245 en action), `masqué` (les messages de statut ne sont pas envoyés du tout). Ce n'est PAS un booléen : le mode `masqué` permet de désactiver totalement l'envoi de ces messages. Le nom exact de la variable et ses valeurs littérales seront fixés à l'implémentation (point ouvert). Sans la variable positionnée, le mode `normal` s'applique.

## Conséquences

- **Positives** : distinction visuelle des statuts sans dépendre du dépôt externe ; taxonomie documentée et réutilisable par les autres adaptateurs ; cohérent avec le traitement distinct que les autres plateformes réservent déjà aux statuts (édition en place, éphémère, exclusion d'historique).
- **Risques acceptés** : (a) classification par heuristique emoji fragile — mitigée par la priorité absolue flag metadata > heuristique et l'interdiction de reclasser un message final en non réel, même s'il commence par un emoji ; (b) repli des clients ne supportant pas la XEP-0245 : le préfixe « /me » littéral reste visible dans le texte ; (c) bruit en salon (MUC), assumé par le propriétaire ; (d) `_interim_send` ne doit JAMAIS déclencher seul un rendu /me (conflation fragment/statut).
- **Invariant** : un envoi `notify=True` issu de `finish(final_text)` est toujours réel ; aucun adaptateur ne doit le rendre /me.
- la variable tri-mode garantit aucun changement de comportement pour les installations existantes tant qu'elle n'est pas positionnée (défaut `normal`), et offre en plus la possibilité de réduire le bruit en masquant totalement les statuts.

## Alternatives considérées

1. Statu quo avec heuristique emoji propre à chaque adaptateur — rejeté : instable, non partagé, piège du « vrai message commençant par un emoji ».
2. Réutiliser `_interim_send` comme seul signal de classement — rejeté : conflation entre fragments de réponse finale et statuts (les chunks streamés seraient rendus /me).
3. Marquage core via une clé de rôle publique (`message_role`) dans le contrat `base.send()` — non retenu dans cette décision (dépôt externe NousResearch/hermes-agent, arbitrage propriétaire du 2026-12-26) ; option future.
4. Rendu /me limité aux DM — non retenu (arbitrage propriétaire : partout, DM + MUC).
5. Hint sémantique (XEP-0334) plutôt que XEP-0245 — non retenu : le ticket #44 demande explicitement la XEP-0245.
6. Variable d'environnement booléenne (on/off) pour le rendu /me — rejetée par le propriétaire du 2026-12-26 : un tri-mode (normal / me / masqué) couvre aussi le besoin de désactivation totale des statuts.

## Points ouverts (hors périmètre de cette décision)

- Interaction du rendu /me avec XEP-0308 (correction) et XEP-0424 (rétraction) sur un statut.
- Partage de la source de vérité de classification avec la gate voice-reply existante (`_is_tool_progress_message`).
- Articulation avec les tiers `display_config` du core (hors périmètre plugin).
- Réévaluation du marquage core si une contribution à NousResearch/hermes-agent devient possible.
- Nom exact de la variable d'environnement tri-mode et de ses valeurs littérales (`normal` / `me` / `masqué` ou équivalent) — à fixer à l'implémentation selon la convention de nommage du plugin.
