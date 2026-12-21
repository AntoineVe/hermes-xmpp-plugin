---
id: TASK-21
title: 'port(xep-0444): reactions'
status: Done
assignee: []
created_date: '2026-12-20T14:09:00Z'
updated_date: '2026-12-21T16:01:05Z'
field_updated_at:
  content: '2026-12-21T16:01:05.060Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: medium
type: feature
ordinal: 5000
workflow_history:
  - at: '2026-12-21T16:01:05Z'
    checked: {ac: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), port B1 of 4 FROM fastfinge INTO our lineage. What: implement XEP-0444 message reactions in hermes-xmpp-plugin. Source: read-only reference clone at /home/antoine/tmp/fastfinge-hermes-xmpp-plugin; file:line anchors in the reconciliation matrix (doc-1 / decision-2). Why: feature parity with upstream for message reactions. DRAFT — do not publish without owner approval. Preparation only: local branch + commits on our lineage, ready to push; no PR is opened without explicit approval of AntoineVe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 #1 Local branch port/xep-0444-reactions exists on our lineage with the XEP-0444 reactions implementation and its tests
- [x] #2 #2 Test suite green on our lineage (hermes-xmpp-plugin)
- [x] #3 #3 PR body drafted in the task notes
- [x] #4 #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
- [x] #5 #5 BLOCKING (PR #1 review, OpenCode, 2026-12-20 16:11 UTC) B1: reaction target id in rooms must be the XEP-0359 stanza-id of the room (by = room bare JID), not the message stanza id; in DMs prefer origin-id then id fallback; add a test asserting the outgoing reaction stanza id derived from the incoming message
- [x] #6 #6 BLOCKING (PR #1 review, OpenCode, 2026-12-20 16:11 UTC) B2: reactions to private room messages must never become public groupchat: derive outgoing mtype from the incoming conversation type, not the bare JID; address the occupant full JID, or send nothing if unsupported
- [x] #7 #7 BLOCKING (PR #1 review, OpenCode, 2026-12-20 16:11 UTC) B3: body-less reaction stanzas must not touch OMEMO chat-state tracking (adapter.py ~620): add an explicit test that an active OMEMO conversation state is unchanged by an inbound body-less reaction stanza
- [x] #8 #8 BLOCKING (PR #1 review, OpenCode, comment 1585, 2026-12-20 16:37 UTC) B4: preserve recipient through the whole processing: key (chat_id, message_id) does not uniquely identify a room event; if the captured route is gone, bare-JID fallback breaks MUC-PM confidentiality — attach recipient, type, target and ack to the event itself; without a reliable route, emit nothing; cover concurrency and missing-route in tests through the completion hook
- [x] #9 #9 BLOCKING (PR #1 review, OpenCode, comment 1585, 2026-12-20 16:37 UTC) B5: select only XEP-0359 ids of the current message: read origin-id and stanza-id among direct children; for rooms require by == room bare JID without folding a resourced JID onto the room; do not make XEP-0359 id capture depend on the message-level id attribute
- [x] #10 #10 BLOCKING (PR #1 review, OpenCode, comment 1585, 2026-12-20 16:37 UTC) B6: include XEP-0333 markers in the OMEMO-state isolation (adapter.py:2278): extend filter and the state-preservation test to body-less marker stanzas; per decision-19 reactions on an OMEMO-protected target are refused fail-closed (no plaintext stanza), replacing the former decision-6 outbound plaintext policy
- [x] #11 #11 BLOCKING (PR #1 review, OpenCode, comment 1589, 2026-12-20 17:02 UTC) P1: adapter.py:2457 — capture still gated on event.message_id; a room message carrying only a valid room-assigned stanza-id (no id, no origin-id) is ignored by both hooks. Let capture decide from the room XEP-0359 stanza-id itself; cover this case in start and completion hooks with tests.
- [x] #12 #12 BLOCKING (PR #1 review, OpenCode, comment 1589, 2026-12-20 17:02 UTC) P2: adapter.py:2268-2273 — the OMEMO exemption also spares messages containing BOTH text and a XEP-0333 marker / legacy chatstate; those must keep the normal OMEMO processing per decision-1. Apply the no-text condition to ALL metadata exemptions (reactions/chat-states too) and adjust the with-text test case. decision-19 (reactions refused fail-closed on OMEMO targets) and decision-7 unchanged.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation Notes — PR body draft (AC#3). DRAFT ONLY: push and PR opening remain gated on explicit approval of AntoineVe (decision-4). Local branch port/xep-0444-reactions, commit 94fe588 (parent main c06a028), trailer "Ports fastfinge@7e627d9, fastfinge@7021d58, fastfinge@eef531c, fastfinge@1cf1690". 120 tests passed (12 new in tests/test_reactions.py), ruff clean, reviewer APPROVED, verifier VERIFIED, nothing pushed.

