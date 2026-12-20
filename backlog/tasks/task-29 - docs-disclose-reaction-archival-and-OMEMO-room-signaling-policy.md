---
id: TASK-29
title: 'docs: disclose reaction archival and OMEMO room signaling policy'
status: To Do
assignee: []
created_date: '2026-12-20T16:03:00Z'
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
Two related deferred, non-blocking Gitea PR #1 findings concern user-facing descriptions of plaintext signaling: servers may archive it, and the room OMEMO policy needs to distinguish message bodies from body-less signaling. Keep this documentation-only, consistent with decision-1, decision-6 and decision-7.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 README and plugin manifest disclose that servers may archive plaintext reaction or marker signaling and do not imply a no-store hint guarantees non-archival.
- [ ] #2 README and manifest make clear that reactions and markers remain plaintext even in XMPP_ROOM_OMEMO=true rooms while the applicable fail-closed policy covers message bodies.
- [ ] #3 README explains the OMEMO preference and TLS-versus-end-to-end distinction consistently with decision-7; no behavior or decision record is changed.
<!-- AC:END -->
