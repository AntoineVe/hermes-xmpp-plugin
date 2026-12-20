---
id: TASK-25
title: 'watch: monitor Baba-Yagan/hermes-xmpp-plugin for upstreamable changes'
status: To Do
assignee: []
created_date: '2026-12-20T14:18:00Z'
labels:
  - watch
  - reconciliation
dependencies: []
documentation:
  - >-
    backlog/docs/doc-1 -
    Diagnostic-conformite-plugin-XMPP-vs-Hermes-Agent-v1.0.7.md
priority: low
type: task
ordinal: 17000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Per decision-3 (accepted 2026-12-20): Baba-Yagan/hermes-xmpp-plugin is a child fork of AntoineVe/hermes-xmpp-plugin (single branch main at merge-base 1619291d, 0 own commits, 0 PRs, 0 issues, last push 2026-11-11, verified 2026-12-20 via gh api). Today there is nothing to merge. This watch task exists so that if Baba-Yagan ever pushes work (new commits ahead of merge-base, PRs toward AntoineVe/hermes-xmpp-plugin, releases or tags), it is detected and evaluated for merging into the canonical Gitea repo. Scope is monitoring only: record the check procedure, cadence, and alert path; do not merge anything under this task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A check procedure is recorded in the task and runnable in one command block: gh api repos/AntoineVe/hermes-xmpp-plugin/compare/Baba-Yagan:main...main for ahead/behind vs merge-base; gh api repos/AntoineVe/hermes-xmpp-plugin/pulls?state=open for PRs from the fork; gh api repos/Baba-Yagan/hermes-xmpp-plugin/branches and gh api repos/Baba-Yagan/hermes-xmpp-plugin/tags for new activity; plus pushed_at on the fork repo.
- [ ] #2 A check cadence is proposed (for example monthly, or via Gitea/GitHub notification on the fork).
- [ ] #3 An alert path is defined: when the fork is ahead of merge-base or a PR appears, open a Gitea issue on the canonical repo referencing decision-3 and evaluate the diff before any merge.
- [ ] #4 Baseline recorded: as of 2026-12-20, 0 ahead, 0 PR, 0 tags, nothing to merge.
<!-- AC:END -->
