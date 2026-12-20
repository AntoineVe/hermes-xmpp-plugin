---
id: DRAFT-1
title: 'draft: external contribution flow with Gitea registrations disabled'
status: Draft
assignee: []
created_date: '2026-12-20T14:22:00Z'
labels: []
dependencies: []
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deferred reflection point raised by the user on 2026-12-20 ("à réfléchir pour plus tard" — no decision now).

Context: On git.antoineve.me (the canonical repo per decision-2), new user registrations are disabled, so external collaborators cannot create a Gitea account and therefore cannot open PRs/issues directly on the canonical repo. Current workaround (decision-2): contributors fork the GitHub mirror and open PRs there; the owner fetches pull/N/head, merges on Gitea, and the push-mirror syncs GitHub.

Reflection points for later:
(a) enable "pull request from fork" style contributions without full accounts (Gitea has no guest PR feature — evaluate);
(b) allow registration but with approval moderation;
(c) keep GitHub-mirror as the only external contribution door and document it in README/CONTRIBUTING;
(d) accept patches by email.
<!-- SECTION:DESCRIPTION:END -->
