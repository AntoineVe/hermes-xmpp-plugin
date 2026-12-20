---
id: decision-5
title: >-
  NO GPG signature with the owner's identity on agent-produced code commits or
  PRs - GPG reserved for signed release tags only
date: '2026-12-20T15:19:00Z'
status: accepted
---
# Decision : aucune signature GPG avec l'identite du proprietaire sur les commits de code ou PR produits par l'agent - GPG reserve aux tags de release signes

## Context
L'agent (Vibe) produit des commits et des PRs dans ce depot avec l'identite Vibe <vibe@antoineve.me> et commit.gpgsign=false — c'est deja la pratique. La question est de savoir si l'identite du proprietaire (AntoineVe) doit signer GPG le code produit par l'agent.

## Decision
1. NON : aucune signature GPG avec l'identite du proprietaire (AntoineVe) sur les commits de code ou les PR produits par l'agent. Les commits de l'agent restent signes (ou non) avec l'identite Vibe <vibe@antoineve.me> et commit.gpgsign=false.
2. Le GPG d'AntoineVe sert UNIQUEMENT aux releases : la validation humaine avec des tags signes (signed tags) pour les releases reste obligatoire.
3. S'applique a tout travail futur dans ce depot : commits, PRs, branches. Les releases restent les seuls artefacts signes en GPG et exigent une validation humaine explicite.

## Consequences
- Les commits et PRs produits par l'agent ne portent jamais de signature GPG de l'identite du proprietaire ; audit possible via l'identite Vibe <vibe@antoineve.me> et commit.gpgsign=false.
- Les releases restent les seuls artefacts signes en GPG (signed tags) et necessitent une validation humaine explicite.

## Alternatives rejetees
- Signer GPG les commits/PR de l'agent avec l'identite du proprietaire : rejete, l'agent ne doit pas produire d'artefacts signes avec l'identite GPG du proprietaire.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (explicite). Revoir uniquement si la politique de signature du depot change.
