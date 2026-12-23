---
id: TASK-47
title: >-
  docs: bilingual README rewrite (README.md canonical English + README.fr.md
  French mirror)
status: Done
assignee: []
created_date: '2026-12-23T20:26:00Z'
updated_date: '2026-12-23T20:49:54Z'
field_updated_at:
  status: '2026-12-23T20:47:37.471Z'
  content: '2026-12-23T20:49:54.042Z'
labels:
  - docs
dependencies: []
documentation:
  - doc-1
  - doc-2
decisions:
  - decision-2
modified_files:
  - README.md
  - README.fr.md
priority: medium
type: docs
ordinal: 36000
workflow_history:
  - at: '2026-12-23T20:26:01Z'
    status: In Progress
  - at: '2026-12-23T20:47:37Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Why: make the README bilingual in one future PR. README.md remains the canonical English source; README.fr.md is created as a complete French mirror in the same PR. USER RULE: code is law — actual code/tests on main override old comments, docstrings, README wording and conflicting/absent decisions; document real behavior including security limits; record decision mismatches as task metadata, never as blockers.

Scope boundary: exactly two files may change — README.md and README.fr.md. No code, manifest or pyproject.toml changes. No push and no PR without explicit orchestrator authorization (no-push boundary). Do not create an ADR (ADR_REQUIRED NO). Do not edit TASK-26, TASK-29 or TASK-44; they are traceability references only, not dependencies and not scope inclusion.

Architect brief (validated): English source first, French mirror second; reciprocal root-only language links; identical heading tree/order/levels; code blocks/commands/env/keys/paths/URLs/versions/badges byte-identical; prose only translated; each file monolingual.

Technical scope R1-R10 (verify each claim against code/tests, code is law):
R1 actual _XMPP_YAML_KEYS = user_jid, password, server, port, omemo_enabled, omemo_allow_untrusted, home_channel, allowed_users, allow_all_users (verified at adapter.py:5192); enablement env-driven.
R2 development install includes pyyaml.
R3 quote only the literal workflow commands install.sh --branch v1.0.7 and hermes plugins validate . --json --install-deps; do not infer tag versus branch.
R4 XEP-0308 = full one-shot replacement of an already-sent message, not continuous streaming; preserve display_overrides tool_progress_grouping separate evidence (adapter.py:5243).
R5 the plugin does not force STARTTLS/direct TLS; transport encryption depends on server/connection configuration; without OMEMO and without transport TLS messages are cleartext; no amplified claim.
R6 _standalone_send bodies are not OMEMO/E2E encrypted by the plugin; transport depends on server/connection, no promise.
R7 uninstall steps are order-independent because profile files are edited; no code change.
R8 preserve two explicit scopes: known-clear targets send body-less XEP-0444/0333/0424 signaling in plaintext; protected/unknown targets without complete protection refuse edit/reaction/retraction fail-closed with no stanza/state change and local WARNING/INFO only; preserve body-less versus body nuance; never cite absent decision-19/20/21/23 and never let decision-6/17 override newer code/tests.
R9 display_overrides separate is correct, verification only.
R10 translate current French lines 139-172 into English in README.md and retain clean French in README.fr.md; preserve honest live-validation-not-performed wording.

External facts: official XEP-0308 v1.2.1; Hermes v1.0.8 tagged display_config.py/run_turn.py/cli-config.yaml.example and config_defaults_voice.py; voice.auto_tts false, auto_tts_mode all, per-chat /voice overrides; pairing approve platform code. Hermes current docs install/update/remove have a tag-parity caveat, so avoid unnecessary version-specific claims.

