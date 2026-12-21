---
labels:
  - revue
  - pull-request
id: doc-3
title: Revue ciblée des pull requests
type: guide
created_date: '2026-12-20T16:05:00Z'
updated_date: '2026-12-20T22:16:00Z'
---
# Revue ciblée des pull requests

## Objet

Document de référence décrivant le processus de revue ciblée déjà utilisé, notamment sur la PR Gitea #1. Il ne crée pas de règles de comportement et ne remplace pas AGENTS.md. Le pointeur depuis AGENTS.md existe déjà, hors de ce bloc généré.

## Décisions à lire selon le périmètre

- Lire les décisions acceptées applicables et respecter leur périmètre explicite.
- decision-2 concerne l'hébergement canonique Gitea ; decision-4 concerne le workflow de port par branches `port/<topic>` ; decision-5 encadre l'identité et la signature Git.
- [decision-8](<../../../decisions/decision-8 - Autorisation-par-défaut-des-corrections-mineures-en-revue-de-PR-critères-cumulatifs-et-protocole.md>) concerne l'autorisation par défaut des corrections mineures pendant une revue ; sa norme complète reste dans la fiche de décision.
- [decision-9](<../../../decisions/decision-9 - Mandat-permanent-borné-de-commentaire-Gitea-en-revue-ciblée-de-PR-et-skill-OpenCode-projet-revue-pr.md>) et [decision-10](<../../../decisions/decision-10 - Mandat-permanent-borné-de-git-push-fast-forward-pour-corrections-mineures-en-revue-ciblée-de-PR.md>) instaurent les mandats permanents bornés et indépendants de commentaire Gitea et de push fast-forward.
- decision-1, decision-6 et decision-7 sont des contraintes illustratives de la PR #1, pas des règles générales de revue.
- decision-7 est documentation seulement et préserve decision-1 et decision-6.

## Déroulé de la revue ciblée

1. Confirmer la PR canonique et épingler les références de base et de tête à examiner.
2. Refaire la revue sur la nouvelle tête après tout changement de head.
3. Limiter la revue statique au comportement intentionnel modifié, aux tests et aux contrats directement nécessaires. Ne pas auditer le code sans rapport ou préexistant.
4. Séparer les blocages étayés par les preuves — introduits par le changement ou cassant directement le comportement intentionnel — des suivis non bloquants. Garder les éléments reportés hors du verdict de la PR.
5. Trier les constats en bloquants, candidats corrections mineures et non-bloquants hors correction mineure. Si un candidat est éligible, appliquer le protocole de la section suivante ; sinon le conserver comme constat avec son motif.
6. Rechercher d'abord dans Backlog. Lier ou réutiliser une tâche existante, ou créer une tâche délimitée et dédupliquée avec des critères d'acceptation ; ajouter des dépendances si pertinentes.
7. Distinguer les constats statiques, les tests locaux et l'interopérabilité live non vérifiée. Ne pas présenter les tests locaux comme une validation live.
8. Pour toute clôture avec publication, suivre la section « Clôture avec mandats permanents bornés » ci-dessous ; elle distingue les mandats permanents de push et de commentaire, leurs opt-outs et les contrôles SHA applicables.


## Style de rédaction des publications

Règle de rédaction (détails dans `AGENTS.md`, section « Rédaction des commentaires de forge (PR, tickets) ») : tout commentaire Gitea de PR ou de ticket, tout corps de PR et toute synthèse de revue s'écrit en **français clair et synthétique**, compréhensible sans lire le code — pas de jargon technique, le détail technique va dans le code documenté. Chaque commit poussé dans une PR peut être accompagné d'un commentaire de ce style. Aucun secret, token ou donnée personnelle dans les publications.

## Corrections mineures lors d'une revue (decision-8)

