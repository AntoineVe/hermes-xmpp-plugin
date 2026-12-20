---
id: decision-13
title: >-
  Track backlog/ and repo-root AGENTS.md in git - project memory and agent
  instructions versioned with the code - reverses 612018f and b0150b3
date: '2026-12-20T17:52:00Z'
status: accepted
---
# Decision : backlog/ et AGENTS.md racine suivis dans git - la memoire projet et les instructions agent versionnees avec le code - renverse 612018f et b0150b3

## Context
Les commits "chore: ignore backlog/" (612018f) et "chore: ignore AGENTS.md" (b0150b3) avaient place le repertoire backlog/ et le fichier AGENTS.md racine dans .gitignore. La question est de savoir si la memoire projet (tasks, decisions, docs, drafts, milestones, config) et les instructions agent au niveau repo doivent faire partie de l'historique versionne.

## Decision
1. Le repertoire backlog/ et le fichier AGENTS.md a la racine du repo sont desormais TRACKED IN GIT (retires de .gitignore).
2. Rationale : la memoire projet et les instructions agent au niveau repo deviennent partie de l'historique revise et versionne et des diffs de PR ; ils sont pousses vers le repo canonique Gitea et miroires vers GitHub comme n'importe quel autre source.
3. Cette decision renverse explicitement "chore: ignore backlog/" (612018f) et "chore: ignore AGENTS.md" (b0150b3).
4. Note : ~/.vibe/AGENTS.md (niveau utilisateur) reste HORS de tout repo.

## Consequences
- backlog/ et AGENTS.md racine apparaissent dans les revues de PR et dans l'historique versionne, au meme titre que le code source.
- Les modifications de la memoire projet sont poussees vers Gitea (canonique) et miroires vers GitHub.
- Seul le AGENTS.md racine du repo est tracke ; le AGENTS.md utilisateur (~/.vibe/AGENTS.md) reste hors repo.

## Alternatives rejetees
- Garder backlog/ et AGENTS.md en .gitignore (statut quo de 612018f / b0150b3) : rejete, la memoire projet perd le benefice de la revue par les pairs et du versionnement.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (explicite). Renverse 612018f et b0150b3. Revoir uniquement si la politique de versionnement de la memoire projet change.
