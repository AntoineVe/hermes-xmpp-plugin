---
id: TASK-23
title: 'port(xep-0424): message retraction'
status: In Progress
assignee: []
created_date: '2026-12-20T14:09:00Z'
updated_date: '2026-12-21T00:21:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: medium
type: feature
ordinal: 7000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), port B3 of 4 FROM fastfinge INTO our lineage. What: implement XEP-0424 message retraction in hermes-xmpp-plugin. Source: read-only reference clone at /home/antoine/tmp/fastfinge-hermes-xmpp-plugin; file:line anchors in the reconciliation matrix (doc-1 / decision-2). Why: feature parity with upstream for message retraction. DRAFT — do not publish without owner approval. Preparation only: local branch + commits on our lineage, ready to push; no PR is opened without explicit approval of AntoineVe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Local branch port/xep-0424-retraction exists on our lineage with the XEP-0424 retraction implementation and its tests
- [ ] #2 Test suite green on our lineage (hermes-xmpp-plugin)
- [ ] #3 PR body drafted in the task notes
- [ ] #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation notes (port B3, branch port/xep-0424-retraction from main@8aebf89):
- Impl commit 78410d8 (adapter.py): xep_0424 registration (optional capability, xep_0444 pattern); delete_message(chat_id, message_id) -> bool matching the hermes-agent platform contract (gateway/platforms/base.py:2544) — refusal returns False with nothing on the wire (the mission envelope mentioned SendResult; the bool platform contract wins, callers leave the message).
- Refusal semantics: only ids this adapter sent are retractable, tracked per bare JID in _retractable_ids, filled ONLY at the post-enqueue recording points (_record_enqueued_id for sends, edit_message for correction fresh ids); unknown/foreign ids refused; a retracted id is discarded (double-emission guard).
- MUC: fastfinge@c04530e guard KEPT and documented — XEP-0424 section 5.1 requires the room-assigned XEP-0359 stanza-id; we capture room stanza-ids for INBOUND messages only (_room_assigned_stanza_id, reaction routes), never for our own reflected outbound stanzas, and _last_sent_id/_retractable_ids track client-generated ids only. Not safe per XEP-0424, so group retraction returns False until an outbound stanza-id mapping exists. DM retraction works fully.
- decision-6 scope FLAG: its enumeration names XEP-0444/0333 explicitly, but item 2 states the general rule (decision-1 fail-closed covers message BODIES only; body-less signaling stanzas are outside its perimeter) and its rejected alternatives refuse both SCE encryption (unimplemented in slixmpp-omemo) and blocking body-less stanzas in OMEMO sessions. Applied to XEP-0424: the retraction is body-less, sent PLAINTEXT even on OMEMO-active DMs, zero encrypt calls, pinned by test. Stricter reading considered and rejected: extending fail-closed to body-less stanzas would make retraction impossible in OMEMO DMs (encrypt_message returns None for them). Owner to confirm or extend the decision-6 wording to name XEP-0424.
- Namespace FLAG: the mission envelope said urn:xmpp:message-retract:0; the installed slixmpp implements the FINAL XEP-0424 namespace urn:xmpp:message-retract:1 (slixmpp/plugins/xep_0424/stanza.py). Tests pin :1 and assert it against the installed library constant plus a real offline stanza serialization. Owner to confirm.
- fastfinge@d8390a7 has NO XEP-0424 tests (re-grep verified; only XEP-0346 jingle-message retracts in calls_engine) — 10 tests written from the TASK-23 acceptance list in our harness style (tests/test_retraction.py, fakes modeled on test_edit_corrections.py).
- Validation: .venv/bin/python -m pytest tests -q -> 163 passed (baseline 153 + 10 new); ruff check . -> clean.
- AC#4 respected: nothing pushed, no PR opened, main untouched.

