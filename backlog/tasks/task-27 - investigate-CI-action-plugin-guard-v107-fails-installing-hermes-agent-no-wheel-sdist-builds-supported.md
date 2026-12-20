---
id: TASK-27
title: >-
  investigate: CI action plugin-guard-v107 fails installing hermes-agent (no
  wheel/sdist builds supported)
status: Done
assignee: []
created_date: '2026-12-20T15:51:00Z'
updated_date: '2026-12-20T17:36:00Z'
labels:
  - ci
  - investigation
dependencies: []
documentation:
  - >-
    backlog/docs/doc-1 -
    Diagnostic-conformite-plugin-XMPP-vs-Hermes-Agent-v1.0.7.md
priority: medium
type: bug
ordinal: 19000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reported by owner AntoineVe on 2026-12-20 while background work was running: the CI action named "plugin-guard-v107" (presumably a GitHub/Gitea Actions job that validates the plugin against Hermes v1.0.7) fails at the step that installs hermes-agent, because something tries to build a wheel/sdist of hermes-agent from source (pip install / build) and hermes-agent refuses: "RuntimeError: Building wheels or sdists for hermes-agent is not supported. Hermes is distributed via the shell installer, Docker image, or Nix." Likely cause: the workflow does a pip install of a hermes-agent checkout/path instead of using the shell installer, a Docker image, or a Nix package. Future investigation only: do not start before pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The workflow definition for plugin-guard-v107 is located (.github/workflows/ or Gitea Actions) and the failure is reproduced locally or confirmed from the run log
- [x] #2 The exact step that triggers the wheel/sdist build of hermes-agent is identified
- [x] #3 Hermes v1.0.7 is installed via the shell installer, Docker image, or Nix instead of building from source, while keeping the plugin validation against v1.0.7
- [x] #4 The plugin-guard-v107 action goes green on a test run
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
CI iteration history on branch fix/ci-plugin-guard-v107 (PR #2, head 1c2d5b8):
- run 9/job 40: pip git+ wheel RuntimeError (root cause 1, fixed by shell installer)
- run 10/job 43: validate probe missing slixmpp in hermes PM env (fixed with --install-deps)
- run 11/job 46: doctor rebuilt boot env without plugin deps, stamp mismatch (attempted fix: plugins install . --yes-deps --enable)
- run 12/job 49: install "." rejected "Invalid plugin identifier"
- run 13/job 52: install "$(pwd)" parsed as owner/repo
Conclusion so far: v1.0.7 plugins install does NOT accept local paths. Next step: install from git URL with ref, or enable local plugin via config + pm sync, or uv pip install into selected venv.

Resolution (2026-12-20, run 14 green): v1.0.7 plugins install does NOT accept local paths (runs 11-13); installing the plugin from its canonical git URL pinned to the run head sha works. Final job shape in .github/workflows/ci.yml: (a) install hermes-agent v1.0.7 via the official shell installer pinned to branch v1.0.7 (install.sh, --non-interactive --no-gateway-service) plus GITHUB_PATH; (b) HERMES_SRC pointing to HOME/.hermes/hermes-agent for scripts/audit_plugin_imports.py; (c) hermes plugins install from https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin with --ref pinned to the head sha, --yes-deps --enable; (d) hermes plugins validate . --json --install-deps; (e) hermes plugins doctor . --ci. PR #2 merged as squash bc4558a on main (CI-only diff, .github/workflows/ci.yml +7/-2); Gitea Actions run 14 all jobs success (lint-and-test, validate-plugin, plugin-guard-v107); GitHub mirror synced.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
plugin-guard-v107 fixed and green. Root cause: the job installed hermes-agent via pip from a git checkout, triggering the anti-wheel guard "RuntimeError: Building wheels or sdists for hermes-agent is not supported". Fix (PR #2, squash bc4558a on main, CI-only diff in .github/workflows/ci.yml): install hermes-agent v1.0.7 via the official shell installer, set HERMES_SRC for the import audit, install the plugin from its canonical git URL pinned to the head sha with --yes-deps --enable, then run hermes plugins validate . --json --install-deps and hermes plugins doctor . --ci. Verification: Gitea Actions run 14 all jobs success (lint-and-test, validate-plugin, plugin-guard-v107); runs 9-13 iterated with RCA recorded in notes. Risks/follow-ups: none for this task; local-path plugin install remains unsupported in v1.0.7 (by design), CI installs from the canonical git URL.
<!-- SECTION:FINAL_SUMMARY:END -->
