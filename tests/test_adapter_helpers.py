"""Behavior tests for the pure helper functions of ``adapter.py`` (TASK-3).

Covers the module-level helpers that do not require a connected client:
``_parse_bool``, ``_log_safe_url``, ``_redact_aesgcm_urls``,
``_is_blocked_ssrf_url``,
``_media_download_blocked``, the content-type/extension sniffers,
``_is_audio_url``/``_is_media_url``, and the platform registration hooks
(``check_requirements``, ``validate_config``, ``is_configured``,
``_env_enablement``, ``_apply_yaml_config``, ``register``).

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3, or the CI lint-and-test job which installs
only pytest/ruff/pyyaml) this module skips cleanly. Only stdlib + pytest +
the local ``adapter`` module are imported here.
"""

import pytest

pytest.importorskip("slixmpp")

try:
    import adapter
except ImportError as exc:
    pytest.skip(
        f"adapter not importable in this interpreter ({exc}); run with the "
        "repo .venv python (see the Hermes core bootstrap in tests/conftest.py)",
        allow_module_level=True,
    )


def _secret_lut(mapping):
    """Replacement for ``adapter._get_scoped_secret`` backed by a dict."""

    def _fake(name, default=None, *args, **kwargs):
        return mapping.get(name, default)

    return _fake


class FakeConfig:
    """Minimal stand-in for the gateway PlatformConfig (only ``extra`` is read)."""

    def __init__(self, extra=None):
        self.extra = extra or {}


# --- _parse_bool -------------------------------------------------------------


def test_parse_bool_truthy_variants():
    for raw in ("1", "true", "TRUE", " yes ", "On"):
        assert adapter._parse_bool(raw) is True
    assert adapter._parse_bool(True) is True


def test_parse_bool_falsy_variants():
    for raw in ("0", "false", "FALSE", " no ", "Off", ""):
        assert adapter._parse_bool(raw) is False
    assert adapter._parse_bool(False) is False


def test_parse_bool_none_and_unknown_use_default():
    assert adapter._parse_bool(None) is False
    assert adapter._parse_bool(None, True) is True
    assert adapter._parse_bool("maybe") is False
    assert adapter._parse_bool("maybe", True) is True


# --- _log_safe_url -----------------------------------------------------------


def test_log_safe_url_redacts_aesgcm_fragment():
    url = "aesgcm://example.com/uploads/abc123#deadbeefkeymaterial"
    safe = adapter._log_safe_url(url)
    assert "deadbeefkeymaterial" not in safe
    assert "<redacted>" in safe
    assert safe.startswith("aesgcm://example.com/uploads/abc123")


def test_log_safe_url_leaves_plain_urls_unchanged():
    url = "https://example.com/photo.jpg?size=large#frag"
    assert adapter._log_safe_url(url) == url
    assert adapter._log_safe_url("") == ""


# --- _redact_aesgcm_urls -----------------------------------------------------


def test_redact_aesgcm_urls_preserves_trailing_closing_paren():
    # OpenCode PR #15 comment 1708: the whole-token pattern must not swallow
    # trailing closers; the fragment key stays inside the masked token.
    redacted = adapter._redact_aesgcm_urls("see (aesgcm://h/f#SECRETKEY) ok")
    assert redacted == "see ([media chiffre]) ok"
    assert "SECRETKEY" not in redacted
    assert "#" not in redacted


def test_redact_aesgcm_urls_preserves_trailing_comma():
    redacted = adapter._redact_aesgcm_urls("aesgcm://h/f#SECRETKEY, next")
    assert redacted == "[media chiffre], next"
    assert "SECRETKEY" not in redacted
    assert "#" not in redacted


def test_redact_aesgcm_urls_masks_ipv6_bracket_host_fully():
    redacted = adapter._redact_aesgcm_urls("aesgcm://[2001:db8::1]/i#SECRETKEY")
    assert redacted == "[media chiffre]"
    assert "SECRETKEY" not in redacted
    assert "2001" not in redacted


def test_redact_aesgcm_urls_masks_uppercase_scheme_fully():
    redacted = adapter._redact_aesgcm_urls("AESGCM://h/f#SECRETKEY")
    assert redacted == "[media chiffre]"
    assert "SECRETKEY" not in redacted


def test_redact_aesgcm_urls_preserves_trailing_closing_bracket_and_brace():
    # Trailing closers ] and } are stripped from the match and kept after
    # the placeholder; the fragment key stays inside the masked token.
    redacted = adapter._redact_aesgcm_urls("aesgcm://h/p#K]")
    assert redacted == "[media chiffre]]"
    assert "#" not in redacted
    redacted = adapter._redact_aesgcm_urls("aesgcm://h/p#K}")
    assert redacted == "[media chiffre]}"
    assert "#" not in redacted


