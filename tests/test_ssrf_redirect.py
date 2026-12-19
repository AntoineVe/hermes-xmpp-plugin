"""RED regression tests for backlog TASK-2 (redirect-based SSRF in media downloads).

Current defect (adapter.py:380): ``self._http = httpx.AsyncClient(timeout=300.0,
follow_redirects=True)`` with NO SSRF redirect guard. The pre-flight check
``_media_download_blocked`` (adapter.py:290) only validates the INITIAL url, so
a public URL answering ``302 Location: http://169.254.169.254/...`` is followed
to a private/internal address (cloud metadata endpoint).

These tests pin the EXPECTED fixed behavior against the planned module-level
factory ``adapter._build_http_client()`` (the production fix is a separate
mission; adapter.py must NOT be modified here):

* default: the factory returns the Hermes core SSRF-guarded client
  (``gateway.platforms.helpers.platform_http_client``), i.e. follow_redirects
  enabled and ``ssrf_redirect_guard`` among the response event hooks;
* operator opt-out ``XMPP_ALLOW_PRIVATE_DOWNLOADS=true``: plain httpx client
  with no guard hook (opt-out must keep working);
* functional: a 302 to the cloud metadata address is refused, the exception
  mentions blocked/private, and the metadata URL is never fetched;
* functional: a 302 to a safe target is still followed (guard does not break
  normal redirects);
* pin: pre-flight ``_media_download_blocked`` keeps its current semantics
  (direct private/loopback URLs blocked by default, allowed with the opt-out).

Environment: run with the repo .venv python (tests/conftest.py bootstraps the
Hermes core source onto sys.path only for that interpreter). Under any other
interpreter (e.g. system python3) this module skips cleanly. Async tests use
``asyncio.run`` wrappers because the .venv has no pytest-asyncio.
"""

import asyncio
import http.server
import threading
from urllib.parse import urlparse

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

METADATA_URL = "http://169.254.169.254/latest/meta-data"
SAFE_BODY = b"safe-body"
OPT_OUT_KEY = "XMPP_ALLOW_PRIVATE_DOWNLOADS"


def _run(coro):
    """Run a coroutine on a fresh event loop (no pytest-asyncio in the .venv)."""
    return asyncio.run(coro)


def _response_hook_names(client):
    """Names of the client's response event hooks (httpx stores them privately)."""
    hooks = getattr(client, "_event_hooks", None) or {}
    return [getattr(h, "__name__", "") for h in hooks.get("response", [])]


def _secret_lut(opt_out_value):
    """Replacement for ``adapter._get_scoped_secret`` fixing the opt-out read."""

    def _fake(name, *args, **kwargs):
        return opt_out_value if name == OPT_OUT_KEY else None

    return _fake


class _RedirectHandler(http.server.BaseHTTPRequestHandler):
    """Loopback stdlib server answering the redirect scenarios."""

    def do_GET(self):  # noqa: N802 (stdlib callback naming)
        self.server.hits.append(self.path)
        if self.path == "/redirect-metadata":
            self.send_response(302)
            self.send_header("Location", METADATA_URL)
            self.end_headers()
        elif self.path == "/redirect-safe":
            self.send_response(302)
            self.send_header(
                "Location", f"http://127.0.0.1:{self.server.server_port}/final"
            )
            self.end_headers()
        elif self.path == "/final":
            self.send_response(200)
            self.send_header("Content-Length", str(len(SAFE_BODY)))
            self.end_headers()
            self.wfile.write(SAFE_BODY)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass  # keep test output clean


