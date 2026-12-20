---
id: decision-7
title: >-
  OMEMO is a preference, not an obligation - users must be told cleartext risk
  without it
date: '2026-12-20T15:41:00Z'
status: accepted
---
# Decision : OMEMO est une PREFERENCE, pas une obligation - l'utilisateur doit etre informe du risque de cleartext sans OMEMO

## Context
Ruling definitif d'AntoineVe le 2026-12-20. Sans OMEMO (et sans TLS de transport), les messages transitent en clair (cleartext). En pratique, tous les serveurs XMPP actuels utilisent le TLS de transport, et ce plugin impose deja STARTTLS/TLS direct, donc le transport est toujours chiffre ; OMEMO ajoute un chiffrement de bout en bout (end-to-end) par-dessus.

## Decision
1. OMEMO est une PREFERENCE, pas une obligation. L'utilisateur doit etre informe que sans OMEMO (et sans TLS de transport) les messages voyagent en cleartext.
2. En pratique tous les serveurs XMPP actuels utilisent le TLS de transport et ce plugin impose STARTTLS/TLS direct : le transport est toujours chiffre ; OMEMO ajoute l'end-to-end par-dessus.
3. Consequence : la documentation (README) doit le dire plainly (sans detour). Aucun changement de comportement code.
4. decision-1 (fail-closed sur les BODIES de message OMEMO quand OMEMO est actif) et decision-6 (stanzas sans body XEP-0444/XEP-0333 en plaintext) restent inchangees.

## Consequences
- Le README doit declarer plainement qu'OMEMO est une preference et que sans OMEMO (hors TLS de transport) les messages sont en cleartext ; le transport reste neanmoins toujours chiffre par STARTTLS/TLS direct imposé par le plugin.
- Aucun changement de comportement code : decision-1 et decision-6 restent inchangees.

## Alternatives rejetees
- Rendre OMEMO obligatoire (fail-closed global) : rejete, OMEMO reste une preference utilisateur ; le transport TLS obligatoire couvre deja la confidentialité sur le reseau.

## Suivi
Decision prise par l'utilisateur (AntoineVe) le 2026-12-20 (definitive). Aucune revision prevue ; revoir uniquement si le support du TLS de transport obligatoire venait a etre remis en cause.
