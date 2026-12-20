---
id: TASK-23
title: 'port(xep-0424): message retraction'
status: In Progress
assignee: []
created_date: '2026-12-20T14:09:00Z'
updated_date: '2026-12-20T23:48:00Z'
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
<!-- SECTION:NOTES:END -->