La décision [decision-8](<../../../decisions/decision-8 - Autorisation-par-défaut-des-corrections-mineures-en-revue-de-PR-critères-cumulatifs-et-protocole.md>) fixe les critères cumulatifs, les exclusions et les garanties. Le présent guide en donne uniquement le mode opératoire.

1. **Examen indépendant et tri.** `@reviewer` reste strictement statique et en lecture seule. Il distingue `Bloquants`, `Candidats corrections mineures` et `Non-bloquants hors correction mineure`. Un bloquant n'est jamais absorbé comme correction mineure ; les retouches couplées aux mêmes lignes qu'un bloquant sont reportées.
2. **Éligibilité et absence d'édition.** L'orchestrateur vérifie l'opt-out, l'arbre propre et aligné sur la tête épinglée, la branche interne modifiable et les droits. En cas d'opt-out, d'arbre non éligible, de droits ou de mandat insuffisants, ou de doute sur un critère : aucune édition. Le point reste un constat de revue, hors verdict bloquant s'il n'est pas bloquant, avec son motif.
3. **Patch séparé délégué.** Si tous les critères sont satisfaits, l'orchestrateur délègue un patch borné à `@coder` ou `@tech-writer`. Les corrections forment un commit additif dédié, sans réécriture d'historique ; `AGENTS.md`, `backlog/` et `.opencode/` ne sont pas inclus dans le diff de la PR. `@reviewer` ne modifie aucun fichier.
4. **Validation proportionnée.** Pour les corrections mécaniques (lint, typos, commentaires, documentation), appliquer le linter/formatter ciblé lorsque applicable et effectuer obligatoirement le contrôle statique du diff. Pour une refactorisation touchant du code exécutable, exiger le linter et les tests locaux ciblés et couvrants pour le changement. Si une logique de contrôle refactorisée n'est pas déjà couverte, un test de non-régression proportionné est obligatoire ; si le coût de validation dépasse le gain, renoncer à la refactorisation. Distinguer explicitement constats statiques, tests locaux et interopérabilité live non vérifiée.
5. **Re-revue et vérification.** Après tout changement de `head`, `@reviewer` examine `old_head..new_head` puis le verdict consolidé sur `base..new_head` ; `@verifier` vérifie les contrôles locaux sur `new_head`.
6. **Tête locale et tête distante.** Si le commit de corrections reste local, distinguer explicitement `local_head` et `remote_head` dans le compte rendu et tout commentaire : SHA, statut (`local uniquement` ou `poussé`), verdicts et contrôles. Les mandats permanents bornés de decision-9 et decision-10 s'appliquent sans confirmation supplémentaire à chaque revue lorsqu'ils sont applicables ; une demande de revue ne vaut pas autorisation pour une action hors de ces mandats. Toute publication suit la séquence « Clôture avec mandats permanents bornés » ci-dessous et les opt-outs fail-closed.
7. **Compte rendu et suivi.** Lister les corrections appliquées et les non-bloquants restants avec leur motif. Pour les non-bloquants actionnables, rechercher d'abord dans Backlog puis lier/réutiliser ou créer une tâche bornée et dédupliquée uniquement si une action ultérieure réelle existe ; les micro-détails cosmétiques sans coût de report restent dans le compte rendu ou le commentaire.

Exemples représentatifs, seulement si tous les critères sont réunis : lint ciblé, typo, indentation ou commentaire local dans le diff ; refactorisation locale simple préservant le comportement ; petite documentation factuelle fidèle au code.

Exemples d'inéligibilité : correctif de bug fonctionnel même en une ligne, changement sémantique, sécurité ou confidentialité, API ou contrat, nettoyage hors diff.

## Clôture avec mandats permanents bornés

Cette séquence clôt une revue ciblée explicitement demandée sur le dépôt canonique. Les mandats permanents bornés de decision-9 (commentaire Gitea) et decision-10 (push fast-forward) s'appliquent sans confirmation supplémentaire à chaque revue, sous leurs conditions cumulatives et leurs opt-outs. Le point d'entrée est la skill OpenCode globale `revue-pr` (`~/.config/opencode/skills/revue-pr/SKILL.md`), disponible dans tous les dépôts.

