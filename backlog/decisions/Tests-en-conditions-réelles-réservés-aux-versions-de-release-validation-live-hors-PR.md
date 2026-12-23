---
id: decision-26
title: >-
  Tests en conditions réelles réservés aux versions de release (validation live
  hors PR)
date: '2026-12-23T22:55:03Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
Les envois XMPP autonomes OMEMO (PR #37, ticket #28, TASK-26) comportent une validation en conditions réelles (déchiffrement constaté chez un correspondant réel, isolation par profil, concurrence avec le gateway live) qui ne peut pas être automatisée. Exécuter ces tests sur une tête de PR non fusionnée exposerait les comptes réels à un code non revu en production et créerait des états d'appareils OMEMO incohérents (nouvelles identités, décisions de confiance) côté correspondants.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
Les tests en conditions réelles (comptes XMPP réels, correspondants réels) ne s'exécutent que sur des versions de release taguées et publiées, jamais sur une branche de PR ou un commit non fusionné. La validation d'une PR se limite aux tests automatisés, à la revue statique et à l'audit de sécurité. La release inclut un runbook de validation live (checklist : déchiffrement constaté côté correspondant, isolation par profil, trois envois concurrents puis redémarrage, gateway toujours OK).
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
TASK-26 AC#7 (validation live) est différé à la release 2.2.0 (TASK-51) au lieu de bloquer la fusion de la PR #37. Les PR ne bloquent plus sur la validation live. Les releases bloquent tant que le runbook live n'est pas exécuté et consigné.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
Tests live sur les têtes de PR : rejeté (état OMEMO des comptes réels modifié par du code non fusionné). Aucun test live : rejeté (régression réelle constatée sur le ticket #28).
<!-- SECTION:ALTERNATIVES:END -->

