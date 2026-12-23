---
id: doc-4
title: Procédure de test en production — release v2.1.1
created_date: '2026-12-21T21:02:59Z'
updated_date: '2026-12-23T12:46:33Z'
labels:
  - smoke-test
  - production
  - release
type: guide
---
# Procédure de test en production — release v2.1.1

## Objet

Runbook de test de fumée (smoke test) à exécuter manuellement en production par le propriétaire (AntoineVe) **après** la publication du tag signé `v2.1.1`. Ce document ne modifie aucun code et n'accorde aucune autorisation : il décrit uniquement des vérifications en lecture seule contre le serveur XMPP réel.

Références de comportement : `README.md` (section OMEMO, XEP-0461, table des variables d'environnement). Décisions applicables : decision-14 (miroir wiki — ce document sera synchronisé), decision-18/19/20 (comportements à vérifier), decision-21 (gate de mention OMEMO en salon, étape 11), decision-22 (réconciliation des devices OMEMO supprimés, contrôle au second redémarrage), decision-7 (avertissement cleartext). Source d'installation canonique : `README.md` (section Installation) — `hermes plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --enable`.

Note de scope : les contrôles decision-21 / decision-22 s'appliquent à `v2.1.1` et aux versions suivantes. Sur le tag v2.1.0 lui-même, marquer ces étapes « N/A — version antérieure ».

## 1. Prérequis

- [ ] Le tag signé `v2.1.1` est poussé sur la forge canonique.
- [ ] Installer le plugin depuis le tag signé (le SHA complet à 40 caractères est obtenu **après** l'existence du tag via `git rev-parse v2.1.1^{commit}`) :
  - `hermes plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --ref <sha-40-complet-du-commit-tague-v2.1.1> --force --yes-deps --enable`.
- [ ] Vérifier la signature du tag avant de résoudre le SHA (l'installeur ne vérifie pas les signatures de tags) : `git verify-tag v2.1.1` réussit, puis `git rev-parse v2.1.1^{commit}`.
- [ ] `hermes plugins doctor xmpp-platform` réussit (contrat d'exécution du plugin installé).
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
| 7 | XEP-0308 édition de message | Édition d'un message envoyé précédemment sur cible plaintext ; sur cible OMEMO : **refus fail-closed** (aucune stanza envoyée) | ✅ si édition OK sur cible plaintext, et refus fail-closed (WARNING, aucune stanza) sur cible OMEMO — un refus correct est noté ✅ |
| 8 | XEP-0424 rétraction (DM) | Message supprimé côté destinataire ; sur cible envoyée en OMEMO : **refusée** (pas de stanza claire) | ✅ si rétraction OK en DM clair, refusée sur cible OMEMO |
| 9 | Média OMEMO entrant (`aesgcm://`) | Téléchargement HTTPS + déchiffrement AES-256-GCM ; le modèle reçoit un **placeholder**, jamais la clé | ✅ si le média est mis en cache et passé comme `media_urls`, la clé n'apparaît nulle part dans les logs |
| 10 | Citation de réponse entrante | Les citations (`reply_to_text`) ne sont extraites **que** de stanzas réellement en clair (aucune charge utile OMEMO) | ✅ si aucune citation extraite d'un message OMEMO |
| 11 | Mention OMEMO en salon | Un message OMEMO de salon dont le payload **déchiffré** mentionne @nick (sans body clair) déclenche une réponse du bot — le gate de mention évalue le texte déchiffré authentifié (decision-21) | ✅ si la réponse du bot est observée |

## 3. Ce qu'il faut capturer

- Logs aux niveaux `WARNING` et `INFO` pendant toute l'exécution.
- **Aucun secret** : ne jamais coller de clés, tokens, mots de passe dans le rapport.
- **Redacter** les URLs `aesgcm://` (la clé est dans le fragment) avant de partager quoi que ce soit.
- Retrait d'un device OMEMO côté serveur : au premier redémarrage suivant le correctif (decision-22), les WARNING de démarrage peuvent encore mentionner l'id (émission avant réconciliation) ; au SECOND redémarrage, aucun WARNING « Bundle not available for device » / « Not including device » ne doit plus apparaître pour cet id dans les logs de démarrage.

## 4. Procédure de rollback

1. Réinstaller le tag précédent : `hermes plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --ref 4cc30640d9c68f3e87adcdf795ecdf4ab5a0f35e --force --yes-deps --enable` (le tag `v2.1.0` existe déjà ; son SHA complet est `4cc30640d9c68f3e87adcdf795ecdf4ab5a0f35e`).
2. Relancer `hermes plugins doctor xmpp-platform` et `hermes doctor`.
3. Refaire les étapes 1–2 de la checklist pour confirmer le retour à la normale.

## 5. Critères globaux de réussite

- ✅ réussi si les étapes 3, 6, 8, 9, 10 et 11 passent ET si l'id de device supprimé n'apparaît plus au second redémarrage (decision-22) ; tout ❌ sur une autre étape est documenté avec logs sans échec global.
- ❌ Échec global si : un ❌ sur l'une des étapes 3, 6, 8, 9, 10 ou 11 — plaintext fallback en session OMEMO (étape 3), stanza claire envoyée sur cible protégée (étapes 6/8), clé aesgcm dans les logs (étape 9), citation extraite d'un contenu OMEMO (étape 10), ou absence de réponse sur mention OMEMO en salon (étape 11, decision-21) — ou si l'id de device supprimé réapparaît au second redémarrage (decision-22) → déclencher le rollback (section 4). Un ❌ sur ces étapes est toujours un échec global, même documenté avec logs.
