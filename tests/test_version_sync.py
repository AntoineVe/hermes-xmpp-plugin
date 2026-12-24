"""Regression test for version-source synchronization (TASK-52, ticket #41).

Guards against the drift that caused ticket #41 (release v2.2.0 shipped
``pyproject.toml`` at 2.2.0 while ``plugin.yaml`` and ``__init__.py`` still
read 2.1.1; fixed in 2.2.1). The three version sources must always agree:

* ``pyproject.toml`` — ``[project]`` table ``version`` key (stdlib ``tomllib``
  on Python 3.11+, regex fallback on Python 3.10);
* ``plugin.yaml`` — top-level ``version:`` line (regex, no PyYAML import:
  PyYAML is not a declared dependency);
* ``__init__.py`` — ``__version__`` assignment (regex, the package is not
  imported: it uses relative imports and is not importable standalone).

stdlib only, so the test runs in the CI lint-and-test job.
"""

import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: tomllib is stdlib from 3.11 only
    tomllib = None

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read_pyproject_version() -> str:
    """Return the ``[project]`` version from ``pyproject.toml``.

    Uses stdlib ``tomllib`` when available (Python 3.11+); on Python 3.10
    (``tomllib is None``) falls back to a regex parse restricted to the
    ``[project]`` section, so the guard stays active on 3.10.
    """
    if tomllib is not None:
        with open(REPO_ROOT / "pyproject.toml", "rb") as f:
            return tomllib.load(f)["project"]["version"]
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    section = re.search(
        r"^\[project\][^\n]*\n(.*?)(?=^\[|\Z)", text, re.MULTILINE | re.DOTALL
    )
    assert section, "no [project] table found in pyproject.toml"
    match = re.search(r'^version\s*=\s*"([^"]+)"', section.group(1), re.MULTILINE)
    assert match, "no version key in the [project] table of pyproject.toml"
    return match.group(1)


def _read_plugin_yaml_version() -> str:
    """Return the top-level ``version:`` value from ``plugin.yaml`` (regex, no yaml import)."""
    text = (REPO_ROOT / "plugin.yaml").read_text(encoding="utf-8")
    match = re.search(r"^version:\s*(\S+)", text, re.MULTILINE)
    assert match, "no top-level 'version:' line found in plugin.yaml"
    # Tolerate a quoted YAML scalar (e.g. version: "2.2.1").
    return match.group(1).strip("\"'")


def _read_init_version() -> str:
    """Return the ``__version__`` value from ``__init__.py`` (regex, no package import)."""
    text = (REPO_ROOT / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r"^__version__\s*=\s*[\"']([^\"']+)[\"']", text, re.MULTILINE)
    assert match, "no __version__ assignment found in __init__.py"
    return match.group(1)


def test_version_sources_are_synchronized():
    """The three version sources (pyproject.toml, plugin.yaml, __init__.py) must be equal."""
    versions = {
        "pyproject.toml [project] version": _read_pyproject_version(),
        "plugin.yaml top-level version": _read_plugin_yaml_version(),
        "__init__.py __version__": _read_init_version(),
    }
    assert len(set(versions.values())) == 1, (
        "Version drift between the three plugin version sources "
        "(ticket #41 regression guard): "
        + ", ".join(f"{source} = {value}" for source, value in versions.items())
    )