Drafted PR body (AC#3) — DO NOT publish without explicit owner approval (AntoineVe):

## Summary
Port XEP-0424 message retraction (delete_message) from the fastfinge lineage — port B3 of the reconciliation program (decision-2), re-expressed on our lineage (disjoint histories, decision-4; trailer: Ports fastfinge@314dde3, fastfinge@c04530e).

## Changes
- adapter.py: xep_0424 plugin registration (optional capability, same pattern as xep_0444); new delete_message(chat_id, message_id) -> bool matching the hermes-agent platform contract (gateway/platforms/base.py).
- DM retraction emits exactly one body-less stanza: mtype=chat, fresh stanza id, one retract element in namespace urn:xmpp:message-retract:1 targeting the sent id, best-effort XEP-0428 store hint (like slixmpp send_retraction).
- Refusal semantics: only messages this adapter sent are retractable (per-chat _retractable_ids filled at post-enqueue recording points); unknown or foreign ids are refused with nothing on the wire; a retracted id is discarded so duplicate calls emit nothing.
- MUC: returns False (fastfinge@c04530e guard kept) — room retraction requires the room-assigned XEP-0359 stanza-id (XEP-0424 section 5.1), which we do not track for outbound stanzas yet.
- OMEMO (decision-6 / decision-1): the body-less retraction is sent plaintext even on OMEMO-active DMs (zero encrypt calls; decision-1 fail-closed covers bodies only).
- State hygiene: retracting the last-sent id clears _last_sent_id and the XEP-0308 correction chain (a following edit is refused and the gateway falls back to a fresh send); the retraction stanza never becomes the last-sent id, so it cannot break a following edit chain.

## Tests
10 new tests in tests/test_retraction.py (fastfinge has no XEP-0424 tests — written from the TASK-23 acceptance list in our harness style). Full suite: 163 passed (baseline 153). ruff clean.

## Flags for owner review
1. decision-6 enumeration names XEP-0444/0333; its rationale covers body-less signaling stanzas generally — confirm or extend the wording to name XEP-0424.
2. Wire namespace is urn:xmpp:message-retract:1 (final XEP-0424, installed slixmpp), not ...:0 (pre-final draft) as the task envelope stated.
3. MUC retraction is intentionally unsupported until an outbound room stanza-id mapping exists.

## Provenance
Ports fastfinge@314dde3, fastfinge@c04530e

Review fix round 1 (reviewer task23 findings F2-F5, non-blocking; F1 handled separately as decision-17 by the tech-writer): F2 README documentes XEP-0424 (supported-XEP list + clause in the OMEMO-in-rooms area mirroring the delete_message docstring: body-less retraction stanza sent plaintext even on OMEMO-active DMs per decision-6, DM-only — MUC retraction refused pending room stanza-id mapping, fastfinge@c04530e). F3 relabeled the <store/> hint citations from XEP-0428 to XEP-0334 Message Processing Hints (urn:xmpp:hints) in adapter.py (delete_message comment) and tests/test_retraction.py (4 sites) — no behavior change; the XEP-0428 mentions at adapter.py:1435/1453 are the legitimate aesgcm media fallback indication and were left untouched. F4 pinned two edge cases with new tests: (a) send() raising BEFORE _record_enqueued_id leaves the id absent from _retractable_ids so delete_message refuses it with nothing on the wire; (b) the retraction stanza's own send() raising inside delete_message returns False AND keeps the id retractable (retry allowed). F5 bounded _retractable_ids growth: per-chat deque(maxlen=_RETRACTABLE_IDS_CAP=50) via the new single fill point _record_retractable_id (used by _record_enqueued_id and edit_message); oldest id evicted on insert, recent ids stay retractable, evicted ids refused like unknown ids; disconnect-pruning considered and rejected (pre-reconnect ids remain valid wire targets). New test: after CAP+1 sends the oldest id is refused and the newest still retractable. Validation: .venv/bin/python -m pytest tests -q -> 166 passed (163 baseline + 3 new); ruff check . -> clean. Committed on top of 8a2a4e0 on port/xep-0424-retraction; NOT pushed, no PR, main untouched (AC#4). ACs stay unchecked, status stays In Progress.

Review fix round 2 (PR #12 review comment 1649, OpenCode; 3 blocking + 1 doc non-blocking). B1: delete_message now emits the ORIGINAL message id per XEP-0424 section 5 — a correction fresh id resolves to its chain root via the new per-id _correction_root_of mapping (written by edit_message at its post-enqueue recording point; pruned on window eviction in _record_retractable_id and on retraction), so resolution survives a newer send that pops the singleton _correction_root/_correction_fresh_id; the test test_correction_fresh_id_is_retractable was updated (it pinned the wrong fresh id) and now pins the emitted value on the wire. B2: on success ALL ids associated with the retracted message (the original AND every correction fresh id resolving to it) are discarded from _retractable_ids and only that message chain is closed (_last_sent_id/_correction_root/_correction_fresh_id cleared when they belong to the retracted message; other chains stay intact); on failure everything is preserved. B3: new _session_ready() gate replaces the client-presence check — requires the adapter connected state (is_connected) AND the session_start event for the current client AND the slixmpp _session_started flag when exposed (slixmpp XMLStream.send parks stanzas in __queued_stanzas until session_start; on a client that a reconnect replaces, a parked retraction would be lost while delete_message returned True); the refusal returns False WITHOUT consuming the id (it stays in _retractable_ids for the retry). Doc: delete_message docstring and README OMEMO clause now cite decision-17 (accepted, addendum to decision-6) and drop the pending-owner-confirmation wording. Tests: 6 new in tests/test_retraction.py (correction fresh id after newer send emits original; original after newer unrelated send emits original with the newer chain intact; retract original invalidates correction ids and edit is refused; failed retraction preserves the full chain; not-ready refusal keeps the id retractable then retry succeeds; mid-reconnect refusal preserves the id then retry succeeds). Validation: .venv/bin/python -m pytest tests -q -> 172 passed (166 baseline + 6 new), 0 skipped; ruff check . -> clean. Committed on top of 33971d4 on port/xep-0424-retraction; NOT pushed, no PR merge, main untouched (AC#4). ACs stay unchecked, status stays In Progress.
<!-- SECTION:NOTES:END -->
