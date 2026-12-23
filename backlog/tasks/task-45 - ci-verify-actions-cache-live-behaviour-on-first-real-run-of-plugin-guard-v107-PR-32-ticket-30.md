---
id: TASK-45
title: >-
  ci: verify actions/cache live behaviour on first real run of plugin-guard-v107
  (PR #32, ticket #30)
status: Done
assignee: []
created_date: '2026-12-23T14:26:26Z'
updated_date: '2026-12-23T16:15:01Z'
field_updated_at:
  status: '2026-12-23T15:59:21.242Z'
  content: '2026-12-23T16:15:01.550Z'
labels:
  - ci
  - infra
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/pulls/32
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/30
documentation:
  - doc-3
decisions:
  - decision-8
priority: medium
type: task
ordinal: 34000
workflow_history:
  - at: '2026-12-23T14:26:27Z'
    status: To Do
  - at: '2026-12-23T15:49:04Z'
    from: To Do
    status: In Progress
    checked: {ac: [1, 2, 3]}
  - at: '2026-12-23T15:59:19Z'
    checked: {ac: [4]}
  - at: '2026-12-23T15:59:21Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up of Gitea PR #32 (branch feat/ci-hermes-actions-cache, linked to issue #30): adds actions/cache@v4 caching of the Hermes Agent v1.0.7 install tree in CI job plugin-guard-v107, in .gitea/workflows/ci.yml and .github/workflows/ci.yml. Independent static review verdict: APPROVED, no blockers. This is the single non-blocking follow-up with real future action value (doc-3, decision-8 section 4): first-ever use in this repository of actions/cache@v4 (including restore/save sub-path actions) and of the hashFiles() expression on the Gitea forge, and NO CI run has been executed yet on this branch (zero action runs verified). The job hard-depends on the cache steps (no continue-on-error); cached paths are only ~/.hermes and ~/.local/bin/hermes while the install script is skipped entirely on a cache hit; runner.arch may be empty on act_runner. PR body precondition: Gitea Runner v3+ with cache enabled, to verify at first real run. Other review findings (unused step ids, step name wording, uv wheels key hashing only pyproject.toml, UV_PYTHON_INSTALL_DIR placement inside the cached tree, README documentation of the cache-key bump procedure) are wait-and-see or cosmetic without real reporting cost: deliberately NO tasks for them (decision-8 section 4).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 One real CI run of job plugin-guard-v107 with cache enabled (Gitea Runner v3+) has been executed on the PR #32 branch and its result is recorded.
- [x] #2 Cache miss then cache hit behaviour observed and conforming: on a hit the install step is skipped, the pristine tree is restored, and plugin install and validate still succeed.
- [x] #3 Cached paths widened if an artifact needed on a cache hit is missing (current paths: ~/.hermes and ~/.local/bin/hermes only).
- [x] #4 A recorded decision on continue-on-error for the cache restore/save steps so a cache outage cannot gate the job.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 live CI run results after merge of PR #32 (merge commit afd58d1 on main), workflow run 63 (ci.yml @ afd58d1), two attempts: attempt 1 = cache miss, 10m38 (owner-reported); attempt 2 (re-run) = cache hit, 3m43, conclusion success (Gitea run 63 completed success, started 2026-12-23T16:41:56+01:00, completed 2026-12-23T16:45:39+01:00). On the hit run the install.sh and "save pristine" steps were correctly skipped (owner-reported); the run succeeded, so plugin install/validate/doctor worked on the restored tree and no cached-path widening was needed.
AC mapping per orchestrator decisions: #1 CHECK (evidence: run 63 attempts on main @ afd58d1); #2 CHECK (evidence: owner report + run 63 success); #3 CHECK satisfied vacuously (no missing artifact observed on the hit run); #4 LEFT UNCHECKED (recorded decision on continue-on-error for cache restore/save steps still open).
New design question raised by the owner on 2026-12-23: whether to also save the Hermes environment AFTER the validate/doctor steps — under arbitration by @architect; no new task created for it (orchestrator decision).

Decision (owner AntoineVe, 2026-12-23, explicit): add continue-on-error: true on the Hermes cache restore/save steps of plugin-guard-v107 so a cache outage cannot gate the job; implementation tracked in TASK-46 (created alongside). AC #4 checked: it required the recorded decision, not the implementation.

Implementation is out of TASK-45 scope and tracked in TASK-46 (ci: ajouter continue-on-error: true aux étapes restore/save du cache Hermes de plugin-guard-v107).

Note du 2026-12-23 : la mention « AC#4 left unchecked / still open » dans la note AC mapping ci-dessus est superseded — AC#4 cochée, décision continue-on-error enregistrée (owner AntoineVe, 2026-12-23, explicite) ; implémentation trackée dans TASK-46.
<!-- SECTION:NOTES:END -->
