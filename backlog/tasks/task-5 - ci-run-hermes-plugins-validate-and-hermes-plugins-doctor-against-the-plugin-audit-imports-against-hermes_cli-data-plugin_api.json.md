---
id: TASK-5
title: >-
  ci: run hermes plugins validate and hermes plugins doctor against the plugin,
  audit imports against hermes_cli/data/plugin_api.json
status: Done
assignee: []
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T15:56:00Z'
labels:
  - infra
  - chore
dependencies: []
priority: low
type: chore
ordinal: 5000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up from conformance diagnostic against Hermes Agent v1.0.7 (see backlog/docs doc titled 'Diagnostic conformite'). Add CI checks: hermes plugins validate, hermes plugins doctor, and audit imports against hermes_cli/data/plugin_api.json to catch private-import usage.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 no private-import warnings remain or each remaining internal import is justified
- [x] #2 doctor exits clean
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Commit 6d58222 on main adds scripts/audit_plugin_imports.py (AST audit of all Hermes-core imports in the repo root *.py against hermes_cli/data/plugin_api.json from the installed Hermes; exit 1 on any non-allowlisted import; JUSTIFIED_EXCEPTIONS = speech.transcription.transcriber + tools.tts_tool with rationale) and a new CI job plugin-guard-v107 in .github/workflows/ci.yml (python 3.13, pip install git+...hermes-agent.git@v1.0.7 since PyPI max is 0.15.2, pip install . for deps, then audit script + hermes plugins validate . --json + hermes plugins doctor . --ci). Existing CI jobs unchanged. adapter.py got 2 comment lines at the lazy private imports; README documents the gate.

AC1 (private imports justified): at v1.0.7 there is no public consume-side STT/TTS seam (plugin_api.json only lists agent.transcription_provider/agent.tts_provider for DEFINING providers; PluginContext only exposes register_*_provider). Bundled discord adapter uses the same two private modules lazily. Justification recorded in backlog doc-2 (backlog/docs/specifications/doc-2) and in the audit script. Verified: audit exit 0 with exactly 2 NOTE lines; negative test exit 1 on a fake gateway.private_thing import and on tools.something_else (exceptions not prefix-leaky); validate warnings list contains exactly the 2 justified modules and nothing else.

AC2 (doctor exits clean): hermes plugins doctor . --ci -> exit 0, OK: runtime discovery, manifest parsing, import, and registration passed; hermes plugins validate . --json -> exit 0, ok=true, 15/15 checks, security scan safe; LOAD_OK (21 kwargs registered).

Non-regression: .venv pytest 25 passed; system python3 pytest 15 passed + 2 skipped; ruff clean; py_compile ok; ci.yml parses, existing jobs byte-identical.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed after implementation and independent verification (commit 6d58222 on main): scripts/audit_plugin_imports.py + CI job plugin-guard-v107 gate private imports and run hermes plugins validate/doctor. AC1 checked: only 2 justified private imports (speech.transcription.transcriber, tools.tts_tool), audit exit 0, negative tests exit 1. AC2 checked: doctor --ci exit 0, validate --json ok=true 15/15. Non-regression green: pytest 25 passed (.venv) / 15 passed + 2 skipped (system), ruff clean, py_compile ok, ci.yml existing jobs byte-identical.
<!-- SECTION:FINAL_SUMMARY:END -->
