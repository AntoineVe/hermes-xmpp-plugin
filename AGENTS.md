
<!-- BACKLOG.MD GUIDELINES START -->
<!-- backlog.md-instructions-version: 2.0.0 -->
<h2>Backlog.md</h2>
<p>This project uses Backlog.md for tasks (plans, acceptance criteria, Q&amp;A), drafts, milestones, docs and project decisions.</p>
<ul>
<li><code>backlog agent-instructions</code> — Start here for Backlog work.</li>
<li><code>backlog &lt;command&gt; --help</code> — Commands and options (record changes via CLI only).</li>
</ul>
<!-- BACKLOG.MD GUIDELINES END -->

## Gestion de projet avec Git

- **Forge canonique (Gitea)** : l'administration de projet et les opérations de maintenance de ce dépôt — gestion des tickets (issues), traitement et intégration des pull requests, `git push` et fusions (`merge`) — se font exclusivement sur le dépôt Gitea canonique `git.antoineve.me/AntoineVe/hermes-xmpp-plugin` (remote `gitea`), conformément à la [décision decision-2](<backlog/decisions/decision-2 - Repository-and-hosting-strategy-for-hermes-xmpp-plugin-Gitea-canonical-GitHub-mirror-fastfinge-targeted-PRs.md>).
- **Miroir GitHub en lecture seule et exceptions** : le dépôt GitHub (remote `origin`) est un miroir en lecture seule alimenté par push-mirror depuis Gitea : aucune écriture directe ni fusion par les mainteneurs sur GitHub.
  - Les contributeurs externes peuvent ouvrir une PR entrante sur le miroir GitHub ; son traitement, son intégration et sa fusion se font uniquement sur le Gitea canonique (jamais sur GitHub).
  - Les PR ciblées vers le dépôt tiers `fastfinge/hermes-xmpp-plugin` relèvent d'une exception distincte et strictement bornée (`decision-2`), soumise à l'approbation explicite du propriétaire avant publication.
- **Suppression automatique de branche après fusion** : la suppression automatique des branches sources/de travail jetables situées dans le dépôt Gitea canonique est autorisée **uniquement après** une fusion de PR autorisée indépendamment et réussie sur Gitea. En cas de doute sur le dépôt source, ne pas supprimer.
  - Sont toujours exclues : les branches cibles, protégées ou persistantes/longue durée — notamment `main` et la branche miroir en lecture seule `fastfinge` ([decision-4](<backlog/decisions/decision-4 - Strategie-de-branches-pour-integrer-le-travail-du-fork-externe-fastfinge-miroir-read-only-branche-fastfinge-ports-via-PR-port-topic.md>)).
  - Toute demande explicite de conservation d'une branche prévaut.
  - Cette autorisation ne permet ni de fusionner une PR, ni d'utiliser `--force`/`--force-with-lease`, ni de supprimer une branche manuellement, et ne fait pas partie des mandats de revue ciblée ci-dessous (`decision-9`, `decision-10`, `doc-3`).
- **Articulation avec la revue de PR** : les règles ci-dessus complètent sans les affaiblir les exclusions et mandats permanents de la section « Revue de pull requests ».

## Revue de pull requests

Avant de relire ou re-relire une pull request, consulter le guide [Revue ciblée des pull requests](<backlog/docs/guides/revue-ciblee-pull-requests/doc-3 - Revue-ciblée-des-pull-requests.md>). Point d'entrée OpenCode : skill globale `revue-pr` (`~/.config/opencode/skills/revue-pr/SKILL.md`), disponible dans tous les dépôts.

Sauf demande explicite de lecture seule, une revue sur une branche interne modifiable éligible autorise par défaut l'application immédiate de corrections mineures bornées au diff, sans changement de comportement, de contrat ni de sécurité, conformément à la [décision decision-8](<backlog/decisions/decision-8 - Autorisation-par-défaut-des-corrections-mineures-en-revue-de-PR-critères-cumulatifs-et-protocole.md>). Le `@reviewer` reste strictement en lecture seule : les retouches passent par un patch correctif additif dédié suivi d'une revalidation et d'une re-revue.

