---
id: TASK-52
title: >-
  release: préparer la release corrective 2.2.1 — alignement des versions de
  plugin (ticket #41)
status: Done
assignee: []
created_date: '2026-12-23T23:57:43Z'
updated_date: '2026-12-24T00:40:51Z'
field_updated_at:
  content: '2026-12-24T00:40:48.907Z'
  status: '2026-12-24T00:40:51.051Z'
labels:
  - chore
dependencies: []
references:
  - https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin/issues/41
decisions:
  - decision-5
priority: high
type: chore
ordinal: 41000
workflow_history:
  - at: '2026-12-23T23:57:43Z'
    status: In Progress
  - at: '2026-12-23T23:59:40Z'
    checked: {ac: [1, 2, 3]}
  - at: '2026-12-24T00:09:29Z'
    checked: {ac: [6, 7]}
  - at: '2026-12-24T00:40:48Z'
    checked: {ac: [4, 5]}
  - at: '2026-12-24T00:40:51Z'
    from: In Progress
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Préparer la release corrective 2.2.1 (patch) suite au ticket #41 : la release v2.2.0 annonce 2.2.0 dans pyproject.toml mais plugin.yaml et __init__.py exposent encore 2.1.1, et Hermes affiche la mauvaise version de plugin après installation. Aligner les trois sources de version (pyproject.toml, plugin.yaml, __init__.py) sur 2.2.1 et ajouter une entrée [2.2.1] dans CHANGELOG.md dans le style existant, décrivant le correctif d'alignement des versions. Exécuter la suite pytest complète et ruff. Seul le propriétaire (Antoine) signe le tag de release GPG et publie la release, après approbation explicite (decision-5). Après publication, vérifier hermes plugins list sur l'artifact publié (demande du ticket #41).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The three version sources (pyproject.toml, plugin.yaml, __init__.py) all read 2.2.1
- [x] #2 CHANGELOG.md has a [2.2.1] entry in the existing style describing the version alignment fix (ticket #41)
- [x] #3 Full pytest suite and ruff are green on the release commit
- [x] #4 Release tag created and signed by the owner only, after explicit owner approval (decision-5)
- [x] #5 hermes plugins list verified on the published artifact, showing version 2.2.1 (ticket #41 request)
- [x] #6 README.md and README.fr.md version badges updated from 2.1.1 to 2.2.1 (ticket #41 follow-up from static review)
- [x] #7 A regression test asserts the three version sources (pyproject.toml, plugin.yaml, __init__.py) stay equal, guarding against recurrence of ticket #41
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation update (2026-12-23): fix implemented by @coder — pyproject.toml, plugin.yaml and __init__.py all read 2.2.1; CHANGELOG.md has a [2.2.1] - 2026-12-23 section (Fixed entry, ticket #41 reference). Static review by @reviewer: APPROVED, no blocking finding. Verified by @verifier: full pytest suite 36 passed / 14 skipped / 0 failed, ruff check clean, runtime __version__ = 2.2.1 (after the orchestrator installed the missing PyYAML test dependency in the worktree venv). Commit pending on branch fix/align-versions-ticket-41. Remaining (owner actions, AC #4 and #5 left unchecked): owner GPG tag sign + release publication after explicit approval (decision-5), then hermes plugins list check on the published artifact.

Owner decision (2026-12-23): two complements added to this corrective release — AC #6 (README.md / README.fr.md version badges 2.1.1 -> 2.2.1, static-review follow-up on ticket #41) and AC #7 (regression test asserting the three version sources stay equal). They will be delivered as separate atomic commits on branch fix/align-versions-ticket-41, then reviewed and verified before push. Status stays In Progress; AC #4 and #5 remain unchecked (owner actions: GPG tag + publish per decision-5, then hermes plugins list on the published artifact).

Complements delivered (2026-12-24): AC #6 and AC #7 implemented by @coder as separate atomic commits on branch fix/align-versions-ticket-41 (README.md:7 / README.fr.md:7 badges version-2.2.1-blue, then new tests/test_version_sync.py asserting pyproject.toml [project].version == plugin.yaml version == __init__.py __version__, stdlib-only, Python 3.10-safe with guarded tomllib import + regex fallback). Static review @reviewer: APPROVED after one blocking finding (tomllib vs Python 3.10) was fixed. Runtime @verifier: VERIFIED — full suite 37 passed / 14 skipped / 0 failed, ruff check clean, helpers return 2.2.1 x3 on both the tomllib path and the 3.10 fallback path. Remaining owner actions unchanged: AC #4 (GPG-signed tag + publish after explicit approval, decision-5) and AC #5 (hermes plugins list on the published artifact) stay unchecked; status stays In Progress.

Closing note (2026-12-24): release fully published and verified — all 7 ACs met. AC #4: PR #42 merged by the owner (merge commit efd985630967dfc404de51741f38ac5032eb5abe on main); Release v2.2.1 published (Gitea release id 92); the forge now serves the owner's GPG-signed annotated tag v2.2.1 (tag object 55f62384f426c66d3c2ba78a5ffe774782fc861b) pointing at the same merge commit efd9856, replacing the auto-generated unsigned lightweight tag created via the web UI — replacement explicitly approved by the owner (decision-5). Caveat for the record: local git tag -v could not run (disk quota exceeded on /tmp, environmental), so cryptographic verification was not re-run; the signature block is present in the tag object. AC #5: Hephaistos (Hermes Agent) verified on the published artifact and commented on ticket #41 on 2026-12-24: 'Vérifié dans la version 2.2.1 : les trois fichiers de version annoncent tous 2.2.1. Le problème est corrigé', then closed ticket #41 (closed_at 2026-12-24T01:22:25+01:00). Follow-ups left open for future tasks (not blocking this closure): PyYAML undeclared as test dependency, and *.egg-info/ not covered by .gitignore.
<!-- SECTION:NOTES:END -->
