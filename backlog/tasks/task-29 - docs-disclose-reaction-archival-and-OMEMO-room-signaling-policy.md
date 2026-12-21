---
id: TASK-29
title: 'docs: disclose reaction archival and OMEMO room signaling policy'
status: To Do
assignee: []
created_date: '2026-12-20T16:03:00Z'
updated_date: '2026-12-21T16:01:16Z'
field_updated_at:
  content: '2026-12-21T16:01:16.510Z'
labels:
  - docs
  - chore
dependencies:
  - TASK-21
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/1
documentation:
  - >-
    backlog/docs/doc-1 -
    Diagnostic-conformite-plugin-XMPP-vs-Hermes-Agent-v1.0.7.md
priority: medium
type: docs
ordinal: 21000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Two related deferred, non-blocking Gitea PR #1 findings concern user-facing descriptions of signaling on OMEMO-protected targets: servers may archive plaintext signaling, and the room OMEMO policy must distinguish message bodies from body-less signaling. Keep this documentation-only, consistent with decision-1, decision-19 and decision-7 (decision-19 partially replaces decision-6 items 1-2 and decision-17 §1: reactions XEP-0444 and retractions XEP-0424 on an OMEMO-protected target are refused fail-closed, not sent plaintext).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 #1 README and plugin manifest disclose that servers may archive plaintext reaction or marker signaling and do not imply a no-store hint guarantees non-archival.
- [ ] #2 #2 README and manifest state that reactions (XEP-0444) and retractions (XEP-0424) on an OMEMO-protected target are refused fail-closed per decision-19 (no plaintext stanza, explicit warning, no silent change), while genuinely plaintext message bodies remain covered by decision-1/decision-7.
- [ ] #3 #3 README explains the OMEMO preference and TLS-versus-end-to-end distinction consistently with decision-7; no behavior or decision record is changed.
<!-- AC:END -->
