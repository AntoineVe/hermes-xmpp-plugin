---
id: TASK-43
title: >-
  docs: documenter le contournement des doubles notifications push sur mobile
  (ticket #24) — exclure xmpp de HERMES_MOBILE_PUSH_HOOK_PLATFORMS
status: To Do
assignee: []
created_date: '2026-12-22T19:39:38Z'
labels:
  - docs
  - notifications
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/24
  - >-
    https://raw.githubusercontent.com/NousResearch/hermes-official-plugins/main/hermes-mobile-app-connector/push/adapter.py
  - >-
    https://raw.githubusercontent.com/NousResearch/hermes-official-plugins/main/hermes-mobile-app-connector/README.md
documentation:
  - doc-1
decisions:
  - decision-2
priority: medium
type: docs
ordinal: 27000
workflow_history:
  - at: '2026-12-22T19:39:39Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket Gitea #24 « Double notifications sur Android » : documenter dans le README la frontière du plugin, la cause probable, le réglage config-only excluant xmpp de HERMES_MOBILE_PUSH_HOOK_PLATFORMS et la procédure de validation. Ne pas promettre de correctif du connecteur ou de l'application.

Faits validés : ce dépôt est un adaptateur XMPP sans code de notification push ni client Android. Le connecteur officiel hermes-mobile-app-connector pousse par défaut pour les plateformes hors NATIVELY_NOTIFYING ; xmpp est absent de cette liste. HERMES_MOBILE_PUSH_HOOK_PLATFORMS est une allowlist permettant d'exclure xmpp. L'application Android ai.nousresearch.hermes.mobile est closed-source ; sa notification locale éventuelle n'est pas vérifiable publiquement. La cause connecteur est une hypothèse étayée, pas un fait live tant que le test n'a pas été fait.

Sources : https://raw.githubusercontent.com/NousResearch/hermes-official-plugins/main/hermes-mobile-app-connector/push/adapter.py et https://raw.githubusercontent.com/NousResearch/hermes-official-plugins/main/hermes-mobile-app-connector/README.md

Hors-scope : modification de hermes-official-plugins, NATIVELY_NOTIFYING, du core Hermes ou de l'application Android ; /mute n'est pas un mute de notification car il coupe les messages entrants.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Une section README explique en français clair que ce plugin n'envoie aucune notification push et présente la cause connecteur comme probable jusqu'à validation live.
- [ ] #2 Le réglage documenté utilise exactement HERMES_MOBILE_PUSH_HOOK_PLATFORMS et exclut xmpp de l'allowlist, conformément à la documentation officielle du connecteur citée dans la tâche.
- [ ] #3 Validation live du comportement attendu : après exclusion de xmpp et redémarrage de la gateway, envoyer N messages (N >= 3) dans une conversation XMPP avec le bot ; consigner (a) zéro notification push du connecteur mobile pour xmpp sur la période de test et (b) zéro notification de la conversation XMPP sur Hermes Agent Android, avec capture ou journal. C'est le critère de clôture du ticket.
- [ ] #4 Une notification éventuelle d'un client XMPP natif (Conversations, Gajim, etc.) est un canal distinct hors périmètre. Si (a) est à zéro mais qu'une notification Hermes Android persiste, documenter ce cas résiduel et la procédure de signalement amont ; l'application closed-source n'est pas modifiable ici et ce cas ne bloque pas la clôture de la tâche docs.
- [ ] #5 La tâche ne modifie ni le code ni la configuration de ce dépôt ; seuls le README et éventuellement les fiches Backlog liées sont concernés ; pytest et ruff restent verts lors de son exécution.
- [ ] #6 Aucun push, PR ou déploiement sans approbation explicite du propriétaire.
<!-- AC:END -->