Les mandats de push et de commentaire sont distincts : chacun a son propre mandat applicable et son propre opt-out. Un opt-out propre à l'un ne vaut pas opt-out pour l'autre ; un opt-out global ou ambigu suspend les deux en mode fail-closed. Une demande de revue, de correction mineure ou de publication ne vaut pas autorisation pour une action hors de ces mandats ; `decision-8` et la politique de la forge interdisent toute action non mandatée.

1. **Mandats distincts.** Vérifier séparément les mandats permanents de decision-9 et decision-10, sans redemander de confirmation à chaque revue lorsqu'ils sont applicables. Le commentaire Gitea canonique et le push restent indépendants : l'inéligibilité, l'exclusion ou l'impossibilité du push ne bloque pas un commentaire autorisé sur la révision distante effectivement revue.
2. **Pré-contrôle et push éventuel.** Avant tout push, relire le SHA local et le SHA distant canonique (`remote_head`). Vérifier que le SHA local exact est celui relu par `@reviewer` et vérifié par `@verifier`, que la plage exacte `remote_head..local_head` ne contient que des commits additifs locaux de corrections mineures éligibles `decision-8`, et que l'avance est strictement fast-forward sur la branche interne modifiable déjà publiée appartenant au propriétaire. En cas d'échec, de doute, d'opt-out ou de contrainte contradictoire : sauter le push. Si tous les critères sont satisfaits, effectuer un push standard fast-forward, sans force ni réécriture ; sinon ne pas pousser. Distinguer `local_head` et `remote_head`.
3. **Paire SHA effective.** Après le push éventuel, ou sans push, avant tout commentaire autorisé, lire sur Gitea les SHA de base effective et de tête effective, les comparer à la paire base/head revue et relire le fil. Tout changement de l'un des deux SHA — y compris un changement de base seul avec diff textuel inchangé — impose la re-revue de l'étape suivante.
4. **Re-revue et nouveau contrôle.** Si l'un des deux SHA a changé, faire examiner la paire mise à jour par `@reviewer` et la vérifier par `@verifier`, avec les contrôles proportionnés, même si le diff est inchangé. Après ces vérifications, relire encore la paire SHA effective et le fil ; ne pas publier si le couple courant ne correspond plus exactement à la paire revue. Ne pas publier de résultat obsolète.
5. **Commentaire et vérification.** Si le commentaire est autorisé et que la paire courante correspond exactement à la paire revue, publier un unique commentaire Gitea actionnable sur la tête distante effective effectivement revue, en indiquant sa révision, le verdict et les validations réellement effectuées. Vérifier ensuite que ce commentaire apparaît sur le fil de la PR. Si le push est inutile, non autorisé, exclu ou impossible — y compris sans correctif éligible — distinguer explicitement `local_head` et `remote_head` et ne jamais présenter les changements locaux comme publiés ; le commentaire reste possible après relecture de la révision distante si son mandat est applicable.

## Limites

- Ne pas dupliquer les règles de comportement d'AGENTS.md ni les critères normatifs de decision-8.
- Ne pas inventer d'approbations ni de permissions de merge.
- Ce document est une connaissance de référence à pointer depuis AGENTS.md ; il ne modifie pas AGENTS.md.

## Exemple non normatif

Les commentaires Gitea 1585/1589 de la PR #1 et les tâches TASK-28 à TASK-31 peuvent illustrer la traçabilité, sans valeur normative.

Exemple de clôture mandatée le 20 décembre 2026 sur la PR #1 : la révision initiale `970ed93` a été suivie du commit additif revu et vérifié `0164de8`, puis d'un push non forcé expressément autorisé sur la branche interne `port/xep-0444-reactions`. La base effective, la tête et le fil ont été relus ; exactement un commentaire Gitea (#1594) a été publié, puis sa présence a été vérifiée. Cet exemple illustre la séquence et ne délègue aucun mandat à une revue ultérieure.

