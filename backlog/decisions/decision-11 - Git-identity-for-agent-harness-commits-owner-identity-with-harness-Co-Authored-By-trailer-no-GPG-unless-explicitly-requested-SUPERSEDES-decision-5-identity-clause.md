---
id: decision-11
title: >-
  Git identity for agent-harness commits - owner identity with harness
  Co-Authored-By trailer, no GPG unless explicitly requested (SUPERSEDES
  decision-5 identity clause)
date: '2026-12-20T17:40:00Z'
status: accepted
---
# Decision : identite Git des commits produits via un agent harness dans ce depot - identite du proprietaire + trailer Co-Authored-By nommant le harness, pas de GPG sauf demande explicite

## Context
Les commits produits dans ce depot via un harness d'agent (Vibe, OpenCode, Codex, Hermes Agent) utilisaient jusqu'ici l'identite du harness (ex. Vibe <vibe@antoineve.me>) comme identite de commit (decision-5). La question est quelle identite Git ces commits doivent porter, et avec quelle signature.

## Decision
1. SUPERSEDE decision-5 (clause identite uniquement) : l'identite Git des commits produits via un harness d'agent dans ce depot est celle du PROPRIETAIRE, pas celle du harness : user.name = "AntoineVe", user.email = "antoine@van-elstraete.net".
2. Chaque commit de ce type porte un trailer Co-Authored-By nommant exactement le HARNESS : "Vibe" (et non "Mistral Vibe"), "OpenCode", "Codex" ou "Hermes Agent" (l'email du trailer est laissé au harness, ex. vibe@antoineve.me pour Vibe).
3. AUCUNE signature GPG sur les commits, sauf si le proprietaire la demande explicitement a ce moment-la. Les tags de release signes (signed tags) restent les seuls artefacts signes en GPG : la clause release de decision-5 reste inchangee.
4. La clause "pas de signature GPG du proprietaire" de decision-5 est reformulee ici : pas de GPG sauf demande explicite du proprietaire.
5. Ne jamais reecrire l'historique publie pour appliquer cette decision ; elle s'applique aux nouveaux commits uniquement.

## Consequences
- Les nouveaux commits produits via un harness portent l'identite AntoineVe <antoine@van-elstraete.net> avec un trailer Co-Authored-By nommant le harness, et ne sont pas signes GPG sauf demande explicite ponctuelle du proprietaire.
- L'audit de la provenance par harness se fait via le trailer Co-Authored-By, pas via l'identite de commit.
- Les releases restent les seuls artefacts signes en GPG (signed tags) ; la clause release de decision-5 est inchangee.

## Alternatives rejetees
- Conserver l'identite du harness (Vibe <vibe@antoineve.me>) comme identite de commit (clause identite de decision-5) : rejete, SUPERSEDE par cette decision.
- Signer systematiquement les commits produits par agent : rejete, pas de GPG sauf demande explicite du proprietaire a ce moment-la.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (explicite). Revoir uniquement si la politique d'identite Git du depot change.
