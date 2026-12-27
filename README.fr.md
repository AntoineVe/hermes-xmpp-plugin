> **Dépôt canonique :** https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin — le miroir GitHub est en lecture seule (synchronisé automatiquement). Veuillez ouvrir les tickets et les PR sur le dépôt canonique ; les PR GitHub externes sont relues et intégrées sur le Gitea canonique, jamais fusionnées sur le miroir.
>
> Version anglaise : [README.md](README.md)

# Hermes XMPP Platform Plugin

![Version](https://img.shields.io/badge/version-2.3.0-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

Adaptateur de passerelle XMPP pour [Hermes Agent](https://github.com/NousResearch/hermes-agent). Connecte l'agent à un serveur XMPP, achemine les messages, prend en charge les médias entrants et sortants, le chiffrement de bout en bout OMEMO par défaut pour les messages directs (DM), ainsi que les messages vocaux/audio via la configuration TTS/STT du cœur Hermes. (Les salons MUC sont en clair par défaut sauf si `XMPP_ROOM_OMEMO=true`, et les envois autonomes via l'expéditeur autonome du plugin ne sont pas chiffrés OMEMO par le plugin — voir la section OMEMO.)

Ce dépôt EST un plugin Hermes : le manifeste du plugin (`plugin.yaml`), l'adaptateur et ses dépendances vivent à la racine du dépôt, donc Hermes l'installe et le met à jour avec ses propres commandes de plugin. Aucun checkout à maintenir et rien à exécuter à la main.

## Table des matières

- [Fonctionnalités](#fonctionnalités)
- [Prérequis](#prérequis)
- [Installation](#installation)
- [Mise à niveau](#mise-à-niveau)
- [Configuration](#configuration)
- [Chiffrement de bout en bout OMEMO](#chiffrement-de-bout-en-bout-omemo)
- [Salons MUC (multi-agents)](#salons-muc-multi-agents)
- [Voix et audio](#voix-et-audio)
- [Avatar](#avatar)
- [Accusés de lecture (marqueurs de chat)](#accusés-de-lecture-marqueurs-de-chat)
- [Réponses en fil de discussion (XEP-0461)](#réponses-en-fil-de-discussion-xep-0461)
- [Images et fichiers entrants](#images-et-fichiers-entrants)
- [Indicateur de frappe](#indicateur-de-frappe)
- [Comportement des réponses](#comportement-des-réponses)
- [Désinstallation](#désinstallation)
- [Développement](#développement)
- [Licence](#licence)

## Fonctionnalités

- Messagerie chiffrée OMEMO (par défaut dans les messages directs/DM ; le clair réel reste autorisé. Les salons MUC sont en clair par défaut sauf si `XMPP_ROOM_OMEMO=true`)
- Indicateurs de frappe XEP-0085
- Accusés de lecture / marqueurs de chat XEP-0333
- Réactions aux messages XEP-0444 (👀 pendant le traitement, ✅/❌ à la fin)
- Rétractation de message XEP-0424 (supprimer un message déjà envoyé ; DM uniquement)
- Réponses en fil de discussion XEP-0461 (contexte de réponse entrant + fil de discussion des réponses sortantes)
- Images, fichiers et messages vocaux entrants XEP-0066 / XEP-0363
- Déchiffrement du partage de médias OMEMO `aesgcm://`
- Publication d'avatar XEP-0084
- Messages vocaux/audio sortants via le TTS du cœur Hermes
- Transcription des messages vocaux entrants via le STT du cœur Hermes

## Prérequis

- Python 3.10+
- Une installation [Hermes Agent](https://github.com/NousResearch/hermes-agent) fonctionnelle
- Un compte XMPP pour le bot

## Installation

L'installation se fait en trois étapes : installer le plugin, exécuter le post-install, puis redémarrer la passerelle.

### 1. Installer le plugin

```bash
hermes plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --enable
hermes plugins enable xmpp-platform   # only if you installed without --enable
```

L'installateur clone le dépôt dans un répertoire temporaire, copie le plugin dans votre accueil Hermes (`~/.hermes/plugins/xmpp-platform/`), exécute son scan de sécurité, puis supprime le clone temporaire. Vous ne conservez jamais de copie de travail de ce dépôt.

### 2. Exécuter le post-install

```bash
python3 ~/.hermes/plugins/xmpp-platform/post_install.py
```

`post_install.py` termine ce que l'installateur du cœur laisse volontairement de côté : il demande un chemin d'avatar de bot facultatif et écrit `XMPP_AVATAR_PATH` dans `~/.hermes/.env`.

Le regroupement de la progression des outils (un message par appel d'outil) est déclaré par le plugin lui-même via `display_overrides={"tool_progress_grouping": "separate"}` dans `register_platform`, donc aucune écriture dans `config.yaml` n'est nécessaire. Tout le reste est géré nativement par `hermes plugins install` (identifiants et dépendances Python) ou par le cœur Hermes (contrôle d'accès via la variable d'environnement de liste d'autorisation ou les codes d'appairage en DM).

La réexécution est sans danger : un avatar existant est préservé.

### 3. Redémarrer la passerelle

```bash
hermes gateway restart
```

### Installation dans un profil spécifique

Les profils Hermes sont indépendants. Installez dans le profil souhaité, en exécutant le post-install pour ce profil avant de redémarrer :

```bash
hermes -p my-bot plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --enable
python3 ~/.hermes/plugins/xmpp-platform/post_install.py --profile my-bot
hermes -p my-bot gateway restart
```

Le post-install lit la config et le `.env` du profil actif ; passez `--profile my-bot` (ou `--hermes-home`) pour le rendre explicite.

Sans terminal, le post-install ignore silencieusement la question facultative d'avatar (en conservant tout avatar existant) : la même commande fonctionne donc pour les installations sans tête, sans option supplémentaire.

## Mise à niveau

```bash
hermes plugins update xmpp-platform
hermes gateway restart
```

C'est toute la mise à niveau. `hermes plugins update` récupère la dernière révision de ce dépôt dans votre répertoire de plugin Hermes, actualise les fichiers installés et réexécute le scan de sécurité ; le redémarrage de la passerelle charge le nouveau code. Vérifiez ce que vous exécutez avec :

```bash
hermes plugins list
```

Parce que ce dépôt est une racine de plugin, les mises à niveau fonctionnent nativement.

Rien dans votre configuration n'est touché par une mise à niveau. Les réglages vivent dans `config.yaml` et les identifiants dans `.env`, tous deux hors du répertoire du plugin : les mises à niveau ne vous demandent donc jamais de ressaisir quoi que ce soit.

## Configuration

Le plugin n'a besoin d'aucun bloc `platforms.xmpp` dans `config.yaml` par défaut. OMEMO est activé dans l'adaptateur (aucune clé de config requise), la plateforme s'active elle-même à partir de vos identifiants (l'activation est pilotée par l'environnement), et `allow_all_users` vaut deny-all (off) par défaut. La valeur d'affichage de la progression des outils est déclarée par le plugin lui-même (`display_overrides` dans `register_platform`) ; ne la surchargez dans `config.yaml` que si vous voulez une autre valeur. Si vous ajoutez le bloc ci-dessous, fusionnez-le dans la structure racine `display:` existante — ne créez jamais un second bloc `display:` de niveau racine (des clés dupliquées peuvent s'écraser silencieusement ; voir l'avertissement complet dans la section notifications ci-dessous) :

```yaml
display:
  platforms:
    xmpp:
      tool_progress_grouping: separate
```

Si vous voulez un bloc `platforms.xmpp` explicite, ses clés supportées sont `user_jid`, `password`, `server`, `port`, `omemo_enabled`, `omemo_allow_untrusted`, `home_channel`, `allowed_users` et `allow_all_users` (les `_XMPP_YAML_KEYS` de l'adaptateur), bien que les réglages OMEMO et de contrôle d'accès soient normalement définis avec les variables `.env` ci-dessous.

Tous les réglages propres à l'installation (identifiants, liste d'autorisation, salon d'accueil, chemin d'avatar) sont stockés dans votre fichier `.env` de Hermes :

```bash
# ~/.hermes/.env
XMPP_USER_JID="hermes@example.com"
XMPP_PASSWORD="hermes-password"
XMPP_ALLOWED_USERS="you@example.com,friend@example.net"
XMPP_HOME_CHANNEL="you@example.com"
XMPP_AVATAR_PATH="/path/to/avatar.png"
```

### Réduire les notifications XMPP (configuration native Hermes Agent v1.0.8)

Le bloc ci-dessous est de la **configuration native Hermes Agent v1.0.8**, à intégrer directement dans votre `config.yaml` : ce n'est ni une nouvelle clé du plugin, ni une modification de code. `display.platforms.xmpp` s'applique à XMPP uniquement et surcharge les valeurs d'affichage globales (ou du plugin) pour cette plateforme. **Fusionnez ces clés dans la structure `display` existante de votre `config.yaml` (et dans `platforms.xmpp` si cette structure existe déjà) : n'ajoutez jamais un second bloc `display:` de niveau racine**, car des clés dupliquées peuvent s'écraser silencieusement l'une l'autre.

```yaml
display:
  platforms:
    xmpp:
      tool_progress: "off"
      show_reasoning: false
      thinking_progress: false
      interim_assistant_messages: false
```

Signification de chaque clé :

- `tool_progress: "off"` désactive les messages de progression des outils ; les guillemets autour de `off` rendent la valeur explicite : un `off` nu est lu comme le booléen `false`, que Hermes ramène à `off` ; la forme citée est explicite et insensible aux analyseurs YAML 1.1.
- `show_reasoning: false` et `thinking_progress: false` masquent respectivement le raisonnement et la progression de réflexion.
- `interim_assistant_messages: false` supprime les messages intermédiaires de l'assistant : seule la réponse finale du tour est conservée, hors rappels de tâche longue décrits ci-dessous. (Par défaut, Hermes v1.0.8 active globalement `interim_assistant_messages` et `long_running_notifications` à `true` ; des surcharges par plateforme sont possibles.)

Le réglage par défaut du plugin, `tool_progress_grouping: separate`, est **préservé** : lorsque la progression des outils est activée, le plugin déclare `display_overrides={"tool_progress_grouping": "separate"}` dans `register_platform`, ce qui produit un message par appel d'outil, car la correction de message XEP-0308 est le remplacement complet et unique d'un message déjà envoyé, et non une édition continue d'un message en cours de rédaction et non envoyé. Aucun changement de ce défaut n'est inclus.

`long_running_notifications` reste **hors** du bloc de base. Si vous ne voulez pas non plus des rappels de type « tâche longue en cours », ajoutez dans la **même** structure `display.platforms.xmpp` uniquement la clé :

```yaml
long_running_notifications: false
```

Le bloc de base laisse ces rappels de tâches longues **activés par défaut**.

**Procédure de validation en conditions réelles (écrite, non encore exécutée — preuve en attente).** Faites une copie de sauvegarde de votre `config.yaml`, puis exécutez la même courte requête multi-outils **avant** d'appliquer le bloc et comptez les notifications reçues sur le téléphone ; appliquez/fusionnez ensuite le bloc, redémarrez la passerelle Hermes, répétez la même requête et comparez. Vérifiez qu'un seul message de réponse finale arrive par tour, sans messages de progression d'outils, de raisonnement ni intermédiaires. Testez ensuite une tâche longue et une demande d'approbation, en gardant une autre plateforme comme témoin. Consignez la date, la version de Hermes, l'extrait de configuration et les preuves de notifications. **Cette validation en conditions réelles n'a pas encore été effectuée ; la preuve est en attente** — aucune validation réelle n'est revendiquée ici.

Sources officielles v1.0.8 : [gateway/display_config.py](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/gateway/display_config.py), [gateway/run_turn.py](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/gateway/run_turn.py), [cli-config.yaml.example](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/cli-config.yaml.example) et le [guide officiel de messagerie](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/apps/docs/content/en/user-guide/messaging/index.md). L'édition directe de `config.yaml` est une pratique acceptée et lue à l'exécution.

### Variables d'environnement

| Variable | Rôle |
|---|---|
| `XMPP_USER_JID` | Adresse XMPP du bot |
| `XMPP_PASSWORD` | Mot de passe du compte du bot |
| `XMPP_ALLOWED_USERS` | JID séparés par des virgules autorisés à écrire au bot (défaut : aucun, tout refusé) |
| `XMPP_ALLOW_ALL_USERS` | Autoriser tout utilisateur à écrire au bot (défaut : false) |
| `XMPP_SERVER` | Surcharge du nom d'hôte du serveur (défaut : le domaine du JID) |
| `XMPP_PORT` | Port du serveur (défaut : 5222) |
| `XMPP_OMEMO_ENABLED` | Activer OMEMO (défaut : true) |
| `XMPP_OMEMO_ALLOW_UNTRUSTED` | Faire automatiquement confiance aux nouveaux appareils OMEMO (défaut : true). Alias historique : `XMPP_OTR_ALLOW_UNTRUSTED` est encore lu en repli |
| `XMPP_AVATAR_PATH` | Chemin vers une image d'avatar (facultatif) |
| `XMPP_HOME_CHANNEL` | JID par défaut pour cron / notifications. Définissez-le avec `/sethome` dans une conversation avec le bot, ou dans `.env` vous-même. |
| `XMPP_ALLOW_PRIVATE_DOWNLOADS` | Autoriser le téléchargement des médias entrants depuis des adresses privées/link-local/loopback (défaut : false). Ne passez à `true` que si votre service de téléversement XMPP est auto-hébergé sur un réseau privé. |
| `XMPP_ALLOWED_ROOMS` | JID de salons séparés par des virgules que le bot rejoint à la connexion (défaut : aucun) |
| `XMPP_MUC_NICK` | Surnom utilisé par le bot dans les salons MUC (défaut : `hermes`) |
| `XMPP_MUC_JOIN_TIMEOUT` | Délai d'attente de jointure MUC par salon en secondes (float, défaut : 300) ; une valeur invalide journalise un avertissement et retombe à 300 (pire cas ~2x par salon, voir section MUC). Supporté par l'adaptateur même si `plugin.yaml` ne le liste pas |
| `XMPP_ALLOW_BOTS` | Dans les salons, répondre à chaque message au lieu des seules mentions (défaut : mentions uniquement ; `all` pour tout répondre dans un salon) |
| `XMPP_ROOM_OMEMO` | Activer OMEMO dans les salons MUC, avec refus systématique de sécurité (fail-closed) (défaut : false, les salons sont en clair) |
| `XMPP_REACTIONS` | Envoyer des réactions XEP-0444 pendant le traitement d'un message (👀 au début, ✅/❌ à la fin ; défaut : true). Sur une cible réellement en clair, la réaction sans corps est envoyée en clair comme d'habitude. Sur une **cible protégée ou inconnue sans protection d'action complète**, la réaction est refusée selon un refus systématique de sécurité (fail-closed) : aucun stanza n'est envoyé, une entrée `WARNING`/`INFO` est écrite dans le journal local du logiciel client (aucune notification réseau), aucun changement d'état n'a lieu, et la session/la réception des messages suivants n'est pas affectée. Id de cible selon XEP-0444 §4.2 : dans les salons, le stanza-id XEP-0359 attribué par le salon (aucune réaction n'est envoyée si le salon n'en a attribué aucun), en DM l'origin-id avec le stanza id en repli. Une réaction à un message privé de salon est envoyée comme stanza de chat au JID complet de l'occupant, jamais en groupchat public. Les stanzas entrants de réaction ou d'état de chat sans corps ne modifient jamais l'état OMEMO d'une conversation |
| `XMPP_STATUS_MODE` | Traitement des messages de statut (paraverbaux) : `normal` (défaut — comportement inchangé), `me` (actions XEP-0245 /me) ou `masked` (non envoyés du tout). Valeurs sensibles à la casse. Voir [Messages de statut](#messages-de-statut-xmpp_status_mode) |

> **Note sur le salon d'accueil :** la livraison cron et les notifications de redémarrage ont besoin d'une cible d'accueil. Elle n'est pas initialisée automatiquement. Utilisez `/sethome` dans une conversation avec le bot, ou définissez `XMPP_HOME_CHANNEL` dans `.env` vous-même. `/sethome` enregistre le salon d'accueil dans `config.yaml` (comportement du cœur Hermes pour chaque plateforme) ; la valeur de `.env` est celle que lit le repli par environnement.

> **Note de sécurité :** sans `XMPP_ALLOWED_USERS` et sans `allow_all_users`, le bot refuse chaque expéditeur jusqu'à approbation. Approuvez un nouvel utilisateur en envoyant un DM au bot depuis un compte non approuvé et en exécutant `hermes pairing approve <code>` sur l'hôte, ou définissez `XMPP_ALLOWED_USERS` dans `.env`.

#### Messages de statut (`XMPP_STATUS_MODE`)

`XMPP_STATUS_MODE` est déclarée dans `plugin.yaml` (`optional_env`) ; définissez-la comme toute autre variable du plugin, en variable d'environnement ou en secret à portée limitée (scoped secret) dans `.env`. Elle pilote le traitement des **messages de statut** (messages paraverbaux qui ne sont pas la vraie réponse), avec trois modes dont les valeurs littérales sont **sensibles à la casse** :

- `normal` (défaut) : comportement actuel strictement inchangé — les messages de statut sont envoyés comme des messages texte ordinaires.
- `me` : les messages de statut de classe A sont rendus sous forme d'actions XEP-0245 « /me ».
- `masked` : les messages de statut de classe A ne sont pas envoyés du tout.

Si la variable est absente ou vide, le mode est `normal`. Toute autre valeur retombe sur `normal` avec un `WARNING` dans le journal. Les valeurs sont **sensibles à la casse** : `ME` ou `MASKED` retombent aussi sur `normal` + `WARNING`.

**Ce que « messages de statut de classe A » signifie :** la progression des outils, les rappels mémoire/Hindsight, les avis de compression de contexte, les avis de background, le repli de provider et les avis de cycle de vie/session. **Les vraies réponses ne sont jamais affectées, quel que soit le mode**, et les messages d'action requise (approbations, clarifications) sont toujours envoyés eux aussi.

**Exclusion à risque accepté :** le heartbeat de repli « still working » et l'avertissement « stuck » sont rendus en **texte normal dans tous les modes** (jamais /me, jamais supprimés), car ils portent le flag `_interim_send` du cœur. Révisable si le cœur estampille un jour un flag de rôle public.

**Détails du mode `me` :**

- Le préfixe `/me ` est au tout début du corps ; **seul le premier chunk** le porte (un statut de plus de ~1996 caractères se rend en action suivie de continuations en texte brut).
- S'applique aux DM comme aux salons MUC.
- Les clients ne supportant pas XEP-0245 affichent le préfixe littéral `/me ` (les messages MUC sont en clair par défaut).
- Un corps de classe A commençant déjà par `/me ` reçoit un double préfixe (risque accepté).
- Les messages non flaggés commençant par une ponctuation (ex. `/help`) peuvent être classés comme statut (risque accepté). Cela s'applique aussi en mode `masked`, où un tel message est supprimé et non envoyé.

**Détails du mode `masked` :**

- Les statuts de classe A ne sont pas émis ; les vraies réponses et les messages d'action requise (approbations, clarifications) sont toujours envoyés. Cela s'applique en DM comme en salon.
- Un statut supprimé retourne un succès (aucune notification d'erreur pour l'utilisateur).
- Limites connues : le mode est lu à chaque envoi — un changement en cours de conversation ne rétracte pas les statuts déjà envoyés, et les éditions de messages ne sont pas filtrées par le mode ; les métriques de livraison du cœur comptent les statuts supprimés comme des livraisons (cosmétique).

**Recommandation :** laissez la variable non définie (`normal`) sauf si vous voulez le rendu /me ou le silence.

## Chiffrement de bout en bout OMEMO

OMEMO (XEP-0384) est activé par défaut. Lorsque OMEMO est utilisé entre le bot et un client XMPP compatible, les corps des messages sont chiffrés de bout en bout ; les messages réellement en clair restent autorisés.

OMEMO est une **préférence, pas une obligation**. Le plugin n'impose pas STARTTLS ni TLS direct : le chiffrement du transport dépend de votre serveur et de la configuration de connexion, et sans OMEMO ni chiffrement de transport, les messages voyagent en clair. OMEMO ajoute un chiffrement de bout en bout par-dessus la protection de transport applicable.

Le chemin d'envoi autonome (`_standalone_send`, utilisé pour les envois hors session d'agent active) n'initialise pas OMEMO : les corps envoyés sur ce chemin ne sont pas chiffrés OMEMO/de bout en bout par le plugin, et leur protection de transport dépend également de la configuration du serveur/connexion.

### Portée de protection et limitation connue

Les changements défensifs portent sur les opérations ancrées connues : les citations de réponse sont validées et nettoyées, les corps de réponse ancrés protégés ou inconnus ne sont pas envoyés en clair, et les éditions, rétractations et réactions exigent une protection d'action complète pour les cibles protégées ou inconnues. Les cibles réellement en clair restent éligibles aux réponses et actions réellement en clair là où c'est déjà supporté.

La signalisation de sécurité suit deux portées précises. Sur les cibles réellement en clair, les réactions XEP-0444 sans corps, les marqueurs de chat / notifications d'état de chat XEP-0333 et les rétractations XEP-0424 sont envoyés en clair comme d'habitude. Sur les cibles protégées ou inconnues sans protection complète, les actions d'édition/réaction/rétractation sont refusées selon un refus systématique de sécurité : aucun stanza n'est envoyé, aucun changement d'état local n'est effectué, des entrées `WARNING`/`INFO` sont écrites uniquement dans le journal local du logiciel client (jamais de notification réseau). Les corps de messages protégés ou inconnus ne sont jamais envoyés en clair.

Hermes ne transmet pas de manière fiable la provenance des sorties sans ancre ou avec une ancre vide, pour certains flux de streaming, vocaux, médias ou d'outils, et pour les tours persistés ou redirigés. Il n'y a aucune garantie pour les sorties non ancrées ou inter-conversations ; supprimer un lien ou une citation ne rend pas à soi seul une réponse sûre. Le retour à un DM réellement en clair reste autorisé et ne crée pas de verrou OMEMO persistant. Les refus ne sont consignés que comme entrées `WARNING`/`INFO` du journal local du logiciel client, jamais comme notifications réseau.

### Modèle de confiance

Par défaut, le bot utilise la **confiance aveugle avant vérification (BTBV)** : les nouveaux appareils OMEMO sont automatiquement de confiance afin que le bot puisse répondre immédiatement. C'est approprié pour un bot personnel dont vous contrôlez les deux extrémités.

Pour exiger une confiance manuelle avant de répondre à un nouvel appareil, définissez `XMPP_OMEMO_ALLOW_UNTRUSTED=false` dans `.env`. Avec la confiance manuelle, le bot journalise un avertissement et les réponses aux appareils non approuvés échouent jusqu'à ce que vous approuviez l'appareil depuis votre client XMPP.

### Stockage des clés

Les clés d'identité OMEMO, sessions, bundles d'appareils et décisions de confiance sont stockés dans un seul fichier JSON créé automatiquement à `~/.hermes/plugin-data/xmpp-platform/omemo.json`. Les anciennes installations utilisaient `~/.hermes/sessions/omemo.json` ; au premier lancement, l'adaptateur copie ce fichier historique vers le nouvel emplacement, et le fichier historique reste en place.

### Désactiver OMEMO

Définissez `XMPP_OMEMO_ENABLED=false` dans `.env`. L'adaptateur utilise alors des messages XMPP en texte clair et continue de fonctionner avec les clients qui ne supportent pas OMEMO.

## Salons MUC (multi-agents)

Le bot peut rejoindre des salons de discussion multi-utilisateurs (XEP-0045) afin que plusieurs agents (ou plusieurs humains) partagent un même salon. Définissez les JID des salons au moment de la connexion :

```bash
# ~/.hermes/.env
XMPP_ALLOWED_ROOMS="lounge@conference.example.com, bots@conference.example.com"
XMPP_MUC_NICK="hermes"            # optional, this is the default
```

Chaque jointure de salon est attendue avec un délai par salon de `XMPP_MUC_JOIN_TIMEOUT` secondes (float, défaut : 300) ; une valeur invalide journalise un avertissement et retombe à 300. Mise en garde : le `_await_join` interne de slixmpp applique ce délai deux fois par salon (attente de la présence propre, puis attente du sujet), donc un seul salon peut bloquer jusqu'à ~2x le délai configuré.

Dans les salons, le bot ne répond qu'aux mentions (`@hermes`, insensible à la casse) ; définissez `XMPP_ALLOW_BOTS=all` pour qu'il réponde à chaque message d'un salon. Ses propres messages sont filtrés et la porte de mention empêche les boucles bot-à-bot. Les messages sortants de salon sont envoyés comme stanzas `groupchat` (`chat_type=group`), et les entrants sont dédupliqués par `room|nick|stanza-id`.

### OMEMO dans les salons

Les salons sont **en clair par défaut** : la première fois que le bot envoie un message en clair dans un salon, il écrit un avertissement uniquement dans le journal local du logiciel client (pas à la jointure) — aucun stanza n'est publié dans le salon et les autres occupants ne sont pas notifiés — puis reste silencieux. Définissez `XMPP_ROOM_OMEMO=true` pour activer OMEMO dans les salons avec un comportement de refus systématique de sécurité (fail-closed) — si le chiffrement échoue, rien n'est envoyé en clair. Les messages directs suivent la même politique par cible : les corps de réponse ancrés protégés ou inconnus ne sont jamais envoyés en clair, tandis que les DM réellement en clair restent autorisés et un retour au clair n'est pas un verrou OMEMO persistant.

Les éditions (XEP-0308), rétractations (XEP-0424) et réactions (XEP-0444) sont vérifiées par rapport au message cible exact, y compris après une correction. Une cible protégée ou inconnue n'est pas envoyée sans protection d'action complète ; la bibliothèque historique installée protège le corps du message, pas les métadonnées d'action. Si la protection complète est indisponible, l'action est refusée selon un refus systématique de sécurité : aucun stanza n'est envoyé, aucun changement local n'est fait, et une entrée `WARNING`/`INFO` est écrite uniquement dans le journal local du logiciel client (aucune notification réseau). Les cibles réellement en clair restent éligibles là où c'est déjà supporté. La rétractation est **DM uniquement** pour l'instant : une rétractation de salon doit référencer le `<stanza-id>` XEP-0359 attribué par le salon (XEP-0424 §5.1), que l'adaptateur ne suit pas encore pour ses propres stanzas sortants, donc les rétractations de salon sont refusées (garde fastfinge@c04530e).

Limitation connue : une `<reference type="mention">` XEP-0453 sans le texte `@nick` dans le corps n'est pas détectée — seuls les messages contenant littéralement `@nick` comptent comme des mentions.

## Voix et audio

Les réponses vocales et la transcription utilisent la configuration TTS/STT du cœur Hermes ; le plugin n'ajoute aucune valeur par défaut de configuration TTS/STT qui lui soit propre. Selon les sources officielles Hermes v1.0.8, les défauts du cœur sont `voice.auto_tts: false`, `voice.auto_tts_mode: "all"` et `stt.enabled: true`, avec des surcharges par conversation `/voice off|on|tts` disponibles.

Avec la configuration par défaut, un message vocal entrant est transcrit via le STT du cœur Hermes (`faster-whisper`) et reçoit **à la fois** la réponse textuelle complète **et** une réponse vocale TTS au niveau de l'adaptateur ; les messages textuels ne reçoivent que des réponses textuelles. Cette réponse vocale de l'adaptateur à une entrée vocale est indépendante du réglage global `voice.auto_tts` et n'est pas désactivée par sa valeur `false` par défaut.

`voice.auto_tts: false` (la valeur par défaut) contrôle le TTS automatique des réponses en général : avec ce réglage, seule une entrée vocale reçoit une réponse vocale. Si vous passez `voice.auto_tts` à `true`, **chaque** réponse (entrée vocale ou textuelle, selon `voice.auto_tts_mode: "all"`) est envoyée comme message vocal TTS en plus de la réponse textuelle.

Changez le modèle STT ou le fournisseur TTS en éditant les blocs correspondants dans `~/.hermes/config.yaml`.

## Avatar

L'adaptateur publie un avatar du bot via XEP-0084 (User Avatar) et XEP-0153 (avatars basés sur vCard). La plupart des clients XMPP l'affichent comme photo de profil du bot.

Fournissez un PNG ou un JPEG ; l'adaptateur recadre en carré centré, redimensionne en 256x256 avec LANCZOS, convertit en PNG, et publie via PEP (XEP-0084) et vCard (XEP-0153) pour une compatibilité client maximale. Les avatars dont l'encodage base64 dépasse 200 Kio sont entièrement ignorés : les publier dépasserait la limite de taille de stanza du serveur et fermerait le flux. `post_install.py` le demande et le stocke comme `XMPP_AVATAR_PATH` dans `.env` (ou définissez-le là vous-même) :

```bash
# ~/.hermes/.env
XMPP_AVATAR_PATH="/path/to/avatar.png"
```

À la connexion, l'adaptateur vérifie l'avatar actuel du serveur et ne publie que s'il est absent ou différent : redémarrer la passerelle ne republic pas un avatar inchangé (ni ne réannonce la présence). Changez le fichier et redémarrez la passerelle pour le mettre à jour.

## Accusés de lecture (marqueurs de chat)

L'adaptateur supporte les marqueurs de chat XEP-0333. Lorsque le bot reçoit un message marquable, il envoie un marqueur `displayed`, ce qui vous donne la deuxième coche dans des clients comme Conversations.

## Réponses en fil de discussion (XEP-0461)

L'adaptateur supporte les réponses aux messages XEP-0461 (réponses en fil de discussion), portées depuis la lignée fastfinge :

- **Entrant :** quand un message porte un élément `<reply/>`, l'adaptateur extrait l'id du message cité (`reply_to_message_id`, l'attribut id de `<reply/>`) et le texte cité du message cité vers le `MessageEvent` de Hermes (`reply_to_text`), afin que la passerelle puisse injecter le contexte de réponse dans le prompt. L'id cité est extrait du **stanza déchiffré quand le message était chiffré OMEMO et que le déchiffrement a réussi**, et du **stanza brut sinon** ; un stanza dont le déchiffrement échoue est entièrement ignoré (aucun événement n'est émis). Le texte cité provient **uniquement des stanzas réellement en clair (sans charge OMEMO)** : `decrypt_message()` de slixmpp-omemo renvoie une copie du stanza brut avec le corps remplacé par le clair, donc les métadonnées `<reply/>`/`<fallback/>` brutes sont conservées **non authentifiées** sur le stanza déchiffré — sur tout stanza porteur d'une charge OMEMO, la citation est omise (`reply_to_text` reste None) quel que soit le niveau de confiance de l'appareil envoyeur (succès du déchiffrement + TRUSTED ne suffit pas), tandis que l'id cité est conservé, un id n'étant pas du contenu. `reply_to_text` est la **région de repli XEP-0428 brute du corps source, non rognée** — y compris les préfixes de citation `> ` et tout en-tête de surnom (p. ex. `> Bob:\n> original question\n`) — découpée en `body[start:end]` depuis le **même intervalle validé que celui utilisé par la vérification de chevauchement ci-dessous** (un seul jeu de bornes pour l'extraction et la vérification de chevauchement), et None quand l'expéditeur n'a inclus aucun repli XEP-0428 (le corps brut — le texte propre de la réponse — n'est délibérément pas utilisé). Les bornes de l'intervalle sont **validées contre le corps source** : `start` et `end` doivent chacun apparaître exactement une fois comme entiers ASCII explicites, non vides et non signés, avec `0 <= start < end <= len(body)` (un intervalle vide est rejeté) ; le même intervalle validé sert à l'extraction et au contrôle de chevauchement. Des bornes absentes, incertaines, inversées, hors limites ou non-ASCII **omettent la citation au moindre doute** — `get_fallback_body()` de slixmpp découpe `body[start:end]` en ne vérifiant que `start <= end`, donc un intervalle invalide pourrait sinon envelopper, tronquer ou forcer silencieusement. Une URL `aesgcm://` **à l'intérieur du texte cité** annule la citation (XEP-0454 : le fragment d'URL est la clé de déchiffrement AES-256-GCM — elle ne doit jamais atteindre le modèle), et il en va de même pour toute citation dont l'intervalle de repli **chevauche** une URL `aesgcm://` dans le corps source (une région de repli coupée en pleine URL ne peut porter que la queue d'URL porteuse de clé, p. ex. `]/img.png#KEY`, sans le schéma) ; une URL `aesgcm://` dans le texte propre de la réponse, hors de la région citée, ne l'annule pas. Indépendamment du contexte de réponse, les URL `aesgcm://` sont **entièrement masquées** — le jeton d'URL complet, hôtes IPv6 entre crochets inclus — et remplacées par un espace réservé neutre dans le texte du message donné au modèle (la ponctuation de fin de phrase et les crochets/guillemets fermants restent hors de l'espace réservé ; le fragment de clé est toujours à l'intérieur du masque), même quand le média ne peut pas être téléchargé.
- **Sortant :** le `reply_to` de la passerelle est honoré par `send()` pour une **cible réellement en clair** : le **premier** morceau d'une réponse passe par le fil de discussion via `make_reply()` du plugin xep_0461 sur le chemin clair uniquement, et les morceaux suivants ne peuvent partir comme simples messages de suivi en clair que tant que la réponse reste réellement en clair. Aucun repli cité n'est préfixé au corps — comme la référence fastfinge, qui ne passe pas non plus d'argument de repli — donc le corps reste propre pour chaque client tandis que les clients compatibles XEP-0461 rendent le fil depuis l'élément `<reply/>` (qui ne porte que `id`/`to`). Dans les salons (groupchat), l'id de réponse est le **stanza-id XEP-0359 canonique attribué par le salon** du message auquel on répond — ancré via l'ancre de réponse de l'événement (`reply_anchor_override`), jamais l'attribut stanza id (XEP-0461 §4.1) ; un salon clair brut sans ce stanza-id est envoyé **sans fil de discussion**. L'indice facultatif d'auteur `to` est omis dans les salons — les clients résolvent le message cité par id ; en DM, l'indice est le JID de la conversation, que XEP-0461 autorise en 1:1 mais qui peut ne pas correspondre à l'appareil exact de citation quand l'expéditeur utilise plusieurs appareils (limitation documentée). Les réponses ancrées protégées ou inconnues suivent la règle de refus systématique de sécurité (fail-closed) dans la note OMEMO ci-dessous.
- Le plugin slixmpp xep_0461 est **facultatif** : s'il est indisponible, le bot se connecte et envoie normalement, juste sans fil de discussion des réponses (un avertissement est journalisé à la connexion, et les envois sortants pour les cibles réellement en clair retombent sur des stanzas ordinaires avec un journal de debug ; les réponses ancrées protégées ou inconnues suivent toujours la note OMEMO ci-dessous). L'extraction entrante se dégrade aussi : sans le plugin, l'interface de stanza `<reply/>` n'est pas enregistrée, donc `reply_to_message_id`/`reply_to_text` restent None et slixmpp journalise un avertissement `Unknown stanza interface: reply` pour chaque stanza porteuse de réponse (toute erreur est absorbée par le try/except de l'extraction).
- **Note OMEMO :** une **cible réellement en clair** peut recevoir une réponse en fil de discussion en clair sur le chemin clair ; le fil de discussion des réponses n'est jamais utilisé pour mélanger du contenu clair et OMEMO. Dans les salons, une réponse en fil de discussion en clair n'utilise que le **stanza-id XEP-0359 canonique attribué par le salon** ; un salon clair brut sans cette ancre est envoyé sans fil de discussion. Pour une **cible ancrée protégée ou inconnue**, le corps de la réponse **n'est jamais envoyé en clair** : il est chiffré et sans fil de discussion quand c'est possible, sinon il est refusé selon un refus systématique de sécurité. Un stanza chiffré ne porte jamais de métadonnées de réponse en clair. Les refus produisent des entrées `WARNING`/`INFO` uniquement dans le journal local du logiciel client, jamais de notification réseau. Les citations entrantes suivent la règle « clair uniquement » ci-dessus. Les éditions (XEP-0308), rétractations (XEP-0424) et réactions (XEP-0444) vérifient la cible exacte, y compris après une correction : les cibles protégées ou inconnues exigent une protection d'action complète ; sans elle, elles sont refusées sans stanza clair ni changement local. La bibliothèque historique installée protège le corps du message, pas les métadonnées d'action. Les cibles réellement en clair restent éligibles là où c'est déjà supporté. Les messages réellement en clair restent autorisés, y compris un DM mixte revenant au clair ; il n'y a pas de verrou OMEMO persistant.
- **Duplication connue (aucun changement de comportement dans ce portage) :** la citation de repli XEP-0428 reste aussi dans le texte de l'événement (traitement du corps préexistant), donc le modèle voit le message cité deux fois — en ligne avec les marqueurs `> ` dans le texte du message et dans le pointeur `[Replying to: "…"]` de la passerelle. Retirer le repli du texte de l'événement est un suivi possible.

## Images et fichiers entrants

L'adaptateur reçoit les images et autres fichiers envoyés depuis des clients XMPP :

- Les URL `https://` simples dans le corps du message sont téléchargées directement.
- Les URL `aesgcm://` (partage de médias chiffré OMEMO utilisé par Conversations) sont téléchargées en HTTPS et déchiffrées avec la clé AES-256-GCM du fragment d'URL.
- Les fichiers téléchargés sont mis en cache dans le cache d'images de Hermes et transmis à l'agent comme `media_urls` afin que des outils comme `vision_analyze` puissent les inspecter.

Aucune configuration supplémentaire n'est requise.

## Indicateur de frappe

L'adaptateur supporte les notifications d'état de chat XEP-0085. Pendant que l'agent génère une réponse, votre client affiche un état de composition ; il disparaît quand la réponse est envoyée. Activé par défaut.

## Comportement des réponses

XMPP n'a pas de transport de streaming en direct, donc les réponses arrivent entières plutôt qu'en flux au fil de leur génération (les longues réponses sont découpées en messages d'environ 2000 caractères). La correction de message XEP-0308 (`edit_message`) est le remplacement complet et unique d'un message déjà envoyé, et non une édition continue d'un message en cours de rédaction et non envoyé : elle n'est donc pas utilisée pour le streaming non plus. Pendant que l'agent travaille, vous voyez toujours la progression en direct : un indicateur de frappe, une courte ligne par appel d'outil, et un message périodique « toujours en cours » sur les longues tâches.

## Désinstallation

Le nettoyage est indépendant de l'état du code du plugin — il ne modifie que des fichiers de niveau profil. Le nettoyage lui-même est indépendant de l'ordre, mais quand vous exécutez le script depuis le répertoire du plugin, exécutez-le avant de supprimer le plugin afin que le script reste disponible :

```bash
python3 ~/.hermes/plugins/xmpp-platform/post_uninstall.py
hermes plugins remove xmpp-platform
hermes gateway restart
```

`post_uninstall.py` supprime la clé `display.platforms.xmpp.tool_progress_grouping` (laissée par d'anciennes installations), les entrées obsolètes `xmpp-platform` dans `plugins.enabled`/`plugins.disabled`, et (avec `--omemo`) le magasin de clés OMEMO à `plugin-data/xmpp-platform/omemo.json` (plus le `sessions/omemo.json` historique). Il laisse délibérément les variables `XMPP_*` dans `.env` et les éventuelles autorisations d'appairage du cœur ; il affiche les commandes pour les supprimer à la main si vous voulez qu'elles disparaissent complètement.

## Développement

```bash
python3 -m pip install pytest ruff pyyaml
ruff check .
python3 -m pytest
```

Disposition : `plugin.yaml`, `__init__.py`, `adapter.py` et `omemo_plugin.py` à la racine du dépôt forment le plugin qu'Hermes installe. `hermes_xmpp_plugin_common.py` contient les helpers de config/`.env` partagés, utilisés par `post_install.py` et les tests.

La CI exécute aussi un job `plugin-guard-v107` qui installe Hermes Agent v1.0.7 via `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash -s -- --branch v1.0.7 --non-interactive --no-gateway-service` et valide le plugin sur l'API publique des plugins : il exécute `scripts/audit_plugin_imports.py` (audit de chaque import du cœur Hermes par rapport à `hermes_cli/data/plugin_api.json`, avec une liste d'exceptions justifiées explicite), `hermes plugins validate . --json --install-deps`, et `hermes plugins doctor . --ci`. En local, dans une installation Hermes Agent, exécutez `python3 scripts/audit_plugin_imports.py` (utilisez `--root` / `--api-json` pour surcharger le répertoire scanné ou le fichier d'API).

## Licence

Licence MIT - voir [LICENSE](LICENSE).

Copyright (c) 2026 rebelcommand.
