---
id: decision-16
title: >-
  Skill OpenCode revue-pr globale pour tous les dépôts (SUPERSEDES decision-9
  clause scope projet)
date: '2026-12-20T22:25:00Z'
status: accepted
---
# Decision : la skill OpenCode revue-pr devient globale (tous les depots) et la copie projet .opencode/skills/revue-pr est supprimee

## Context
`decision-9` §3 definit le point d'entree de revue ciblee comme `.opencode/skills/revue-pr/SKILL.md`, avec « ID `revue-pr`, scope projet uniquement » ; son §4 et ses Consequences pointent le meme chemin projet. L'Option C de `decision-9` avait retenu ce scope pour « borner physiquement la skill au seul depot » et ne pas exposer le mandat d'ecriture forge a d'autres projets.

Or cette skill ne porte aucune norme ni aucune autorisation : c'est un routeur court qui charge `AGENTS.md`, le guide Backlog de revue ciblee et les decisions acceptees du depot courant. Le mandat de commentaire Gitea reste porte par `decision-9` §1/§2, `doc-3` et `AGENTS.md` du depot. Le scope projet impose donc de dupliquer l'artefact depot par depot, alors que le point d'entree doit etre declenchable dans tous les depots. De plus, le registre des skills d'OpenCode est indexe par ID : deux fichiers portant l'ID `revue-pr` (global et projet) se recouvrent sans avertissement, ce qui rend le comportement indetermine.

## Decision
1. SUPERSEDE decision-9 (clause scope de la skill uniquement) : le point d'entree `revue-pr` est une skill GLOBALE unique, `~/.config/opencode/skills/revue-pr/SKILL.md`, disponible dans tous les depots ; la copie projet `.opencode/skills/revue-pr/SKILL.md` est supprimee.
2. La skill reste un routeur sans autorite : elle charge `AGENTS.md` du depot courant, le guide Backlog de revue ciblee et les decisions acceptees applicables, sans dupliquer aucune norme et sans accorder aucune autorisation. Sans guide ni decisions de revue dans le depot courant : revue en lecture seule, aucune ecriture forge, aucun `git push`.
3. Le mandat permanent borne de commentaire Gitea de `decision-9` §1/§2 (conditions cumulatives, exclusions, opt-outs independants) reste en vigueur et inchange ; `decision-8` et `decision-10` ne sont pas modifiees.
4. La permission `skill` de l'agent qui declenche la revue doit autoriser cet ID : `skill: revue-pr*` dans la configuration OpenCode globale de l'orchestrateur.
5. Les pointeurs de `AGENTS.md` et `doc-3` designent la skill globale ; les mentions du chemin projet `.opencode/skills/revue-pr/SKILL.md` en `decision-9` §4 et dans ses Consequences sont remplacees par cette decision.
6. Aucune reecriture retroactive : `decision-9` reste `accepted` pour ses §1/§2 ; seules les clauses visees ci-dessus sont remplacees.

## Consequences
- Un seul artefact a maintenir ; le point d'entree est disponible dans tous les depots, sans duplication par depot.
- La frontiere d'autorite reste portee par les documents du depot courant (`AGENTS.md`, `backlog/docs/`, `backlog/decisions/`) : une skill globale n'accorde rien par elle-meme.
- La skill vit desormais hors depot (`~/.config/opencode/`) : elle n'est pas versionnee avec le code et n'est pas revue par les PR du depot, contrairement aux mandats qui restent dans `backlog/`.
- Un agent dont la configuration OpenCode refuse les skills ne peut pas charger ce point d'entree.
- Toute evolution structurelle du workflow de revue doit verifier la coherence des pointeurs dans `AGENTS.md` et `doc-3` (qui designent la skill globale) en plus de `decision-9` et `decision-10`.

## Alternatives rejetees
- Conserver le scope projet (statu quo, Option C de `decision-9`) : rejete, imposait une copie de la skill par depot alors que le point d'entree doit etre declenchable partout.
- Skill globale plus copie projet conservee : rejetee, deux fichiers pour un meme ID `revue-pr` se recouvrent sans avertissement dans le registre (derniere source enregistree gagne), comportement indetermine.
- Skill globale recopiant la norme (mandats, checklist) : rejetee, dupliquerait `AGENTS.md`, `doc-3` et les decisions, contre la repartition documentaire fixee par `decision-9` §4 et les Limites de `doc-3`.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (explicite). Revoir si le point d'entree de revue ciblee change de support (nom, emplacement global, ou retour a un scope par depot).
