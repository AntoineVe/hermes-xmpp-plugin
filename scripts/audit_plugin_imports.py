#!/usr/bin/env python3
"""Audit Hermes-core imports of this plugin against the public plugin API.

Scans every ``*.py`` file directly under ``--root`` (the repository root by
default; ``tests/`` and ``.venv/`` are not scanned) and collects every
``import X`` / ``from X import ...`` whose top-level package is a Hermes-core
package (``gateway``, ``tools``, ``plugins``, ``agent``, ``utils``,
``speech``, ``hermes_constants``, ``hermes_state``, ``hermes_cli``).

Each collected module must be allowlisted by the public plugin API
(``hermes_cli/data/plugin_api.json`` from the installed Hermes Agent) or appear
in ``JUSTIFIED_EXCEPTIONS`` below. Anything else is a violation and makes the
script exit 1, so CI fails when a plugin starts depending on a private Hermes
module that is not an explicit, documented exception.

Usage:
    python3 scripts/audit_plugin_imports.py [--root DIR] [--api-json FILE]

Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from importlib import resources
from pathlib import Path

# Hermes-core top-level packages whose imports are audited.
WATCHED_TOP_LEVEL = {
    "gateway",
    "tools",
    "plugins",
    "agent",
    "utils",
    "speech",
    "hermes_constants",
    "hermes_state",
    "hermes_cli",
}

# Private Hermes-core imports that are intentional and documented. Each entry
# must be re-justified on every Hermes upgrade (this gate re-runs the audit
# against the new version's plugin_api.json).
JUSTIFIED_EXCEPTIONS = {
    "speech.transcription.transcriber": (
        "no public consume-side STT seam at v1.0.7 "
        "(agent.transcription_provider is for defining providers); "
        "same lazy import pattern as the bundled discord adapter; "
        "re-audited on every Hermes upgrade via this gate"
    ),
    "tools.tts_tool": (
        "no public consume-side TTS seam at v1.0.7 "
        "(agent.tts_provider is for defining providers); "
        "same lazy import pattern as the bundled discord adapter; "
        "re-audited on every Hermes upgrade via this gate"
    ),
}


def find_api_json(explicit: str | None) -> Path:
    """Locate the plugin_api.json allowlist file."""
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise SystemExit(f"error: --api-json not found: {path}")
        return path
    try:
        candidate = resources.files("hermes_cli") / "data" / "plugin_api.json"
        if candidate.is_file():
            return Path(str(candidate))
    except (ImportError, ModuleNotFoundError, TypeError):
        pass
    hermes_src = os.environ.get("HERMES_SRC")
    if hermes_src:
        candidate = Path(hermes_src) / "hermes_cli" / "data" / "plugin_api.json"
        if candidate.is_file():
            return candidate
    raise SystemExit(
        "error: cannot locate hermes_cli/data/plugin_api.json; "
        "run inside a Hermes Agent install, set HERMES_SRC, or pass --api-json"
    )


def load_allowlist(api_json: Path) -> set[str]:
    """Load allowlist module prefixes from plugin_api.json.

    Entry format: ``"module.path"`` (allows that module and its submodules)
    or ``"module.path:Name"`` (allows that one name; the ``:Name`` part is
    stripped here because importing the module is what we audit).
    """
    data = json.loads(api_json.read_text(encoding="utf-8"))
    raw_entries: list[str] = []
    if isinstance(data, dict):
        groups = data.get("groups", [])
        if isinstance(groups, list):
            for group in groups:
                if isinstance(group, dict):
                    raw_entries.extend(group.get("entries", []))
        # Also tolerate a flat {"entries": [...]} shape.
        if isinstance(data.get("entries"), list):
            raw_entries.extend(data["entries"])
    elif isinstance(data, list):
        raw_entries.extend(data)
    entries = set()
    for entry in raw_entries:
        if isinstance(entry, str) and entry.strip():
            entries.add(entry.split(":", 1)[0].strip())
    if not entries:
        raise SystemExit(f"error: no allowlist entries found in {api_json}")
    return entries


def is_allowed(module: str, entries: set[str]) -> bool:
    """True if some allowlist entry covers ``module`` (or a parent of it)."""
    return any(module == entry or module.startswith(entry + ".") for entry in entries)


def justified_root(module: str) -> str | None:
    """Return the justified-exception root covering ``module``, if any."""
    for root in JUSTIFIED_EXCEPTIONS:
        if module == root or module.startswith(root + "."):
            return root
    return None


def collect_imports(py_file: Path) -> list[tuple[int, str]]:
    """Collect (line, module) pairs of audited Hermes-core imports in a file."""
    try:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    except SyntaxError as exc:
        print(f"warning: skipping unparseable file {py_file}: {exc}", file=sys.stderr)
        return []
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module = alias.name
                if module.split(".", 1)[0] in WATCHED_TOP_LEVEL:
                    found.append((node.lineno, module))
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import (from . import x) — not Hermes-core
                continue
            module = node.module or ""
            if not module:
                continue
            if module.split(".", 1)[0] not in WATCHED_TOP_LEVEL:
                continue
            if "." in module:
                found.append((node.lineno, module))
            else:
                # "from package import submodule" — audit the submodules.
                for alias in node.names:
                    found.append((node.lineno, f"{module}.{alias.name}"))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit plugin Hermes-core imports against the public plugin API."
    )
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent),
        help="directory whose top-level *.py files are scanned "
        "(default: the repository root)",
    )
    parser.add_argument(
        "--api-json",
        default=None,
        help="override path to plugin_api.json "
        "(default: hermes_cli/data/plugin_api.json from the installed Hermes)",
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"error: --root is not a directory: {root}", file=sys.stderr)
        return 2
    api_json = find_api_json(args.api_json)
    entries = load_allowlist(api_json)

    py_files = sorted(root.glob("*.py"))
    if not py_files:
        print(f"error: no *.py files directly under {root}", file=sys.stderr)
        return 2

    checked = 0
    violations: list[tuple[str, int, str]] = []
    notes: set[tuple[str, int, str]] = set()
    for py_file in py_files:
        for lineno, module in collect_imports(py_file):
            checked += 1
            if is_allowed(module, entries):
                continue
            root_cause = justified_root(module)
            if root_cause is not None:
                notes.add((py_file.name, lineno, root_cause))
            else:
                violations.append((py_file.name, lineno, module))

    for filename, lineno, root_cause in sorted(notes):
        print(
            f"NOTE: {filename}:{lineno}: justified private import "
            f"'{root_cause}': {JUSTIFIED_EXCEPTIONS[root_cause]}"
        )

    if violations:
        for filename, lineno, module in violations:
            print(
                f"VIOLATION: {filename}:{lineno}: import of '{module}' is not in "
                "the public plugin API and not a justified exception"
            )
        print(
            f"AUDIT_FAILED: {len(violations)} non-allowlisted import(s) "
            f"in {root} (API: {api_json})"
        )
        return 1

    print(
        f"AUDIT_OK: {checked} Hermes-core import(s) checked in {len(py_files)} "
        f"file(s) under {root} against {api_json} "
        f"({len(entries)} allowlist entries, {len(notes)} justified exception(s))"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
