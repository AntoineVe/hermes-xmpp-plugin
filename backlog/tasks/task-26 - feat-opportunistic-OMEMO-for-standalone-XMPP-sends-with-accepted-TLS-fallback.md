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
Hermes send and other out-of-process callers use standalone_sender_fn. The current _standalone_send creates a bare ClientXMPP, never configures xep_0384 and sends msg.body, so standalone delivery is TLS-only even when XMPP_OMEMO_ENABLED=true. Antoine explicitly accepted this plaintext fallback on 2026-12-20 because the stanza travels over strong TLS. Goal: add opportunistic OMEMO for standalone DMs when feasible, while preserving and documenting the accepted TLS-only fallback. This is an enhancement, not a fail-closed security bug. The live gateway DM path remains fail-closed per decision-1; this task must document the standalone exception and avoid concurrent OMEMO store or ratchet corruption.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Standalone DM sends initialize OMEMO when enabled and produce an encrypted stanza when valid recipient bundles are available.
- [ ] #2 On OMEMO setup or encryption failure, the accepted TLS-only fallback remains allowed, is logged, and is documented as transport encryption only rather than E2EE; delivery must not claim OMEMO success.
- [ ] #3 decision-1 is amended to distinguish live gateway DM fail-closed behavior from the explicitly accepted standalone TLS fallback; the MUC policy is unchanged.
- [ ] #4 The storage and concurrency design prevents OMEMO store corruption or ratchet divergence when the live gateway and a standalone sender coexist; tests cover the chosen design.
- [ ] #5 Tests prove encrypted output for valid bundles and explicit fallback behavior on errors; the existing pytest suite and ruff stay clean.
- [ ] #6 Nothing is pushed, no PR is opened and nothing is deployed without explicit approval of AntoineVe.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Evidence: the CLI test displayed Message non chiffré on Conversations and a red open padlock on Gajim. The live gateway round trip from Conversations was encrypted in both directions (gateway log encrypted=True at 15:46:27 and 15:47:40, user-confirmed). Deployed adapter.py:2455-2487 and local adapter.py:2513-2545 contain the same bare-client implementation. Do not naively share the live OMEMO store between concurrent processes; choose and test a storage and concurrency design. No push, PR or deployment without explicit AntoineVe approval.
<!-- SECTION:NOTES:END -->