Follow-up metadata to record in task notes during execution (not in the README, not blockers): decision-7 TLS mismatch; decision-6/17 versus newer code; code comments citing absent 19/20/21/23; avatar prompt 480 vs actual 256; stale display comments; plugin.yaml missing XMPP_MUC_JOIN_TIMEOUT; post_uninstall env list incomplete; read-marker timing if still unverified.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 README.md documents the actual _XMPP_YAML_KEYS exactly: user_jid, password, server, port, omemo_enabled, omemo_allow_untrusted, home_channel, allowed_users, allow_all_users, and states enablement is env-driven (R1).
- [x] #2 README.md development install section includes pyyaml (R2).
- [x] #3 README.md quotes only the literal commands install.sh --branch v1.0.7 and hermes plugins validate . --json --install-deps, with no inferred tag-versus-branch claim (R3).
- [x] #4 README.md describes XEP-0308 as a full one-shot replacement of an already-sent message, not continuous streaming, and preserves the display_overrides tool_progress_grouping separate evidence (R4, R9).
- [x] #5 README.md states the plugin does not force STARTTLS/direct TLS, that transport encryption depends on server/connection configuration, and that without OMEMO and without transport TLS messages are cleartext, with no amplified claim (R5).
- [x] #6 README.md states _standalone_send bodies are not OMEMO/E2E encrypted by the plugin and that transport depends on server/connection, with no promise (R6).
- [x] #7 README.md documents uninstall steps as order-independent because profile files are edited; no code change (R7).
- [x] #8 README.md preserves both explicit scopes: known-clear targets send body-less XEP-0444/0333/0424 signaling in plaintext; protected/unknown targets without complete protection refuse edit/reaction/retraction fail-closed with no stanza/state change and local WARNING/INFO only; body-less versus body nuance preserved; absent decision-19/20/21/23 never cited (R8).
- [x] #9 Current French lines 139-172 of README.md are translated into clean English in README.md and retained as clean French in README.fr.md, preserving the honest live-validation-not-performed wording (R10).
- [x] #10 README.fr.md exists as a complete French mirror of README.md with identical heading tree, order and levels; each file is monolingual.
- [x] #11 Code blocks, commands, env vars, keys, paths, URLs, versions and badges are byte-identical between README.md and README.fr.md; only prose is translated.
- [x] #12 Reciprocal language links exist at root only between README.md and README.fr.md, and every local link in both files resolves.
- [x] #13 La modification technique est limitée à README.md et README.fr.md ; le commit atomique peut aussi contenir uniquement la fiche de suivi TASK-47 ; pyproject.toml, plugin.yaml, le code, les tests et toute autre fiche Backlog restent inchangés ; aucune ADR n'est créée.
- [x] #14 pytest and ruff pass on the branch with no regressions.
- [x] #15 Independent technical, linguistic and security reviews of both files are recorded in the task notes with their evidence.
- [x] #16 Follow-up metadata (decision-7 TLS mismatch, decision-6/17 versus newer code, comments citing absent 19/20/21/23, avatar 480 vs 256, stale display comments, plugin.yaml missing XMPP_MUC_JOIN_TIMEOUT, post_uninstall env list, read-marker timing) is recorded as task-notes metadata, not in the README and not as blockers.
- [x] #17 Aucun push et aucune ouverture de PR sans autorisation explicite du propriétaire.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Correct and complete the canonical English README.md per R1-R10 (code is law: verify each claim against actual code/tests on main).
2. Create README.fr.md as the complete French mirror in the same future PR: identical heading tree/order/levels, byte-identical code blocks/commands/env/keys/paths/URLs/versions/badges, prose only translated, each file monolingual, reciprocal root-only language links.
3. Run bilingual static checks (heading parity, byte-identical blocks, local link validity) plus pytest and ruff.
4. Obtain independent technical, linguistic and security reviews of both files; record their evidence in the task notes.
5. Commit locally only, with evidence; no push and no PR without explicit orchestrator authorization.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
FINALIZATION EVIDENCE (verified against worktree at close): README.md (canonical English, corrected per R1-R10) and README.fr.md (complete natural French mirror) produced; 336 lines each; reciprocal root-only language links at line 3 of each file; pyproject.toml, plugin.yaml, code and tests untouched (git status: only README.md modified, README.fr.md untracked); no ADR created. README blobs at verification and re-verified identical at finalization: README.md f70e0aeb90beef51e0e19daea63f7ccc12ab2a61, README.fr.md 33c0976d00a8f852c3e848deb2c36144c90483e7. Independent reviews: reviewer-readme-bilingual turn 7 APPROVED on current diff (33 raw headings / 30 real ATX headings with identical levels and positions, 14 byte-identical fenced blocks, inline-span mismatch 0, numeric mismatch 0, zero broken local links/anchors, no decision-N citations); techwriter-readme-fr-review turn 3 LINGUISTIC_APPROVED (complete natural consistent French, no blocking issue, prior full-document approval valid); security-auditor-readme-bilingual turn 5 APPROVED pinned to exact final diff (all security meaning/scope intact in both languages, no amplification or weakening, no absent decision citations); verifier-readme-bilingual turn 1 VERIFIED (pytest exit 0, 36 passed/13 skipped; ruff exit 0 All checks passed; git diff/whitespace checks clean; 3 YAML blocks per file parse with PyYAML and parsed objects equal; headings/blocks/inline spans/numeric literals/links/external URL sets all pass; no bash/install/gateway command executed). LIVE_VALIDATION NOT_RUN and external Hermes-core runtime NOT_VERIFIED. Finalization re-verification in this worktree: blob hashes unchanged; pytest exit 0 and ruff exit 0 re-run green (local runner collected 24 passed/14 skipped, a collection difference vs the verifier run, same exit 0); README.md line 128 lists the exact _XMPP_YAML_KEYS, line 323 includes pyyaml, line 330 quotes only the literal install.sh --branch v1.0.7 and hermes plugins validate . --json --install-deps commands, lines 205/207 carry the exact TLS and _standalone_send wording, line 310 states the cleanup is order-independent, line 171 preserves the honest live-validation-not-performed wording; no French remnants in README.md; no decision-N citations in either file.