@pytest.fixture
def redirect_server():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
    server.hits = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def ssrf_policy(monkeypatch):
    """Patch the Hermes core URL-safety policy for the functional tests:
    loopback is allowed, everything else (incl. 169.254.169.254) stays blocked.

    Returns the list of hosts the connect-time guard was asked to dial, so a
    test can assert the metadata address was never fetched.
    """
    import utils.url_safety as url_safety

    dialed = []

    def fake_is_safe_url(url):
        host = (urlparse(url).hostname or "").strip("[]")
        return host in ("127.0.0.1", "localhost")

    def fake_connect_ips(host, port, scheme, *, public_only=False):
        dialed.append(host)
        if host not in ("127.0.0.1", "localhost"):
            raise url_safety.SSRFConnectionBlocked(
                f"Blocked request to private/internal address during connect: {host}"
            )
        return ["127.0.0.1"]

    # ssrf_redirect_guard imports is_safe_url inside the function body, and the
    # guarded transport looks _resolved_http_connect_ips up as a module global
    # at call time, so patching the module attributes is effective.
    monkeypatch.setattr(url_safety, "is_safe_url", fake_is_safe_url)
    monkeypatch.setattr(url_safety, "_resolved_http_connect_ips", fake_connect_ips)
    return dialed


def test_factory_uses_ssrf_guarded_client_by_default(monkeypatch):
    """Default factory output must be the core SSRF-guarded client:
    follow_redirects enabled and ssrf_redirect_guard in the response hooks."""
    monkeypatch.delenv(OPT_OUT_KEY, raising=False)
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(None))
    client = adapter._build_http_client()
    try:
        assert client.follow_redirects is True
        assert "ssrf_redirect_guard" in _response_hook_names(client)
    finally:
        _run(client.aclose())


def test_factory_opt_out_returns_plain_client(monkeypatch):
    """XMPP_ALLOW_PRIVATE_DOWNLOADS=true must keep working: the factory returns
    a plain follow-redirects client with NO ssrf_redirect_guard hook."""
    monkeypatch.setenv(OPT_OUT_KEY, "true")
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut("true"))
    client = adapter._build_http_client()
    try:
        assert client.follow_redirects is True
        assert "ssrf_redirect_guard" not in _response_hook_names(client)
    finally:
        _run(client.aclose())


def test_redirect_to_cloud_metadata_blocked(redirect_server, ssrf_policy, monkeypatch):
    """A public URL 302-ing to the cloud metadata address must be refused: the
    fetch raises an error mentioning blocked/private and the metadata URL is
    never dialed."""
    monkeypatch.delenv(OPT_OUT_KEY, raising=False)
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(None))
    client = adapter._build_http_client()
    base = f"http://127.0.0.1:{redirect_server.server_port}"

    async def _fetch():
        try:
            return await client.get(f"{base}/redirect-metadata")
        finally:
            await client.aclose()

    with pytest.raises(ValueError) as excinfo:
        _run(_fetch())
    message = str(excinfo.value).lower()
    assert "blocked" in message or "private" in message
    # the redirect target was never dialed ...
    assert "169.254.169.254" not in ssrf_policy
    # ... and the loopback server only ever saw the initial request
    assert redirect_server.hits == ["/redirect-metadata"]


def test_redirect_to_safe_target_followed(redirect_server, ssrf_policy, monkeypatch):
    """The guard must not break normal redirects: a 302 to a safe target on the
    same loopback server is followed and the final body is returned."""
    monkeypatch.delenv(OPT_OUT_KEY, raising=False)
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(None))
    client = adapter._build_http_client()
    base = f"http://127.0.0.1:{redirect_server.server_port}"

    async def _fetch():
        try:
            return await client.get(f"{base}/redirect-safe")
        finally:
            await client.aclose()

    response = _run(_fetch())
    assert response.status_code == 200
    assert response.content == SAFE_BODY
    assert redirect_server.hits == ["/redirect-safe", "/final"]


def test_preflight_still_blocks_direct_private_url(monkeypatch):
    """Pin of existing pre-flight behavior the fix must preserve: direct
    private/loopback URLs are blocked by default and allowed with the
    operator opt-out."""
    monkeypatch.delenv(OPT_OUT_KEY, raising=False)
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut(None))
    assert adapter._media_download_blocked("http://169.254.169.254/") is True
    assert adapter._media_download_blocked("http://127.0.0.1/x") is True

    monkeypatch.setenv(OPT_OUT_KEY, "true")
    monkeypatch.setattr(adapter, "_get_scoped_secret", _secret_lut("true"))
    assert adapter._media_download_blocked("http://169.254.169.254/") is False
    assert adapter._media_download_blocked("http://127.0.0.1/x") is False
