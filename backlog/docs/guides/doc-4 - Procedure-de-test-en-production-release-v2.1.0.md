---
id: doc-4
title: Procédure de test en production — release v2.1.0
created_date: '2026-12-21T21:02:59Z'
updated_date: '2026-12-21T21:06:50Z'
labels:
  - smoke-test
  - production
  - release
type: guide
---
# Procédure de test en production — release v2.1.0

## Objet

Runbook de test de fumée (smoke test) à exécuter manuellement en production par le propriétaire (AntoineVe) **après** la publication du tag signé `v2.1.0`. Ce document ne modifie aucun code et n'accorde aucune autorisation : il décrit uniquement des vérifications en lecture seule contre le serveur XMPP réel.

Références de comportement : `README.md` (section OMEMO, XEP-0461, table des variables d'environnement). Décisions applicables : decision-14 (miroir wiki — ce document sera synchronisé), decision-18/19/20 (comportements à vérifier), decision-7 (avertissement cleartext). Source d'installation canonique : `README.md` (section Installation) — `hermes plugins install rebelcommand/hermes-xmpp-plugin --enable`.

## 1. Prérequis

- [ ] Le tag signé `v2.1.0` est poussé sur la forge canonique.
- [ ] Installer le plugin depuis le tag signé :
  - `hermes plugins install rebelcommand/hermes-xmpp-plugin @ v2.1.0`, ou
  - depuis un chemin local : `hermes plugins install <chemin-local> @ v2.1.0`.
- [ ] `hermes plugins validate` réussit.
- [ ] `hermes doctor` réussit (aucun diagnostic bloquant).
- [ ] Les variables d'environnement XMPP sont confirmées dans `.env` : `XMPP_USER_JID`, `XMPP_PASSWORD`, `XMPP_ALLOWED_USERS` (ou `XMPP_ALLOW_ALL_USERS`), `XMPP_SERVER`, `XMPP_PORT`, `XMPP_OMEMO_ENABLED`, `XMPP_ALLOWED_ROOMS`, `XMPP_MUC_NICK` selon le déploiement.

## 2. Checklist de tests de fumée en direct (serveur réel)

Chaque étape a un résultat attendu et un critère succès/échec. Noter ✅ ou ❌ par étape.

| # | Test | Résultat attendu | Succès si |
|---|------|------------------|-----------|
| 1 | Connexion / login | Le bot se connecte et s'authentifie sans erreur | ✅ si session établie, aucune erreur d'auth dans les logs |
| 2 | DM en clair : envoi/réception | Message plaintext de test envoyé et reçu dans les deux sens | ✅ si le message est délivré en clair dans les deux sens |
| 3 | DM OMEMO | Session OMEMO chiffrée établie ; échange chiffré | ✅ si le contenu est chiffré de bout en bout et **aucune dégradation en clair (plaintext fallback)** n'apparaît dans les logs |
| 4 | MUC : rejoindre un salon + réponse sur mention | Le bot rejoint le salon ; ne répond qu'aux messages le mentionnant (`XMPP_ALLOW_BOTS` non réglé sur `all`) | ✅ si jointure OK et réponse uniquement sur mention |
| 5 | XEP-0461 réponse filée en salon | La réponse du bot ancre sur le **stanza-id canonique attribué par le salon (XEP-0359)** ; si le salon n'en a pas attribué, envoi **non filé** | ✅ si ancre = stanza-id du salon, ou envoi unthreaded quand absent |
| 6 | XEP-0444 réactions 👀/✅ | Réactions envoyées sur cible plaintext ; sur cible OMEMO/protégée : **refus fail-closed** — entrée `WARNING`/`INFO` dans le log, **aucune stanza** envoyée | ✅ si 👀/✅ sur plaintext, et WARNING sans stanza sur cible OMEMO |
| 7 | XEP-0308 édition de message | Édition d'un message envoyé précédemment | ✅ si le destinataire voit la correction |
| 8 | XEP-0424 rétraction (DM) | Message supprimé côté destinataire ; sur cible envoyée en OMEMO : **refusée** (pas de stanza claire) | ✅ si rétraction OK en DM clair, refusée sur cible OMEMO |
| 9 | Média OMEMO entrant (`aesgcm://`) | Téléchargement HTTPS + déchiffrement AES-256-GCM ; le modèle reçoit un **placeholder**, jamais la clé | ✅ si le média est mis en cache et passé comme `media_urls`, la clé n'apparaît nulle part dans les logs |
| 10 | Citation de réponse entrante | Les citations (`reply_to_text`) ne sont extraites **que** des messages plaintext déchiffrés/authentifiés | ✅ si aucune citation extraite d'un message OMEMO |

## 3. Ce qu'il faut capturer

- Logs aux niveaux `WARNING` et `INFO` pendant toute l'exécution.
- **Aucun secret** : ne jamais coller de clés, tokens, mots de passe dans le rapport.
- **Redacter** les URLs `aesgcm://` (la clé est dans le fragment) avant de partager quoi que ce soit.

## 4. Procédure de rollback

1. Réinstaller le tag précédent : `hermes plugins install rebelcommand/hermes-xmpp-plugin @ v2.0.0` (ou chemin local équivalent).
2. Relancer `hermes plugins validate` et `hermes doctor`.
3. Refaire les étapes 1–2 de la checklist pour confirmer le retour à la normale.

## 5. Critères globaux de réussite

- ✅ Runbook réussi si toutes les étapes 1–10 passent. Un ❌ sur une étape autre que 3/6/8/9/10 peut être documenté avec logs sans échec global.
- ❌ Échec global si : un ❌ sur l'une des étapes 3, 6, 8, 9 ou 10 — plaintext fallback en session OMEMO (étape 3), stanza claire envoyée sur cible protégée (étapes 6/8), clé aesgcm dans les logs (étape 9), ou citation extraite d'un contenu OMEMO (étape 10) → déclencher le rollback (section 4). Un ❌ sur ces étapes est toujours un échec global, même documenté avec logs.
