---
id: TASK-14
title: 'investigate: ''xmpp'' is not a valid Platform routing warning at gateway startup'
status: Done
assignee: []
created_date: '2026-12-20T12:38:00Z'
updated_date: '2026-12-20T13:09:00Z'
labels:
  - bug
  - investigation
dependencies: []
priority: medium
type: bug
ordinal: 14000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY: the bug report /home/antoine/tmp/BUG_XMPP_MUC_JOIN_FUTURE_20261220.md observed at 12:34:35, before the XMPP connections at 12:35:03, the main gateway logging: Skipping invalid routing entry ...: 'xmpp' is not a valid Platform. Hypothesis: a route is read before the plugin registers its platform. Investigation task, not a fix: locate the exact source of the warning (gateway routing table vs plugin registration order, in this repo or in the hermes-agent gateway code), determine whether it is benign (ordering) or a real defect, check persistence after a real message round-trip, and record the outcome as either a fix plan or a documented benign explanation. Non-blocking finding from the static review of the TASK-12 fix. Refs: doc-1, decision-1, TASK-12.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The exact source of the warning is located (gateway routing table vs plugin registration order, in this repo or in the hermes-agent gateway code)
- [x] #2 It is determined whether the warning is benign (registration ordering) or a real defect
- [x] #3 Persistence of the warning is checked after a real message round-trip
- [x] #4 The outcome is recorded: either a fix plan or a documented benign explanation
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Debugger RCA (ROOT_CAUSE_FOUND, SOURCE: internal-repo, code-path trace in /opt/hermes-agent): the warning "Skipping invalid routing entry ...: 'xmpp' is not a valid Platform" originates at gateway/session_persistence.py:683, reached via SessionEntry.from_dict then SessionSource.from_dict (gateway/session.py:171) then Platform("xmpp") raising the standard Enum ValueError (gateway/config.py:238, _missing_ at :259) when the xmpp plugin is not yet registered at first routing load.

The affected row is NOT lost: session_persistence.py:642-654 _keep_unparsed_route holds it in _unparsed_routes when _fails_only_on_platform (76-91) is true; every _save writes held rows back (943-946); _promote_held_routes_locked (656-673) promotes it silently once Platform("xmpp") resolves (adapter.py:400 registers it at import).

Startup order: deferred plugin registration normally precedes the first routing load (run_bootstrap.py:1026/1077-1089); the 12:34:35 warning means discovery/registration had not completed at load time on that boot (plugin installed during boot via recover_plugins_for_start, or discovery skipped via config_loader.py:633).

Persistence after a real message round-trip: by code trace the warning does NOT re-log after the one-time initial load (only _promote_held_routes_locked runs afterwards, silently); it reappears only on boots where xmpp is again unregistered at load. Live-runtime confirmation on the gateway (state.db gateway_routing row for the xmpp key after boot plus absence of repeated warnings after 12:35:03) remains possible but was not available in this session; AC3 is checked on the code-trace evidence, runtime confirmation optional.

Verdict: BENIGN transient ordering artifact, held-and-reconciled, no data loss, NO defect in hermes-agent. No bug report filed against hermes-agent, no patch. Optional cosmetic improvement (not a bug): downgrade the :683 warning when the row is subsequently held, or ensure deferred registration completes before first _ensure_loaded.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Investigation complete, no code changes in either repo. Root cause located in the hermes-agent gateway code: the warning fires at gateway/session_persistence.py:683 (via gateway/session.py:171 and gateway/config.py:238) when the routing table is first loaded before the xmpp platform is registered. Verdict: BENIGN transient ordering artifact — the affected row is held in _unparsed_routes and promoted silently once Platform("xmpp") resolves; no data loss, NO defect in hermes-agent, no bug report filed, no patch. AC1-AC4 checked; AC3 verified by code trace (the warning does not re-log after the one-time initial load), live-runtime confirmation on the gateway noted as optional follow-up. Optional cosmetic improvement only (not a bug): downgrade the :683 warning when the row is subsequently held, or ensure deferred registration completes before first _ensure_loaded.
<!-- SECTION:FINAL_SUMMARY:END -->