def test_redact_aesgcm_urls_preserves_surrounding_quotes():
    # Quote-wrapped URL: the closing quote stays outside the placeholder,
    # no key/fragment residue inside the masked token.
    redacted = adapter._redact_aesgcm_urls('"aesgcm://h/p#K"')
    assert redacted == '"[media chiffre]"'
    assert "#" not in redacted
    redacted = adapter._redact_aesgcm_urls("'aesgcm://h/p#K'")
    assert redacted == "'[media chiffre]'"
    assert "#" not in redacted


def test_redact_aesgcm_urls_strips_closing_bracket_of_bare_ipv6_host():
    # Bare bracket host (no path/fragment): the host's closing "]" is
    # stripped to after the placeholder. Safe because a bare host carries
    # no fragment/key; pinned as the current (correct) behavior.
    redacted = adapter._redact_aesgcm_urls("aesgcm://[2001:db8::1]")
    assert redacted == "[media chiffre]]"
    assert "#" not in redacted
    assert "2001" not in redacted


def test_redact_aesgcm_urls_preserves_trailing_path_closer():
    # Path ending in ")": the closer is stripped from the match and kept
    # after the placeholder (it may belong to the URL itself — cosmetic
    # only). Pins the current behavior.
    redacted = adapter._redact_aesgcm_urls("aesgcm://h/p)")
    assert redacted == "[media chiffre])"


# --- _is_blocked_ssrf_url ----------------------------------------------------


def test_ssrf_blocked_internal_addresses():
    for url in (
        "http://127.0.0.1/x",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/x",
        "http://[::1]/x",
        "http://192.168.1.1/x",
    ):
        assert adapter._is_blocked_ssrf_url(url) is True, url


def test_ssrf_blocked_empty_hostname():
    assert adapter._is_blocked_ssrf_url("") is True
    assert adapter._is_blocked_ssrf_url("not a url at all") is True


def test_ssrf_allows_public_literal_ip():
    # A public literal IP needs no DNS resolution to be classified.
    assert adapter._is_blocked_ssrf_url("http://8.8.8.8/x") is False


def test_ssrf_allows_unresolvable_name():
    # .invalid is reserved (RFC 2606) and never resolves; the actual fetch is
    # left to fail and log rather than being blocked as SSRF.
    assert adapter._is_blocked_ssrf_url("http://nonexistent-host-zzq.invalid/x") is False


# --- _media_download_blocked -------------------------------------------------


def test_media_download_blocked_loopback_by_default(monkeypatch):
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut({}))
    assert adapter._media_download_blocked("http://127.0.0.1/x") is True
    assert adapter._media_download_blocked("http://8.8.8.8/x") is False


def test_media_download_blocked_opt_out_allows_private(monkeypatch):
    monkeypatch.setattr(
        adapter, "_get_scoped_secret", _secret_lut({"XMPP_ALLOW_PRIVATE_DOWNLOADS": "true"})
    )
    assert adapter._media_download_blocked("http://127.0.0.1/x") is False
    assert adapter._media_download_blocked("http://169.254.169.254/x") is False


# --- content-type / extension sniffers ----------------------------------------

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def test_guess_content_type_magic_bytes():
    assert adapter._guess_content_type(PNG_BYTES) == "image/png"
    assert adapter._guess_content_type(JPEG_BYTES) == "image/jpeg"
    assert adapter._guess_content_type(b"GIF89a" + b"\x00" * 10) == "image/gif"
    assert adapter._guess_content_type(b"ID3" + b"\x00" * 10) == "audio/mp3"
    assert adapter._guess_content_type(b"\x00\x01") == "unknown"
    assert adapter._guess_content_type(b"") == "unknown"


def test_guess_extension_from_data():
    assert adapter._guess_extension_from_data(PNG_BYTES) == ".png"
    assert adapter._guess_extension_from_data(JPEG_BYTES) == ".jpg"
    assert adapter._guess_extension_from_data(b"\x00\x01\x02\x03") == ""


def test_mime_from_extension():
    assert adapter._mime_from_extension(".png") == "image/png"
    assert adapter._mime_from_extension(".MP3") == "audio/mpeg"
    assert adapter._mime_from_extension(".ogg") == "audio/ogg"
    assert adapter._mime_from_extension(".xyz") == "application/octet-stream"


