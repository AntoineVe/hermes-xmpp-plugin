---
id: decision-8
title: >-
  Autorisation par défaut des corrections mineures en revue de PR (critères
  cumulatifs et protocole)
date: '2026-12-20T16:19:00Z'
status: accepted
---
## Contexte

Lors des revues de pull requests du projet (`doc-3`, « Revue ciblée des pull requests »), des constats strictement mineurs et mécaniques apparaissent fréquemment dans le diff examiné : fautes de frappe, indentation, règles de lint locales, petits commentaires, refactorisations locales élémentaires ou courtes précisions documentaires.

Sans règle explicite :
- soit chaque micro-détail impose un aller-retour complet de revue/correction disproportionné ;
- soit l'application opportuniste de retouches pendant une revue risque de brouiller les rôles (`@reviewer` devant rester statique et en lecture seule), d'étendre le périmètre au code préexistant, d'introduire un changement sémantique ou sécuritaire caché, de réécrire l'historique (`decision-4`), d'enfreindre les règles d'identité/signature Git (`decision-5`) ou de pousser/publier sans mandat (`decision-2`).

Forces en présence :
- **Vélocité pragmatique** sur les branches de travail internes du projet (ex. `port/<topic>`).
- **Sûreté et auditabilité** : préserver une revue statique indépendante, un périmètre strictement borné au diff et des garanties intactes sur la sécurité et la confidentialité (OMEMO, TLS, stanzas XMPP, rédaction des logs).
- **Respect des décisions acceptées** : `decision-2` (Gitea canonique, pas de push non autorisé vers l'externe), `decision-4` (branches `port/<topic>`, jamais de rebase sur branches publiées ni d'édition sur le miroir read-only `fastfinge`), `decision-5` (interdiction d'utiliser l'identité et la signature GPG du propriétaire sur les commits et PR produits par agent, inchangée), et séparation stricte entre documentation et changement de comportement illustrée par `decision-7`.
- **Clarté documentaire** : distinguer la règle courte d'entrée dans `AGENTS.md`, la décision normative dans `backlog/decisions/` et le mode opératoire dans `doc-3` sans duplication.

## Options considérées

### Option A — Revue strictement en lecture seule en toute circonstance (zéro édition)
- *Avantages* : simplicité maximale, aucun risque d'édition non souhaitée.
- *Compromis / limites* : friction inutile sur les branches internes pour des retouches mécaniques triviales (typo, lint local, docstring évidente), allongeant les cycles de revue sans gain de sûreté.

### Option B — Autoriser le `@reviewer` à éditer directement lors de la revue
- *Avantages* : un seul passage apparent.
- *Compromis / limites* : **rejetée** — viole l'indépendance de la revue (le relecteur deviendrait juge de ses propres modifications), rompt le mandat lecture seule du `@reviewer` et augmente le risque de dérive de périmètre non contrôlée.

### Option C (Retenue) — Autorisation par défaut de corrections mineures via patch séparé, critères cumulatifs fail-closed et re-revue obligatoire
- *Avantages* : élimine les allers-retours inutiles sur les retouches mécaniques dans le diff tout en préservant l'indépendance stricte du `@reviewer`, la traçabilité Git/Gitea et les frontières de sécurité et de mandat.
- *Compromis / limites* : ajoute une étape de filtrage et un passage court de re-revue et de vérification sur la nouvelle tête dès qu'un commit de retouche est créé.

## Décision

Une demande de revue de pull request sur une branche de travail interne modifiable du dépôt canonique autorise **par défaut** l'application immédiate de **corrections mineures**, sous réserve de **toutes** les règles suivantes :

1. **Primauté de l'opt-out, état de l'arbre, droits de branche et mandat de publication** :
   - Toute consigne explicite « revue seule », « sans modification », « lecture seule », « ne touche pas au code » ou « avis uniquement » suspend totalement cette autorisation.
   - L'arbre de travail ciblé (ou un worktree dédié) doit être **propre et aligné sur la tête (`head`) épinglée** ; à défaut, aucune édition n'est appliquée.
   - Aucune édition ni aucun push sur `main`, sur le miroir read-only `fastfinge` (`decision-4`), ni sur une branche tierce/fork externe ou sans droit/mandat d'écriture explicite.
   - **Une demande de revue seule n'autorise pas par elle-même un `git push` ni une publication Gitea non mandatés.** L'autorisation implicite couvre uniquement le **commit local additif** sur la branche interne modifiable ; un `git push` vers le Gitea canonique n'est autorisé que sur une branche interne déjà publiée appartenant au propriétaire, lorsqu'aucune contrainte locale ou de tâche ne restreint le push et que la mise à jour de la PR entre dans le mandat de la demande.

