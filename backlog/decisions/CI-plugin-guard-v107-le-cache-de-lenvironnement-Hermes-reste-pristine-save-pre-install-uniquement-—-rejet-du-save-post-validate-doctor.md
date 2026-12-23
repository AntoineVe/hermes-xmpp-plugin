---
id: decision-24
title: >-
  CI plugin-guard-v107 : le cache de l'environnement Hermes reste pristine (save
  pre-install uniquement) — rejet du save post-validate/doctor
date: '2026-12-23T15:59:08Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
PR #32 (fusionnée sur main @ afd58d1) met en cache l'arbre d'installation Hermes Agent v1.0.7 de façon « pristine » : la sauvegarde (actions/cache/save) a lieu strictement AVANT l'installation du plugin, pour que l'arbre cachée reste exempt de tout plugin et de ses dépendances. Résultats live constatés sur main (run 63, ci.yml @ afd58d1) : premier passage en cache miss 10m38, re-run en cache hit 3m43 avec succès, étapes install.sh et save pristine correctement évitées au hit. Question du propriétaire le 2026-12-23 : les étapes « Hermes Plugin Validate » et « Hermes Plugin Doctor » installent elles aussi beaucoup de dépendances à chaque run — ne vaudrait-il pas mieux sauvegarder l'environnement Hermes APRES ces étapes ? La revue de la PR #32 avait par ailleurs signalé que le job dépend en dur du service de cache (TASK-45 AC#4).
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
Option A. Invariants : (1) le cache env Hermes (~/.hermes + ~/.local/bin/hermes) reste exempt de tout plugin et de ses dépendances ; (2) exact-key uniquement sur ce cache, JAMAIS de restore-keys (un préfixe pourrait restaurer un arbre sauvé sous une autre version Hermes/Python) ; (3) le save reste strictement gated sur steps.hermes-install.outputs.cache-hit != 'true', avant toute installation du plugin ; (4) les chemins cachés ne sont pas élargis au-delà de ~/.hermes + ~/.local/bin/hermes (TASK-45 AC#3 : rien d'autre n'est nécessaire au hit) ; (5) .gitea/workflows/ci.yml et .github/workflows/ci.yml restent byte-identiques (decision-2) ; (6) le plugin testé est toujours le courant : hermes plugins install <url> --ref $(git rev-parse HEAD) --yes-deps puis validate --install-deps et doctor --ci s'exécutent à chaque run, y compris au hit. L'installation des dépendances du plugin à chaque run n'est pas un overhead à éliminer : c'est le test lui-même (installabilité du manifeste de dépendances du plugin courant à chaque push), en fail-closed.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Aucun changement de fichier ; confirme l'intent de la PR #32 ; gain mesuré 10m38 → 3m43 au hit ; réversible à faible coût (ajouter un step actions/cache/save suffirait à revenir en arrière). Point connexe : la décision continue-on-error sur les étapes restore/save du cache (propriétaire, 2026-12-23, explicite : oui) est consignée dans TASK-45 AC#4 et son implémentation est suivie dans une tâche dédiée — hors périmètre de cette fiche. Conditions de révision : (a) si la part « install deps du plugin » devient dominante dans les runs hit ET si les re-runs de même commit deviennent fréquents → réévaluer l'option C (second cache keyé SHA de commit, exact-key, restore pristine en fallback) ; (b) introduction d'un uv.lock → l'ajouter au hashFiles du cache uv ; (c) bump Hermes Agent ou Python → bump c1→c2 dans les deux fichiers miroir ; (d) si validate/doctor cessait de devoir tourner contre le plugin fraîchement installé → réexaminer la sémantique pristine.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
A — statu quo : save pristine uniquement, clé versionnée hermes-<os>-<arch>-v1.0.7-py3.13-c1 en exact-key, sans restore-keys (RETENUE). B — save après validate/doctor avec la même clé versionnée (REJETÉE : servirait un arbre avec code plugin + deps figés au moment du save alors que le plugin change à chaque push ; validate --install-deps pourrait considérer les deps « already satisfied » et valider contre des deps ne correspondant plus au manifeste → faux vert CI ; viole l'intent pristine de la PR #32). C — save post-install keyée version + hash du plugin (hashFiles ou SHA de commit) (REJETÉE : sûre contre la staleness mais ne fait hit que sur les re-runs du même commit ; gain borné à la part dep-install des 3m43 ; second cache multi-Go, 2 restore + 2 save supplémentaires, environnement potentiellement muté par doctor ; KISS). D — optimiser la couche dépendances sans toucher au cache env (DÉJÀ EN PLACE : cache de wheels uv keyé sur hashFiles('pyproject.toml') avec restore-keys préfixe ; les deps du plugin — slixmpp, httpx, Pillow, cryptography, slixmpp-omemo — sont téléchargées via uv donc cachées à la bonne couche et invalidées exactement quand pyproject.toml change).
<!-- SECTION:ALTERNATIVES:END -->

## Suivi

Fiche enregistrée en statut « proposed » suite à l'accord de formalisation du propriétaire le 2026-12-23 ; le passage en « accepted » attend son « accepte » explicite (une décision accepted ne se modifie jamais). Références : TASK-45, PR #32, ticket #30, run 63 (main @ afd58d1), décision du propriétaire du 2026-12-23. Fait non connu signalé par @architect (non bloquant) : l'idempotence exacte de hermes plugins install v1.0.7 (skip si déjà installé ?) — ne change pas la recommandation, mais serait déterminante si l'option C était un jour retenue. Acceptée sur accord explicite du propriétaire (AntoineVe) le 2026-12-23 (message « GO, passage de decision-24 en accepted »).
