---
id: TASK-26
title: 'feat: opportunistic OMEMO for standalone XMPP sends with accepted TLS fallback'
status: In Progress
assignee: []
created_date: '2026-12-20T14:49:00Z'
updated_date: '2026-12-23T20:45:51Z'
field_updated_at:
  status: '2026-12-23T20:45:51.398Z'
labels:
  - omemo
  - standalone
  - tls
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/28
decisions:
  - decision-23
priority: low
type: enhancement
ordinal: 18000
workflow_history:
  - at: '2026-12-23T20:45:51Z'
    from: To Do
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Hermes send and other out-of-process callers use standalone_sender_fn. The current _standalone_send creates a bare ClientXMPP, never configures xep_0384 and sends msg.body, so standalone delivery is TLS-only even when XMPP_OMEMO_ENABLED=true. Antoine explicitly accepted this plaintext fallback on 2026-12-20 because the stanza travels over strong TLS. Goal: add opportunistic OMEMO for standalone DMs when feasible, while preserving and documenting the accepted TLS-only fallback. This is an enhancement, not a fail-closed security bug.

Ticket: https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/28

Governing framework: decision-1 (live gateway DM path stays fail-closed, decision not modified), decision-7 (TLS transport always encrypted), decision-19, and decision-23, accepted on 2026-12-23 with its addendum to decision-1 and decision-25 (room_plaintext), which carries the standalone exception. The MUC policy is unchanged. The implementation is merged via PR #37 (release 2.2.0, tag v2.2.0); per decision-26, live validation runs only on the release.

Storage design (decided, no separate spike): dedicated OMEMO store for the standalone sender, with its own identity/device and a distinct file under plugin_data_dir("xmpp-platform"), never shared with the gateway; inter-process protection via fcntl.flock around load/modify/save for concurrent standalone sends.

Trade-offs to document: a second OMEMO device visible to correspondents, and ratchets not shared with the gateway.

Required validations: real decryption by a real correspondent (for example Conversations/Gajim) in live conditions with evidence recorded on the correspondent side, not only local tests; per decision-26, this live validation runs only on the release (2.2.0); profile isolation, the standalone sender resolving its store via the active profile hermes-home (plugin_data_dir), tested with two profiles; explicit README deliverable covering the accepted TLS fallback, the visible second OMEMO device and default trust behavior, with a link to ticket #28.

Out of scope: modifying decision-1 or any accepted decision, sharing the store with the gateway, routing via the gateway, core Hermes changes, push/PR/deployment without explicit approval.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Standalone DM sends initialize OMEMO when enabled and produce an encrypted stanza when valid recipient bundles exist.
- [ ] #2 On OMEMO setup or encryption failure, the TLS-only fallback remains allowed, is logged, and is documented as transport encryption only, not E2EE; no OMEMO success claim.
- [ ] #3 decision-23, with its addendum to decision-1 (decision-1 unchanged), is recorded and accepted, distinguishing the live gateway fail-closed behavior from the standalone TLS-transport exception; the MUC policy is unchanged.
- [ ] #4 The dedicated standalone OMEMO store, with its own identity and an fcntl.flock inter-process lock around load/modify/save, prevents store corruption or ratchet divergence when gateway and standalone coexist; dedicated tests, including concurrent standalone sends.
- [ ] #5 Tests prove encrypted output for valid bundles and the explicit fallback; pytest and ruff stay green.
- [ ] #6 No push, PR or deployment without explicit approval from AntoineVe.
- [ ] #7 Real decryption validated by a real correspondent (for example Conversations/Gajim) in live conditions, with evidence recorded on the correspondent side, not only local tests (deferred to release 2.2.0 per decision-26: live validation runs only on release versions).
- [ ] #8 Profile isolation: the standalone sender resolves its store via the active profile hermes-home (plugin_data_dir), never a shared global path; test with two profiles.
- [ ] #9 Explicit README deliverable: accepted TLS fallback, visible second OMEMO device and default trust behavior, with a link to ticket #28.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Evidence: the CLI test displayed Message non chiffré on Conversations and a red open padlock on Gajim. The live gateway round trip from Conversations was encrypted in both directions (gateway log encrypted=True at 15:46:27 and 15:47:40, user-confirmed). Deployed adapter.py:2455-2487 and local adapter.py:2513-2545 contain the same bare-client implementation. Storage design is now decided (see Description): dedicated standalone OMEMO store under plugin_data_dir("xmpp-platform") with fcntl.flock around load/modify/save; never share the live OMEMO store between processes. decision-23 is accepted (2026-12-23) and the implementation is merged via PR #37 (release 2.2.0, tag v2.2.0). No push, PR or deployment without explicit AntoineVe approval.
<!-- SECTION:NOTES:END -->
