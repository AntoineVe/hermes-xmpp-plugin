---
id: decision-4
title: >-
  Strategie de branches pour integrer le travail du fork externe fastfinge -
  miroir read-only branche fastfinge - ports via PR port/<topic>
date: '2026-12-20T14:27:00Z'
status: accepted
---
# Decision : strategie de branches pour integrer le travail du fork externe fastfinge - miroir read-only - ports via PR

## Contexte
Le depot integre des travaux issus d'un fork externe (actuellement fastfinge/hermes-xmpp-plugin, potentiellement d'autres forks ulterieurs). Les historiques sont disjoints (0 commit commun, verifie le 2026-12-20) et les structures divergent (A : pyproject modulaire vs B : monolithe), ce qui rend tout merge de branches impossibe sans `--allow-unrelated-histories` et toute resolution "wholesale" du cote fastfinge dangereuse. Le perimetre d'integration est borne par la decision-2 (XEP-0444/0461/0424/0308 uniquement ; Jingle exclu ; aucun changement de packaging/manifest venant de fastfinge).

## Decision
1. MIROIR READ-ONLY : une branche longue duree nommee "fastfinge" dans notre depot est un MIROIR VERBATIM en lecture seule du main de fastfinge — creee avec `git switch -c fastfinge fastfinge/main` (historiques disjoints : 0 commit commun, verifie le 2026-12-20, donc JAMAIS de `merge --allow-unrelated-histories`), mise a jour UNIQUEMENT par `git fetch fastfinge` + `git merge --ff-only fastfinge/main` + push ; elle ne recoit jamais de commit local ; protegee sur Gitea (push owner-only).
2. PORTS : les ports/integrations sont developpes sur des branches courte duree `port/<topic>` coupees depuis main, livres a main via PR sur le depot canonique Gitea ; squash merge recommande avec les SHA source dans le message.
3. PROVENANCE : chaque commit de port porte le trailer `Ports fastfinge@<sha>` (audit via `git log --grep`) ; `git cherry-pick -x` uniquement pour les blocs autonomes, sinon re-expression manuelle guidee par `git show fastfinge@<sha>` — jamais de resolution de conflit en prenant le cote fastfinge en bloc.
4. PERIMETRE : conforme a la decision-2 — XEP-0444/0461/0424/0308 uniquement ; Jingle exclu ; aucun changement de packaging/manifest venant de fastfinge.
5. Le branche miroir est poussee sur Gitea et mirrorée vers GitHub par le push-mirror (transparence envers l'upstream).
6. JAMAIS de rebase sur les branches publiees (main, fastfinge).

Rationale : main reste lineaire et 100% notre structure ; la branche fastfinge est reference-only ; on evite les merges d'arbres entiers malgre la divergence structurelle.

Bootstrap execute le 2026-12-20 : remote fastfinge ajoute, branche fastfinge creee a fastfinge/main, poussee sur Gitea.

## Consequences
- main reste lineaire et 100% compose de notre structure ; la branche fastfinge est purement reference (read-only, ff-only, protegee).
- Toute integration upstream passe par une PR `port/<topic>` avec tracabilite `Ports fastfinge@<sha>`.
- Aucun merge `--allow-unrelated-histories` n'est jamais autorise ; aucun rebase des branches publiees.
- Le miroir fastfinge est visible publiquement (Gitea + push-mirror GitHub), facilitant la transparence envers l'upstream.

## Alternatives rejetees
- Merge regulier des branches fastfinge dans main (meme avec --allow-unrelated-histories) : rejete, risquerait d'importer en bloc une structure monolithique divergente et de casser la linearite de main.
- Resolution systematique des conflits en prenant le cote fastfinge : rejete, perd la maitrise de notre structure.

## Suivi
Decision prise par l utilisateur (AntoineVe) le 2026-12-20 (GO explicite). Revoir si un autre fork externe doit etre integre (la strategie est generalisable) ou si la structure du depot evolue significativement.
