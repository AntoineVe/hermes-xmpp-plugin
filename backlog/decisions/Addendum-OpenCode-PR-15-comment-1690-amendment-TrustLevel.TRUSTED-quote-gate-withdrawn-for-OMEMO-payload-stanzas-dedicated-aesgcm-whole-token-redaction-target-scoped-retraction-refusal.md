---
id: decision-20
title: >-
  Addendum (OpenCode PR #15 comment 1690 amendment): TrustLevel.TRUSTED quote
  gate withdrawn for OMEMO-payload stanzas; dedicated aesgcm whole-token
  redaction; target-scoped retraction refusal
date: '2026-12-21T16:01:24Z'
status: proposed
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
OpenCode review comment 1690 on Gitea PR #15 (TASK-22, branch port/xep-0461-threads) amended the accepted decision-18/decision-19 pair. slixmpp_omemo decrypt_message returns a copy(stanza) in which the wire <reply/> and <fallback/> elements survive decryption unauthenticated, so wire citation metadata cannot be treated as decrypted-and-authenticated content; twomemo SCE is unimplemented in slixmpp-omemo 2.2.0. decision-18 is accepted and therefore not edited; this addendum records the amendment as a new proposed decision referencing decision-18 and decision-19.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
1. The TrustLevel.TRUSTED quote gate of decision-18 is withdrawn as insufficient: reply_to_text is never populated for OMEMO-payload stanzas (implemented in commit 062d697). 2. The clause of decision-18 reusing the _extract_url regex for aesgcm redaction is replaced by the dedicated full-token redaction pattern aesgcm://\S+ , masking whole tokens incl. IPv6 hosts, with a quote-overlap guard. 3. Per decision-19, retraction refusal is target-scoped (per sent-id protection), not only chat-scoped. References: decision-18, decision-19, PR #15 comment 1690.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Quotes can no longer leak from unauthenticated wire citation metadata carried on OMEMO-payload stanzas; aesgcm keys are masked whole-token regardless of host form; reactions and retractions on OMEMO-protected targets fail closed per decision-19. Accepted decision-18/decision-19 files are untouched.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
Keep the TrustLevel.TRUSTED gate and treat decrypted copies as authentic (rejected: wire <reply/>+<fallback/> survive decryption unauthenticated); reuse the _extract_url regex for redaction (rejected: does not mask whole aesgcm tokens incl. IPv6 hosts); keep retraction refusal chat-scoped only (rejected: sent-id protection requires target scope).
<!-- SECTION:ALTERNATIVES:END -->

