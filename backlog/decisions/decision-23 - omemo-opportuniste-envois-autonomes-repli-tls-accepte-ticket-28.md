---
id: decision-23
title: OMEMO opportuniste pour les envois XMPP autonomes avec repli TLS accepté
date: '2026-12-23'
status: accepted
---

## Contexte

Le plugin XMPP d'Hermes expose deux chemins d'émission de messages directs (DM) :

1. Le **gateway live** (`adapter.py`), connexion XMPP persistante appliquant une politique OMEMO strictement **fail-closed** en DM conformément à `decision-1` (`omemo_storage_path = plugin_data_dir("xmpp-platform") / "omemo.json"`).
2. Le **sender autonome** (`_standalone_send`, `adapter.py:5147-5189`), utilisé pour les envois ponctuels hors gateway (tâches cron, CLI, relances isolées). Dans son état initial, `_standalone_send` crée un `ClientXMPP` nu, ignore `XMPP_OMEMO_ENABLED`, envoie `msg["body"]` en clair sur TLS, et retourne `{"success": True}` ou `{"error": str(e)}`.

L'activation d'OMEMO sur `_standalone_send` (ticket Gitea `#28`, `TASK-26`) impose quatre contraintes simultanées :

- **Isolation stricte avec le gateway** : `JSONFileStorage` (`omemo_plugin.py:21-139`) n'utilise qu'un verrou `asyncio` intra-processus et charge `_data` une fois à l'initialisation ; partager ou copier `omemo.json` corromprait les sessions Double Ratchet (XEP-0384) du gateway live.
- **Identité persistante et stable** : générer un appareil OMEMO éphémère à chaque invocation polluerait la liste PEP du compte et casserait la confiance côté destinataire.
- **Concurrence cross-process** : deux tâches cron simultanées ciblant le même compte doivent sérialiser le cycle complet `load -> encrypt -> save` pour préserver l'intégrité du Double Ratchet.
- **Repli TLS-only accepté pré-émission** : validé par le propriétaire le 2026-12-20 (ticket `#28`), à condition d'une journalisation explicite « transport TLS seul, pas de chiffrement de bout en bout » et de l'interdiction absolue de réémettre en clair en cas d'incertitude post-émission (XEP-0384).

## Décision

Nous adoptons un **chiffrement OMEMO opportuniste avec appareil autonome distinct, persistant et verrouillé cross-process** pour `_standalone_send`, sans modifier le comportement fail-closed du gateway live (`decision-1`) ni la politique MUC :