--- PR DRAFT ---
Title: feat(xep-0444): port message reactions from fastfinge lineage
Target: main on git.antoineve.me/AntoineVe/hermes-xmpp-plugin
Source: port/xep-0444-reactions (local only)

Body:
## Summary
Ports XEP-0444 message reactions from the fastfinge lineage (port B1 of the reconciliation program).

- Outbound reactions via Hermes processing hooks: eyes ack on start, check/cross on complete, CANCELLED retracts the reaction
- xep_0444 plugin registration
- XMPP_REACTIONS env var (default true, declared in plugin.yaml)
- message_id propagation in the inbound MessageEvent
- Reaction stanzas sent as plaintext (documented OMEMO limitation)
- 12 new tests in tests/test_reactions.py; full suite 120 passed, ruff clean

## Provenance
Ports fastfinge@7e627d9, fastfinge@7021d58, fastfinge@eef531c, fastfinge@1cf1690

## Status
Local branch only — nothing pushed, no PR opened. Push and PR opening require explicit approval of AntoineVe (decision-4).
--- END PR DRAFT ---

OWNER RULING (AntoineVe, 2026-12-20, explicit answer): XEP-0444 reaction stanzas are sent PLAINTEXT even on OMEMO DMs — slixmpp-omemo cannot encrypt body-less stanzas (encrypt_message() returns None), consistent with the existing plaintext XEP-0333 marker precedent; decision-1 scope (message bodies) is not breached. Documented in _send_reaction docstring, README, and commit body. PR opened on canonical repo: https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1 (branch port/xep-0444-reactions @ 97878ae, base main c06a028, mergeable). Branch pushed to gitea; push-mirror will sync GitHub. Merge of the PR is left to the owner. Note appended only — status and acceptance criteria intentionally unchanged (merge pending owner action).

BLOCKING REVIEW FINDINGS — OpenCode review comment on Gitea PR #1 (https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1), 2026-12-20 16:11 UTC, branch port/xep-0444-reactions @ 97878ae. Three blockers recorded as AC#5-7 (left unchecked; status intentionally unchanged):
(B1) reaction target id in rooms must be the XEP-0359 stanza-id of the room (by = room bare JID), not the message stanza id; in DMs prefer origin-id then id fallback; add a test asserting the outgoing reaction stanza id derived from the incoming message.
(B2) reactions to private room messages must never become public groupchat: derive outgoing mtype from the incoming conversation type, not the bare JID; address the occupant full JID, or send nothing if unsupported.
(B3) body-less reaction stanzas must not touch OMEMO chat-state tracking (adapter.py ~620): add an explicit test that an active OMEMO conversation state is unchanged by an inbound body-less reaction stanza.
Outbound plaintext decision stands (owner ruling, see note above).

BLOCKING REVIEW FINDINGS (second review) — OpenCode review comment id 1585 on Gitea PR #1 (https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1), 2026-12-20 16:37 UTC, branch port/xep-0444-reactions @ ef7cbc6. Three new blockers recorded as AC#8-10 (left unchecked; status and existing AC check states intentionally unchanged):
(B4) preserve recipient through the whole processing: key (chat_id, message_id) does not uniquely identify a room event; if the captured route is gone, bare-JID fallback breaks MUC-PM confidentiality — attach recipient, type, target and ack to the event itself; without a reliable route, emit nothing; cover concurrency and missing-route in tests through the completion hook.
(B5) select only XEP-0359 ids of the current message: read origin-id and stanza-id among direct children; for rooms require by == room bare JID without folding a resourced JID onto the room; do not make XEP-0359 id capture depend on the message-level id attribute.
(B6) include XEP-0333 markers in the OMEMO-state isolation (adapter.py:2278): extend filter and the state-preservation test to body-less marker stanzas; decision-6 unchanged for outbound plaintext metadata.
Outbound plaintext decision stands (decision-6, owner ruling).

