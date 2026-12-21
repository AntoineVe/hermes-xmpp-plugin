---
id: decision-19
title: >-
  Addendum OMEMO : interdiction du mélange clair/OMEMO et refus fail-closed des
  réactions, éditions et suppressions
date: '2026-12-21T14:52:27Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
Le présent addendum normatif complète `decision-18` à la suite d'un arbitrage explicite du propriétaire du projet dans le contexte de la revue de la PR #15 (`TASK-22`, commentaire bloquant `#1690`). Le statut `accepted` est justifié directement par cette validation explicite du propriétaire fixant la politique de sécurité attendue.

Les décisions antérieures `decision-6` (items 1–2) et `decision-17` (§1) autorisaient l'envoi en clair de certaines actions sur des sessions OMEMO (réactions XEP-0444 et retraits XEP-0424) au motif de limitations techniques. Aucune ADR dédiée n'encadrait encore l'édition de messages OMEMO (`TASK-24` documente déjà un comportement *fail-closed* partiel). `doc-1` est un document de diagnostic, non normatif.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
### Tolérance des échanges réellement en clair

Les messages réellement en clair demeurent tolérés, notamment en salon, conformément à `decision-1` et `decision-7`. La présente décision n'instaure aucun refus global des messages réellement en clair.

### Interdiction du mélange clair / OMEMO

- Aucun contenu utilisateur ni aucune action utilisateur en clair ne doit être mélangé à un échange OMEMO.
- Seul un indicateur neutre de compatibilité, sans contenu utilisateur, est permis. Il ne sert jamais de repli applicatif, de source de citation ni de contenu utilisateur.
- Toute citation portant sur un message OMEMO doit provenir à la fois d'un texte et de métadonnées d'origine authentifiée, conformément à `decision-18`, incluant la vérification de l'appareil de l'expéditeur (`TrustLevel.TRUSTED`). Un déchiffrement réussi ou cette vérification ne suffit pas à établir l'origine des métadonnées. À défaut, omettre la citation. Le texte en clair n'est une source de citation que si la stanza ne contient pas de charge OMEMO.

### Réactions, éditions et suppressions sur cible OMEMO

Toute réaction (XEP-0444), édition (XEP-0308) ou suppression / retrait (XEP-0424) portant sur un message OMEMO requiert la protection OMEMO appropriée. Si elle est indisponible côté bibliothèque, client ou serveur, seule l'action est refusée (*fail-closed*) :

1. Aucun envoi en clair.
2. Aucune modification silencieuse, ni locale ni distante.
3. Avertissement explicite côté client, distinct de l'avertissement lié à un choix assumé d'envoi réellement en clair (`decision-7`).
4. Le refus n'altère ni la session ni la réception des messages suivants.

### Articulation avec les décisions existantes

- Addendum à `decision-18` : maintient ses exigences et précise que le repli en clair ne s'applique jamais à une stanza OMEMO, ni à son indicateur neutre. Aucune fiche existante n'est modifiée.
- Remplace partiellement `decision-6` (items 1–2), uniquement pour les permissions d'envoyer une réaction XEP-0444 en clair sur une cible OMEMO. Sans changement pour l'item 3, les marqueurs XEP-0333 et les états de saisie.
- Remplace partiellement `decision-17` (§1), uniquement pour la permission d'envoyer un retrait XEP-0424 en clair sur une cible OMEMO.
- Les éditions de messages OMEMO suivent la même règle de refus, sans ADR dédiée antérieure à remplacer.
- `decision-1` et `decision-7` restent applicables dans leur périmètre pour les messages réellement en clair. Le renvoi historique de `decision-7` à `decision-6` ne permet plus les réactions en clair sur cible OMEMO.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
### Politique et conformité actuelle

L'acceptation de cette politique ne valide pas l'implémentation. Les protections exigées par `decision-18`, notamment le masquage complet des clés de médias dans le texte et les citations transmis au modèle, ne sont pas attestées sur la PR #15. Le commentaire bloquant `#1690` reste ouvert. `TASK-24` ne documente qu'un refus *fail-closed* partiel pour l'édition.

### Travail futur (hors périmètre de cet addendum)

- Implémenter et vérifier le refus *fail-closed*, l'avertissement client et la continuité de réception pour chaque action concernée ; confirmer que l'indicateur neutre ne sert jamais de repli.
- Traiter et vérifier séparément les écarts relevés dans `#1690`.
- Mettre en conformité la documentation publique, notamment la mention de repli en clair dans le README, sans anticiper la conformité du code.
- Réexaminer les marqueurs XEP-0333 et les états de saisie uniquement sur décision ultérieure.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
1. Conserver les réactions et retraits en clair sur cible OMEMO et autoriser l'édition en clair : rejeté, car cela exposerait des actions ou leur contenu.
2. Interdire globalement tous les messages en clair : rejeté, car cela romprait les usages légitimes couverts par `decision-1` et `decision-7`.
3. Tolérer les échanges réellement en clair et refuser les actions sur cible OMEMO quand elles ne peuvent pas être protégées : retenu.
<!-- SECTION:ALTERNATIVES:END -->