1. **Appareil OMEMO autonome distinct et persistant par `(profil Hermes, bare JID)`** :
   - Répertoire racine : `plugin_data_dir("xmpp-platform")` (`<hermes_home>/plugin-data/xmpp-platform`), assurant l'isolation par profil via `get_hermes_home()`.
   - Dérivation par compte : normaliser le compte en bare JID minuscules (`bare_jid = JID(user_jid).bare.lower()`), puis `account_hash = hashlib.sha256(bare_jid.encode("utf-8")).hexdigest()[:16]`.
   - **Magasin JSON dédié** : `<plugin_data_dir>/omemo-standalone-<account_hash>.json` (permissions `0o600`), jamais partagé avec `omemo.json`, jamais copié depuis celui-ci, et réutilisé entre invocations successives (identité et `device_id` stables). Son fichier temporaire d'écriture atomique `omemo-standalone-<account_hash>.tmp` (`JSONFileStorage._write_sync`) est disjoint de `omemo.tmp`.
   - **Fichier de verrou dédié** : `<plugin_data_dir>/omemo-standalone-<account_hash>.lock` (fichier distinct indispensable car `tmp.replace()` remplace l'inode du `.json`).
   - **Ressource XMPP distincte** : connecter le `ClientXMPP` autonome avec le bare JID (ou une ressource éphémère distincte de `/Hermes`) afin de ne jamais provoquer de conflit de ressource avec le gateway live.

2. **Sérialisation cross-process par `fcntl.flock` sur le seul magasin autonome** :
   - Verrou fichier exclusif `fcntl.flock(fd, fcntl.LOCK_EX)` sur `omemo-standalone-<account_hash>.lock` (acquis sans bloquer la boucle `asyncio`, timeout borné par défaut 30 s, libéré dans un `finally`).
   - Section critique couvrant l'intégralité du cycle `load (instanciation HermesOMEMO/JSONFileStorage) -> session_start + omemo_initialized -> récupération des bundles -> encrypt_message (avancement Double Ratchet) -> émission stanza -> save`.
   - Le verrou ne couvre **jamais** `<plugin_data_dir>/omemo.json`.

3. **Réutilisation directe de `HermesOMEMO` et `JSONFileStorage` (KISS)** :
   - Aucune sous-classe cryptographique dédiée : `_standalone_send` enregistre directement `HermesOMEMO` (`name="xep_0384"`, `pconfig={"allow_untrusted": allow_untrusted, "storage_path": str(standalone_storage_path)}`).
   - Lecture de `XMPP_OMEMO_ENABLED` (défaut `True`) et `XMPP_OMEMO_ALLOW_UNTRUSTED` (défaut `True`, fallback `XMPP_OTR_ALLOW_UNTRUSTED`) via `_get_scoped_secret` et `_parse_bool`.
   - Si OMEMO est activé, `slixmpp_omemo` disponible et les bundles du destinataire récupérables : chiffrement DM via `omemo.encrypt_message(msg, recipient_jids={recipient}, identifier=str(recipient.bare))` après `msg.set_to`/`msg.set_from`, ajout de la balise EME XEP-0380 (`eu.siacs.conversations.axolotl` / OMEMO), puis `encrypted.send()`.
   - Politique MUC inchangée (`decision-1`).

4. **Repli TLS-only pré-émission et règle d'incertitude XEP-0384** :
   - **Échec strictement avant émission** (ou `XMPP_OMEMO_ENABLED=false`) : repli TLS-only autorisé (`msg["body"]`), obligatoirement journalisé (`logger.warning`, préfixe `"XMPP: ..."`) comme **« transport TLS seul, pas de chiffrement de bout en bout »** avec code de raison normalisé, sans jamais présenter ce repli comme un succès OMEMO ni exposer de contenu/secret/URL `aesgcm` non rédigée.
   - **Règle d'incertitude post-émission (XEP-0384)** : dès lors que la stanza chiffrée a pu être émise (`encrypted.send()` appelé) et que le résultat de livraison devient inconnu, **NE JAMAIS réémettre le message en clair** ; journaliser explicitement l'incertitude et la remonter dans le dictionnaire de retour.

5. **Contrat de retour compatible Hermes core (`gateway/outbound/send.py:547-550`)** :
   - **Succès OMEMO** : `{"success": True, "encryption": "omemo"}`
   - **Succès repli TLS-only** : `{"success": True, "encryption": "tls-only", "fallback_reason": "<code_normalise>"}` (`omemo_disabled`, `omemo_unavailable`, `lock_timeout`, `init_failed`, `no_recipient_bundles`, `untrusted_device`, `encrypt_failed`)
   - **Incertitude post-émission OMEMO** : `{"success": False, "encryption": "omemo", "uncertain": True, "error": "<diagnostic factuel>"}`
   - **Échec franc (connexion, auth, transport TLS)** : `{"success": False, "error": str(e)}`

## Conséquences

### Positives
- Les envois autonomes bénéficient par défaut du chiffrement OMEMO de bout en bout (XEP-0384 + EME XEP-0380) avec une identité d'appareil stable par `(profil, bare JID)`.
- Isolation totale entre le magasin du gateway (`omemo.json` + `/Hermes`) et le chemin autonome (`omemo-standalone-<hash>.json` + `.lock`).
- Intégrité garantie du Double Ratchet lors d'envois concurrents (cron simultanés) et après redémarrage.
- Transparence totale du niveau de protection réel (`encryption` + logs explicites) et zéro fuite en clair en cas d'incertitude post-émission.

### Négatives et compromis acceptés
- Un second appareil OMEMO apparaît dans la liste PEP du compte par `(profil, bare JID)` et requiert une validation manuelle initiale côté correspondant lorsque `allow_untrusted=False`.
- Sérialisation des envois autonomes concurrents sur un même compte (latence bornée par le timeout du verrou `fcntl.flock`).
- Dépendance POSIX (`fcntl.flock`) ; une cible Windows ultérieure nécessiterait une abstraction dédiée.
- Dégradation pré-émission vers le transport TLS seul assumée pour ce chemin et formalisée dans l'addendum séparé à `decision-1`.

## Alternatives rejetées

1. **Partager `<plugin_data_dir>/omemo.json` avec le gateway** : rejeté (corruption Double Ratchet, `JSONFileStorage` sans verrou cross-process).
2. **Copier `omemo.json` au démarrage autonome** : rejeté (divergence immédiate des compteurs Double Ratchet entre gateway et processus autonome).
3. **Créer un appareil éphémère à chaque invocation** : rejeté (pollution PEP et rupture de confiance).
4. **Rendre `_standalone_send` strictement fail-closed** : rejeté par arbitrage explicite du propriétaire (2026-12-20, ticket `#28`) afin de préserver la délivrabilité des envois autonomes tout en maintenant le gateway fail-closed.
5. **Sous-classer `HermesOMEMO` ou ajouter `flock` dans `JSONFileStorage`** : rejeté (KISS ; éviter tout impact sur le chemin critique du gateway live).

## Suivi

- **Validation et acceptation** : statut `accepted` acté le 2026-12-23 suite à la validation propriétaire du repli TLS-only (2026-12-20, ticket `#28`) et à la directive explicite du propriétaire de pousser une PR corrigeant le ticket `#28` (2026-12-23).
- **Traçabilité** : `TASK-26`, ticket Gitea `#28`, branche `fix/ticket-28-standalone-omemo`, addendum séparé `Addendum-decision-23-exception-autonome-tls-transport-ticket-28.md` (`decision-1` inchangée).
- **Note de réconciliation inter-worktrees** : un fichier portant `id: decision-23` existe dans le worktree voisin `.worktrees/open-tickets-backlog` (`Addendum-OMEMO-—-envois-standalone-...`) ; à réconcilier lors de l'intégration de cette branche si elle est fusionnée ultérieurement.
- **Tests discriminants attendus avant fusion** :
  1. Deux envois autonomes concurrents suivis d'un troisième après redémarrage : identité autonome stable, 3 messages déchiffrés côté correspondant, gateway live (`omemo.json`) intact et opérationnel.
  2. Premier contact avec validation manuelle de confiance (`allow_untrusted=False`) : pas d'envoi OMEMO non approuvé, repli TLS-only journalisé avant approbation, puis chiffrement OMEMO après validation.
  3. Erreur post-émission après `encrypted.send()` : aucune réémission en clair, retour `{"success": False, "encryption": "omemo", "uncertain": True, "error": ...}`.
  4. Isolation multi-comptes (deux bare JID distincts → deux fichiers `omemo-standalone-<hash>.json` et `.lock` disjoints).
