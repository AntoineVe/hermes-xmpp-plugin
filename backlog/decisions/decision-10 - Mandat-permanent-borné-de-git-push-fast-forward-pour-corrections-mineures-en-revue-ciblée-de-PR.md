---
id: decision-10
title: >-
  Mandat permanent borné de git push fast-forward pour corrections mineures en
  revue ciblée de PR
date: '2026-12-20T16:37:00Z'
status: accepted
---
## Contexte

Cette fiche complémentaire complète `decision-8` et `decision-9` sans aucun `SUPERSEDE`. Elle est conforme à `decision-2`, `decision-4` et `decision-5` ; le guide opérationnel est `doc-3`.

Elle instancie le mandat de push distinct déjà prévu par `decision-8:45`, `doc-3:56` et `decision-9`.

## Décision

1. **Statut** : second mandat permanent explicite, borné et révocable, **indépendant** du mandat de commentaire Gitea (`doc-3:56`), supprimant la demande de confirmation à chaque revue lorsqu'il est applicable.
2. **Action couverte (unique)** : `git push` standard (fast-forward uniquement) vers le dépôt Gitea canonique `git.antoineve.me/AntoineVe/hermes-xmpp-plugin`, exclusivement pour publier des **commits locaux additifs de corrections mineures éligibles** conformes à `decision-8` et `decision-5` produits dans le cadre d'une revue ou re-revue ciblée demandée par le propriétaire.
3. **Conditions cumulatives obligatoires (fail-closed au moindre doute)** :
   - Commits limités aux seules corrections mineures éligibles (`decision-8`), sans `AGENTS.md`, `backlog/` ni `.opencode/` dans le diff de la PR ;
   - Commits préalablement **relus** (`@reviewer` sur `old_head..new_head` + verdict consolidé `base..new_head`) et **vérifiés** (tests proportionnés + `@verifier` sur `new_head`) ;
   - Cible : branche de travail interne modifiable **déjà publiée** sur le dépôt Gitea canonique et **appartenant au propriétaire** ;
   - Revalidation préalable : SHA local et SHA distant (`remote_head`) revérifiés et avance **strictement fast-forward** confirmée ;
   - Absence de tout opt-out explicite (« sans push », « ne pousse pas », « en local uniquement », « lecture seule », « sans modification », « ne touche à rien ») et absence de contrainte locale ou de tâche contradictoire.
4. **Exclusions absolues** : jamais de `--force`, `--force-with-lease`, réécriture d'historique (`--amend`, `rebase`, `reset`), jamais sur `main`, branche miroir `fastfinge` (`decision-4`), branche tierce/fork externe, miroir GitHub (`decision-2`), `fastfinge/hermes-xmpp-plugin`, jamais de push de tags (`decision-5`), jamais de push de modifications non couvertes par `decision-8` (fonctionnel, sécurité, API/contrat, hors diff), et jamais de `merge`.
5. **Ordonnancement avec le commentaire Gitea** : lorsque des corrections mineures éligibles ont été commitées, relues et vérifiées et que le mandat de push s'applique, **pousser avant de publier le commentaire**, puis revérifier `base`/`head`/fil sur Gitea avant de poster l'unique commentaire sur la nouvelle tête distante. Si aucun patch n'est présent, ou si le push est exclu (opt-out/contrainte) ou impossible (branche non éligible, divergence non fast-forward), **ne pas bloquer le commentaire Gitea** sur la révision distante effectivement revue, en distinguant explicitement `remote_head` et `local_head` sans jamais attribuer le verdict local à `remote_head`.
6. **Indépendance des opt-outs** : les opt-outs de push et de commentaire sont indépendants ; un opt-out global ou ambigu (« en local uniquement », « ne touche à rien ») suspend les deux en mode fail-closed.

## Conséquences

- Le push et le commentaire Gitea restent des mandats distincts : un opt-out propre à l'un ne vaut pas opt-out pour l'autre, sauf opt-out global ou ambigu qui suspend les deux.
- En cas de doute sur l'éligibilité, la fast-forward, la relecture ou la vérification, le push est refusé en mode fail-closed ; le commentaire suit l'ordonnancement prévu lorsqu'il est exclu ou impossible.

