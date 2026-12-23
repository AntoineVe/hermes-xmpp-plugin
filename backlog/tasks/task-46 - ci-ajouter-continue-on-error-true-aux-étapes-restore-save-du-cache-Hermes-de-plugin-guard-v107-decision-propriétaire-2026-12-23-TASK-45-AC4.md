---
id: TASK-46
title: >-
  ci: ajouter continue-on-error: true aux étapes restore/save du cache Hermes de
  plugin-guard-v107 (decision propriétaire 2026-12-23, TASK-45 AC#4)
status: Done
assignee: []
created_date: '2026-12-23T15:59:16Z'
updated_date: '2026-12-23T16:15:47Z'
field_updated_at:
  status: '2026-12-23T16:06:21.891Z'
  content: '2026-12-23T16:15:47.412Z'
labels:
  - ci
  - infra
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/32
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/30
  - >-
    backlog/tasks/task-45 -
    ci-verify-actions-cache-live-behaviour-on-first-real-run-of-plugin-guard-v107-PR-32-ticket-30.md
documentation:
  - doc-3
decisions:
  - decision-2
  - decision-8
  - decision-24
priority: medium
type: task
ordinal: 35000
workflow_history:
  - at: '2026-12-23T15:59:17Z'
    status: To Do
  - at: '2026-12-23T16:06:16Z'
    from: To Do
    status: In Progress
  - at: '2026-12-23T16:06:20Z'
    checked: {ac: [1, 2, 3, 4]}
  - at: '2026-12-23T16:06:21Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implementation of the owner decision of 2026-12-23 (owner AntoineVe, explicit, recorded in TASK-45 AC#4): add continue-on-error: true on the Hermes cache restore/save steps of CI job plugin-guard-v107 so a cache outage cannot gate the job. Source: PR #32 (merged on main @ afd58d1), ticket #30, TASK-45. The pristine cache semantics are formalized in a separate decision record (proposed, handled by @tech-writer — not in this task scope). Open point NOT covered by the decision as formulated: same treatment for the "Cache uv wheels" step (actions/cache@v4) — to settle with the owner during the PR, do not assume it. Tranché par le propriétaire le 2026-12-23 : l'étape Cache uv wheels est incluse dans le même PR (continue-on-error: true).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Dedicated branch + PR on the canonical Gitea repo (main is protected, PR-only — no direct push to main).
- [x] #2 continue-on-error: true added on the steps "Cache uv wheels", "Restore pristine Hermes Agent v1.0.7 install tree" and "Save pristine Hermes Agent v1.0.7 install tree" (owner extension of 2026-12-23: the "Cache uv wheels" step is also included) in BOTH .gitea/workflows/ci.yml and .github/workflows/ci.yml, kept byte-identical (decision-2).
- [x] #3 Targeted review (@reviewer) and verification (@verifier) per doc-3 before any merge.
- [x] #4 Open question settled with the owner during that PR: same treatment for the "Cache uv wheels" step (actions/cache@v4) — NOT covered by the decision as formulated, do not assume it.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation evidence (2026-12-23): branch fix/ci-cache-continue-on-error in worktree .worktrees/ci-cache-continue-on-error, commit a7756ad2aefd1a3d2a3f5a1be619429b81b75f4c on top of base afd58d1 (== gitea/main). continue-on-error: true added on THREE steps ("Cache uv wheels", "Restore pristine Hermes Agent v1.0.7 install tree", "Save pristine Hermes Agent v1.0.7 install tree") in BOTH .gitea/workflows/ci.yml and .github/workflows/ci.yml, kept byte-identical (decision-2). @reviewer verdict: APPROVED (no blockers, no minor candidates). @verifier verdict: VERIFIED (9/9 controls, pytest 310 passed in the worktree .venv).

AC mapping: #1 CHECK (branch fix/ci-cache-continue-on-error created; PR opening immediately by the orchestrator on the canonical Gitea repo — main protected, PR-only, no direct push); #2 CHECK (commit a7756ad, 3 steps x 2 mirror files byte-identical, @verifier VERIFIED; AC wording extended to the "Cache uv wheels" step per the owner extension of 2026-12-23); #3 CHECK (@reviewer APPROVED + @verifier VERIFIED on the code diff; a consolidated re-review on the final head including the backlog files runs before merge); #4 CHECK (owner settled 2026-12-23 via orchestrator question: the "Cache uv wheels" step is included in the same PR).

Per the owner explicit request, the PR contains both the code change and the backlog writings (TASK-45, TASK-46, decision-24 files). Per the repo established pattern this task is marked Done in the committed file before the PR merge; the merge is pre-authorized by the owner and a consolidated re-review on the final head runs before it — if that re-review failed, the orchestrator would reopen this task.
<!-- SECTION:NOTES:END -->
