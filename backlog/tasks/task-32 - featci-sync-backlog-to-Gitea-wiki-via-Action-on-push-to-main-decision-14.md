---
id: TASK-32
title: 'feat(ci): sync backlog/ to Gitea wiki via Action on push to main (decision-14)'
status: Done
assignee: []
created_date: '2026-12-20T20:31:00Z'
updated_date: '2026-12-20T20:44:00Z'
labels:
  - ci
  - wiki
  - sync
dependencies: []
references:
  - >-
    backlog/decisions/decision-14 -
    Native-Gitea-wiki-of-AntoineVe-hermes-xmpp-plugin-as-read-only-one-way-mirror-of-git-tracked-backlog-synchronized-by-Gitea-Action.md
priority: medium
type: task
ordinal: 24000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Decision-14 records the native Gitea wiki of AntoineVe/hermes-xmpp-plugin as the read-only one-way mirror of the git-tracked backlog/ directory, synchronized by a Gitea Action. This task implements that synchronization so backlog content (tasks, decisions, docs, drafts, milestones, archive) stays visible on the wiki without manual copying. Applicable decisions: decision-2 (Gitea canonical hosting), decision-4 (branch/PR integration workflow), decision-13 (backlog/ and AGENTS.md tracked in git), decision-14 (wiki mirror). Reference doc: doc-1.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Bootstrap done: first wiki page Home created via Gitea API/UI so .wiki.git exists
- [x] #2 .gitea/workflows/wiki-sync.yml added on a branch, PR merged to main (decision-4 workflow), workflow triggers on push to main + workflow_dispatch, permissions contents:write
- [x] #3 First run green: wiki repo contains tasks/ decisions/ docs/ drafts/ milestones/ archive/ mirrored from backlog/ (config.yml excluded), generated Home.md + _Sidebar.md with read-only banner, filenames verbatim
- [x] #4 Verify GITEA_TOKEN can push to .wiki.git (else PAT secret WIKI_SYNC_TOKEN scope repo)
- [x] #5 Re-run via workflow_dispatch works
- [x] #6 Full test suite still green + ruff clean
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-20 progress: decision-14 recorded; wiki bootstrapped (Home page created via API, .wiki.git exists, branch main); .gitea/workflows/wiki-sync.yml merged to main via PR #4 (25a6261); fixed empty-subdir cp via PR #5 (ab81d76); switched wiki auth to secrets.WIKI_SYNC_TOKEN with fallback GITEA_TOKEN via PR #6 (merged). Runs 18/19 failed: 18 = empty milestones dir cp (fixed), 19 = Actions GITEA_TOKEN cannot push to .wiki.git (fixed by WIKI_SYNC_TOKEN). PENDING OWNER ACTION: create a PAT (scope repo) in Gitea Settings > Applications and store it as repo Actions secret WIKI_SYNC_TOKEN (repo Settings > Actions > Secrets) - never share the token in chat. Then re-run workflow_dispatch and verify the wiki content.

2026-12-20 finalization verification (planner, mandate from orchestrator): AC #1 Home created via API, .wiki.git exists on branch main. AC #2 wiki-sync.yml on main via PR #4 (25a6261), PR #5 (ab81d76 empty-subdir fix), PR #6 (0cdafae WIKI_SYNC_TOKEN auth); triggers push@main + workflow_dispatch, permissions contents:write - verified in file on main. AC #3 run 21 (workflow_dispatch) green: wiki holds 50 md files = 48 git-tracked backlog md mirrored (tasks/ decisions/ docs/ drafts/) + generated Home.md and _Sidebar.md with read-only banner; config.yml excluded (workflow copies only the 6 subdirs); filenames verbatim via cp -r. Caveats: milestones/ and archive/ are empty locally so skipped by design (PR #5, git does not track empty dirs); the decision-14 and task-32 records themselves are not yet git-tracked, so they will appear on the wiki after the next push to main once committed (decision-13). AC #4 run 19 proved the Actions GITEA_TOKEN cannot push to .wiki.git; owner created a PAT (scope repo) stored as Actions secret WIKI_SYNC_TOKEN; PR #6 wires secrets.WIKI_SYNC_TOKEN with GITEA_TOKEN fallback; run 21 green proves the push works. AC #5 run 21 = manual workflow_dispatch success; auto-trigger on push to main confirmed (runs 18-20 fired on push). AC #6 verified at finalization on HEAD 0cdafae: pytest -q = 134 passed, ruff check = All checks passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Implements decision-14: .gitea/workflows/wiki-sync.yml on main (PR #4 25a6261 + fixes PR #5 ab81d76 and PR #6 0cdafae) mirrors the git-tracked backlog/ one-way fast-forward to the native Gitea wiki branch main - tasks/ decisions/ docs/ drafts/ milestones/ archive/ with config.yml excluded, filenames verbatim, generated Home.md and _Sidebar.md carrying the read-only banner - triggered on every push to main and via workflow_dispatch. Wiki auth uses the owner PAT stored as Actions secret WIKI_SYNC_TOKEN because the Actions GITEA_TOKEN cannot push to .wiki.git (proven by failed run 19). Verification: manual workflow_dispatch run 21 green with 50 md pages on the wiki (48 mirrored + 2 generated), auto-trigger confirmed on runs 18-20, full test suite 134 passed and ruff clean at finalization. Risks/follow-ups: decision-14 and task-32 records are not yet committed to git so they are not yet mirrored - they will sync on the next push to main; milestones/ and archive/ will appear on the wiki once they contain tracked files.
<!-- SECTION:FINAL_SUMMARY:END -->
