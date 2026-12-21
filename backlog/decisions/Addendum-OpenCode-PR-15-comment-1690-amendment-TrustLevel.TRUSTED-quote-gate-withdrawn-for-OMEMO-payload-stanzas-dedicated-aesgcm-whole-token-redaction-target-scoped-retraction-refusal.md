---
updated_date: '2026-12-21T18:58:58Z'
id: decision-20
title: >-
  Addendum (OpenCode PR #15 comment 1690 amendment): TrustLevel.TRUSTED quote
  gate withdrawn for OMEMO-payload stanzas; dedicated aesgcm whole-token
  redaction; target-scoped retraction refusal
date: '2026-12-21T16:01:24Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
OpenCode review comment 1690 on Gitea PR #15 (TASK-22, branch port/xep-0461-threads) amended the accepted decision-18/decision-19 pair. slixmpp_omemo decrypt_message returns a copy(stanza) in which the wire <reply/> and <fallback/> elements survive decryption unauthenticated, so wire citation metadata cannot be treated as decrypted-and-authenticated content; twomemo SCE is unimplemented in slixmpp-omemo 2.2.0. decision-18 is accepted and therefore not edited; this addendum records the amendment as a new proposed decision referencing decision-18 and decision-19.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
1. The TrustLevel.TRUSTED quote gate of decision-18 is withdrawn as insufficient: reply_to_text is never populated for OMEMO-payload stanzas (implemented in commit 062d697). 2. The clause of decision-18 reusing the _extract_url regex for aesgcm redaction is replaced by the dedicated full-token redaction pattern aesgcm://\S+ , masking whole tokens incl. IPv6 hosts, with a quote-overlap guard. Trailing-delimiter carve-out: whole-token masking keeps trailing closers ".,;:!?)]}\"'" outside the placeholder, because the XEP-0454 aesgcm fragment is base64url (alphabet A-Z a-z 0-9 - _ and the = padding is not part of the URL fragment) and therefore never contains those characters — so no key character can land outside the mask. Caveat: this guarantee holds only for conforming aesgcm:// URLs; a non-conforming fragment containing a trailing-closer character would have that character left outside the placeholder. 3. Per decision-19, retraction refusal is target-scoped (per sent-id protection), not only chat-scoped. 4. Owner clarification (PR #15 comment 1702): "notification côté client" means a WARNING/INFO log entry in the XMPP client software logs, never an XMPP message sent to the sender or recipient. Genuine cleartext remains allowed (decision-1/decision-7); content or actions tied to an OMEMO message are never retransmitted in cleartext — prefer breaking the thread over mixing. 5. W1 (comment 1701): quote extraction uses the validated shared fallback span body[start:end] with an overlap guard, omit-on-doubt. 6. W2 (comment 1703): OMEMO protection is target/chain-scoped for edits (XEP-0308) and retractions (XEP-0424), including after corrections. 7. W3 (comment 1703): use a thread-break instead of a cleartext <reply/> to an OMEMO-received message. References: decision-18, decision-19, decision-1, decision-7, PR #15 comments 1690/1701/1702/1703. STATUS NOTE (rebase onto new PR #15 head ad0c85c, OpenCode commits 6fb5b1c/5d7979a/ad0c85c, 296 tests per comment 1708): this decision stays "proposed" until the merge of PR #15 and flips to "accepted" at that merge, so the ADR never lags the shipped code.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Quotes can no longer leak from unauthenticated wire citation metadata carried on OMEMO-payload stanzas; aesgcm keys are masked whole-token regardless of host form; reactions and retractions on OMEMO-protected targets fail closed per decision-19. The client-side notification is a log entry only — no XMPP message is ever sent to sender or recipient for an OMEMO-protection refusal, and cleartext content genuinely sent in cleartext remains allowed while anything tied to an OMEMO message is never retransmitted in cleartext (thread-break preferred over mixing). W1/W2/W3 are implemented in commit 634c285 (239 tests passed, ruff clean, reviewer APPROVED 0 blocking, verifier VERIFIED). Accepted decision-18/decision-19 files are untouched. RE-EVALUATION CONDITION (rebase onto ad0c85c): the guardrails above — no quote from OMEMO-payload stanzas because the slixmpp-omemo 2.2.0 decrypt_message copy(stanza) keeps the wire reply/fallback unauthenticated and twomemo SCE raises NotImplementedError; whole-token aesgcm masking; target-scoped fail-closed refusals; thread-break — compensate for the missing SCE support. If a future slixmpp-omemo/twomemo release adds SCE (authenticated envelope incl. reply/fallback), re-evaluate these guardrails — same pattern as the MLS re-evaluation note in decision-1.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
Keep the TrustLevel.TRUSTED gate and treat decrypted copies as authentic (rejected: wire <reply/>+<fallback/> survive decryption unauthenticated); reuse the _extract_url regex for redaction (rejected: does not mask whole aesgcm tokens incl. IPv6 hosts); keep retraction refusal chat-scoped only (rejected: sent-id protection requires target scope). Considered and deferred (OpenCode PR #15 comment 1708): a typed OMEMOActionRefusedError/callback contract from the Vibe follow-up branch was NOT adopted — do not port without agreement on the contract. Adopted separately on the rebased follow-up: trailing-punctuation preservation for aesgcm whole-token masking.
<!-- SECTION:ALTERNATIVES:END -->

NOTE (2026-12-21): PR #15 merged into main as 1df6a39 on 2026-12-21; per this clause the addendum is now accepted. The follow-up branch fix/pr15-decision-20-followups (trailing-delimiter preservation for aesgcm masking + doc alignment) is delivered as a separate PR after the merge.

