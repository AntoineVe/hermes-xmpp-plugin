---
id: addendum-decision-23-decision-1-standalone-omemo
title: Addendum à decision-1 — Exception OMEMO opportuniste et repli TLS transport seul pour les envois XMPP autonomes (ticket #28)
date: '2026-12-23'
status: accepted
---

## Référence et portée

- **Décision complétée (immuable et inchangée)** : `decision-1` (OMEMO fail-closed en DM, en clair en MUC).
- **Décision d'architecture associée** : `decision-23` (*OMEMO opportuniste pour les envois XMPP autonomes avec repli TLS accepté*).
- **Traçabilité** : ticket Gitea `#28`, `TASK-26`, validation explicite du propriétaire le 2026-12-20 et directive de livraison de PR du 2026-12-23.

Le présent addendum séparé ne modifie pas `decision-1` (`status: accepted`, immuable). Il formalise la frontière normative entre le chemin DM fail-closed du gateway live et l'exception bornée accordée au seul chemin d'envoi autonome `_standalone_send`.

## Distinction normative : gateway live vs envois autonomes

| Chemin d'émission | Politique DM | Politique MUC | Magasin OMEMO | Échec OMEMO avant émission | Résultat inconnu après émission chiffrée |
|---|---|---|---|---|---|
| **Gateway live** (`adapter.py`, connexion persistante) | **Fail-closed strict** (`decision-1` inchangée) | En clair (`decision-1` inchangée) | `<plugin_data_dir>/omemo.json` | Refus d'envoi (aucun repli en clair) | Aucune réémission en clair |
| **Envoi autonome** (`_standalone_send`, hors gateway) | **OMEMO opportuniste** (`decision-23`) | En clair (`decision-1` inchangée) | `<plugin_data_dir>/omemo-standalone-<sha256(bare_jid)[:16]>.json` + `.lock` (`fcntl.flock`) | Repli **TLS-only accepté**, journalisé « transport TLS seul, pas de chiffrement de bout en bout » (`{"success": True, "encryption": "tls-only", ...}`) | **Interdiction absolue de réémission en clair** (`{"success": False, "encryption": "omemo", "uncertain": True, "error": ...}`) |

## Clauses contraignantes

1. **Non-régression du gateway live** : le chemin DM du gateway reste strictement fail-closed (`decision-1`). Son magasin `omemo.json` n'est jamais partagé, copié ni verrouillé par `_standalone_send`.
2. **Repli strictement pré-émission** : le repli sur le transport TLS seul n'est autorisé que si l'initialisation OMEMO, le verrou ou le chiffrement échoue *avant* toute remise de stanza chiffrée à la couche d'envoi (ou si `XMPP_OMEMO_ENABLED=false`).
3. **Transparence obligatoire** : un repli TLS-only est journalisé explicitement « transport TLS seul, pas de chiffrement de bout en bout » et retourné avec `"encryption": "tls-only"` ; il n'est jamais présenté comme un succès OMEMO.
4. **Règle d'incertitude XEP-0384** : si la stanza chiffrée a pu être émise mais que son issue est inconnue, aucune réémission en clair n'est autorisée ; l'incertitude est signalée dans les logs et dans le dictionnaire de retour (`"uncertain": True`).
5. **Politique MUC inchangée** : les salons MUC conservent la politique définie par `decision-1`.
