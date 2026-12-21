---
id: TASK-22
title: 'port(xep-0461): threaded replies'
status: Done
assignee: []
created_date: '2026-12-20T14:09:00Z'
updated_date: '2026-12-21T21:38:49Z'
field_updated_at:
  status: '2026-12-21T21:38:49.525Z'
  content: '2026-12-21T21:38:49.526Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: medium
type: feature
ordinal: 6000
workflow_history:
  - at: '2026-12-21T10:15:46Z'
    from: To Do
    status: In Progress
  - at: '2026-12-21T21:38:49Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), port B2 of 4 FROM fastfinge INTO our lineage. What: implement XEP-0461 threaded replies in hermes-xmpp-plugin. Source: read-only reference clone at /home/antoine/tmp/fastfinge-hermes-xmpp-plugin; file:line anchors in the reconciliation matrix (doc-1 / decision-2). Why: feature parity with upstream for reply threading. DRAFT — do not publish without owner approval. Preparation only: local branch + commits on our lineage, ready to push; no PR is opened without explicit approval of AntoineVe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Local branch port/xep-0461-threads exists on our lineage with the XEP-0461 threaded replies implementation and its tests
- [x] #2 Test suite green on our lineage (hermes-xmpp-plugin)
- [x] #3 PR body drafted in the task notes
- [x] #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation Notes — PR body draft (AC#3). Merge remains gated on explicit approval of AntoineVe (decision-4; owner instruction for this delivery: NO merge into main). Branch port/xep-0461-threads: commits bcf890f (implementation, trailer: Ports fastfinge@7e627d9) + 771e479 (tests, trailer: Refs: fastfinge@eef531c) + 8cf66fc (orchestrator ruling follow-up: inbound reply_to_text = quoted fallback text) + f055745 (review r1 findings) + 5225cd5 (review r2 F1+F2), parent main bb5526f. 194 tests passed (17 new in tests/test_xep_0461_threads.py), ruff check clean.

STATUS RECORD (review r3 refresh): PR #15 OPEN on Gitea — https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/15 (branch port/xep-0461-threads). At review iteration 3, local_head == remote_head == 5225cd5 (pushed by the orchestrator; confirmed via git ls-remote gitea refs/heads/port/xep-0461-threads). Each pushed commit is commented on the PR (bcf890f, 771e479, 8cf66fc, f055745, 5225cd5). NO MERGE — owner instruction: deliver without merging into main.

