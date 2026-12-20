---
id: decision-12
title: >-
  Detection mechanism for the harness Co-Authored-By trailer - global
  prepare-commit-msg git hook - complement to decision-11
date: '2026-12-20T17:48:00Z'
status: accepted
---
# Decision : mecanisme de detection du harness pour le trailer Co-Authored-By - hook git global prepare-commit-msg - complement de decision-11

## Context
decision-11 definit la regle d'identite : les commits produits via un harness portent l'identite du proprietaire (AntoineVe <antoine@van-elstraete.net>) avec un trailer Co-Authored-By nommant le harness. La question restante est COMMENT detecter quel harness produit le commit, de maniere fiable et sans jamais toucher a l'auteur/commetteur ni a la signature GPG.

## Decision
1. La detection du harness pour le trailer Co-Authored-By (decision-11) est realisee par un hook git GLOBAL installe a ~/.config/git/hooks/prepare-commit-msg, active via git config --global core.hooksPath=~/.config/git/hooks.
2. Ordre de detection : (1) ancetres du processus via /proc (correspondance comm+cmdline : vibe/opencode/codex/hermes), (2) variables d'environnement (VIBE_SESSION/VIBE_HOME, CODEX_SESSION_ID/CODEX_HOME, HERMES_HOME, OPENCODE_CONFIG_DIR/OPENCODE_CLIENT), (3) si le message contient deja un trailer Co-Authored-By, ne rien ajouter.
3. Les merges (SRC=merge) sont ignores. En cas d'echec de detection (fallback) : omettre le trailer plutot que de mal attribuer.
4. Emails de trailer confirmes par le proprietaire : Vibe <vibe@antoineve.me>, OpenCode <opencode@antoineve.me>, Codex <codex@antoineve.me>, Hermes Agent <hephaistos@antoineve.me>.
5. Le hook ne touche JAMAIS a l'auteur/commetteur (toujours AntoineVe <antoine@van-elstraete.net>) ni a la signature GPG.
6. Confirme le meme jour : include_commit_signature=false dans ~/.vibe/config.toml (trailer natif Vibe desactive, le hook est la source unique) et git config --global commit.gpgsign=false (pas de GPG sauf demande explicite ; tags de release signes inchanges per decision-5).

## Consequences
- Un seul mecanisme (le hook global) fournit le trailer Co-Authored-By ; le trailer natif de Vibe est desactive, evitant les doublons.
- L'attribution du harness repose sur la detection d'environnement/processus, jamais sur l'identite de commit.
- Aucun commit n'est signe GPG par defaut ; les signed release tags restent les seuls artefacts signes (decision-5, clause release inchangee).
- En cas de detection incertaine, le trailer est omis : pas de fausse attribution.

## Alternatives rejetees
- Laisser chaque harness ajouter lui-meme son trailer (y compris le trailer natif Vibe) : rejete, risque de doublons et d'incoherence ; include_commit_signature=false retenu a la place.
- Detecter le harness uniquement via les variables d'environnement : rejete, moins fiable que la combinaison /proc + env.
- Ajouter un trailer par defaut en cas d'echec de detection : rejete, preferer omettre plutot que mal attribuer.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (explicite, 4 points confirmes). Complement de decision-11. Revoir uniquement si le mecanisme de detection ou la liste des harness_supportes change.
