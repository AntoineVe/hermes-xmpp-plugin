---
id: decision-9
title: >-
  Mandat permanent borné de commentaire Gitea en revue ciblée de PR et skill
  OpenCode projet revue-pr
date: '2026-12-20T16:36:00Z'
status: accepted
---
## Contexte

Cette fiche complète `decision-8` sans la remplacer et sans `SUPERSEDE`. Elle est conforme à `decision-2` et `decision-4` ; le guide opérationnel est `doc-3`.

- `decision-8` (`accepted`) autorise par défaut les correctifs mineurs locaux en revue de PR sur branche interne modifiable, tout en précisant (`decision-8:45`) qu'une demande de revue seule n'autorise pas de `git push` ni de publication Gitea non mandatés.
- `doc-3` consacre l'indépendance des mandats de `git push` et de commentaire Gitea, et impose des garde-fous stricts avant tout commentaire (revalidation `base`/`head`, relecture du fil, re-revue si changement de SHA, distinction `local_head`/`remote_head`, vérification post-publication).
- Demander une confirmation explicite à chaque revue pour poster le commentaire de synthèse Gitea crée une friction répétitive, alors que le propriétaire autorise explicitement et durablement cette unique action sur les PR de ce dépôt et souhaite encapsuler le démarrage du workflow dans une skill OpenCode.
- Forces à concilier : fluidité opérationnelle, maintien strict de la frontière de sécurité forge (aucune dérive vers `git push`, `merge`, force-push, GitHub ou `fastfinge`), absence de duplication documentaire (`decision-8:73-76`) et immutabilité de `decision-8`.

## Options considérées

1. **Option A — Demander confirmation à chaque revue (statu quo)** : aucun changement documentaire, mais friction systématique contraire à la volonté explicite du propriétaire et absence de point d'entrée skill unifié.
2. **Option B — Modifier ou remplacer (`SUPERSEDE`) `decision-8` + skill globale `~/.config/opencode/skills/`** : `decision-8` est `accepted` (immutabilité) et reste valide sur son objet (correctifs mineurs et principe de mandat) ; une supersession complète serait disproportionnée, et une skill globale exposerait ce mandat d'écriture forge à d'autres projets.
3. **Option C — Décision complémentaire dédiée + skill projet `.opencode/skills/revue-pr/SKILL.md` (retenue)** : respecte l'immutabilité de `decision-8` et la répartition documentaire `decision-8:73-76` ; borne physiquement la skill au seul dépôt via le scope projet natif OpenCode ; zéro duplication de `doc-3`/`AGENTS.md`, au prix d'un quatrième artefact léger à maintenir cohérent.

## Décision

1. **Mandat permanent borné de commentaire Gitea** : sur toute demande explicite du propriétaire/utilisateur de revue ou re-revue ciblée d'une PR du dépôt canonique `git.antoineve.me/AntoineVe/hermes-xmpp-plugin`, la publication d'**un unique commentaire Gitea de synthèse actionnable** en clôture est autorisée de manière permanente sans confirmation supplémentaire, **sous réserve cumulative** :
   - d'absence d'opt-out explicite (ex. « sans commenter », « ne publie pas », « en local uniquement », « brouillon seul », « dry-run », « ne touche à rien » ; en cas d'ambiguïté globale → fail-closed : ne pas commenter) ;
   - de vérification préalable de l'identité exacte du dépôt cible (`git.antoineve.me`, `AntoineVe/hermes-xmpp-plugin`) ;
   - d'exécution intégrale des garde-fous de `doc-3` (comparaison SHA `base`/`head`, relecture du fil, re-revue statique et `@verifier` si un SHA a changé, tests proportionnés, distinction stricte `remote_head`/`local_head` sans jamais attribuer un verdict local non poussé à `remote_head`, vérification post-publication).
2. **Exclusions strictes** : ce mandat ne couvre jamais `git push` (qui reste indépendant et soumis à mandat explicite selon `decision-8` et `doc-3`), ni `merge`, `close`/`reopen`, force-push, réécriture d'historique (`--amend`, `rebase`, `reset`), édition de métadonnées PR, approbation formelle, édition/suppression de commentaires, création de PR, ni aucune action sur un autre dépôt ou une autre forge (miroir GitHub, `fastfinge/hermes-xmpp-plugin`, forks externes, autres dépôts Gitea), ni aucune PR non explicitement soumise à revue.
3. **Skill OpenCode de projet** : définir `.opencode/skills/revue-pr/SKILL.md` (ID `revue-pr`, scope projet uniquement) comme point d'entrée / routeur opérationnel court (~25–40 lignes) chargeant `AGENTS.md` et `doc-3`, sans recopier leur contenu normatif ni stocker d'état de PR (pas de pilier mémoire).
4. **Répartition documentaire** : cette décision porte la norme complète ; `AGENTS.md` porte la règle comportementale courte et les pointeurs ; `doc-3` porte le mode opératoire et la checklist (y compris la non-inclusion de `.opencode/` dans les patchs de revue, au même titre que `AGENTS.md` et `backlog/`) ; `.opencode/skills/revue-pr/SKILL.md` sert de point d'entrée déclenchable à la demande.

## Conséquences

- **Positives** : suppression de la confirmation répétitive sur les revues Gitea de ce dépôt ; frontière de sécurité claire, auditable et étanche au dépôt canonique ; démarrage standardisé des revues via la skill OpenCode `revue-pr` sans gonfler le contexte de base hors revue.
- **Ce qui devient plus difficile / contraintes induites** :
  - L'utilisateur doit formuler un opt-out explicite lorsqu'il souhaite une revue sans publication Gitea (inversion du défaut uniquement pour le commentaire sur ce dépôt).
  - Toute évolution structurelle du workflow de revue exige de vérifier la cohérence des pointeurs dans `.opencode/skills/revue-pr/SKILL.md` en plus de `AGENTS.md` et `doc-3`.
  - Tout révoquement ou élargissement du mandat nécessitera une nouvelle décision remplaçant celle-ci (règle d'immutabilité F7).

