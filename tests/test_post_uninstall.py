"""Tests for ``post_uninstall.py`` (TASK-3) — system-python-safe.

These tests import only stdlib + pytest + the local flat modules
(``post_uninstall``, ``hermes_xmpp_plugin_common``), so they RUN under the
system python3 and in the CI lint-and-test job (which installs only
pytest/ruff/pyyaml — no slixmpp, no Hermes core).

Covered, on a tmp hermes home:
* ``main(["--hermes-home", ..., "--omemo", "--non-interactive"])`` exits 0,
  removes the plugin entries and the ``display.platforms.xmpp`` key from
  config.yaml (leaving a backup), deletes both OMEMO store files, and
  preserves the ``XMPP_*`` variables in .env;
* without ``--omemo`` the OMEMO stores are kept;
* a second run is idempotent (still exit 0).
"""

import post_uninstall

CONFIG = """\
plugins:
  enabled:
    - xmpp-platform
    - other-plugin
display:
  platforms:
    xmpp:
      tool_progress_grouping: separate
  theme: dark
"""

ENV = """\
XMPP_USER_JID="bot@example.com"
XMPP_PASSWORD="secret"
"""


def _build_home(tmp_path):
    home = tmp_path / "hermes"
    home.mkdir()
    (home / "config.yaml").write_text(CONFIG)
    (home / ".env").write_text(ENV)
    omemo_plugin_data = home / "plugin-data" / "xmpp-platform" / "omemo.json"
    omemo_plugin_data.parent.mkdir(parents=True)
    omemo_plugin_data.write_text("{}")
    omemo_legacy = home / "sessions" / "omemo.json"
    omemo_legacy.parent.mkdir(parents=True)
    omemo_legacy.write_text("{}")
    return home, omemo_plugin_data, omemo_legacy


def test_full_cleanup_removes_plugin_state(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_PROFILE", raising=False)
    home, omemo_plugin_data, omemo_legacy = _build_home(tmp_path)

    rc = post_uninstall.main(
        ["--hermes-home", str(home), "--omemo", "--non-interactive"]
    )

    assert rc == 0

    # config.yaml: plugin entries and the display key removed, the rest kept.
    text = (home / "config.yaml").read_text()
    assert "xmpp-platform" not in text
    assert "tool_progress_grouping" not in text
    assert "other-plugin" in text
    assert "theme: dark" in text

    # A backup of the original config was created first.
    backup = home / "config.yaml.postuninstall-backup"
    assert backup.exists()
    assert "xmpp-platform" in backup.read_text()

    # Both OMEMO store locations deleted.
    assert not omemo_plugin_data.exists()
    assert not omemo_legacy.exists()

    # XMPP_* credentials in .env are deliberately preserved.
    env_text = (home / ".env").read_text()
    assert "XMPP_USER_JID" in env_text
    assert "XMPP_PASSWORD" in env_text


def test_run_twice_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_PROFILE", raising=False)
    home, _omemo_plugin_data, _omemo_legacy = _build_home(tmp_path)
    argv = ["--hermes-home", str(home), "--omemo", "--non-interactive"]

    assert post_uninstall.main(argv) == 0
    config_after_first = (home / "config.yaml").read_text()
    assert post_uninstall.main(argv) == 0

    # Second run changes nothing further and still exits 0.
    assert (home / "config.yaml").read_text() == config_after_first
    assert "xmpp-platform" not in config_after_first


def test_omemo_stores_kept_without_flag(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_PROFILE", raising=False)
    home, omemo_plugin_data, omemo_legacy = _build_home(tmp_path)

    rc = post_uninstall.main(["--hermes-home", str(home), "--non-interactive"])

    assert rc == 0
    # Config cleanup still happened ...
    assert "xmpp-platform" not in (home / "config.yaml").read_text()
    # ... but the OMEMO stores are opt-in and were kept.
    assert omemo_plugin_data.exists()
    assert omemo_legacy.exists()
