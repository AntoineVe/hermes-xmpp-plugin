---
id: TASK-1
title: >-
  fix: replace removed tools.transcription_tools import with v1.0.7 path
  (speech/transcription/transcriber.transcribe_audio)
status: Done
assignee: []
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T14:44:00Z'
labels:
  - backend
  - bug
dependencies: []
priority: high
type: bug
ordinal: 1000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up from conformance diagnostic against Hermes Agent v1.0.7 (see backlog/docs doc titled 'Diagnostic conformite'). adapter.py imports tools.transcription_tools, removed in v1.0.7; switch to speech/transcription/transcriber.transcribe_audio so the plugin loads.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 adapter.py no longer imports tools.transcription_tools
- [x] #2 plugin loads under Hermes v1.0.7 (hermes plugins list shows no load error)
- [x] #3 voice transcription still works
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation evidence (runtime verification against Hermes Agent v1.0.7):
- Fix committed as f80c9f3 on main: adapter.py no longer imports tools.transcription_tools (grep zero hits); lazy import of speech.transcription.transcriber.transcribe_audio at the call site with await asyncio.to_thread(transcribe_audio, media_path), matching bundled discord adapter v1.0.7 pattern (plugins/platforms/discord/adapter.py:3383-3384).
- Verified against real Hermes Agent v1.0.7 at /opt/hermes-agent: python3 -m py_compile ok; pytest 20 passed; adapter module loads with real core modules and real plugin deps (LOAD_OK, register() registers 20 kwargs, name=xmpp); hermes plugins validate <repo> --json exits 0 with ok=true, capability probe "register() ran in isolation", security scan "safe"; transcribe_audio probe returns the expected {success, transcript, error} envelope handled by the adapter.
- Residual note: validate emits one non-blocking warning that speech.transcription.transcriber and tools.tts_tool are private core seams (doc-1 risk R1) - tracked by TASK-5.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed after successful implementation and runtime verification against Hermes Agent v1.0.7. Fix committed as f80c9f3 on main; full evidence in implementation notes. Residual private-core-seam warning (doc-1 risk R1) tracked by TASK-5.
<!-- SECTION:FINAL_SUMMARY:END -->
