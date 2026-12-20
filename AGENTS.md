
<!-- BACKLOG.MD GUIDELINES START -->
<!-- backlog.md-instructions-version: 1.55.3 -->
<CRITICAL_INSTRUCTION>

## Backlog.md Workflow

This project uses Backlog.md for task and project management.

**At the beginning of each conversation in this project, run `backlog instructions overview` before answering or taking action. Re-read it only if you have not read it yet in the current conversation.**

Use the overview to decide whether to search, read, create, or update Backlog tasks.

Before task lifecycle actions, read the matching detailed guide:
- `backlog instructions task-creation` before creating or splitting tasks
- `backlog instructions task-execution` before planning, changing status or assignee, adding a plan or implementation notes, or implementing task work
- `backlog instructions task-finalization` before checking acceptance criteria, writing final summaries, or moving tasks to terminal statuses

Use `backlog <command> --help` before running unfamiliar commands. Help shows options, fields, and examples.

Do not edit Backlog task, draft, document, decision, or milestone markdown files directly. Use the `backlog` CLI so metadata, relationships, and history stay consistent.

</CRITICAL_INSTRUCTION>
<!-- BACKLOG.MD GUIDELINES END -->

## Revue de pull requests

Avant de relire ou re-relire une pull request, consulter le guide [Revue ciblée des pull requests](<backlog/docs/guides/revue-ciblee-pull-requests/doc-3 - Revue-ciblée-des-pull-requests.md>). Point d'entrée OpenCode : skill globale `revue-pr` (`~/.config/opencode/skills/revue-pr/SKILL.md`), disponible dans tous les dépôts.

Sauf demande explicite de lecture seule, une revue sur une branche interne modifiable éligible autorise par défaut l'application immédiate de corrections mineures bornées au diff, sans changement de comportement, de contrat ni de sécurité, conformément à la [décision decision-8](<backlog/decisions/decision-8 - Autorisation-par-défaut-des-corrections-mineures-en-revue-de-PR-critères-cumulatifs-et-protocole.md>). Le `@reviewer` reste strictement en lecture seule : les retouches passent par un patch correctif additif dédié suivi d'une revalidation et d'une re-revue.

Deux mandats permanents distincts s'appliquent sur le dépôt Gitea canonique `git.antoineve.me/AntoineVe/hermes-xmpp-plugin`, sans confirmation par revue dans leur périmètre (opt-outs indépendants ; un opt-out global ou ambigu suspend tout en mode fail-closed) :

- **Commentaire Gitea** ([decision-9](<backlog/decisions/decision-9 - Mandat-permanent-borné-de-commentaire-Gitea-en-revue-ciblée-de-PR-et-skill-OpenCode-projet-revue-pr.md>)) : publication d'un unique commentaire de synthèse par revue ou re-revue explicitement demandée, sauf opt-out et après exécution intégrale des garde-fous de `doc-3`.
- **`git push` fast-forward** ([decision-10](<backlog/decisions/decision-10 - Mandat-permanent-borné-de-git-push-fast-forward-pour-corrections-mineures-en-revue-ciblée-de-PR.md>)) : uniquement pour des commits locaux additifs de corrections mineures éligibles (`decision-8`), relus (`@reviewer`) et vérifiés (`@verifier`/tests), sur une branche interne modifiable déjà publiée appartenant au propriétaire, sauf opt-out.

Restent exclus : `merge`, `--force`/`--force-with-lease`, réécriture d'historique, tags, toute modification hors périmètre `decision-8`, ainsi que toute action sur le miroir GitHub ou `fastfinge/hermes-xmpp-plugin` ([decision-2](<backlog/decisions/decision-2 - Repository-and-hosting-strategy-for-hermes-xmpp-plugin-Gitea-canonical-GitHub-mirror-fastfinge-targeted-PRs.md>)). Les exclusions portant sur `main`, la branche miroir `fastfinge` ([decision-4](<backlog/decisions/decision-4 - Strategie-de-branches-pour-integrer-le-travail-du-fork-externe-fastfinge-miroir-read-only-branche-fastfinge-ports-via-PR-port-topic.md>)) et les branches tierces/forks externes visent les éditions et `git push`, sans empêcher un commentaire de synthèse indépendamment autorisé (`decision-9`) sur une PR du dépôt Gitea canonique (jamais sur le fork lui-même ni sur une autre forge).

## Exception locale Backlog — corps d'une nouvelle décision

Autorisation explicite du propriétaire du projet : « Je confirme explicitement l'autorisation d'écriture directe de la fiche si ni la cli ni le mcp ne le permet. Cette autorisation est à consigner en modifiant AGENTS.md ».

Cette exception restreint uniquement la règle générale ci-dessus pour la rédaction du corps d'une nouvelle décision (`decision` / ADR) :

- Préférer systématiquement la CLI et le MCP natifs. Le repli vers une édition directe n'est autorisé qu'une fois établie l'absence de prise en charge de l'édition du corps par les deux outils (et non sur un refus temporaire ou une simple hypothèse non vérifiée).
- Lorsque la CLI native est disponible, l'utiliser pour allouer l'identifiant, le nom de fichier et le frontmatter de la décision.
- Limiter l'édition manuelle au seul corps de la nouvelle fiche de décision ; les décisions acceptées existantes ne sont jamais modifiées rétroactivement.
- Préserver le mandat d'écriture normal (F7) et effectuer une relecture de contrôle via la CLI ou le MCP après modification.
- Les autres types de fiches Backlog (`task`, `draft`, `document`, `milestone`) restent soumis à l'interdiction d'édition directe existante.