# --- URL classifiers ----------------------------------------------------------


def test_is_audio_url():
    assert adapter._is_audio_url("https://example.com/audio.mp3?token=abc") is True
    assert adapter._is_audio_url("https://example.com/clip.OGG") is True
    assert adapter._is_audio_url("https://example.com/photo.png") is False
    assert adapter._is_audio_url("https://example.com/page.html") is False


def test_is_media_url():
    assert adapter._is_media_url("https://example.com/photo.jpg?size=large") is True
    assert adapter._is_media_url("https://example.com/audio.mp3#frag") is True
    assert adapter._is_media_url("https://example.com/doc.pdf") is True
    assert adapter._is_media_url("https://example.com/page.html") is False


# --- registration hooks --------------------------------------------------------


def test_check_requirements_true_in_venv():
    # The .venv has slixmpp, httpx, PIL and cryptography installed.
    assert adapter.check_requirements() is True


def test_validate_config_and_is_configured(monkeypatch):
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut({}))
    assert adapter.validate_config(FakeConfig({"user_jid": "a@b.c", "password": "pw"})) is True
    assert adapter.is_configured(FakeConfig({"user_jid": "a@b.c", "password": "pw"})) is True
    assert adapter.validate_config(FakeConfig({})) is False
    assert adapter.validate_config(FakeConfig({"user_jid": "a@b.c"})) is False


def test_validate_config_reads_secrets(monkeypatch):
    monkeypatch.setattr(
        adapter,
        "_get_scoped_secret",
        _secret_lut({"XMPP_USER_JID": "a@b.c", "XMPP_PASSWORD": "pw"}),
    )
    assert adapter.validate_config(FakeConfig({})) is True


def test_env_enablement(monkeypatch):
    monkeypatch.setattr(
        adapter,
        "_get_scoped_secret",
        _secret_lut(
            {
                "XMPP_USER_JID": "bot@example.com",
                "XMPP_PASSWORD": "secret",
                "XMPP_SERVER": "example.com",
            }
        ),
    )
    assert adapter._env_enablement() == {
        "user_jid": "bot@example.com",
        "password": "secret",
        "server": "example.com",
    }


def test_env_enablement_none_without_credentials(monkeypatch):
    monkeypatch.setattr(
        adapter, "_get_scoped_secret", _secret_lut({"XMPP_USER_JID": "bot@example.com"})
    )
    assert adapter._env_enablement() is None
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut({}))
    assert adapter._env_enablement() is None


def test_apply_yaml_config_seeds_extra_and_bridges_env(monkeypatch):
    written = {}

    def fake_setter(name, value):
        written[name] = value

    monkeypatch.setattr(adapter, "yaml_env_setter", lambda: fake_setter)
    seeded = adapter._apply_yaml_config(
        {},
        {
            "user_jid": "bot@example.com",
            "allow_all_users": True,
            "allowed_users": "alice@example.com",
        },
    )
    assert seeded == {
        "user_jid": "bot@example.com",
        "allow_all_users": True,
        "allowed_users": "alice@example.com",
    }
    assert written == {
        "XMPP_ALLOW_ALL_USERS": "true",
        "XMPP_ALLOWED_USERS": "alice@example.com",
    }


def test_apply_yaml_config_empty_returns_none(monkeypatch):
    monkeypatch.setattr(adapter, "yaml_env_setter", lambda: lambda name, value: None)
    assert adapter._apply_yaml_config({}, {}) is None


def test_register_kwargs_snapshot():
    """Pin the platform-registration contract the gateway relies on."""

    class RecordingCtx:
        def __init__(self):
            self.kwargs = None

        def register_platform(self, **kwargs):
            self.kwargs = kwargs

    ctx = RecordingCtx()
    adapter.register(ctx)
    kwargs = ctx.kwargs
    assert kwargs is not None
    assert kwargs["name"] == "xmpp"
    assert kwargs["required_env"] == ["XMPP_USER_JID", "XMPP_PASSWORD"]
    assert kwargs["cron_deliver_env_var"] == "XMPP_HOME_CHANNEL"
    assert kwargs["max_message_length"] == 2000
    assert kwargs["display_overrides"] == {"tool_progress_grouping": "separate"}
    assert callable(kwargs["standalone_sender_fn"])
    assert callable(kwargs["adapter_factory"])
    assert kwargs["check_fn"] is adapter.check_requirements
    assert kwargs["validate_config"] is adapter.validate_config
    assert kwargs["is_connected"] is adapter.is_configured
