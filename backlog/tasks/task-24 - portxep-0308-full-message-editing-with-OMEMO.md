---
id: TASK-24
title: 'port(xep-0308): full message editing with OMEMO'
status: Done
assignee: []
created_date: '2026-12-20T14:09:00Z'
updated_date: '2026-12-20T23:34:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: medium
type: feature
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), port B4 of 4 FROM fastfinge INTO our lineage. What: implement XEP-0308 full message editing with OMEMO in hermes-xmpp-plugin. Source: read-only reference clone at /home/antoine/tmp/fastfinge-hermes-xmpp-plugin; file:line anchors in the reconciliation matrix (doc-1 / decision-2). Why: feature parity with upstream for message editing. Constraint: must respect decision-1 OMEMO policy (plaintext in MUC rooms by default, DM-only OMEMO, fail-closed opt-in via XMPP_ROOM_OMEMO). DRAFT — do not publish without owner approval. Preparation only: local branch + commits on our lineage, ready to push; no PR is opened without explicit approval of AntoineVe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Local branch port/xep-0308-editing exists on our lineage with the XEP-0308 editing implementation and its tests
- [x] #2 Test suite green on our lineage (hermes-xmpp-plugin)
- [x] #3 Editing behavior respects the decision-1 OMEMO policy in MUC rooms and DMs
- [x] #4 PR body drafted in the task notes
- [x] #5 Nothing pushed and no PR opened without explicit approval of AntoineVe — SATISFIED: push/PR were performed WITH explicit owner approval of AntoineVe (2026-12-20), so the criterion condition held
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PR #9 follow-up: strengthen the XML correction fixture and verify exactly one namespaced replace element targeting the original ID; clarify the adapter comment and simplify the redundant OMEMO condition without changing fail-closed behavior.

Correct the TASK-24 draft and label prepublication notes as historical; review and run the targeted tests, local suite and Ruff. Keep Git identity and publication out of scope.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation notes (port B4, TASK-24):
- Branch port/xep-0308-editing cut from main (dbae4e1). Commit 1: fba11c3 feat(adapter): reconcile XEP-0308 edit_message with OMEMO policy (trailer Ports fastfinge@314dde3). Commit 2: tests + these notes.
- Source: fastfinge@314dde3, XEP-0308 edit_message part ONLY. XEP-0424 delete_message deliberately NOT ported (TASK-23); edit_message has no dependency on it.
- Ported from fastfinge: the correction returns its FRESH stanza id in SendResult.message_id (hermes-agent chains edits via result.message_id in gateway/run_turn_progress.py; our baseline returned the replaced id, which broke every second edit); XEP-0380 EME hint on OMEMO-encrypted corrections; explicit set_to/set_from before encrypt_message (matching _send_text).
- Kept from our baseline: refusal of non-last-message corrections; manual stanza construction via the replace plugin interface with <replace/> re-attached after encrypt_message clears it; groupchat mtype for tracked MUC rooms; public edit_message(chat_id, message_id, content, *, finalize=False) signature unchanged.
- Decision-1 reconciliation on the edit seam: (1) room corrections now honor the XMPP_ROOM_OMEMO=true opt-in and fail closed on encryption error (previously silent plaintext in opted-in rooms); (2) OMEMO-active DM corrections fail closed when the OMEMO plugin is unavailable or encryption raises (previously force_omemo with no plugin fell through to a plaintext send); (3) plaintext-room corrections keep the once-per-room plaintext warning; (4) DM corrections mirror the _send_text encrypt-when-possible path.
- Test source discrepancy: fastfinge@eef531c tests/test_first_class_features.py contains NO XEP-0308 cases (its 13 tests cover XEP-0444/0004/0050/0461/0394/0447 only). The 9 new tests in tests/test_edit_corrections.py were written from the TASK-24 acceptance list in the repo harness style (test_muc_omemo.py / test_muc_extra.py fakes).
- Validation: .venv/bin/python -m pytest tests -q -> 143 passed (134 baseline + 9 new); ruff check . -> All checks passed.
- AC#5: nothing pushed, no PR opened; branch is local only.

