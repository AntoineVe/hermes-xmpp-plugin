"""Test bootstrap for the plugin repository.

The repository root is itself a Hermes plugin (``__init__.py`` + ``adapter.py``
at the root), so it must NOT be importable as a package during tests: a bare
``__init__.py`` on ``sys.path`` is imported as a top-level module named
``__init__`` and its relative imports collapse with
"attempted relative import with no known parent package".

Putting this conftest in ``tests/`` instead of relying on ``pythonpath = .``
keeps the repository root off pytest's import path while still letting the test
modules import the flat helper modules (``hermes_xmpp_plugin_common``) that sit
beside the plugin files.
"""

import importlib.util
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# --- Hermes core source bootstrap (TASK-2 SSRF regression tests) ------------
# tests/test_ssrf_redirect.py imports the plugin ``adapter`` module, which
# needs the Hermes core source tree (``gateway``, ``utils``, ...). Put that
# tree on sys.path ONLY when the tests run with the repository's own .venv
# python: the system python3 in this environment can also import the core
# once the source is on sys.path, and the SSRF tests must SKIP (not run)
# under it so the pre-existing system-python suite keeps passing. Set
# HERMES_SRC to override the core source location.
_HERMES_SRC = os.environ.get("HERMES_SRC", "/opt/hermes-agent")
_REPO_VENV = (REPO_ROOT / ".venv").resolve()
if (
    Path(sys.prefix).resolve() == _REPO_VENV
    and os.path.isdir(_HERMES_SRC)
    and importlib.util.find_spec("gateway") is None
):
    sys.path.insert(0, _HERMES_SRC)
