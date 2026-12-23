---
updated_date: '2026-12-22T15:57:12Z'
id: decision-22
title: >-
  Réconciliation locale des listes de devices OMEMO au démarrage : suppression
  des devices inactifs dans tous leurs namespaces + prune des sessions sous les
  deux namespaces (ticket #23, RCA device-id) — addendum opérationnel à
  decision-1
date: '2026-12-22T13:38:19Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
RCA ticket #23 (ROOT_CAUSE_FOUND) : la bibliothèque (omemo/session_manager.py:1115) stocke /devices/{jid}/list = new ∪ old (append-only) et ne fait que marquer active[ns]=False (:1109) un device retiré côté serveur ; les WARNING :1499-1501/:1519-1522 de get_device_information() au startup ré-échoent alors l'id supprimé. Côté dépôt, la boucle peer de prune_stale_sessions (omemo_plugin.py:227) lisait parts[4] au lieu de parts[3] et ne couvrait que le namespace oldmemo → no-op ; les sessions des devices supprimés n'étaient jamais prunées.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
1. Bugfix : boucle peer de prune_stale_sessions sur parts[3], itérant eu.siacs.conversations.axolotl ET urn:xmpp:omemo:2. 2. Nouvelle passe reconcile_device_lists() au démarrage (après prune, dans _finish_setup) : pour les listes PEER uniquement, retirer de /devices/{jid}/list tout id possédant un enregistrement active explicite avec TOUS ses namespaces à False, et supprimer ses clés pér-device (les clés de session sont ensuite prunées par l'étape 1, l'id n'étant plus listé). 3. Invariants : jamais l'id propre actif (branche own de prune) ; jamais sur active absent/malformé (fail-closed keep) ; trust /trust/… inchangé ; store local uniquement, aucune re-publication ; encapsulé en try/except, le startup ne crash jamais. 4. Effet à partir du redémarrage suivant (les WARNING du boot courant sont déjà émis avant la réconciliation). La migration legacy (adapter.py:897-904) n'est pas modifiée.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Les ids supprimés côté serveur cessent de réapparaître dans les logs au démarrage et leurs sessions obsolètes sont prunées sous les deux namespaces ; le store cesse de gonfler. Devient plus difficile : décrypter sans ré-échange de clés un device temporairement absent du serveur puis revenu (il est traité comme nouveau — fail-closed, acceptable). Coût : un ré-échange de clés par id recyclé.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
- (a) seul (fix prune uniquement) : insuffisant, l'id reste dans la liste union → WARNING persistants. - (c) seul sans condition d'inactivité : rejeté, supprimerait des devices actifs. - (d) masquer les logs : rejeté, masque le symptôme, édition .venv non durable. - Ne rien faire côté liste, ne fixer que prune : rejeté, le symptôme log (ticket) resterait. SUPERSEDE : aucun.
<!-- SECTION:ALTERNATIVES:END -->

