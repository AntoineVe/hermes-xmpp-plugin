---
id: TASK-34
title: Qualifier la provenance des sorties Hermes pour la confidentialité XMPP
status: To Do
assignee: []
created_date: '2026-12-21T18:56:24Z'
labels: []
dependencies: []
documentation:
  - doc-1
decisions:
  - decision-7
type: spike
ordinal: 26000
workflow_history:
  - at: '2026-12-21T18:56:25Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Suivi de TASK-22 et de la PR Gitea #15, fusionnée par 1df6a39. Les protections des réponses et actions ciblées ne garantissent pas la confidentialité des sorties dont Hermes ne transmet pas une provenance exploitable. Ce cadrage est distinct de la PR de suivi de Vibe. Le texte et les médias réellement en clair restent permis, y compris le retour en clair dans les DM mixtes, sans verrou OMEMO global par conversation. Ne pas réémettre en clair un contenu protégé ni une citation ou action qui lui est liée. Si une protection nécessaire est indisponible, refuser et journaliser localement, sans notification XMPP.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Une matrice distingue les flux avec et sans provenance exploitable : envois sans ancre, streaming, voix et médias, outils, redirections entre conversations et reprise de session.
- [ ] #2 La frontière plugin/Hermes est documentée et une proposition précise comment transmettre la provenance et traiter les cas où elle manque, avec les limites résiduelles explicites.
- [ ] #3 Des critères de tests hors ligne sont définis pour la non-réémission en clair des contenus protégés et pour la préservation du texte et des médias réellement en clair, y compris le retour en clair des DM mixtes.
<!-- AC:END -->
