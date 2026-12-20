---
id: TASK-2
title: >-
  fix: close redirect-based SSRF on media downloads (follow_redirects=True at
  adapter.py:381)
status: Done
assignee: []
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T15:02:00Z'
labels:
  - backend
  - bug
dependencies:
  - TASK-1
priority: high
type: bug
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up from conformance diagnostic against Hermes Agent v1.0.7 (see backlog/docs doc titled 'Diagnostic conformite'). Media downloads follow redirects without re-validating each hop against the SSRF blocklist; depends on TASK-1 (plugin must load first).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 every redirect hop is re-validated against the SSRF blocklist or core ssrf_redirect_guard/platform_http_client is used
- [x] #2 tests cover redirect to loopback/private IP
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Fix committed as 387f9ca on main (adapter.py + tests/test_ssrf_redirect.py + tests/conftest.py): new module-level _build_http_client() returns gateway.platforms.helpers.platform_http_client(timeout=300.0) by default (connect-time SSRF check + ssrf_redirect_guard on every redirect hop; gateway.platforms.helpers is in the v1.0.7 public plugin_api.json) and a plain httpx.AsyncClient(follow_redirects=True) only under the XMPP_ALLOW_PRIVATE_DOWNLOADS=true opt-out; constructor uses self._http = _build_http_client().

Verified: .venv/bin/python -m pytest -> 25 passed (incl. test_redirect_to_cloud_metadata_blocked: 302 to http://169.254.169.254/ raises ValueError, metadata host never dialed; test_redirect_to_safe_target_followed: normal redirects still work); system python3 -m pytest -> 20 passed + 1 skip; py_compile ok; LOAD_OK against real core; hermes plugins validate <repo> --json exit 0, ok=true, 15/15 checks, capability probe "register() ran in isolation", security scan safe. Independent functional SSRF proof re-run by verifier: DIALED_HOSTS [127.0.0.1] only, SSRF_PROOF_OK.

Residual: non-blocking validate warning about private core seams (tools.tts_tool, speech.transcription.transcriber) tracked by TASK-5.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed after implementation and independent runtime verification against Hermes Agent v1.0.7. Fix 387f9ca on main: module-level _build_http_client() returns gateway.platforms.helpers.platform_http_client(timeout=300.0) by default (connect-time SSRF check + ssrf_redirect_guard on every redirect hop), plain httpx.AsyncClient(follow_redirects=True) only under the XMPP_ALLOW_PRIVATE_DOWNLOADS=true opt-out. Verified: .venv pytest 25 passed, system pytest 20 passed + 1 skip, py_compile ok, LOAD_OK against real core, hermes plugins validate exit 0 ok=true 15/15 checks, independent functional SSRF proof re-run by verifier DIALED_HOSTS [127.0.0.1] only SSRF_PROOF_OK. Residual non-blocking validate warning about private core seams tracked by TASK-5.
<!-- SECTION:FINAL_SUMMARY:END -->