2. **Six critères cumulatifs de « correction mineure » (règle fail-closed)** :
   Une correction n'est qualifiée de mineure que si elle satisfait **simultanément** les six critères suivants :
   1. **Zéro changement sémantique observable** : aucune modification du comportement à l'exécution, des entrées/sorties, du protocole XMPP/stanzas, des codes ou cas d'erreur, des contrats publics (API, CLI, configuration, variables d'environnement, dépendances, packaging), ni des propriétés de sécurité ou de confidentialité.
   2. **Périmètre strict du diff** : limitée aux fichiers et hunks déjà modifiés par la PR, ou aux docstrings/notes documentaires/tests immédiatement couplés au changement de la PR ; aucun nettoyage opportuniste sur du code préexistant hors diff.
   3. **Portée locale, atomique et réversible** : diff court et isolé, annulable par un unique `git revert <sha>`, sans restructuration multi-fichiers ni arbitrage d'architecture.
   4. **Absence d'ambiguïté d'intention** : correction mécanique ou objectivement évidente (une seule forme raisonnable), excluant les préférences stylistiques subjectives et les choix produit.
   5. **Vérifiable localement avec certitude** : validable intégralement par relecture statique du diff, linter/formatter et tests locaux existants, sans nécessiter d'interopérabilité live (`doc-3` étape 6).
   6. **Conformité stricte aux décisions acceptées et à la provenance** : respecte `decision-1` à `decision-7` (notamment préservation des notices MIT/copyright `decision-2`, traçabilité `Ports fastfinge@<sha>` `decision-4`, absence de changement politique/sécurité caché en documentation comme cadré par `decision-7`).
   - **Refus en cas de doute (fail-closed)** : si un seul critère manque ou fait débat, la correction n'est pas appliquée et reste un constat de revue.

3. **Catégories autorisées et exclusions absolues** :
   - *Autorisés sous réserve des 6 critères* : lint/formatage ciblé dans le diff, typos/indentation/commentaires locaux, refactorisation locale simple strictement préservant la sémantique, petit ajout ou précision documentaire reflétant fidèlement le code déjà présent. Les auto-fixers (`ruff --fix`, formatteurs) ne sont autorisés que ciblés sur les fichiers du diff, sans corrections non sûres (`--unsafe-fixes`), et obligatoirement suivis d'une inspection ligne par ligne du diff généré.
   - *Exclusions absolues (jamais mineurs)* : tout changement lié à la sécurité ou à la confidentialité (OMEMO, TLS, chiffrement, rédaction de secrets/clés dans les logs, validation d'entrées XMPP/XML, contrôle d'accès, politique fail-closed — y compris une précision documentaire engageant une garantie de sécurité), tout correctif de bug fonctionnel même en une ligne, tout changement d'API/contrat/politique produit, tout nettoyage hors diff.

4. **Distinction bloquant / non-bloquant / mineur et suivi Backlog** :
   - Un **bloquant** n'est jamais absorbé comme correction mineure ; il figure dans le verdict bloquant de la revue.
   - Ne jamais confondre **non-bloquant** et **mineur** : un non-bloquant qui ne satisfait pas les 6 critères (ou un mineur laissé non édité par opt-out, branche tierce, arbre non éligible ou couplage à un bloquant) n'est pas édité, **reste hors du verdict bloquant de la PR** (`doc-3` étape 4) et est consigné dans une section dédiée du compte rendu avec son motif.
   - **Suivi Backlog proportionné** (`doc-3` étape 5) : rechercher d'abord dans Backlog pour lier/réutiliser ou créer une tâche délimitée et dédupliquée uniquement si le point reporté présente une valeur d'action ultérieure réelle (dette technique mesurable, refactor hors périmètre, durcissement) ; laisser les micro-détails cosmétiques sans coût de report uniquement dans le compte rendu/commentaire sans polluer Backlog.

5. **Protocole d'examen indépendant, d'édition, de validation, de re-revue et de traçabilité** :
   - **Examen statique indépendant** : `@reviewer` reste strictement statique et en lecture seule ; il classe ses constats en trois compartiments (`Bloquants`, `Candidats corrections mineures`, `Non-bloquants hors correction mineure`).
   - **Correctif dédié additif** : l'orchestrateur contrôle les 6 critères et délègue un patch séparé et borné à `@coder` (code/lint/refactor/tests) ou `@tech-writer` (documentation uniquement) — en différant les mineurs couplés aux mêmes lignes qu'un bloquant. Les corrections mineures sont enregistrées dans **un commit additif dédié**, conforme aux règles Git applicables de l'environnement et à `decision-5` (aucune identité ni signature GPG du propriétaire sur les commits et PR produits par agent ; `decision-5` reste inchangée), sans jamais utiliser `--amend`, `rebase`, `reset` ou `force-push` (`decision-4`), et sans jamais inclure `AGENTS.md` ni `backlog/` dans le diff de la PR.
   - **Validation proportionnée** : linter/formatter et contrôle du diff pour lint/typos/commentaires/doc ; linter et tests locaux ciblés pour une refactorisation touchant du code exécutable, avec test de non-régression proportionné si une logique de contrôle refactorisée n'est pas déjà couverte (ou renoncement à la refactorisation si le coût dépasse le gain, KISS). Distinguer explicitement constats statiques, tests locaux et interopérabilité live non vérifiée (`doc-3` étape 6).
   - **Re-revue et vérification obligatoires sur la nouvelle révision** : après tout changement de `head` (`doc-3` étape 2), `@reviewer` examine `old_head..new_head` (conformité aux 6 critères et verdict consolidé sur `base..new_head`) et `@verifier` vérifie les contrôles locaux sur `new_head`.
   - **Distinction stricte tête locale vs tête distante dans les comptes rendus et commentaires** : si le commit de corrections mineures reste local (non poussé), **ne jamais présenter le verdict de la révision locale comme celui de la tête distante** ; distinguer explicitement les deux révisions (`remote_head` vs `local_head`), leurs SHA, leur statut (`local uniquement` vs `poussé`) et leurs verdicts/contrôles respectifs dans tout compte rendu et dans tout commentaire Gitea éventuel (`doc-3` étape 7).

6. **Répartition documentaire sans duplication** :
   - `AGENTS.md` : règle comportementale courte (autorisation par défaut, opt-out prioritaire, lignes rouges, pointeurs vers cette décision et `doc-3`).
   - Cette fiche de décision : norme complète, critères cumulatifs et protocole.
   - `doc-3` : mode opératoire et checklist (référençant cette décision sans dupliquer les règles comportementales d'`AGENTS.md`).

## Conséquences

### Ce qui devient plus simple
- Les micro-défauts mécaniques (lint, typos, petites docstrings, refactorisations locales triviales) sur les branches internes sont résolus dans le même cycle sans aller-retour manuel superflu.
- La frontière entre revue indépendante (`@reviewer`), édition (`@coder`/`@tech-writer`) et vérification (`@verifier`) reste explicite, auditable et réversible.

### Ce qui devient plus difficile ou exige une discipline supplémentaire
- Toute retouche mineure crée un nouveau commit additif et impose une re-revue et une vérification sur `new_head`, ajoutant un léger surcoût d'orchestration par rapport à une revue purement statique.
- L'orchestrateur doit arbitrer strictement la frontière « mineur vs non-mineur » (en particulier sur les refactorisations locales et les ajouts documentaires) et refuser toute édition en cas de doute.
- Lorsque le commit mineur n'est pas poussé, le compte rendu et tout commentaire Gitea doivent maintenir une séparation rigoureuse entre le verdict de la tête distante et celui de la tête locale.
- Sur les PR comportant déjà des bloquants sur les mêmes lignes, il faut résister à l'envie d'éditer immédiatement des retouches mineures couplées afin d'éviter un diff bruité.


