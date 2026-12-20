---
id: TASK-10
title: >-
  docs: README section for salons MUC (rooms, nick, mentions, OMEMO policy, env
  vars)
status: Done
assignee: []
created_date: '2026-12-19T16:18:00Z'
updated_date: '2026-12-19T16:59:00Z'
labels:
  - docs
dependencies:
  - TASK-7
  - TASK-8
  - TASK-9
priority: low
type: docs
ordinal: 10000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Document the MUC salon feature from TASK-7/TASK-8/TASK-9 in README.md: joining rooms via XMPP_ALLOWED_ROOMS, nick via XMPP_MUC_NICK, mention-gated responses and XMPP_ALLOW_BOTS, and the OMEMO room policy (plaintext by default, XMPP_ROOM_OMEMO opt-in fail-closed) referencing decision-1 (backlog/decisions/decision-1). Touch the plugin.yaml description only if needed.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 README documents XMPP_ALLOWED_ROOMS, XMPP_MUC_NICK, XMPP_ALLOW_BOTS and XMPP_ROOM_OMEMO
- [x] #2 README states the plaintext-room policy and references decision-1 (OMEMO policy in MUC rooms)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Evidence: commit f8342f9 on main (docs: README section for MUC rooms (multi-agent salons)). README.md +23: TOC entry + MUC Rooms section with 4 env-var rows (XMPP_ALLOWED_ROOMS, XMPP_MUC_NICK, XMPP_ALLOW_BOTS, XMPP_ROOM_OMEMO) and an OMEMO-in-rooms subsection implementing decision-1: plaintext rooms by default with one warning at first plaintext send, XMPP_ROOM_OMEMO=true opt-in fail-closed, XEP-0453 mention limitation documented. Verified in working tree at HEAD 0216f89.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed after f8342f9 landed on main; both ACs verified against README.md (4 env vars documented; plaintext-room policy per decision-1 stated with warning-at-first-plaintext-send and XEP-0453 limitation).
<!-- SECTION:FINAL_SUMMARY:END -->
