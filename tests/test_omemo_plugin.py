"""Tests for ``omemo_plugin.py`` storage-path resolution (TASK-3).

The path resolution is what these tests pin:
* an explicit ``{"storage_path": ...}`` config wins;
* an empty config falls back to ``plugin_data_dir("xmpp-platform")/"omemo.json"``
  under ``$HERMES_HOME`` (set to a tmp dir via monkeypatch before
  construction; the Hermes core ``get_hermes_home`` reads the env live);
* ``allow_untrusted`` config flag drives ``_allow_untrusted`` / ``_btbv_enabled``.

``JSONFileStorage`` is replaced with a recording stub so no real key store is
touched; the slixmpp ``BasePlugin.__init__`` accepts a falsy ``xmpp`` (it only
skips the ``api`` wrapper), so the plugin is constructed with ``xmpp=None``.

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3, or the CI lint-and-test job which installs
only pytest/ruff/pyyaml) this module skips cleanly.
"""

from pathlib import Path

import pytest

pytest.importorskip("slixmpp")

try:
    import plugins.plugin_storage  # noqa: F401  (Hermes core, repo .venv only)

    import omemo_plugin
except ImportError as exc:
    pytest.skip(
        f"omemo_plugin/hermes core not importable in this interpreter ({exc}); "
        "run with the repo .venv python (see tests/conftest.py)",
        allow_module_level=True,
    )


class _StorageStub:
    """Recording stand-in for ``omemo_plugin.JSONFileStorage``."""

    instances = []

    def __init__(self, path):
        self.path = Path(path)
        self.sanitize_calls = 0
        _StorageStub.instances.append(self)

    def sanitize_device_lists(self):
        self.sanitize_calls += 1
        return 0


@pytest.fixture
def storage_stub(monkeypatch):
    _StorageStub.instances = []
    monkeypatch.setattr(omemo_plugin, "JSONFileStorage", _StorageStub)
    return _StorageStub


def test_storage_path_config_wins(tmp_path, storage_stub):
    custom = tmp_path / "custom" / "omemo.json"
    plugin = omemo_plugin.HermesOMEMO(None, {"storage_path": str(custom)})
    assert len(storage_stub.instances) == 1
    assert storage_stub.instances[0].path == custom
    assert plugin._storage_path == custom
    # The store is sanitized at construction (repairs dangling device lists).
    assert storage_stub.instances[0].sanitize_calls == 1


def test_storage_path_fallback_plugin_data_dir(tmp_path, monkeypatch, storage_stub):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    plugin = omemo_plugin.HermesOMEMO(None, {})
    expected = tmp_path / "plugin-data" / "xmpp-platform" / "omemo.json"
    assert len(storage_stub.instances) == 1
    assert storage_stub.instances[0].path == expected
    assert plugin._storage_path == expected


def test_allow_untrusted_default_and_config(tmp_path, storage_stub):
    default_plugin = omemo_plugin.HermesOMEMO(None, {"storage_path": str(tmp_path / "a.json")})
    assert default_plugin._allow_untrusted is True
    assert default_plugin._btbv_enabled is True

    strict_plugin = omemo_plugin.HermesOMEMO(
        None, {"storage_path": str(tmp_path / "b.json"), "allow_untrusted": False}
    )
    assert strict_plugin._allow_untrusted is False
    assert strict_plugin._btbv_enabled is False