FOLLOW-UP METADATA (AC16; notes only, not README, not blockers): (1) decision-7 item 2 TLS wording mismatches code: no force_starttls/use_ssl. (2) decision-6/17 versus newer signaling code/tests and code comments citing absent decision-19/20/21/23; code/tests prevailed under code is law. (3) adapter.py:566 and shared helper comments still describe post-install writing the display key, while actual register_platform display_overrides is authoritative. (4) post_install avatar prompt says 480 while actual resize is 256x256. (5) plugin.yaml omits adapter-supported XMPP_MUC_JOIN_TIMEOUT. (6) post_uninstall environment-report list is incomplete. (7) Read-marker timing was clarified from actual receive-path code; no remaining README ambiguity. (8) Hermes current-docs install/update/remove tag parity and external core runtime remain NOT_VERIFIED; no live gateway/XMPP validation performed. (9) TASK-26 and TASK-29 are traceability-only related work, not dependencies; any future feature/policy delivery must update both README files together.

TEST EVIDENCE CLARIFICATION (verifier-readme-bilingual turn 2, authoritative): the authoritative test command from this worktree is .venv/bin/python -m pytest, unpiped, exit 0 = 36 passed/13 skipped; collect-only shows 36 importable tests from 4 modules, and 13 other modules skip at module level because ruamel and plugins.plugin_storage are absent from that interpreter (which has slixmpp/yaml/anyio but not ruamel/plugins). The planner's earlier 24 passed/14 skipped figure came from system Python 3.14 intercepted by the rtk output-filtering proxy (run as rtk pytest), piped through tail, with an invalid exit-code capture (0 was tail's status, not pytest's); it is not a controlled native measurement and is explicitly disregarded as comparative evidence. The 24/14 signature is reproduced by the CI-like interpreter without slixmpp/ruamel/plugins: 24 = test_common 15 + post_install 6 + post_uninstall 3, and test_omemo_plugin flips from 12 runs in the project venv to a module skip; 36 = 24 + 12, and 13 versus 14 skips is that same module. No test changed from pass to fail; the diff is docs-only. Also intentional: security-auditor-readme-bilingual turn 5 is the final exact-diff approval (turn 4 was an earlier gate), so the existing turn-5 citation in the notes above is correct.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Two coherent README files produced under code-is-law: README.md canonical English corrected per R1-R10 and README.fr.md complete French mirror (336 lines each, reciprocal root-only language links, byte-identical code blocks/commands/keys/URLs). Independent approvals on the exact final diff: technical reviewer APPROVED (turn 7), linguistic LINGUISTIC_APPROVED (turn 3), security APPROVED (turn 5); verifier VERIFIED (turn 1) with pytest exit 0 (36 passed/13 skipped), ruff exit 0 and bilingual/YAML/link checks green, re-confirmed at finalization. Local-only scope: exactly README.md and README.fr.md plus this TASK-47 record; live validation not performed and external Hermes-core runtime NOT_VERIFIED; no push and no PR without explicit owner authorization.
<!-- SECTION:FINAL_SUMMARY:END -->
