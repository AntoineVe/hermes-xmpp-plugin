---
id: decision-25
title: >-
  Addendum à decision-23 — code de retour room_plaintext pour les envois
  autonomes vers un salon (PR #37, ticket #28)
date: '2026-12-23T21:43:49Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
La revue ciblée de la PR #37 (constats R-C2 du reviewer et A-2 de l'auditeur sécurité) a établi qu'un destinataire salon (MUC) est reporté avec fallback_reason="omemo_disabled" alors qu'OMEMO n'a jamais été désactivé : les salons sont en clair par politique (decision-1), pas par repli. Ce code trompe les opérateurs qui diagnostiquent des envois en clair et contredit les clauses de transparence de decision-23 §4 / addendum clause 3.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
Étendre l'enum des codes normalisés fallback_reason (decision-23 §5) avec le code « room_plaintext », utilisé lorsque le destinataire est classé salon (_standalone_is_room) : l'envoi est en clair par politique, pas par repli. Le WARNING « repli transport TLS seul, pas de chiffrement de bout en bout » ne doit pas se déclencher sur cette branche ; il est remplacé par un journal explicite « salon en clair par politique (decision-1) ». decision-23 (fiche accepted, immuable) n'est pas modifiée : cet addendum la complète.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Les consommateurs du contrat de retour voient un nouveau code possible ; tout usage de « omemo_disabled » pour un salon devient non conforme ; le correctif code correspondant (commit fix de la vague de remédiation PR #37) ne peut être fusionné que avec cet addendum accepted.

Références : PR #37, ticket #28, TASK-26, constats de revue R-C2/A-2.
<!-- SECTION:CONSEQUENCES:END -->

