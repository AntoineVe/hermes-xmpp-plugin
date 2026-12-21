---
updated_date: '2026-12-21T14:01:54Z'
id: decision-18
title: >-
  XEP-0461 groupchat replies anchor on the room-assigned stanza-id
  (reply_anchor_override); reply citations extracted only from
  decrypted-and-authenticated content (PR #15, OpenCode comment 1682 F1/F2;
  amended per OpenCode comment 1686 counter-review)
date: '2026-12-21T12:40:56Z'
status: accepted
---
# Decision : ancrage XEP-0461 des reponses groupchat sur le stanza-id assigne par la room (reply_anchor_override) ; citations de reponse extraites uniquement du contenu dechiffre et authentifie (PR #15, commentaire OpenCode 1682 F1/F2 ; amendement commentaire OpenCode 1686)

SUPERSEDES : aucun (applique decision-2 "we adapt, not bug-for-bug" ; decision-6/17 non concernees — l element reply de XEP-0461 ne porte pas de body). Statut : accepted.

## Context
<!-- SECTION:CONTEXT:BEGIN -->
Le commentaire de revue OpenCode 1682 (2026-12-21) sur la PR Gitea #15 a souleve deux findings bloquants.

- F1 — en groupchat, la reponse doit utiliser l id assigne par la room au message cite (XEP-0461 §4.1 : l attribut id de stanza groupchat NE DOIT PAS etre utilise pour les reponses ; le stanza-id XEP-0359 assigne par la room avec by = JID bare de la room doit etre utilise ; les messages de groupe sans stanza-id XEP-0359 ne peuvent pas faire l objet d une reponse). Le code posait reply_to = event.message_id = l id de stanza reflete (adapter.py:3178-3184 at drafting time ; core _reply_anchor_for_event base.py:157-176).
- F2 — une citation associee a un message chiffre peut transmettre une cle au modele (XEP-0454 : le fragment d URL aesgcm:// EST la cle AES-256-GCM) ; le code extrayait la citation de la stanza wire (adapter.py:3209-3214 at drafting time) tandis que le garde aesgcm scannait la variable body dechiffree (adapter.py:3221-3222 at drafting time) → fuite possible sur une stanza portant a la fois un payload OMEMO et un body en clair.

Le contre-avis OpenCode 1686 (2026-12-21T14:23:45, head e963fd1) sur la PR Gitea #15 maintient deux points bloquants :

- messages chiffres toujours bloquants : « renoncer à cette citation tant que son origine ne peut pas être établie, et ne jamais reprendre le texte non vérifié comme solution de repli » ;
- cles media toujours bloquantes : « retirer la clé aussi du texte que reçoit le modèle, même si le média ne peut pas être chargé, et tester les deux chemins ».

<!-- SECTION:CONTEXT:END -->
## Decision
<!-- SECTION:DECISION:BEGIN -->
- F1 = option B : poser event.reply_anchor_override = stanza-id de la room, ou chaine vide quand absent (semantique documentee "do-not-quote" du core, session_envelope.py:28), lu en premier par _reply_anchor_for_event (base.py:157-158) ; fail-closed, redirect-safe.
- F2 = option A + garde sur la citation transmise : extraire le contexte de reponse depuis la stanza DECHIFFREE quand le dechiffrement OMEMO a reussi (plaintext authentifie AEAD/GCM), depuis la stanza wire sinon, sans jamais melanger les deux ; garde aesgcm applique a reply_to_text lui-meme (le texte exact envoye au modele) — parite fastfinge (fastfinge adapter.py:1717-1727, 1822-1842).
- Origin established = TrustLevel.TRUSTED ONLY (manually verified fingerprint; slixmpp_omemo base_session_manager.py:22-33). A successful OMEMO decryption GCM tag is NOT sufficient: with allow_untrusted=true (default) the device is auto BLINDLY_TRUSTED (BTBV) without fingerprint verification; UNDECIDED and DISTRUSTED are unverified. Rule: reply_to_text is extracted from the decrypted content ONLY if OMEMO decryption succeeded AND device_info.trust_level_name == TRUSTED (adapter.py:2955-2972 decrypt branch; origin gate adapter.py:3299-3300 (positions at drafting time); device_info.trust_level_name consumed since commit 421065c); otherwise reply_to_text = None (reply_to_message_id is kept — an id is not content; the gateway pointer requires text+id).
- No fallback to unverified text: the wire body of a stanza carrying an OMEMO payload is NEVER quoted (mixed stanza: the cleartext body is not GCM-authenticated); the wire body is quotable only for a stanza WITHOUT an OMEMO payload (genuinely plaintext message, decision-1/decision-7).
- Media key redaction in the model-facing text: every aesgcm:// URL (XEP-0454 — the URL fragment IS the AES-256-GCM key) is replaced by the neutral placeholder [media chiffre] in display_text in ALL cases — successful download (already replaced by the local path; the regex catches residual occurrences), download failure (otherwise the aesgcm://…#KEY URL stays in the text sent to the model, adapter.py:3208/3327), URL elsewhere in the body — via the same regex as _extract_url (adapter.py:2548), applied to display_text at adapter.py:3327 just before event construction (adapter.py:3328) (positions at drafting time). Scope: display_text only; internal raw body unchanged. Test both paths (download success and failure).
- Hardening r8 (commit 32bee36): the redaction match is case-insensitive (re.IGNORECASE, adapter.py:340) while _extract_url stays case-sensitive, and _on_message logs now redact aesgcm URLs/bodies via _log_safe_url / _redact_aesgcm_urls (adapter.py:2936, 3164, 3168).

<!-- SECTION:DECISION:END -->
## Consequences
<!-- SECTION:CONSEQUENCES:BEGIN -->
- Aucun changement de contrat core ; event.message_id inchange ; les envois groupchat partent non threades quand la room n a assigne aucun stanza-id (conforme a la norme) ; les reponses OMEMO retrouvent leur contexte de reponse ; une cle aesgcm ne peut plus atteindre le LLM via reply_to_text ; fail-closed si slixmpp-omemo retourne un jour une stanza dechiffree sans les elements SCE reinseres (alors : pas de citation).
- Amendement 1686 : une cle aesgcm ne peut plus atteindre le LLM ni via reply_to_text ni via le texte du message (meme en cas d echec de chargement du media) ; une citation OMEMO n est transmise que depuis un device TRUSTED, sinon la reponse part sans la citation (fail-closed).
- Tests : voir les criteres d acceptation enregistres dans les notes de TASK-22 (ancrage stanza-id groupchat y compris by resourced ignore et cas chaine vide ; extraction depuis la source dechiffree ; pin de fuite sur stanza mixte ; nulling aesgcm-dans-citation ; suppression en cas d echec de dechiffrement).

<!-- SECTION:CONSEQUENCES:END -->
## Alternatives rejetees
- F1 — A (poser event.message_id = stanza-id de la room) : rejete, rayon d impact core (ledger de livraison run_busy.py:841/1022-1028, comparaison pending/dispatched base.py:4397-4398) et necessite quand meme un canal not-repliable ; C (map cote adapter + TTL + traduction a l envoi) : rejete, etat mutable redondant avec B.
- F2 — B (extraction wire-only) : rejete, perd tout contexte de reponse sur OMEMO et garde le desaccord du garde.
- Amendement 1686 — « Verified = GCM tag only » : rejete (commentaire 1686 : le GCM n etablit pas l origine verifiee de la citation) ; « fallback sur le body wire d une stanza OMEMO non dechiffree » : rejete (texte non verifie) ; « redaction uniquement en cas d echec de telechargement » : rejete (une cle peut rester dans le texte en cas de succes partiel ou hors de l URL media).