Deux mandats permanents distincts s'appliquent sur le dépôt Gitea canonique `git.antoineve.me/AntoineVe/hermes-xmpp-plugin`, sans confirmation par revue dans leur périmètre (opt-outs indépendants ; un opt-out global ou ambigu suspend tout en mode fail-closed) :

- **Commentaire Gitea** ([decision-9](<backlog/decisions/decision-9 - Mandat-permanent-borné-de-commentaire-Gitea-en-revue-ciblée-de-PR-et-skill-OpenCode-projet-revue-pr.md>)) : publication d'un unique commentaire de synthèse par revue ou re-revue explicitement demandée, sauf opt-out et après exécution intégrale des garde-fous de `doc-3`.
- **`git push` fast-forward** ([decision-10](<backlog/decisions/decision-10 - Mandat-permanent-borné-de-git-push-fast-forward-pour-corrections-mineures-en-revue-ciblée-de-PR.md>)) : uniquement pour des commits locaux additifs de corrections mineures éligibles (`decision-8`), relus (`@reviewer`) et vérifiés (`@verifier`/tests), sur une branche interne modifiable déjà publiée appartenant au propriétaire, sauf opt-out.

Restent exclus : `merge`, `--force`/`--force-with-lease`, réécriture d'historique, tags, toute modification hors périmètre `decision-8`, ainsi que toute action sur le miroir GitHub ou `fastfinge/hermes-xmpp-plugin` ([decision-2](<backlog/decisions/decision-2 - Repository-and-hosting-strategy-for-hermes-xmpp-plugin-Gitea-canonical-GitHub-mirror-fastfinge-targeted-PRs.md>)). Les exclusions portant sur `main`, la branche miroir `fastfinge` ([decision-4](<backlog/decisions/decision-4 - Strategie-de-branches-pour-integrer-le-travail-du-fork-externe-fastfinge-miroir-read-only-branche-fastfinge-ports-via-PR-port-topic.md>)) et les branches tierces/forks externes visent les éditions et `git push`, sans empêcher un commentaire de synthèse indépendamment autorisé (`decision-9`) sur une PR du dépôt Gitea canonique (jamais sur le fork lui-même ni sur une autre forge).

## Rédaction des commentaires de forge (PR, tickets)

Tout texte publié sur la forge — commentaire de PR (y compris le commentaire accompagnant chaque commit poussé dans une PR), commentaire ou corps de ticket, corps de PR, synthèse de revue — se rédige en **français clair et synthétique**, compréhensible sans ouvrir le code : une phrase par idée, vocabulaire usuel, zéro jargon technique ni abréviation. Le détail technique appartient au code documenté et aux fiches `backlog/`, jamais aux commentaires. Aucun secret, token, chemin personnel ou donnée déductible dans une publication.

## Exception locale Backlog — corps d'une nouvelle décision

Autorisation explicite du propriétaire du projet : « Je confirme explicitement l'autorisation d'écriture directe de la fiche si ni la cli ni le mcp ne le permet. Cette autorisation est à consigner en modifiant AGENTS.md ».

Cette exception restreint uniquement la règle générale ci-dessus pour la rédaction du corps d'une nouvelle décision (`decision` / ADR) :

- Préférer systématiquement la CLI et le MCP natifs. Le repli vers une édition directe n'est autorisé qu'une fois établie l'absence de prise en charge de l'édition du corps par les deux outils (et non sur un refus temporaire ou une simple hypothèse non vérifiée).
- Lorsque la CLI native est disponible, l'utiliser pour allouer l'identifiant, le nom de fichier et le frontmatter de la décision.
- Limiter l'édition manuelle au seul corps de la nouvelle fiche de décision ; les décisions acceptées existantes ne sont jamais modifiées rétroactivement.
- Préserver le mandat d'écriture normal (F7) et effectuer une relecture de contrôle via la CLI ou le MCP après modification.
- Les autres types de fiches Backlog (`task`, `draft`, `document`, `milestone`) restent soumis à l'interdiction d'édition directe existante.

<!-- groma:start -->
## Groma

This project uses Groma. Before you scan, inspect, or curate architecture, or change files for a Backlog task, run `groma agent-instructions` and read the guide it names for that job. When it reports a first scan, ask the user whether they want you to curate the architecture. Do not edit Groma-owned architecture files directly.
<!-- groma:end -->