## Checklist de revue

- [ ] PR canonique confirmée et base/head épinglés.
- [ ] Revue refaite après tout changement de head.
- [ ] Revue statique limitée au changement intentionnel, aux tests et aux contrats directement nécessaires.
- [ ] Décisions acceptées applicables lues dans leur périmètre.
- [ ] Mandats permanents bornés decision-9 (commentaire) et decision-10 (push) vérifiés séparément, sans confirmation répétitive ; opt-outs indépendants, et opt-out global ou ambigu fail-closed pour les deux.
- [ ] Blocages étayés séparés des suivis non bloquants ; éléments reportés hors du verdict.
- [ ] decision-8 vérifiée : opt-out, éligibilité et absence de doute ; aucune édition sinon.
- [ ] Exclusions de patch respectées : `AGENTS.md`, `backlog/` et `.opencode/` absents du diff de la PR.
- [ ] `@reviewer` resté en lecture seule ; patch additif séparé délégué si corrections retenues.
- [ ] Validation conforme à decision-8 : linter/formatter ciblé si applicable et contrôle statique du diff pour les corrections mécaniques ; linter et tests locaux ciblés couvrants pour les refactorisations exécutables ; test de non-régression proportionné obligatoire si la logique de contrôle refactorisée n'est pas déjà couverte, ou abandon de la refactorisation si le coût dépasse le gain.
- [ ] Re-revue et `@verifier` sur `new_head` après changement de head.
- [ ] Tête locale/distante distinguée ; push et commentaire restent indépendants, sans action hors mandat implicite.
- [ ] Corrections et non-bloquants restants consignés ; suivi Backlog dédupliqué si actionnable.
- [ ] Backlog recherché ; tâches liées, réutilisées ou créées de façon dédupliquée avec critères d'acceptation.
- [ ] Constats statiques, tests locaux et interopérabilité live non vérifiée distingués.
- [ ] Push et commentaire Gitea vérifiés sous les mandats permanents bornés decision-9/decision-10 ; l'inéligibilité, l'exclusion ou l'impossibilité du push ne bloque pas le commentaire Gitea canonique autorisé sur la révision distante effectivement revue.
- [ ] Avant tout push : SHA local et SHA distant canonique relus ; SHA local exact relu par `@reviewer` et vérifié par `@verifier` ; plage exacte `remote_head..local_head` limitée aux commits additifs locaux mineurs éligibles decision-8 ; avance strictement fast-forward sur la branche interne modifiable déjà publiée appartenant au propriétaire ; en cas d'échec, de doute, d'opt-out ou de contrainte : push ignoré, sans force ni réécriture.
- [ ] Après push éventuel ou sans push, avant tout commentaire autorisé : SHA de base effective et de tête effective Gitea relus et comparés à la paire base/head revue, et fil de discussion relu ; tout changement, y compris base seule avec diff inchangé, impose l'étape suivante.
- [ ] Si l'un des deux SHA a changé : `@reviewer` et `@verifier` examinent et vérifient la paire mise à jour, même si le diff est inchangé ; puis nouvelle relecture de la paire SHA effective et du fil ; ne pas publier si le couple courant ne correspond plus exactement à la paire revue.
- [ ] Si le commentaire est autorisé et que la paire courante correspond exactement à la paire revue : un unique commentaire Gitea actionnable sur la tête distante effective effectivement revue, avec sa révision, le verdict et les validations ; présence vérifiée.
- [ ] Si le push est inutile, non autorisé, exclu ou impossible (y compris sans correctif éligible) : push ignoré, `local_head` et `remote_head` distingués, aucun changement local présenté comme publié ; le commentaire reste possible si autorisé après relecture de la révision distante et contrôle de la paire effective.
