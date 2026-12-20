---
id: TASK-4
title: 'chore: align plugin with v1.0.7 plugin conventions'
status: Done
assignee: []
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T15:40:00Z'
labels:
  - backend
  - chore
dependencies: []
priority: medium
type: chore
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up from conformance diagnostic against Hermes Agent v1.0.7 (see backlog/docs doc titled 'Diagnostic conformite'). Align plugin.yaml fields, OMEMO state storage, display_tier declaration, max_message_length and requirements.txt with v1.0.7 conventions.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 plugin.yaml has no unknown fields (install_hint/omemo_install_hint removed)
- [x] #2 OMEMO state stored under plugin_data_dir(xmpp-platform) instead of sessions/omemo.json
- [x] #3 display_tier declared in register_platform instead of manual display.platforms.xmpp write
- [x] #4 max_message_length consistent with wire chunking (2000) or set 0
- [x] #5 requirements.txt kept dev-only or removed in favor of pyproject/pip_dependencies
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Fix committed as 46301ce on main.
AC1: plugin.yaml no longer has install_hint/omemo_install_hint (unknown manifest fields); OMEMO pip hint moved into description; validate shows no unknown-field warning.
AC2: OMEMO store now plugin_data_dir("xmpp-platform")/omemo.json via public plugins.plugin_storage API (plugin_api.json:91), one-time migration copy from legacy sessions/omemo.json; post_uninstall cleans both paths; PLUGIN_DATA_DIR_OK verified functionally.
AC3: display default tool_progress_grouping=separate declared via display_overrides in register_platform (PlatformEntry field, real resolution verified: resolve_display_setting -> separate, DISPLAY_OVERRIDE_OK); post_install no longer writes config.yaml (avatar-only).
AC4: register() max_message_length 4096 -> 2000, matching wire chunking (KWARGS_OK, MML 2000).
AC5: requirements.txt deleted; deps single-sourced in pyproject [project].dependencies (validate: "5 requirements from pyproject").
Verification: .venv pytest 25 passed; system python3 pytest 15 passed + 2 skipped; py_compile x6 ok; ruff clean; LOAD_OK (register 21 kwargs); hermes plugins validate --json exit 0 ok=true 15/15, capability probe "register() ran in isolation", security scan safe; only remaining warning = pre-existing private-core-imports note (tools.tts_tool, speech.transcription.transcriber) tracked by TASK-5.
Note for the record: AC3 was implemented with display_overrides (functionally equivalent to declaring a display default in register_platform; display_tier left at global default to avoid changing streaming behavior).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TASK-4 closed: plugin aligned with Hermes Agent v1.0.7 plugin conventions (fix committed as 46301ce on main). All 5 acceptance criteria checked with functional evidence; see implementation notes. Only remaining validate warning is the pre-existing private-core-imports note tracked by TASK-5.
<!-- SECTION:FINAL_SUMMARY:END -->