Draft PR body (AC#4) — DRAFT, do not publish without explicit owner approval (AntoineVe):

Title: feat(adapter): XEP-0308 message editing with OMEMO policy (port B4 from fastfinge)

Summary:
Re-expresses the XEP-0308 Last Message Correction work from fastfinge@314dde3 on the AntoineVe lineage, reconciled with our existing edit_message baseline and the decision-1 OMEMO policy. Brings the edit seam to feature parity with upstream while keeping our fail-closed posture. XEP-0424 delete_message is explicitly out of scope (TASK-23).

Changes:
- adapter.py edit_message: the correction returns its fresh stanza id in SendResult.message_id so the gateway can chain edits (run_turn_progress stores result.message_id as the next edit target; the previous baseline returned the replaced id and broke every second edit).
- OMEMO-encrypted corrections re-attach the <replace/> element after encrypt_message() clears it and carry the XEP-0380 EME hint, matching _send_text; explicit set_to/set_from before encryption.
- Room corrections honor the XMPP_ROOM_OMEMO=true opt-in and fail closed on encryption error; OMEMO-active DM corrections fail closed when encryption fails or the plugin is unavailable — no silent plaintext fallback anywhere on the edit seam.
- Plaintext-room corrections stay plaintext groupchat stanzas with the once-per-room warning; non-last-message corrections are still refused so the gateway falls back to a fresh send.
- tests/test_edit_corrections.py: 9 new tests pinning the decision-1 policy on the edit seam (OMEMO DM encrypted + chained edit; DM fail-closed on encryption error and on missing plugin; plaintext room stays plaintext with no OMEMO attempt; opt-in room encrypted; opt-in room fail-closed; non-last refusal before any encryption).

Decision-1 compliance:
- OMEMO DM correction: encrypted via the same omemo.encrypt_message path as normal messages, fail-closed (test_correction_in_omemo_dm_is_encrypted, test_correction_in_omemo_dm_fails_closed_on_encryption_error, test_correction_in_omemo_dm_fails_closed_without_plugin).
- Plaintext MUC room correction: plaintext, zero OMEMO attempts (test_correction_in_plaintext_room_stays_plaintext).
- XMPP_ROOM_OMEMO=1 room correction: encrypted and fail-closed on error (test_correction_in_optin_room_is_encrypted, test_correction_in_optin_room_fails_closed).
- decision-6 unaffected (corrections carry a body); decision-7 unchanged (TLS mandatory, OMEMO a preference).

Test results: .venv/bin/python -m pytest tests -q -> 143 passed (134 baseline + 9 new); ruff check . -> clean.

Provenance: Ports fastfinge@314dde3 (re-expressed manually; histories disjoint per decision-4). Note: fastfinge@eef531c contained no XEP-0308 test cases, so the new tests were written from the TASK-24 acceptance list in the repo harness style.

Review fix round (static review of port/xep-0308-editing, findings F1-F5, all non-blocking):
- F1: implementation commit reworded — provenance trailer is now the colon-less literal 'Ports fastfinge@314dde3' per decision-4 and the cf45cc3 precedent (supersedes the colon form mentioned above).
- F2: test commit reworded — trailer is now 'Refs: fastfinge@314dde3' (tests written from the TASK-24 AC list, NOT ported; fastfinge@eef531c has zero XEP-0308 cases).
- F3/F4: tests/test_edit_corrections.py gains 2 tests (9 total): plugin-interface path with a dict-like stanza fake WITHOUT a .xml attribute (encrypted['replace'] / encrypted['eme']), fail-closed DM when encryption produces no stanza (_FakeOmemo encrypt_result='none', previously unused mode), plus double-emission guards (len(client.sent) == N) on the encrypted-DM and opt-in-room correction tests.
- F5: AC checkboxes reverted to [ ] — they are ticked by the orchestrator after review/merge, not self-certified. Status stays In Progress; implementation notes and drafted PR body kept.
- Validation after fixes: .venv/bin/python -m pytest tests -q -> 143 passed (134 baseline + 9 new); ruff check . -> clean. Branch still local-only, nothing pushed, no PR (AC#5).

Review fix round 2 (targeted PR #9 review, comment id 1622 by OpenCode; 2 blocking + 1 non-blocking), fixed on top of 2e1327a:

Blocking 1 — successive corrections target the ORIGINAL id (XEP-0308 §4): edit_message resolves the <replace/> target via the new _resolve_correction_target helper. The caller may pass the original id (what the hermes-agent gateway keeps across edits; run_turn_progress only replaces its stored id after a fresh SEND) or the previous correction fresh id (SendResult.message_id chaining); both resolve to the original id while the message is still the last-sent stanza of the chat. New per-chat state _correction_root / _correction_fresh_id, written only by edit_message; a fresh send implicitly invalidates the chain via _last_sent_id. Each correction stanza keeps a FRESH id returned in SendResult.message_id. Updated the chained-edit assertions in test_correction_in_omemo_dm_is_encrypted (original-id and fresh-id chaining both target the original id) and added test_successive_corrections_target_original_id (3 corrections with the same original id, fresh stanza id each time, _last_sent_id tracking consistent).

Blocking 2 — last-message check raced with interleaved sends: chose review option (b), re-validate the last-message state AFTER the OMEMO encryption await and BEFORE any emission or state update (also before the plaintext emission, which can follow an awaited failed encryption), aborting with the same "not the last message" refusal. No await between re-validation and state update keeps the critical section atomic; option (a) per-chat lock was rejected because it would also have to wrap _send_text and _send_media_stanza. Added test_correction_aborted_when_send_interleaves_during_encryption (gated fake OMEMO, interleaved fresh send during the encryption await: correction refused, nothing obsolete emitted, _last_sent_id reflects the newest message).

Non-blocking — outer-body leak / double-OMEMO: inspected the real slixmpp-omemo encrypt_message (xep_0384.py): it copies the stanza, clears the payload, sets a generic fallback body and appends <encrypted/>, so the correction text does NOT remain in the outer body. The _FakeOmemo encrypted mode now mirrors that (payload cleared, OMEMO_FALLBACK_BODY set, stanza id preserved) and the encrypted-correction tests assert the correction text is absent from the outer body.

Validation: .venv/bin/python -m pytest tests -q -> 145 passed (143 baseline + 2 new); ruff check . -> All checks passed. decision-1 behavior unchanged (all 9 original edit-seam tests still pass). Plain push to port/xep-0308-editing on top of 2e1327a; PR #9 NOT merged, main untouched. AC checkboxes stay [ ], status stays In Progress.

Review fix round 3 (targeted PR #9 review, comment id 1625 by OpenCode; 2 blocking), fixed on top of 134f42a:

Blocking 1 - fragmented sends raced corrections (_send_text): _send_text now records EACH chunk stanza id in _last_sent_id (and pops any open _correction_root/_correction_fresh_id chain) as soon as the chunk is created, BEFORE any await yields control, not only after the chunking loop. A correction targeting the pre-fragmentation message is refused (not the last message) once a newer chunk exists, even while the send is still mid-loop and even when the chunk loop errors right after queueing the first chunk. New tests: test_fragmented_send_invalidates_correction_mid_loop (fragmented send parked mid-loop via the new _ChunkGateOmemo fake; correction refused while chunk 1 exists but is not yet on the wire) and test_correction_refused_after_fragmented_send_fails_mid_loop (chunk loop errors after queueing chunk 1; id still recorded, correction refused at entry). (superseded by round 5, see below)

Blocking 2 - stale plaintext fallback (edit_message): the OMEMO requirement decided at entry could be stale at emission time. New _omemo_required helper; edit_message re-evaluates the requirement IMMEDIATELY BEFORE emission (same revalidation point as the last-message check) and refuses the plaintext fallback fail-closed (SendResult success=False, error set, nothing on the wire) if OMEMO was required at entry OR is required now - decision-1: no silent plaintext ever. A successful encryption still emits the correction encrypted (no over-refusal). New tests: test_correction_refused_when_dm_becomes_omemo_required_during_encryption (DM joins _omemo_chats during the parked encryption await, encryption produces no stanza, correction REFUSED, client.sent unchanged) and test_correction_encrypted_when_dm_becomes_omemo_required_during_encryption (inverse safe: requirement flips but encryption succeeds, emitted encrypted).

Validation: .venv/bin/python -m pytest tests -q gives 149 passed (145 baseline + 4 new); ruff check . gives All checks passed. The 3 refusal tests were verified RED against pre-fix code (temp copy under /tmp/vibe); the inverse-safe test passes pre- and post-fix by design. decision-1 intact (all 9 original edit-seam tests still pass). Plain push to port/xep-0308-editing on top of 134f42a; PR #9 NOT merged, main untouched. AC checkboxes stay [ ], status stays In Progress.

Review fix round 4 (targeted PR #9 review, reviewer r5 at 707936d; 4 non-blocking findings N1-N4), fixed on top of 707936d:

N1 - media sends raced corrections (_send_media_stanza): the stanza id is now recorded in _last_sent_id (and any open _correction_root/_correction_fresh_id chain popped) as soon as the stanza exists, BEFORE the encryption await yields control - mirroring _send_text. The id is assigned by the callers (send_voice / send_image_file) before _send_media_stanza is awaited and no await happens in between, so the recording is atomic with stanza creation; the two late post-send writes were removed. A correction targeting the pre-media message is refused ('not the last message') once the media stanza exists, even mid-flow and even when the send later fails. New tests: test_media_send_invalidates_correction_mid_flow (media send parked mid-flow via the new _MediaGateOmemo fake; correction refused while the stanza exists but is not yet on the wire, recorded last id reflects the media stanza) and test_correction_refused_after_media_send_fails_mid_flow (encryption raises right after queueing; id still recorded, correction refused at entry). Both verified RED against pre-fix code (temp copy under /tmp/vibe). (superseded by round 5, see below)

N2 - stale entry-time is_room at the revalidation point (edit_message): is_room is now recomputed at the pre-emission revalidation alongside _omemo_required (defensive - room tracking does not mutate mid-await today). Behavior unchanged in practice.

N3 - unreachable 'force_omemo or' disjunct in the pre-emission guard: kept with a one-line comment documenting that it records the entry-requirement case (the 'if force_omemo:' branch above already returned). Behavior identical; minimal diff.

N4 - worktree hygiene: AGENTS.md and backlog/docs/** NOT touched (handled separately by PR #10); the commit contains only adapter.py, tests/test_edit_corrections.py and this TASK-24 note.

Validation: .venv/bin/python -m pytest tests -q -> 151 passed (149 baseline + 2 new); ruff check . -> All checks passed. decision-1 intact (all 15 pre-existing edit tests still pass). Plain push to port/xep-0308-editing on top of 707936d; PR #9 NOT merged, main untouched. AC checkboxes stay [ ], status stays In Progress.

Review fix round 5 (PR #9 last blocking finding, owner message refs adapter.py:1157/1200/1429 - last-sent id at ENQUEUE, preserved on failure), fixed on top of b754950:

Blocking - last-sent id recorded at stanza CREATION instead of ENQUEUE: new _record_enqueued_id helper writes _last_sent_id (and pops any open _correction_root/_correction_fresh_id chain) ONLY after a successful send() - in _send_text after each per-chunk enqueue (encrypted and plaintext paths) and in _send_media_stanza after the encrypted or plaintext send. A send that fails before enqueueing (encryption error, send exception, mid-loop abort) now PRESERVES the previous valid id; a mid-loop failure leaves the id of the last chunk actually enqueued; two concurrent sends leave the id of the stanza enqueued LAST (ordering by enqueue, not creation). This supersedes the eager-at-creation recording of review comment 1625 / reviewer r5 N1: the correction chain is now invalidated when a newer stanza is actually ENQUEUED, not merely created - a correction of the previous message stays allowed while no newer stanza has been enqueued. edit_message's own post-emission state write is unchanged. Docstrings/comments updated accordingly (adapter.py __init__ state comments, _send_text, _send_media_stanza, test module pinned contract).

Tests: the 4 tests pinning the old eager semantics were updated to the enqueue-time semantics (renamed: test_fragmented_send_records_id_at_enqueue_not_creation, test_fragmented_send_failure_preserves_last_enqueued_id, test_media_send_records_id_at_enqueue_not_creation, test_media_send_failure_preserves_last_enqueued_id) and 2 added: test_concurrent_sends_record_last_enqueued_id (creation order A then B, enqueue order B then A -> recorded id is A's, the last enqueued) and test_send_failure_before_enqueue_preserves_last_id (send() raises before enqueue -> previous id preserved, correction of it still allowed). New fakes: _FirstSendGateOmemo, _MidLoopFailOmemo, _SendBoomStanza. All 6 verified RED against pre-fix adapter.py (temp copy under /tmp/vibe) and GREEN after the fix.

Validation: .venv/bin/python -m pytest tests -q -> 153 passed (151 baseline + 2 new); ruff check . -> No issues found. decision-1 intact (all pre-existing edit-seam tests still pass). Plain push to port/xep-0308-editing on top of b754950; PR #9 NOT merged, main untouched. AC checkboxes stay [ ], status stays In Progress.

Review fix round 6 (targeted PR #9 review, reviewer r7 at 4d16ef9; 5 non-blocking findings F1-F5), fixed on top of 4d16ef9:

F1 - adapter.py _record_enqueued_id: the stanza parameter is now annotated stanza: Any (deliberate: production call sites pass slixmpp Message stanzas, but the helper only relies on the mapping interface for the id lookup and test fakes pass dict-like stanzas without the full Message interface).

F2 - adapter.py _record_enqueued_id: when an enqueued stanza carries no id (previously a silent no-op), a logger.debug now makes it observable; behavior otherwise unchanged.

F3 - adapter.py _send_media_stanza encrypted branch: SendResult.message_id now returns the encrypted stanza id, the SAME value recorded via _record_enqueued_id (previously returned the pre-encryption msg id); record/return symmetric with the plaintext branch. No behavior change in practice (slixmpp-omemo preserves stanza attributes).

F4 - this task file: the round-3 Blocking 1 and round-4 N1 narrative paragraphs that still describe the eager-at-creation recording now carry a (superseded by round 5, see below) cross-reference. Nothing else in the file changed.

F5 - tests/test_edit_corrections.py test_fragmented_send_records_id_at_enqueue_not_creation: the hard-coded len(client.sent) == 5 is now derived from adapter._WIRE_CHUNK_SIZE (frag_len = 4500; expected_chunks = math.ceil(frag_len / adapter._WIRE_CHUNK_SIZE); assertion expects 2 + expected_chunks, i.e. 1 initial + 1 correction + one stanza per wire chunk), equally strict.

Validation: .venv/bin/python -m pytest tests -q -> 153 passed; ruff check . -> All checks passed. decision-1 intact (all 19 edit-seam tests pass). Plain push to port/xep-0308-editing on top of 4d16ef9; PR #9 NOT merged, main untouched. AC checkboxes stay [ ], status stays In Progress.

Authoritative clarification (append-only; historical text preserved): this note supersedes the inaccurate draft passages flagged in review.

- Publication: the earlier "DRAFT — do not publish" and local-only / nothing-pushed / no-PR statements describe the prepublication state. Canonical Gitea PR #9 is published and open. The historical passages are not current instructions to publish or merge.
- Correction IDs: Hermes keeps the original message handle across edits. The <replace/> element targets the original message ID. The returned SendResult.message_id is the fresh correction stanza ID, not the handle Hermes uses for the next edit. The adapter also accepts the latest correction ID when applicable and still resolves it to the original target.
- Fallback: a caller making a fresh send after a stale-target refusal is distinct from the adapter falling back to plaintext. The adapter does not fall back to plaintext if OMEMO was required at entry or before emission; fallback is limited to optional contexts allowed by the existing policy.

CLOSURE (TASK-24 terminé): merged via PR #9 (Gitea merge commit 95f6fae on main, branch port/xep-0308-editing, 7 commits + 2 parallel commits 9579da9/1fe7174 included in the merge). Suite 153 passed / ruff clean at merge head. Review rounds r1-r8 APPROVED with zero remaining findings; verifier VERIFIED. decision-1 OMEMO policy enforced on the edit seam. AC#5 satisfied: push/PR performed WITH explicit owner approval of AntoineVe (2026-12-20).
<!-- SECTION:NOTES:END -->