RULING RECORD (orchestrator follow-up on the TASK-22 report): inbound reply_to_text semantics changed from strip_fallback_content() (fastfinge@7e627d9 upstream slip: returns the body with the quote removed, i.e. the reply's own new text) to the validated body[start:end] shared fallback span — the QUOTED text of the replied-to message (XEP-0428 fallback body), None when the sender sent no XEP-0428 fallback (no raw-body fallback). Per the hermes contract (gateway/platforms/event.py: reply_to_text = text of the replied-to message) and run_inbound.py (renders a Replying-to pointer). Implemented in commit 8cf66fc; not ported bug-for-bug per decision-2 (we adapt).

REVIEW R1 RECORD (reviewer-t22-r1, 0 blocking / 10 non-blocking, verifier VERIFIED): all 10 findings fixed in commit f055745 — provenance cites (aesgcm guard = fastfinge@f5f25fc, verified via git log -G; upstream eef531c test characterization corrected), README precision (raw untrimmed fallback region; plugin-unavailable inbound degradation; decision-6/17 misattribution removed), room coverage (outbound groupchat + inbound groupchat tests), dedupe (_make_reply_stanza helper, dead hasattr guard dropped), fake make_reply delegation, and the known-duplication note.

REVIEW R2 RECORD (reviewer-t22-r2, 0 blocking / 3 non-blocking, verifier VERIFIED at f055745): F1 — residual decision-6/17 citations removed (adapter.py inbound comment, test module docstring, wire-form test docstring), restated as plain XEP-0461 facts (Reply.interfaces == id/to); F2 — groupchat sends now OMIT the optional reply to author hint (probed against .venv slixmpp 1.18: setting the interface to empty removes the attribute), DMs keep the conversation-JID hint; room/DM tests updated + new real-slixmpp offline pin; README sentence added; F3 — notes refresh. All fixed in commit 5225cd5.

REVIEW R3 RECORD (reviewer-t22-r3 at 5225cd5, 0 blocking / 4 non-blocking, verifier VERIFIED at 5225cd5 — 194 passed, ruff clean, wire-form probe ALL_PASS): ZERO code findings in the 3 changed files. The 4 findings were documentation-only staleness: the LIVE PR #15 body (outbound bullet still cited decision-6/17 and missed the r2 to-hint rule; test plan still said 14 tests/191 passed; provenance still claimed upstream has no outbound 0461 test; inbound bullet missing the raw-untrimmed precision; Status paragraph in French) and this notes file (stale local-only statements). Fixed by the orchestrator directly at r3: PR #15 body rewritten in full (English, consistent, head 5225cd5, 17 tests/194 passed, trailer convention, to-hint rule) and these notes refreshed — no code change, so no new commit.

REVIEW R4-R7 RECORD (OpenCode comment 1682, 2026-12-21, on PR #15): comment 1682 raised 2 blocking findings — F1 groupchat replies must use the room-assigned id of the quoted message (full path reception→send); F2 a quote tied to an encrypted message can leak a key to the model — use only decrypted+verified content or no quote — plus 2 non-blocking doc items (DM author hint may be wrong with several devices; document that the model sees the quote twice). Architect ruling recorded as decision-18 (status proposed, file backlog/decisions/XEP-0461-...-F1-F2.md): F1 = event.reply_anchor_override = room-assigned XEP-0359 stanza-id or "" when absent (groupchat only; DMs unchanged; event.message_id unchanged); F2 = reply context extracted from the decrypted stanza iff OMEMO decryption succeeded, wire stanza otherwise, never mixed; aesgcm guard scans reply_to_text itself. Implemented in commits 335e204 (code+tests+README, 10 new tests) and e963fd1 (docstring fix from review r4). Suite: 204 passed (27 in tests/test_xep_0461_threads.py), ruff clean. Reviews: r4 = 0 blocking / 2 non-blocking (stale aesgcm docstring in tests; stale PR body) → fixed by e963fd1 + PR body rewrite; r5 = APPROVED 0/0 but flagged commit identity → commits re-authored to owner identity + Co-Authored-By: Vibe (decision-11), trees identical; r6 = APPROVED 0/0 + verifier VERIFIED on e963fd1 (204 passed, ruff clean, 3-file diff); r7 final = APPROVED 0 blocking / 0 non-blocking on effective pair base 131c501 / head e963fd1 incl. live PR body. Pushed fast-forward 5225cd5..e963fd1 to gitea port/xep-0461-threads (goal-authorized push). PR #15 body rewritten in clear synthetic French (style rule on main 131c501). One synthesis comment posted: issuecomment-1685. NOT merged (goal forbids merge; owner call). decision-18 remains proposed (owner acceptance pending).

REVIEW R8-R9 RECORD (reviews r8 and r9 on PR #15, 2026-12-21): OpenCode comment 1686 (2026-12-21T14:23:45) was treated — its two remaining blocking points fixed in commit 421065c (OMEMO quote only from a TRUSTED device; aesgcm keys redacted from model-facing text incl. download failure) and commit 32bee36 (r8 findings: log redaction, pinned contract, case-insensitive redaction). Suite 212 passed (35 tests in tests/test_xep_0461_threads.py), ruff clean. Reviews r8 = 0 blocking / 3 non-blocking (doc) and r9 = 0 blocking / 5 non-blocking (doc), all findings fixed in this pass. Verifier VERIFIED at 32bee36. decision-18 status per CLI: accepted. NO MERGE.

REVIEW R10 RECORD (review r10 on PR #15): r10 = APPROVED, 0 blocking / 0 non-blocking on the PR diff (adapter.py, tests/test_xep_0461_threads.py, README.md) at head d1975cd; verifier VERIFIED at d1975cd (212 passed, ruff clean, 3-file diff, decision-11 identity); OpenCode 1686 fully treated (TRUSTED-only quote origin; aesgcm keys redacted from model text in all cases incl. download failure and case variants); the single r10 non-blocking was this notes file itself (now refreshed). NO MERGE.

PROVENANCE CONVENTION RECORD (review r1 finding 9): test-only commits on port branches carry the trailer Refs: fastfinge@<sha> (precedent: 2e1327a on main for TASK-24), while implementation commits carry Ports: fastfinge@<sha> per decision-4. Audit reading: git log --grep=Ports fastfinge lists implementation commits; git log --grep=Refs: fastfinge lists test-only commits. No history rewritten.

KNOWN DUPLICATION (review r1 finding 10, documented in README too): the XEP-0428 fallback quote stays inside the event text (pre-existing body handling), so the model sees the quoted message twice — inline with > markers in the message text and in the gateway Replying-to pointer. No behavior change in this port; possible follow-up: strip the fallback from the event text.

--- PR DRAFT ---
Title: feat(xep-0461): port threaded replies from the fastfinge lineage
Target: main on git.antoineve.me/AntoineVe/hermes-xmpp-plugin
Source: port/xep-0461-threads (PR #15)

Body: identical to the live PR #15 body (rewritten in clear synthetic French at e963fd1 per the style rule on main 131c501; see that PR for the current text).

## Status
PR #15 OPEN on Gitea: https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/15 (branch port/xep-0461-threads). PRE-REBASE HISTORICAL VALUE (superseded by the D20-REBASE RECORD below): at review r14 the head was dc5261f (polish on top of 634c285, which implemented OpenCode PR #15 comments 1701/1702/1703: W1 validated shared fallback span body[start:end] for quote extraction with overlap guard, omit-on-doubt; W2 target/chain-scoped OMEMO protection for edits (XEP-0308) and retractions (XEP-0424) incl. after corrections; W3 thread-break instead of a cleartext <reply/> to an OMEMO-received message) with suite 241 tests passed, ruff clean, reviewer r14 APPROVED 0 blocking, verifier r14 VERIFIED. CURRENT STATE after the d20 rebase: head 214938d on branch fix/pr15-decision-20-followups — base c122db3 (new main, including the PR #15 merge 1df6a39 and the PR #19 merge c122db3) with follow-up commits 78d2187 / 722b2a1 / b262d75 / 214938d (the pre-rebase SHAs 4b98e04 / 72f8165 are superseded by the rebase); suite 303 tests passed, ruff clean. NO MERGE — owner instruction: deliver without merging into main; merge remains the owner's call.
--- END PR DRAFT ---

REVIEW R11/R12 RECORD (OpenCode comment 1690 on PR #15; corrections on branch port/xep-0461-threads): commit 062d697 implements OpenCode 1690 F1+F2 — OMEMO-payload stanzas never yield a quote because the slixmpp_omemo decrypt_message copy(stanza) keeps the wire <reply/>+<fallback/> unauthenticated, so the TrustLevel.TRUSTED quote gate is withdrawn (reply_to_text is never populated for OMEMO-payload stanzas); aesgcm URLs masked whole-token incl. IPv6 hosts, with a quote-overlap guard. Commits 7a17bfc + the r12 fix commit implement decision-19 fail-closed target-scoped reactions/retractions (XEP-0444/XEP-0424 on an OMEMO-protected target refused: no plaintext stanza, explicit warning, no silent change, reception unaffected; XEP-0308 editions remain OMEMO-encrypted or refused). Reviewer r11 verdict: 1 blocking, fixed in r12. Verifier VERIFIED 223 passed, ruff clean.

REVIEW R13 RECORD (OpenCode PR #15 comments 1701/1702/1703, implemented in commit 634c285): W1 — validated shared fallback span body[start:end] for quote extraction with overlap guard, omit-on-doubt; W2 — target/chain-scoped OMEMO protection for edits (XEP-0308) and retractions (XEP-0424), including after corrections; W3 — thread-break instead of a cleartext <reply/> to an OMEMO-received message. Suite: 239 tests passed, ruff clean. Reviewer APPROVED 0 blocking; verifier VERIFIED. NO MERGE — owner instruction: deliver without merging into main.

REVIEW R13-POLISH / R14 RECORD (polish commit dc5261f on top of 634c285: single _THREAD_BROKEN_OMEMO_WARNING constant, single hoisted source_body read, 2 new tests, README scoping): reviewer r14 APPROVED 0 blocking / 4 non-blocking doc-only; verifier r14 VERIFIED — 241 tests passed, ruff clean. NO MERGE — owner instruction.

REVIEW D20-REBASE RECORD (follow-up branch rebased onto new PR #15 head ad0c85c, OpenCode commits 6fb5b1c, 5d7979a, ad0c85c): only the aesgcm trailing-delimiter preservation + tests and the README decision-20 citation were ported as a new commit; the typed OMEMOActionRefusedError/callback idea from the Vibe follow-up branch was NOT ported per OpenCode PR #15 comment 1708 (do not port without agreement on the contract); suite 296+ tests passed at the new head ad0c85c; decision-20 was flipped to accepted after PR #15 merged into main as 1df6a39 (see decision-20); NO MERGE. Status head reference updated: dc5261f -> ad0c85c.

CLOSING NOTE (2026-12-21, planner on behalf of orchestrator): PR #15 merged into main as 1df6a39 (branch port/xep-0461-threads), follow-up PR #20 merged as f6d8ad2, decision-18/19/20 accepted, release v2.1.0 prepared in PR #22 (branch release/v2.1.0, runbook doc-4), NO further merge action pending from the harness — merge was the owner call and is done.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-21T11:04:00Z

---

Delivery per owner session goal (revision 1): code delivered on PR #15 (port/xep-0461-threads @ 5225cd5), every commit pushed and commented on the PR, NOT merged into main (merged=false, main still bb5526f). AC#4 satisfied with explicit owner approval given in that goal (push each commit to the PR with a comment; no merge). Review: 5 iterations (budget 15), final reviewer verdict APPROVED with zero findings (code + docs + PR comments); verifier VERIFIED at 5225cd5 (194 passed = 177 baseline + 17 new, ruff clean, slixmpp wire-form probe ALL_PASS). AC#1 branch+impl+tests ✔ (5 commits: bcf890f, 771e479, 8cf66fc, f055745, 5225cd5); AC#2 suite green ✔; AC#3 PR body in notes ✔ (kept identical to the live PR #15 body). Status stays In Progress: merge remains the owner's call.

---
<!-- COMMENTS:END -->
