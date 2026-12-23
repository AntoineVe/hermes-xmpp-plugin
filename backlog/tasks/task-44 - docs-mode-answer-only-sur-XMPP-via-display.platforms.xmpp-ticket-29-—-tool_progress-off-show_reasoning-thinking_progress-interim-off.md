---
id: TASK-44
title: >-
  docs: mode answer-only sur XMPP via display.platforms.xmpp (ticket #29) —
  tool_progress off, show_reasoning/thinking_progress/interim off
status: In Progress
assignee: []
created_date: '2026-12-22T19:40:41Z'
updated_date: '2026-12-23T19:52:07Z'
field_updated_at:
  status: '2026-12-23T19:52:07.893Z'
  content: '2026-12-23T19:52:07.894Z'
labels:
  - docs
  - display
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/29
documentation:
  - doc-1
decisions:
  - decision-2
modified_files:
  - README.md
priority: low
type: docs
ordinal: 28000
workflow_history:
  - at: '2026-12-22T19:40:42Z'
    status: To Do
  - at: '2026-12-23T19:52:07Z'
    from: To Do
    status: In Progress
    checked: {ac: [1, 2, 3, 5]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket Gitea #29 « Rendre les pensées et utilisation d'outils optionnelles » (https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/29), selon la planification @architect-open-tickets. Objectif : documenter dans le README un mode « réponse seule » (answer-only) pour XMPP, sans aucun code et sans nouvelle clé plugin.

Bloc YAML exact à documenter (préserver l'indentation) :
display:
  platforms:
    xmpp:
      tool_progress: "off"
      show_reasoning: false
      thinking_progress: false
      interim_assistant_messages: false

Note : long_running_notifications reste en dehors du bloc de base ; il ne doit pas y figurer et n'est évoqué que comme prudence optionnelle séparée.

Faits validés sur Hermes Agent v1.0.8 : display.platforms.<platform>.<key> surcharge les réglages globaux et les defaults du plugin. Clés existantes : tool_progress (off|new|all|verbose|log), tool_progress_grouping (accumulate|separate), interim_assistant_messages, thinking_progress et show_reasoning. tool_progress: "off" désactive les messages de progression des outils ; show_reasoning et thinking_progress à false masquent les raisonnements/pensées ; interim_assistant_messages: false masque les messages intermédiaires.

Ce réglage est une configuration Hermes existante, pas une nouvelle option du plugin. Le plugin relais les messages du core et déclare actuellement tool_progress_grouping: separate via le mot-clé display_overrides passé à l'enregistrement de la plateforme dans adapter.py, donc un message par outil ; ce default reste inchangé car le plugin ne modifie pas une bulle en cours de rédaction. Toute modification de ce default sera un chantier séparé. Ne pas proposer de filtre basé sur les emoji. Les issues core #102271/#114264 concernant _interim_send sont des liens de contexte, hors-scope.

Sources officielles Hermes v1.0.8 :
- https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/gateway/display_config.py
- https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/gateway/run_turn.py
- https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/cli-config.yaml.example
- https://hermesagent.com/docs/user-guide/messaging

Livrable : une section README rédigée en français clair. Hors-scope : modifier display_overrides, le core Hermes, display_config.py, run_turn*.py ou les issues core #102271/#114264. Aucun push, PR ou déploiement sans approbation explicite du propriétaire (decision-2).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Une section README contient le bloc YAML exact de la description et l'explique en français clair.
- [x] #2 Chaque clé et chaque valeur correspondent aux sources officielles Hermes v1.0.8 citées dans la tâche ; la définition answer-only de cli-config.yaml.example est respectée.
- [x] #3 Le texte explique que le default plugin tool_progress_grouping: separate est conservé et pourquoi le plugin ne modifie pas une bulle en cours ; aucun changement de default n'est inclus.
- [ ] #4 Procédure de validation live écrite : appliquer la configuration, redémarrer la gateway, exécuter des tours avec appels d'outils et vérifier qu'une seule réponse finale est reçue par tour, sans message de progression d'outil ni pensée/raisonnement, avec preuve consignée.
- [x] #5 Aucun changement de code, aucune nouvelle clé plugin et aucun filtre sur emoji ; pytest et ruff restent verts lors de l'exécution ; aucun push, PR ou déploiement sans approbation explicite du propriétaire.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implémentation README +34/-0. Revue statique reviewer-ticket29 : APPROVED après correction du risque de duplication de display:. Vérification verifier-ticket29 : VERIFIED — 36 passed, 13 skipped ; ruff exit 0 ; git diff --check exit 0 ; PyYAML 6.0.5 safe_load confirme tool_progress comme chaîne "off" et long_running_notifications à false hors du bloc de base. AC1 reste autoréférentielle au bloc corrigé de la description ; texte des AC inchangé. LIVE_VALIDATION: NOT_RUN — AC4 reste décochée en attendant un run réel avec preuve. Caveat : le chargement direct de config.yaml et la lecture runtime des quatre clés sont établis sur v1.0.8 ; l'appelant éventuel d'OVERRIDEABLE_KEYS (notamment hermes config set) n'a pas été localisé, aucune validation par cet outil n'est revendiquée. Cycle de convergence autorisé par le propriétaire.
<!-- SECTION:NOTES:END -->
