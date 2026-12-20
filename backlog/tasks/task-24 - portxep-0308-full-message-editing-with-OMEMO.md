---
id: TASK-24
title: 'port(xep-0308): full message editing with OMEMO'
status: In Progress
assignee: []
created_date: '2026-12-20T14:09:00Z'
updated_date: '2026-12-20T21:29:00Z'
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
- [ ] #1 Local branch port/xep-0308-editing exists on our lineage with the XEP-0308 editing implementation and its tests
- [ ] #2 Test suite green on our lineage (hermes-xmpp-plugin)
- [ ] #3 Editing behavior respects the decision-1 OMEMO policy in MUC rooms and DMs
- [ ] #4 PR body drafted in the task notes
- [ ] #5 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->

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
<!-- SECTION:NOTES:END -->
