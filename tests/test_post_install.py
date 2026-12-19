"""Tests for ``post_install.py`` (TASK-3) — system-python-safe.

These tests import only stdlib + pytest + the local flat modules
(``post_install``, ``hermes_xmpp_plugin_common``), so they RUN under the
system python3 and in the CI lint-and-test job (which installs only
pytest/ruff/pyyaml — no slixmpp, no Hermes core).

Covered:
* ``main(["--hermes-home", ...])`` on a headless (non-tty) run returns 0 and,
  since TASK-4, does NOT create/modify ``config.yaml`` and does not write
  ``XMPP_AVATAR_PATH`` when no avatar is set;
* ``_write_avatar`` upserts a single quoted ``XMPP_AVATAR_PATH`` entry and is
  idempotent across re-runs;
* ``get_hermes_home`` / ``get_profile_dir`` precedence
  (cli > env > active_profile file > default) on tmp dirs.
"""

import io
import sys

import post_install
from hermes_xmpp_plugin_common import DEFAULT_HERMES_HOME, get_hermes_home, get_profile_dir


def test_main_headless_returns_zero_without_touching_config(tmp_path, monkeypatch):
    """Headless run: no config.yaml created/modified, no avatar written."""
    monkeypatch.delenv("HERMES_PROFILE", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))  # isatty() -> False
    config = tmp_path / "config.yaml"
    config.write_text("plugins:\n  enabled:\n    - other-plugin\n")

    rc = post_install.main(["--hermes-home", str(tmp_path)])

    assert rc == 0
    # TASK-4 removed the config.yaml write from post_install.
    assert config.read_text() == "plugins:\n  enabled:\n    - other-plugin\n"
    # No avatar prompt happened (non-tty), so no .env write either.
    assert not (tmp_path / ".env").exists()


def test_main_headless_preserves_existing_avatar(tmp_path, monkeypatch):
    monkeypatch.delenv("HERMES_PROFILE", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))  # isatty() -> False
    env = tmp_path / ".env"
    env.write_text('XMPP_AVATAR_PATH="/tmp/existing.png"\n')

    rc = post_install.main(["--hermes-home", str(tmp_path)])

    assert rc == 0
    assert env.read_text() == 'XMPP_AVATAR_PATH="/tmp/existing.png"\n'


def test_write_avatar_idempotent_single_quoted_entry(tmp_path):
    env = tmp_path / ".env"
    env.write_text('XMPP_USER_JID="bot@example.com"\n')

    post_install._write_avatar(env, "/tmp/avatar.png")
    post_install._write_avatar(env, "/tmp/avatar.png")

    content = env.read_text()
    assert content.count("XMPP_AVATAR_PATH") == 1
    assert 'XMPP_AVATAR_PATH="/tmp/avatar.png"' in content
    assert 'XMPP_USER_JID="bot@example.com"' in content


def test_write_avatar_upsert_replaces_prior_value(tmp_path):
    env = tmp_path / ".env"
    env.write_text('XMPP_AVATAR_PATH="old.png"\nOTHER_VAR=1\n')

    post_install._write_avatar(env, "new.png")

    content = env.read_text()
    assert content.count("XMPP_AVATAR_PATH") == 1
    assert 'XMPP_AVATAR_PATH="new.png"' in content
    assert "old.png" not in content
    assert "OTHER_VAR=1" in content


def test_get_hermes_home_precedence(tmp_path, monkeypatch):
    cli_home = tmp_path / "cli_home"
    env_home = tmp_path / "env_home"

    # CLI argument wins over the environment.
    monkeypatch.setenv("HERMES_HOME", str(env_home))
    assert get_hermes_home(str(cli_home)) == cli_home.resolve()

    # Environment wins when no CLI value is given.
    assert get_hermes_home(None) == env_home.resolve()

    # Default when neither is set.
    monkeypatch.delenv("HERMES_HOME", raising=False)
    assert get_hermes_home(None) == DEFAULT_HERMES_HOME


def test_get_profile_dir_precedence(tmp_path, monkeypatch):
    home = tmp_path / "hermes"
    home.mkdir()

    # Explicit profile argument wins.
    monkeypatch.setenv("HERMES_PROFILE", "envprof")
    assert get_profile_dir(home, "work") == home / "profiles" / "work"

    # Then the HERMES_PROFILE env var.
    assert get_profile_dir(home, None) == home / "profiles" / "envprof"

    # Then the sticky active_profile file.
    monkeypatch.delenv("HERMES_PROFILE", raising=False)
    (home / "active_profile").write_text("sticky\n")
    assert get_profile_dir(home, None) == home / "profiles" / "sticky"

    # Fall back to the base hermes home.
    (home / "active_profile").unlink()
    assert get_profile_dir(home, None) == home
