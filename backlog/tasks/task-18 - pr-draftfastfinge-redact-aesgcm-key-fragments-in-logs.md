---
id: TASK-18
title: 'pr-draft(fastfinge): redact aesgcm key fragments in logs'
status: To Do
assignee: []
created_date: '2026-12-20T14:09:00Z'
labels:
  - reconciliation
  - pr-draft
dependencies: []
priority: high
type: task
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconciliation program per decision-2 (accepted 2026-12-20), PR A2 of 4 toward fastfinge/hermes-xmpp-plugin. What: port the _log_safe_url redaction so AES-GCM key fragments never appear in logs, as a targeted PR to fastfinge. Where: logging call sites in the fastfinge adapter (exact file:line anchors in the reconciliation matrix, doc-1 / decision-2; not extracted within this planning read budget). Why: key material leakage into logs is a critical non-structural security improvement from our lineage. DRAFT — do not publish without owner approval. Preparation only: local branch + commits, ready to push; no PR is opened without explicit approval of AntoineVe. Jingle calls package explicitly EXCLUDED.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Local branch pr-draft/redact-aesgcm-logs exists in the working clone targeting fastfinge/hermes-xmpp-plugin, carrying the log redaction change and its tests
- [ ] #2 Test suite green on the fastfinge target lineage
- [ ] #3 PR body drafted in the task notes
- [ ] #4 Nothing pushed and no PR opened without explicit approval of AntoineVe
<!-- AC:END -->
