---
id: decision-14
title: >-
  Native Gitea wiki of AntoineVe/hermes-xmpp-plugin as read-only one-way mirror
  of git-tracked backlog/ synchronized by Gitea Action
date: '2026-12-20T20:30:00Z'
status: accepted
---
# Decision : le wiki natif Gitea de AntoineVe/hermes-xmpp-plugin est un MIROIR READ-ONLY unidirectionnel du repertoire backlog/ suivi dans git, synchronise par une Gitea Action

## Context
La decision-13 a rendu le repertoire backlog/ partie de l'historique git versionne. La question est de savoir comment exposer cette memoire projet en lecture dans l'interface Gitea sans creer de source de verite concurrente : le wiki natif Gitea est le candidat naturel, mais il ne doit jamais devenir un endroit d'edition.

## Decision
1. Le wiki natif Gitea de AntoineVe/hermes-xmpp-plugin est declare READ-ONLY one-way MIRROR du repertoire backlog/ tracke dans git (decision-13). Git reste l'unique source de verite.
2. La synchronisation est assuree par une Gitea Action (.gitea/workflows/wiki-sync.yml) declenchee on push to main et on workflow_dispatch.
3. Full-sync a chaque push (jamais --force sauf resync manuel deliberé), branche wiki master, tout le contenu de backlog/ sauf config.yml, noms de fichiers conserves verbatim (espaces/accents/sous-repertoires OK sur Gitea 1.27).
4. Home.md et _Sidebar.md sont generes par le workflow avec une banniere read-only.
5. Les editions dans l'UI wiki sont interdites (elles seront ecrasees a la prochaine synchronisation).
6. Bootstrap manuel requis une seule fois (creer la premiere page wiki via UI/API) car le repo .wiki.git est cree lazily.
7. Un hook local post-push est accepte comme option de dev non canonique.
8. Fallback si le GITEA_TOKEN des Actions ne peut pas pousser vers .wiki.git : PAT dans le secret WIKI_SYNC_TOKEN, scope repo.
9. Cette decision complete decision-2, decision-4 et decision-13 ; elle ne les remplace pas.

## Consequences
- Toute modification de backlog/ pousse sur main est visible dans le wiki Gitea apres la prochaine synchronisation.
- Les lecteurs du wiki disposent d'une vue read-only ; les contributeurs doivent passer par git.
- Le bootstrap manuel initial et le secret WIKI_SYNC_TOKEN (fallback) sont des operations ponctuelles documentees.
- L'arbitrage architecte du 2026-12-20 a recommande l'Action plutot que le hook local comme mecanisme canonique.

## Alternatives rejetees
- Hook git local post-push comme mecanisme principal : rejete comme canonique (non fiable, depend du poste de dev), accepte seulement comme option de dev non canonique.
- Edition wiki autorisee : rejete, creerait une divergence avec git et serait perdue a la prochaine sync.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (GO explicite). Complemente decision-2, decision-4 et decision-13. Revoir uniquement si la strategie de publication read-only de la memoire projet change.
