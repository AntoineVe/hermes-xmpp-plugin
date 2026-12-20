---
id: TASK-3
title: >-
  test: extend coverage beyond hermes_xmpp_plugin_common (adapter, omemo_plugin,
  post_install, post_uninstall)
status: Done
assignee: []
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T16:10:00Z'
labels:
  - backend
  - test
dependencies: []
priority: medium
type: task
ordinal: 3000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up from conformance diagnostic against Hermes Agent v1.0.7 (see backlog/docs doc titled 'Diagnostic conformite'). Current pytest suite only covers hermes_xmpp_plugin_common; extend to adapter, omemo_plugin, post_install, post_uninstall.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 pytest suite covers the changed modules (adapter, omemo_plugin, post_install, post_uninstall)
- [x] #2 all tests pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Evidence (test-coverage mission verified):
- Commit 3824829 on main adds 5 test files (787 insertions, zero production changes): tests/test_adapter_helpers.py (24), test_adapter_behaviors.py (7), test_omemo_plugin.py (3), test_post_install.py (6), test_post_uninstall.py (3) = 43 new tests covering adapter.py, omemo_plugin.py, post_install.py, post_uninstall.py.
- Verified: repo .venv suite 68 passed (was 25); system python3 24 passed + 5 skipped (skips = exactly the 5 venv-guarded modules, no gateway core); fresh-venv CI simulation (pytest+pyyaml only) 24 passed + 5 skipped, 0 errors - matches the lint-and-test CI job; ruff clean; mutation sanity on send-chunking test (chunk size mutation detected, assert sizes == [2000,2000,500] is strict); LOAD_OK, plugins validate ok=true exit 0, plugins doctor --ci exit 0, audit_plugin_imports AUDIT_OK.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-3 closed: coverage extended beyond hermes_xmpp_plugin_common to adapter, omemo_plugin, post_install, post_uninstall via commit 3824829 (43 new tests, 787 insertions, zero production changes). All verification passed (68 passed in repo .venv; 24 passed + 5 venv-guarded skips on system python3 and fresh-venv CI simulation; ruff clean; mutation sanity strict; LOAD_OK, plugins validate/doctor exit 0, AUDIT_OK).
<!-- SECTION:FINAL_SUMMARY:END -->