BLOCKING REVIEW FINDINGS (final review) — OpenCode review comment id 1589 on Gitea PR #1 (https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1), 2026-12-20 17:02 UTC, branch port/xep-0444-reactions @ 4e71e35. Two final review points recorded as AC#11-12 (left unchecked; status and existing AC check states intentionally unchanged):
(P1) adapter.py:2457 — capture still gated on event.message_id; a room message carrying only a valid room-assigned stanza-id (no id, no origin-id) is ignored by both hooks. Let capture decide from the room XEP-0359 stanza-id itself; cover this case in start and completion hooks with tests.
(P2) adapter.py:2268-2273 — the OMEMO exemption also spares messages containing BOTH text and a XEP-0333 marker / legacy chatstate; those must keep the normal OMEMO processing per decision-1. Apply the no-text condition to ALL metadata exemptions (reactions/chat-states too) and adjust the with-text test case.
Outbound plaintext decision stands (decision-6, owner ruling); decision-7 unchanged.

FINAL NOTES — 2026-12-20 (task finalization, post-merge):
PR #1 (https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1) MERGED into main as squash commit cf45cc3 'feat(xep-0444): port message reactions from the fastfinge lineage (TASK-21)'. GitHub mirror synced (push origin main). Branch port/xep-0444-reactions history: b26e2f9 (port, trailer Ports fastfinge@7e627d9,8f00d7f,7021d58,eef531c,1cf1690), ef7cbc6 (blockers B1-B3), 628067e (blockers B4-B6), 4e71e35 (README decision-7), 970ed93 (final P1/P2), 0164de8 (test naming by reviewer).
Review rounds: 3 OpenCode reviews on PR #1 — round 1 (2026-12-20 16:11 UTC, B1-B3 recorded as AC#5-7), round 2 (comment 1585, 16:37 UTC, B4-B6 recorded as AC#8-10), round 3 (comment 1589, 17:02 UTC, P1/P2 recorded as AC#11-12). All blockers resolved; final review favorable (comment 1594).
Decisions applied: decision-6 (reaction/marker stanzas sent plaintext — owner ruling, slixmpp-omemo cannot encrypt body-less stanzas), decision-7 (OMEMO preference not obligation, documented in README), decision-5 (commits unsigned, identity Vibe), decision-4 (push/PR gated on owner approval — approval granted, PR opened then merged by owner).
Verification on merged main @ cf45cc3 (repo .venv python): 134 tests passed (26 in tests/test_reactions.py), ruff clean. AC #1-#12 all checked.

CORRECTION RECORD (decision-19 accepted; OpenCode PR #15 comment 1690 corrections on branch port/xep-0461-threads, commits 062d697 + 7a17bfc + r12 fix): the passages above stating that XEP-0444 reaction stanzas are sent PLAINTEXT on OMEMO targets (the OWNER RULING paragraph, the PR-draft bullet Reaction stanzas sent as plaintext, the review-record lines Outbound plaintext decision stands, and the FINAL NOTES Decisions applied line citing decision-6) are SUPERSEDED. Per decision-19 (which partially replaces decision-6 items 1-2): reactions (XEP-0444) on an OMEMO-protected target are REFUSED fail-closed — no plaintext stanza on the wire, explicit client warning, no silent local or remote change, reception of following messages unaffected. Editions (XEP-0308) remain OMEMO-encrypted or refused. Reception-side handling is unchanged.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
XEP-0444 message reactions ported from the fastfinge lineage and merged to main via PR #1 (squash cf45cc3). Delivered: outbound reactions via Hermes processing hooks (eyes ack on start, check/cross on complete, CANCELLED retracts), xep_0444 plugin registration, XMPP_REACTIONS env var (default true), message_id propagation, plaintext reaction stanzas per decision-6 with README documentation per decision-7. All 6 review blockers (B1-B6) and 2 final review points (P1/P2) from 3 OpenCode review rounds resolved and review-approved (final favorable comment 1594). Verified on merged main: 134 tests passed (26 new in tests/test_reactions.py), ruff clean. Follow-ups already tracked as separate tasks: TASK-28, TASK-29, TASK-30, TASK-31.
<!-- SECTION:FINAL_SUMMARY:END -->
