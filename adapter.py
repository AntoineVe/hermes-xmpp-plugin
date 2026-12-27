import asyncio
import errno
import hashlib
import io
import ipaddress
import logging
import math
import os
import re
import secrets
import shutil
import socket
import ssl
import uuid
import xml.etree.ElementTree as ET
from collections import OrderedDict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from gateway.config import Platform
from gateway.platforms._shared import (
    get_scoped_secret as _get_scoped_secret,
)
from gateway.platforms._shared import (
    yaml_env_setter,
)
from gateway.platforms.base import (
    BasePlatformAdapter,
    MessageEvent,
    MessageType,
    ProcessingOutcome,
    SendResult,
    cache_media_bytes,
    validate_inbound_media_size,
)
from gateway.platforms.helpers import MessageDeduplicator, platform_http_client
from PIL import Image
from plugins.plugin_storage import plugin_data_dir
from slixmpp import JID, ClientXMPP
from slixmpp.exceptions import PresenceError
from slixmpp.plugins.base import register_plugin
from slixmpp.stanza import Message

# R-C5 (PR #37 targeted review): fcntl is POSIX-only. An unconditional
# module-level import made the whole plugin unimportable on non-POSIX
# interpreters, while decision-23 accepts only the POSIX runtime limitation,
# not an import-time hard failure. Fall back to None and degrade gracefully
# in the lock helpers (logged lock_timeout path); zero behavior change on
# POSIX.
try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX interpreters only
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# XMPP servers and clients choke on very large stanzas, so send() splits every
# reply into wire-sized chunks (see _send_text below). MAX_MESSAGE_LENGTH is
# declared at the true ceiling (below) so the gateway's progress-text and
# cron-delivery paths do not assume the 4096 default, and splits_long_messages
# tells the delivery router that send() chunks natively and should receive the
# full payload rather than a pre-truncated one.
_WIRE_CHUNK_SIZE = 2000

# TASK-23 (reviewer task23 F5): per-chat cap on the XEP-0424 retraction
# window. ``_retractable_ids`` keeps only the last ``_RETRACTABLE_IDS_CAP``
# ids per chat (deque maxlen trims the oldest on insert) so a long-lived
# chat cannot grow the mapping without bound. Recent ids stay retractable;
# ids that fall out of the window are refused by ``delete_message`` like any
# unknown id. Pruning the whole chat entry on disconnect was considered and
# rejected: ids sent before a reconnect are still on the wire and remain
# valid retraction targets, so only the per-chat window is bounded.
_RETRACTABLE_IDS_CAP = 50

# OpenCode PR #15 comments 1702/1703 (W3 / defensive reply-target tracking):
# separate bounded per-chat caps for plaintext authorizations vs protected
# tombstones. Plaintext eviction only yields ``unknown``; protected eviction
# latches anchor-only saturation for that chat (no new clear authorizations
# may be added afterwards; already-known disjoint clear entries remain until
# expiration or protected purge).
_PLAINTEXT_REPLY_TARGETS_CAP = 500
_PROTECTED_REPLY_TARGETS_CAP = 2048
# Separate bounded windows for outbound target/chain protection bookkeeping
# (PR #15 / decision-19): kept independent from ``_retractable_ids`` so
# retractability eviction or cleanup never drops protected evidence or lets an
# unknown/evicted id appear known-clear.
_OUTBOUND_PLAINTEXT_TARGETS_CAP = 500
_OUTBOUND_PROTECTED_TARGETS_CAP = 2048
_OUTBOUND_CORRECTION_LINKS_CAP = 2048
_OUTBOUND_AMBIGUOUS_TARGETS_CAP = 2048
_OUTBOUND_INDEPENDENT_TARGETS_CAP = 2048

# Disjoint identifier namespaces for inbound reply targets:
# - DM uses ``dm`` (raw/origin id)
# - MUC separates ``room_canonical`` (room-assigned XEP-0359 stanza-id) from
#   ``raw`` (message id / origin-id fallback). Only ``room_canonical`` or
#   ``dm`` may carry a cleartext XEP-0461 <reply/> link.
_REPLY_TARGET_NS_DM = "dm"
_REPLY_TARGET_NS_ROOM_CANONICAL = "room_canonical"
_REPLY_TARGET_NS_RAW = "raw"

# Explicit per-(chat, namespace, message_id) classification states for inbound
# reply targets. Absence/eviction is always treated as ``unknown`` (fail-closed:
# never permission for plaintext emission or a cleartext <reply/> link).
_REPLY_TARGET_PLAINTEXT = "known_plaintext"
_REPLY_TARGET_PROTECTED = "known_protected"
_REPLY_TARGET_UNKNOWN = "unknown"


@dataclass(frozen=True)
class _OutboundTargetResolution:
    """Resolved outbound target provenance and protection state for one chat."""

    root_id: Optional[str]
    chain_ids: frozenset[str]
    protection: str
    reason: str

# Single definitions of the WARNING logs emitted by _send_text when a reply
# target is not known_plaintext (never include user content, keys or secrets):
# - thread broken when an encrypted body is emitted without a cleartext <reply/>;
# - refusal when no encrypted stanza can be emitted for a protected/unknown target.
_THREAD_BROKEN_OMEMO_WARNING = (
    "XMPP: thread broken: reply target state=%s; no cleartext <reply/>"
    " attached — sending encrypted body unthreaded"
    " (OpenCode PR #15 comments 1702/1703)"
)
_REPLY_PLAINTEXT_REFUSED_WARNING = (
    "XMPP: reply send refused: target state=%s; refusing plaintext emission"
    " without OMEMO encryption (OpenCode PR #15 comments 1702/1703)"
)
# Fixed content-free warning for an outbound text stanza whose actual wire id
# does not satisfy the instance-issued expected-id authority check.
_OUTBOUND_TARGET_ID_CLEAR_REFUSED_WARNING = (
    "XMPP: outbound text target id authority mismatch; refusing known-clear provenance"
)


def _omemo_available() -> bool:
    try:
        import slixmpp_omemo  # noqa: F401
        return True
    except Exception:
        return False


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    s = str(value).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off", ""):
        return False
    return default


def _parse_positive_float(value: Any, default: float = 300.0) -> float:
    """Parse a positive finite float from a scoped secret (TASK-13).

    Used for ``XMPP_MUC_JOIN_TIMEOUT`` (seconds). ``None``/empty falls back
    to ``default`` silently; an unparseable, non-finite (NaN/inf) or
    non-positive value logs a warning and falls back to ``default``. Never
    raises. The warning has a single site (TASK-16/F1) and renders the
    default with ``%g`` so integral values read "falling back to 300"
    rather than "300.0" (TASK-16/F5), matching the README prose.
    """
    if value is None or str(value).strip() == "":
        return default
    raw = value
    parsed = None
    try:
        parsed = float(raw)
    except (ValueError, TypeError):
        pass
    if parsed is None or not math.isfinite(parsed) or parsed <= 0:
        logger.warning(
            "XMPP: invalid XMPP_MUC_JOIN_TIMEOUT=%r, falling back to %g",
            raw,
            default,
        )
        return default
    return parsed


_STATUS_MODES = ("normal", "me", "masked")


def _get_status_mode() -> str:
    """Read the tri-mode ``XMPP_STATUS_MODE`` env var (TASK-53, decision-27).

    Returns one of ``"normal"`` (default), ``"me"`` or ``"masked"`` — the
    owner-arbitrated literal values (2026-12-26) piloting the treatment of
    class-A status messages. Unset or empty value returns ``"normal"``
    silently (current behavior strictly unchanged); any other value logs a
    WARNING and falls back to ``"normal"`` — never raises (same fallback
    pattern as ``XMPP_MUC_JOIN_TIMEOUT`` / ``_parse_positive_float``).
    Values are matched literally (case-sensitive) after stripping
    surrounding whitespace. Reusable by the classification and mode-render
    tasks (TASK-54/55/56); this helper only reads the variable, it does not
    implement any mode behavior.
    """
    raw = _get_scoped_secret("XMPP_STATUS_MODE")
    if raw is None or str(raw).strip() == "":
        return "normal"
    mode = str(raw).strip()
    if mode in _STATUS_MODES:
        return mode
    logger.warning(
        "XMPP: invalid XMPP_STATUS_MODE=%r, falling back to %s",
        raw,
        "normal",
    )
    return "normal"


def _is_mentioned(body: str, nick: str) -> bool:
    """Return True when ``f"@{nick}"`` appears in ``body`` (case-insensitive).

    TASK-8 mention gate for MUC groupchat messages: a room message reaches
    the bot only when it mentions the bot's MUC nick, unless
    XMPP_ALLOW_BOTS=all.
    """
    if not body or not nick:
        return False
    return f"@{nick}".lower() in str(body).lower()


def _guess_content_type(data: bytes) -> str:
    """Inspect file magic bytes to determine the real content type."""
    if len(data) < 4:
        return "unknown"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "audio/m4a"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"ID3"):
        return "audio/mp3"
    if len(data) >= 2 and data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mp3"
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    return "unknown"


def _guess_extension_from_data(data: bytes) -> str:
    """Return a file extension based on actual file content."""
    content_type = _guess_content_type(data)
    return {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/bmp": ".bmp",
        "audio/m4a": ".m4a",
        "audio/ogg": ".ogg",
        "audio/mp3": ".mp3",
        "audio/wav": ".wav",
        "audio/webm": ".webm",
    }.get(content_type, "")


def _mime_from_extension(ext: str) -> str:
    return {
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".opus": "audio/opus",
        ".ogg": "audio/ogg",
        ".oga": "audio/ogg",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".webm": "audio/webm",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
    }.get(ext.lower(), "application/octet-stream")


def _is_audio_url(url: str) -> bool:
    # Strip query string and fragment so URLs like
    # https://example.com/audio.mp3?token=abc are still recognized as audio.
    try:
        path = urlparse(url).path
    except Exception:
        path = url
    return any(path.lower().endswith(ext) for ext in (
        ".ogg", ".oga", ".mp3", ".m4a", ".webm", ".wav", ".opus"
    ))


def _guess_audio_is_voice(url: str, body: str, data: Optional[bytes] = None) -> bool:
    """Heuristic to decide if an incoming audio URL is a voice message.

    A URL must NOT be treated as voice just because it is short or OMEMO-
    encrypted. OMEMO uses aesgcm:// for images, files, and voice alike, and
    a bare HTTPS URL is a text link unless it actually points to audio.

    The caller only invokes this after confirming the downloaded content is
    audio, so the final branch treats a bare audio URL with no caption as a
    voice message regardless of container (m4a, mp3, wav, ogg, etc.). That is
    intentional: a standalone audio attachment with no accompanying text is the
    signature of a voice message, while shared music/podcast files almost
    always carry a filename or description and stay AUDIO.
    """
    lowered = url.lower()
    # Conversations and similar clients often use voice-message-* filenames.
    if "voice-message" in lowered:
        return True
    # Voice messages are usually short, unadorned clips in these containers.
    if any(lowered.endswith(ext) for ext in (".ogg", ".oga", ".opus", ".webm")):
        return True
    # A bare audio URL with no caption is the signature of a voice message, so
    # treat any audio content as voice here (the caller has already confirmed
    # the content is audio). Shared music/podcast files carry a filename or
    # description, so they do not reach this branch and stay AUDIO.
    stripped = body.strip()
    if (stripped == url or not stripped) and data is not None:
        return _guess_content_type(data).startswith("audio/")
    return False


def _guess_audio_extension(url: str, data: bytes) -> str:
    """Return a sensible file extension for an audio file.

    First inspects the file magic bytes via the shared content-type sniffer
    (single source of truth for magic-byte detection), then falls back to the
    URL extension, then defaults to .ogg.
    """
    extension_by_type = {
        "audio/m4a": ".m4a",
        "audio/ogg": ".ogg",
        "audio/mp3": ".mp3",
        "audio/wav": ".wav",
        "audio/webm": ".webm",
    }
    content_type = _guess_content_type(data)
    if content_type in extension_by_type:
        return extension_by_type[content_type]

    lowered = url.lower()
    for ext in (".m4a", ".mp4", ".ogg", ".oga", ".opus", ".mp3", ".webm", ".wav"):
        if lowered.endswith(ext):
            return ext
    return ".ogg"

def _is_media_url(url: str) -> bool:
    """Return True if the URL path has a known media file extension.

    Query strings and fragments are stripped before the extension check so
    URLs like https://example.com/photo.jpg?size=large or
    https://example.com/audio.mp3#frag are still recognized as media.
    """
    try:
        path = urlparse(url).path
    except Exception:
        path = url
    lowered = path.lower()
    return any(lowered.endswith(ext) for ext in (
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".ico",
        ".mp3", ".m4a", ".ogg", ".oga", ".opus", ".wav", ".webm",
        ".mp4", ".mov", ".mkv", ".avi",
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".zip", ".tar", ".gz", ".tgz", ".bz2", ".7z",
    ))


def _log_safe_url(url: str) -> str:
    """Return a URL safe to write to logs.

    An ``aesgcm://`` URL carries its AES-256-GCM key in the URL fragment
    (XEP-0454), and that key is the only secret protecting the uploaded
    ciphertext. Never log it: the fragment is replaced with a marker. All
    other URLs are returned unchanged.
    """
    if not url:
        return url
    try:
        parsed = urlparse(url)
    except Exception:
        return url
    if parsed.scheme == "aesgcm" and parsed.fragment:
        return parsed._replace(fragment="<redacted>").geturl()
    return url


# Redaction-only aesgcm:// URL pattern (OpenCode PR #15 comment 1690,
# finding 2): matches the ENTIRE URL token, including IPv6 bracket hosts —
# the previous pattern stopped at "]" and left the key-bearing tail
# ("]/img.png#KEY") in the text. Deliberately NOT the _extract_url pattern:
# the case-sensitive download path is unchanged (decision-18).
_AESGCM_URL_PATTERN = r"aesgcm://\S+"


def _redact_aesgcm_urls(text: str) -> str:
    """Replace every ``aesgcm://`` URL in ``text`` with a neutral placeholder.

    An ``aesgcm://`` URL carries its AES-256-GCM key in the URL fragment
    (XEP-0454), and that key is the only secret protecting the uploaded
    ciphertext: it must never reach the model-facing text, in ANY case —
    including when the media download fails and the raw body would otherwise
    be delivered unchanged. The scheme match is CASE-INSENSITIVE (RFC 3986
    schemes are case-insensitive): an "AESGCM://" variant bypasses the
    case-sensitive download path (``url.startswith("aesgcm://")`` /
    :meth:`XMPPAdapter._extract_url`, pre-existing) but must still be redacted
    here. The match covers the ENTIRE URL token (OpenCode PR #15 comment
    1690, finding 2) — including IPv6 bracket hosts, which the old pattern
    truncated at "]", leaving the key-bearing tail in the text. Trailing
    sentence punctuation and closers (.,;:!?)]}"') are stripped from the
    match and kept after the placeholder: the XEP-0454 key lives in the URL
    fragment, whose base64url alphabet (A-Z a-z 0-9 - _) never contains any
    of those characters, so trailing chars AFTER the fragment can be safely
    kept outside the placeholder (OpenCode PR #15 comment 1708). Caveat: the
    rstrip may also move closers that belong to the URL itself (a bare IPv6
    bracket host "aesgcm://[2001:db8::1]" redacts to "[media chiffre]]"; a
    path ending in ) ] } likewise) — still safe for the key because the
    base64url fragment never contains those characters; cosmetic only.
    """
    if not text:
        return text

    def _replace(match: re.Match) -> str:
        # Divergence from _extract_url's narrower rstrip set (".,;:!?") is
        # INTENTIONAL: redaction-only, secrecy-first — strip more closers so
        # no key-bearing tail can leak. Do not "align" the two sets.
        url = match.group(0).rstrip(".,;:!?)]}\"'")
        return "[media chiffre]" + match.group(0)[len(url):]

    return re.sub(_AESGCM_URL_PATTERN, _replace, text, flags=re.IGNORECASE)


class _AesgcmRedactingFilter(logging.Filter):
    """Rewrite dependency log records so ``aesgcm://`` keys never reach logs.

    Security fix (PR #37 security audit, blocking finding 3 / decision-23 §4):
    slixmpp logs raw outgoing stanzas and slixmpp-omemo logs the plaintext body
    at DEBUG without redaction, which would leak XEP-0454 keys. The filter
    rewrites ``record.msg`` and ``record.args`` through
    :func:`_redact_aesgcm_urls` before any handler formats the record.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = _redact_aesgcm_urls(record.msg)
            args = record.args
            if isinstance(args, dict):
                record.args = {
                    key: (
                        _redact_aesgcm_urls(value)
                        if isinstance(value, str)
                        else value
                    )
                    for key, value in args.items()
                }
            elif isinstance(args, tuple):
                record.args = tuple(
                    (
                        _redact_aesgcm_urls(value)
                        if isinstance(value, str)
                        else value
                    )
                    for value in args
                )
            elif isinstance(args, str):
                record.args = _redact_aesgcm_urls(args)
        except Exception:
            # Redaction must never break logging; keeping the record unchanged
            # would leak, so the best effort is still applied above.
            pass
        return True


_DEPENDENCY_REDACTING_FILTER = _AesgcmRedactingFilter()


def _install_dependency_log_redaction() -> None:
    """Attach the aesgcm redaction filter to slixmpp/slixmpp_omemo loggers.

    Idempotent and best effort: called at module import and lazily before the
    standalone send/plug-in registration because ``slixmpp_omemo`` loggers are
    created when that optional module is imported. Logger filters are not
    inherited by child loggers (``Logger.callHandlers`` does not consult
    ancestor logger filters), so the filter is added to every existing logger
    under the two package prefixes as well as to the package roots.
    """
    prefixes = ("slixmpp", "slixmpp_omemo")
    targets = [logging.getLogger(prefix) for prefix in prefixes]
    for name, logger_obj in list(logging.root.manager.loggerDict.items()):
        if not isinstance(logger_obj, logging.Logger):
            continue
        for prefix in prefixes:
            if name == prefix or name.startswith(prefix + "."):
                targets.append(logger_obj)
                break
    for target in targets:
        if _DEPENDENCY_REDACTING_FILTER not in target.filters:
            target.addFilter(_DEPENDENCY_REDACTING_FILTER)


_install_dependency_log_redaction()


def _reply_fallback_span(stanza: Message) -> Optional[tuple[int, int]]:
    """The VALIDATED XEP-0428 ``<fallback for="urn:xmpp:reply:0">`` body
    start/end span of ``stanza``, or None when absent, malformed, or
    out of bounds.

    Read from the raw XML (direct children of the message only) so the check
    does not depend on the optional xep_0428 stanza plugin being registered.
    The span indexes the stanza's RAW body and is used by _on_message() both
    to slice the quoted text AND to detect a quoted region that overlaps an
    aesgcm:// URL (OpenCode PR #15 comment 1690, finding 2: a fallback region
    that cut mid-URL can carry only the key-bearing URL tail, with no scheme
    left for the scheme guard to see).

    OpenCode PR #15 comments 1701/1703: the bounds are VALIDATED against the
    stanza body — ``(start, end)`` is returned only when there is exactly one
    direct ``<fallback for="urn:xmpp:reply:0">`` with exactly one direct
    ``{urn:xmpp:fallback:0}body`` selector, explicit nonempty unsigned ASCII
    integer ``start``/``end`` attributes, and ``0 <= start < end <= len(body)``,
    else None. Unrelated ``<fallback for="...">`` declarations are ignored.
    slixmpp's ``Reply.get_fallback_body()`` slices ``body[start:end]`` with
    only ``start <= end`` checked, so a negative start silently wraps around
    and an oversized end mis-slices; non-integer, empty, or ambiguous
    duplicate declarations must not be coerced or accepted either. One
    validated span now serves BOTH the quote extraction and the overlap check,
    and the quote is omitted on any doubt.
    """
    body = stanza.get("body") or ""
    fallbacks = [
        fallback
        for fallback in stanza.xml.findall("{urn:xmpp:fallback:0}fallback")
        if (fallback.get("for") or "") == "urn:xmpp:reply:0"
    ]
    if len(fallbacks) != 1:
        return None
    body_els = fallbacks[0].findall("{urn:xmpp:fallback:0}body")
    if len(body_els) != 1:
        return None
    body_el = body_els[0]
    raw_start = body_el.get("start")
    raw_end = body_el.get("end")
    if not raw_start or not raw_end:
        return None
    if not (
        raw_start.isascii()
        and raw_start.isdigit()
        and raw_end.isascii()
        and raw_end.isdigit()
    ):
        return None
    try:
        start = int(raw_start)
        end = int(raw_end)
    except (TypeError, ValueError):
        return None
    if not (0 <= start < end <= len(body)):
        # Invalid bounds (negative start, empty range, start > end, end beyond
        # the body): omit the quote on doubt (comments 1701/1703).
        return None
    return start, end


def _is_blocked_ssrf_url(url: str) -> bool:
    """Return True when a URL resolves to a loopback/private/link-local/reserved address.

    Inbound messages may carry arbitrary URLs; fetching them blindly turns the
    gateway into an SSRF proxy that can reach internal hosts (cloud metadata
    endpoints, the local network, etc.). Hostnames are resolved before the
    range check so a name that maps to an internal address is caught too. The
    DNS lookup is blocking, so callers run this via ``asyncio.to_thread``.
    """
    try:
        hostname = urlparse(url).hostname
    except Exception:
        hostname = None
    if not hostname:
        return True
    host = hostname.strip().strip("[]")

    addresses: list[str] = []
    try:
        for info in socket.getaddrinfo(host, None):
            addr = str(info[4][0])
            if addr not in addresses:
                addresses.append(addr)
    except OSError:
        addresses = []
    if not addresses:
        # Could not resolve by name; treat a literal IP as authoritative.
        try:
            addresses = [str(ipaddress.ip_address(host))]
        except ValueError:
            # Unresolvable hostname: let the actual fetch fail and log it.
            return False

    for addr in addresses:
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if (
            ip.is_loopback
            or ip.is_private
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return True
    return False


def _media_download_blocked(url: str) -> bool:
    """True when SSRF protection should refuse this media download.

    Only plain http(s) URLs are subject to the internal-address block; an
    operator who self-hosts their XMPP upload service on a private network can
    opt out with ``XMPP_ALLOW_PRIVATE_DOWNLOADS=true``.
    """
    if _parse_bool(_get_scoped_secret("XMPP_ALLOW_PRIVATE_DOWNLOADS"), False):
        return False
    return _is_blocked_ssrf_url(url)


def _build_http_client() -> httpx.AsyncClient:
    """HTTP client for media downloads.

    By default this is the Hermes core SSRF-safe client: connect-time address
    validation plus a per-redirect-hop ``ssrf_redirect_guard`` response hook,
    so a public URL cannot 302 the fetch to an internal address (cloud
    metadata endpoints, the local network, etc.). An operator who self-hosts
    their XMPP upload service on a private network can opt out with
    ``XMPP_ALLOW_PRIVATE_DOWNLOADS=true``, which returns a plain client.
    """
    if _parse_bool(_get_scoped_secret("XMPP_ALLOW_PRIVATE_DOWNLOADS"), False):
        return httpx.AsyncClient(timeout=300.0, follow_redirects=True)
    return platform_http_client(timeout=300.0)


class XMPPAdapter(BasePlatformAdapter):
    """
    XMPP Platform Adapter for Hermes.

    Features:
      - Plain-text or OMEMO-encrypted messaging
      - XEP-0085 typing indicators
      - XEP-0333 read receipts (chat markers)
      - XEP-0066 / XEP-0363 inbound images, files, and voice messages
      - aesgcm:// OMEMO media sharing decryption
      - XEP-0084 avatar publishing
      - Outgoing voice/audio messages via the Hermes core TTS tool
    """

    # XMPP's only edit primitive is XEP-0308 Last Message Correction: a
    # one-shot replace of the immediately previous message. It cannot express
    # the gateway's incremental streamed-edit model, so the draft/stream
    # consumer's mid-stream edits would be silently dropped and leave a stuck
    # cursor ("white block") partial.
    # SUPPORTS_MESSAGE_EDITING=False makes the gateway skip the stream consumer
    # for XMPP: no orphaned cursor and no duplicate partial+final delivery.
    # Tool progress still renders mid-turn as separate messages (the
    # post-install sets display.platforms.xmpp.tool_progress_grouping: separate,
    # so each tool call is its own send with no edit); only draft streaming of
    # the final answer and interim commentary are gone. edit_message below stays
    # and is used by the gateway's long-running "still working" heartbeat, which
    # edits its bubble in place via XEP-0308.
    SUPPORTS_MESSAGE_EDITING = False
    # XMPP has no edit or streaming transport, so replies are delivered whole
    # and split into wire-sized stanzas by send(). Declaring the true ceiling
    # and the native-chunking capability lets the gateway treat XMPP as a
    # self-chunking platform instead of assuming the 4096 default ceiling and
    # pre-truncating cron output at 4000 chars.
    splits_long_messages = True
    MAX_MESSAGE_LENGTH = _WIRE_CHUNK_SIZE

    # TASK-21 / XEP-0444 message reactions (ported from the fastfinge
    # lineage). Hermes base-adapter contract (gateway/platforms/base.py,
    # "Processing lifecycle hooks"). PR #1 counter-review B4: BOTH hooks are
    # overridden below and the whole reaction state (routing + pending 👀
    # ack) is attached to the MessageEvent itself — the base class default
    # on_processing_complete() only passes (chat_id, message_id) to
    # _add_reaction/_remove_reaction, and that key is NOT unique for room
    # events (two occupants can send the same stanza id in one room), so the
    # lifecycle is driven from the event, never from a (chat_id,
    # message_id)-keyed map.
    _ACK_EMOJI = "👀"
    _OK_EMOJI = "✅"
    _FAIL_EMOJI = "❌"

    def __init__(self, config, **kwargs):
        platform = Platform("xmpp")
        super().__init__(config=config, platform=platform)

        extra = getattr(config, "extra", {}) or {}

        self.user_jid = _get_scoped_secret("XMPP_USER_JID") or extra.get("user_jid", "")
        self.password = _get_scoped_secret("XMPP_PASSWORD") or extra.get("password", "")
        self.server = _get_scoped_secret("XMPP_SERVER") or extra.get("server", "")
        self.port = 5222
        raw_port = _get_scoped_secret("XMPP_PORT") or extra.get("port")
        if raw_port:
            try:
                self.port = int(raw_port)
            except (ValueError, TypeError):
                self.port = 5222

        # OMEMO is on by default. No installer writes an omemo_enabled key into
        # config.yaml anymore, so the default lives here in the adapter; an
        # explicit false (env or config) still disables it.
        self.omemo_enabled = _parse_bool(
            _get_scoped_secret("XMPP_OMEMO_ENABLED") or extra.get("omemo_enabled"), True
        )
        self.omemo_allow_untrusted = _parse_bool(
            _get_scoped_secret("XMPP_OMEMO_ALLOW_UNTRUSTED")
            or _get_scoped_secret("XMPP_OTR_ALLOW_UNTRUSTED")
            or extra.get("omemo_allow_untrusted"),
            True,
        )
        self.omemo_plugin_name = "xep_0384"
        self.omemo_storage_path: Optional[Path] = None
        self._omemo_ready_event = asyncio.Event()

        # XEP-0085 typing indicators are always enabled; do not allow config
        # to disable them. This also prevents an accidental null/false value
        # in config.yaml from breaking the composing indicator.
        self.typing_indicator = True
        self.avatar_path = _get_scoped_secret("XMPP_AVATAR_PATH") or ""
        self.home_channel = _get_scoped_secret("XMPP_HOME_CHANNEL") or extra.get("home_channel", "")

        self._session_started_event = asyncio.Event()
        self.client: Optional[ClientXMPP] = None
        self._roster_request: Optional[asyncio.Future] = None
        self._http = _build_http_client()
        self._keepalive_task: Optional[asyncio.Task] = None
        self._avatar_republish_task: Optional[asyncio.Task] = None
        self._internal_reconnect_task: Optional[asyncio.Task] = None
        self._xmpp_background_tasks: set[asyncio.Task] = set()
        self._last_activity: float = 0.0
        self._ping_interval = 30.0
        self._ping_timeout = 10.0
        # Inbound stanza dedup (TASK-6): drops replayed stanzas (MAM replay
        # after reconnect, XEP-0280 carbons). The attribute name MUST stay
        # exactly `_dedup`: the gateway runner's carry_inbound_dedup absorbs
        # same-named MessageDeduplicator attributes across reconnects.
        self._dedup = MessageDeduplicator(ttl_seconds=600)

        # TASK-21 / XEP-0444: the reaction routing and the pending 👀 ack
        # are attached to the MessageEvent itself — in _on_message() via
        # _capture_reaction_route() (event._xmpp_reaction_route) and in
        # on_processing_start() (event._xmpp_pending_ack). PR #1
        # counter-review B4: a (chat_id, message_id)-keyed map does not
        # uniquely identify room events (two occupants can share a stanza
        # id in one room) and its bare-JID fallback could leak a MUC
        # private message's confidentiality, so no such map exists; the
        # event-scoped state dies with the event and needs no TTL.

        # Track chats where the last inbound message was a voice message so we
        # can reply with TTS audio at the end of the agent turn, not on the first
        # intermediate message. The simple "next non-tool message wins" approach
        # caused short acknowledgments to steal the voice reply before the real
        # response was ready.
        self._voice_reply_chats: Dict[str, Dict[str, Any]] = {}
        # Per-chat debounce tasks. A single global task would let a second
        # chat's voice message cancel the first chat's pending reply (leaving
        # the first entry stuck in _voice_reply_chats forever), so each chat
        # owns its own debounce timer.
        self._voice_reply_debounce_tasks: Dict[str, asyncio.Task] = {}
        self._voice_reply_debounce_delay: float = 2.0
        self._last_resources: Dict[str, str] = {}
        # Track bare JIDs that have sent us OMEMO-encrypted messages so replies
        # to those chats are always encrypted rather than falling back to plaintext.
        self._omemo_chats: set[str] = set()
        # TASK-9 / decision-1: rooms already warned that they are plaintext
        # (exactly one warning per room, on the first plaintext room send).
        self._room_plaintext_warned: set[str] = set()
        # MUC rooms (TASK-7): bare JIDs of the groupchat rooms this adapter
        # joins (configured via XMPP_ALLOWED_ROOMS). Inbound groupchat stanzas
        # route as chat_type="group" with chat_id = room bare JID and user_id =
        # the sender's nick; outbound sends to a tracked room go out as
        # mtype="groupchat" addressed to the room bare JID.
        self._muc_rooms: set[str] = set()
        # Per-chat last-sent stanza id, recorded only AFTER a stanza is
        # successfully enqueued (send() returned), never at stanza creation
        # (PR #9 last blocking finding, round 5) — a send that fails before
        # enqueueing preserves the previous valid id. XEP-0308 Last Message
        # Correction can only replace the immediately previous message, so
        # edit_message must refuse to correct anything that is no longer the
        # most recent message we sent (a client silently ignores a correction
        # whose target is not the last message, leaving the stale bubble on
        # screen).
        self._last_sent_id: Dict[str, str] = {}
        # Instance-local opaque target-id authority (TASK-22 follow-up):
        # ``hx-<token_hex(8)>-<monotonic counter>``. The random prefix is
        # fixed for this adapter instance and the counter never resets, so an
        # outbound text/media/correction id is never reused even after bounded
        # tracking entries are evicted. Wired first into _send_text only;
        # media/edit keep their existing path until the next unit.
        self._outbound_target_prefix = f"hx-{secrets.token_hex(8)}"
        self._outbound_target_counter = 0
        # XEP-0308 correction-chain state (PR #9 review round 2, comment 1622):
        # while the last stanza sent in a chat is one of OUR corrections,
        # ``_correction_root`` holds the ORIGINAL message id that every
        # <replace/> must keep targeting (XEP-0308 §4 rules) and
        # ``_correction_fresh_id`` the fresh stanza id of that last
        # correction. Both are written only by edit_message; a fresh send
        # invalidates them when a newer stanza is successfully ENQUEUED
        # (_send_text / _send_media_stanza pop them at the post-enqueue
        # recording point — PR #9 round 5, superseding the eager-at-creation
        # invalidation of review comment 1625), and any send moving
        # ``_last_sent_id`` to a new id makes a stale chain unresolvable in
        # _resolve_correction_target.
        self._correction_root: Dict[str, str] = {}
        self._correction_fresh_id: Dict[str, str] = {}
        # XEP-0424 retraction state (TASK-23): per bare JID, the ids of the
        # stanzas THIS adapter sent that may still be retracted. Filled only
        # at the post-enqueue recording points (_record_enqueued_id for
        # sends, edit_message for correction stanzas) — never at stanza
        # creation — so a stanza that was never enqueued is never
        # retractable. delete_message refuses any id outside this window
        # (unknown / foreign ids are never retracted, nothing on the wire),
        # and a successfully retracted id is discarded so a duplicate call
        # emits nothing (double-emission guard). Reviewer task23 F5: each
        # chat's window is BOUNDED to the last _RETRACTABLE_IDS_CAP ids
        # (deque maxlen trims the oldest on insert, see
        # _record_retractable_id) so the mapping cannot grow without bound
        # in a long-lived chat; ids that fall out of the window are refused
        # like any unknown id.
        self._retractable_ids: Dict[str, deque] = {}
        # OpenCode PR #15 comments 1702/1703: separate bounded per-chat windows
        # for plaintext reply-target authorizations and protected tombstones,
        # keyed by ``(namespace, message_id)`` where DM uses ``dm`` and MUC
        # uses disjoint ``room_canonical`` / ``raw`` namespaces. Protected
        # evidence dominates identical id strings across all namespaces and
        # purges matching plaintext authorizations. On first protected eviction
        # the chat is latched in ``_reply_targets_saturated`` so no new clear
        # authorizations are added for that chat.
        self._plaintext_reply_targets: Dict[str, OrderedDict[tuple[str, str], bool]] = {}
        self._protected_reply_targets: Dict[str, OrderedDict[tuple[str, str], bool]] = {}
        self._reply_targets_saturated: set[str] = set()
        # Separate bounded per-chat records for OUTBOUND message/chain
        # protection (PR #15 / decision-19). Kept independent from
        # ``_retractable_ids`` so eviction or retraction never drops a
        # protected tombstone or turns absence into known-clear permission.
        self._outbound_plaintext_ids: Dict[str, OrderedDict[str, bool]] = {}
        self._outbound_protected_ids: Dict[str, OrderedDict[str, bool]] = {}
        self._outbound_ambiguous_ids: Dict[str, OrderedDict[str, bool]] = {}
        self._outbound_independent_ids: Dict[str, OrderedDict[str, bool]] = {}
        self._outbound_chain_root_of: Dict[str, OrderedDict[str, str]] = {}
        # Anti-race typing state: stop_typing sets a cooldown so that stray
        # refresh ticks from the base adapter's _keep_typing loop (which may
        # outlive the adapter's own stop_typing call after /new or media sends)
        # cannot resurrect the composing indicator.
        self._typing_state: Dict[str, str] = {}
        self._typing_stop_until: Dict[str, float] = {}
        # Per-chat background refresh tasks owned by the XMPP adapter.  The base
        # adapter's _keep_typing loop can get orphaned across /new because the
        # session guard is swapped and the old task's stop_event is no longer the
        # one in _active_sessions.  By tracking our own task we can kill it
        # deterministically from send()/stop_typing() without relying on the base
        # adapter to cancel it for us.
        self._typing_refresh_tasks: Dict[str, asyncio.Task] = {}

    @property
    def name(self) -> str:
        return "XMPP"

    # -- OMEMO helpers -------------------------------------------------------

    def _configure_omemo(self) -> bool:
        if not self.omemo_enabled or self.client is None:
            return False
        if not _omemo_available():
            logger.error(
                "XMPP_OMEMO_ENABLED=true but slixmpp-omemo is not installed; "
                "run: pip install slixmpp-omemo"
            )
            return False
        try:
            from .omemo_plugin import HermesOMEMO

            register_plugin(HermesOMEMO, name=self.omemo_plugin_name)
            self.client.register_plugin(
                self.omemo_plugin_name,
                pconfig={
                    "allow_untrusted": self.omemo_allow_untrusted,
                    "storage_path": str(self.omemo_storage_path) if self.omemo_storage_path else None,
                },
            )
            logger.info("XMPP: OMEMO plugin enabled")
            return True
        except Exception as exc:
            logger.exception("XMPP: failed to configure OMEMO: %s", exc)
            return False

    def _omemo_plugin(self) -> Any:
        if self.client is None:
            return None
        try:
            return self.client[self.omemo_plugin_name]
        except Exception:
            return None

    # -- Connection ----------------------------------------------------------

    async def connect(self, *, is_reconnect: bool = False) -> bool:
        if not self.user_jid or not self.password:
            logger.error("XMPP: user_jid and password are required")
            self._set_fatal_error(
                "missing_credentials", "XMPP user_jid/password missing", retryable=False
            )
            return False

        # If this is a reconnect, tear down the old client and tasks first so
        # we don't end up with two slixmpp event loops racing or the old one
        # silently swallowing events while the new one claims to be connected.
        if is_reconnect:
            logger.info("XMPP: tearing down old client before reconnect")
            await self._cleanup_client()

        self._session_started_event.clear()
        self._omemo_ready_event.clear()

        try:
            # Use a fixed Hermes resource if none was provided, and advertise
            # a service-discovery identity so XMPP clients label the account
            # as "Hermes" in tooltips/contact lists.
            jid_str = self.user_jid
            if "/" not in jid_str:
                jid_str = f"{jid_str}/Hermes"

            self.client = ClientXMPP(jid_str, self.password)
            self.client.use_message_ids = True
            self.client.register_plugin("xep_0030")  # Service discovery
            try:
                disco = self.client.plugin.get("xep_0030")
                if disco is not None:
                    disco.add_identity(
                        category="client",
                        itype="pc",
                        name="Hermes",
                    )
            except Exception as exc:
                logger.debug("XMPP: could not set disco identity: %s", exc)

            self.client.register_plugin("xep_0004")  # Data Forms
            self.client.register_plugin("xep_0060")  # PubSub
            self.client.register_plugin("xep_0066")  # Out of Band Data
            self.client.register_plugin("xep_0054")  # vcard-temp
            self.client.register_plugin("xep_0084")  # User Avatar
            self.client.register_plugin("xep_0153")  # vCard-based Avatars
            self.client.register_plugin("xep_0085")  # Chat State Notifications
            self.client.register_plugin("xep_0163")  # PEP
            self.client.register_plugin("xep_0280")  # Message Carbons
            self.client.register_plugin("xep_0333")  # Chat Markers
            self.client.register_plugin("xep_0334")  # Message Processing Hints
            self.client.register_plugin("xep_0363")  # HTTP File Upload
            self.client.register_plugin("xep_0199")  # XMPP Ping
            self.client.register_plugin("xep_0308")  # Last Message Correction
            # TASK-23: XEP-0424 Message Retraction (delete_message).
            # Optional capability: if this slixmpp lacks the plugin, keep
            # connecting without retraction rather than failing the whole
            # connect (same pattern as xep_0444 above).
            try:
                self.client.register_plugin("xep_0424")  # Message Retraction (TASK-23)
            except Exception as exc:
                logger.warning("XMPP: xep_0424 unavailable, retraction disabled: %s", exc)
            self.client.register_plugin("xep_0045")  # Multi-User Chat (TASK-7)
            # TASK-21: XEP-0444 Message Reactions (👀/✅/❌ processing ack).
            # Optional capability: if this slixmpp lacks the plugin (its
            # xep_0030 / xep_0334 deps are registered above), keep connecting
            # without reactions rather than failing the whole connect.
            try:
                self.client.register_plugin("xep_0444")  # Message Reactions (TASK-21)
            except Exception as exc:
                logger.warning("XMPP: xep_0444 unavailable, reactions disabled: %s", exc)
            # TASK-22: XEP-0461 Message Replies (threaded replies).
            # Optional capability: if this slixmpp lacks the plugin (its
            # xep_0030 / xep_0428 deps are registered above / auto-loaded by
            # register_plugin), keep connecting without reply threading
            # rather than failing the whole connect (same pattern as
            # xep_0424 / xep_0444 above).
            try:
                self.client.register_plugin("xep_0461")  # Message Replies (TASK-22)
            except Exception as exc:
                logger.warning("XMPP: xep_0461 unavailable, reply threading disabled: %s", exc)

            if self.omemo_enabled:
                from hermes_constants import get_hermes_home

                # v1.0.7 convention: OMEMO state lives under the plugin-data
                # directory. Migrate the legacy store on first run so existing
                # keys/sessions are kept.
                new_path = plugin_data_dir("xmpp-platform") / "omemo.json"
                legacy_path = get_hermes_home() / "sessions" / "omemo.json"
                if not new_path.exists() and legacy_path.exists():
                    shutil.copy2(legacy_path, new_path)
                    # Security fix (PR #37 targeted review, blocking finding;
                    # covered by the owner authorization « toutes les corrections
                    # nécessaires », outside decision-8's minor-correction mandate):
                    # shutil.copy2 preserves the legacy file mode — force 0o600
                    # on the migrated gateway store (decision-23 §1).
                    os.chmod(new_path, 0o600)
                    logger.info(
                        "XMPP: migrated OMEMO store from %s to %s", legacy_path, new_path
                    )
                self.omemo_storage_path = new_path
                self.client.add_event_handler(
                    "omemo_initialized", self._omemo_initialized
                )
                if not self._configure_omemo():
                    logger.warning(
                        "XMPP: OMEMO requested but could not be enabled; falling back to plaintext"
                    )

            self.client.add_event_handler("session_start", self._session_start)
            self.client.add_event_handler("message", self._on_message)
            self.client.add_event_handler("presence_subscribe", self._on_presence_subscribe)
            self.client.add_event_handler("exception", self._slixmpp_exception_handler)
            self.client.add_event_handler("disconnected", self._on_disconnected)
            self.client.add_event_handler("stream_negotiated", self._on_stream_negotiated)
            self.client.add_event_handler("failed_auth", self._on_failed_auth)

            logger.info("XMPP: connecting as %s to %s:%s ...", self.user_jid, self.server or "(auto)", self.port)

            # slixmpp connect() returns a Future that completes when the
            # connection *ends*; do not await it. Wait for session_start instead.
            connect_future = self.client.connect(host=self.server or None, port=self.port)
            if connect_future is not None:
                self._xmpp_background_tasks.add(
                    asyncio.create_task(self._watch_client_future(connect_future))
                )

            try:
                await asyncio.wait_for(
                    self._session_started_event.wait(), timeout=30.0
                )
                logger.info("XMPP: session_start event received and awaited")
            except asyncio.TimeoutError:
                logger.error("XMPP: session_start did not arrive within 30s")
                self._set_fatal_error(
                    "connect_timeout", "session_start timed out", retryable=True
                )
                return False

            self._mark_connected()
            self._last_activity = asyncio.get_event_loop().time()
            self._keepalive_task = asyncio.create_task(self._keepalive_loop())

            # TASK-7: join the configured MUC rooms now that the session is up.
            await self._join_muc_rooms()

            # Finish slow setup in the background so connect() returns quickly.
            asyncio.create_task(self._finish_setup())
            return True
        except Exception as e:
            logger.error("XMPP: failed to connect as %s - %s", self.user_jid, e)
            self._set_fatal_error("connect_failed", str(e), retryable=True)
            return False

    async def _join_muc_rooms(self) -> None:
        """Join every MUC room configured in XMPP_ALLOWED_ROOMS (TASK-7).

        Reads the comma-separated room list, the MUC nick (default
        "hermes") and the per-room join timeout (XMPP_MUC_JOIN_TIMEOUT,
        default 300s, TASK-13) through the scoped secret getter and joins
        via the client's xep_0045 plugin. ``join_muc_wait()`` is awaited
        directly (TASK-12/TASK-13): a room bare JID enters ``_muc_rooms``
        and gets the "joined MUC room" log only after its join resolved
        successfully. Per-room failures (asyncio.TimeoutError /
        PresenceError) are logged and swallowed so a bad room never crashes
        connect() nor blocks the other rooms, and no join exception
        resurfaces later as "Task exception was never retrieved".
        """
        try:
            raw_rooms = _get_scoped_secret("XMPP_ALLOWED_ROOMS") or ""
            nick = str(_get_scoped_secret("XMPP_MUC_NICK") or "").strip() or "hermes"
            rooms = [r.strip() for r in str(raw_rooms).split(",") if r.strip()]
            if not rooms:
                return
            # Parse the join timeout only once at least one room is configured
            # (TASK-15/F3): with no rooms, no warning may be emitted for an
            # invalid XMPP_MUC_JOIN_TIMEOUT.
            join_timeout = _parse_positive_float(
                _get_scoped_secret("XMPP_MUC_JOIN_TIMEOUT")
            )
            if self.client is None:
                logger.warning("XMPP: cannot join MUC rooms, client not connected")
                return
            try:
                muc = self.client.plugin["xep_0045"]
            except Exception:
                muc = None
            if muc is None or not hasattr(muc, "join_muc_wait"):
                logger.warning(
                    "XMPP: xep_0045 (MUC) plugin unavailable; rooms tracked but not joined"
                )
            for room in rooms:
                try:
                    room_bare = str(JID(room).bare)
                except Exception as exc:
                    logger.warning("XMPP: invalid MUC room JID %r: %s", room, exc)
                    continue
                if muc is None or not hasattr(muc, "join_muc_wait"):
                    # No join coroutine to await (plugin unavailable): keep
                    # the TASK-7 behavior of tracking the room for routing.
                    self._muc_rooms.add(room_bare)
                    continue
                try:
                    # Await slixmpp's join_muc_wait() directly (TASK-12/
                    # TASK-13) so the room is tracked/logged only once the
                    # join resolved and a failure is caught here instead of
                    # resurfacing as an unretrieved exception. The timeout
                    # is per-room (no global budget). Caveat (TASK-15/F5):
                    # slixmpp's _await_join applies the timeout twice per
                    # room (self-presence wait, then subject wait), so one
                    # room can block up to ~2x the configured timeout; the
                    # per-room semantics are kept as-is (documented only,
                    # not halved).
                    await muc.join_muc_wait(
                        room_bare, nick, maxstanzas=0, timeout=join_timeout
                    )
                except (asyncio.TimeoutError, PresenceError) as exc:
                    logger.warning("XMPP: failed to join MUC room %s: %s", room_bare, exc)
                    continue
                self._muc_rooms.add(room_bare)
                logger.info("XMPP: joined MUC room %s as %s", room_bare, nick)
            if self._muc_rooms:
                logger.info("XMPP: tracking MUC rooms: %s", sorted(self._muc_rooms))
        except Exception as exc:
            logger.warning("XMPP: _join_muc_rooms failed: %s", exc)

    async def _watch_client_future(self, future) -> None:
        """Wait for slixmpp's connection future and trigger reconnect if it exits."""
        try:
            await future
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.warning("XMPP: client future ended with error: %s", exc)
        if self.is_connected:
            logger.warning("XMPP: client future ended while still marked connected")
            self._schedule_internal_reconnect("client_future_done", "slixmpp connection future ended")

    async def _finish_setup(self):
        if self.omemo_enabled:
            try:
                await asyncio.wait_for(self._omemo_ready_event.wait(), timeout=30.0)
                logger.info("XMPP: OMEMO ready")
            except asyncio.TimeoutError:
                logger.warning("XMPP: OMEMO did not signal readiness within 30s")
            # Prune stale OMEMO sessions/devices so the store does not balloon
            # and desynced ratchets do not accumulate, then reconcile peer
            # device lists (decision-22): drop server-deleted device IDs that
            # are inactive in every namespace so they stop resurfacing in the
            # startup logs. Each pass runs in its OWN try/except (review P3.8,
            # ticket #23): a prune failure must not skip the reconcile pass;
            # startup must never crash on cleanup (fail-closed).
            # Review W5, ticket #23: guard the lookup itself so a hypothetical
            # _omemo_plugin() failure cannot crash startup. It never raises
            # today (internal try/except); on exception we fall back to
            # omemo = None, the pre-P3.8 behavior (both hasattr guards skip).
            try:
                omemo = self._omemo_plugin()
            except Exception as exc:
                logger.warning("XMPP: OMEMO plugin lookup failed: %s", exc)
                omemo = None
            if omemo is not None and hasattr(omemo, "prune_stale_sessions"):
                try:
                    removed = await omemo.prune_stale_sessions()
                    if removed:
                        logger.info("XMPP: pruned %d stale OMEMO session/device keys", removed)
                except Exception as exc:
                    logger.warning("XMPP: OMEMO startup prune failed: %s", exc)
            if omemo is not None and hasattr(omemo, "reconcile_device_lists"):
                try:
                    reconciled = await omemo.reconcile_device_lists()
                    if reconciled:
                        logger.info(
                            "XMPP: reconciled %d inactive OMEMO device-list entries",
                            reconciled,
                        )
                except Exception as exc:
                    logger.warning("XMPP: OMEMO startup reconcile failed: %s", exc)
        if self.avatar_path:
            logger.info("XMPP: publishing avatar from %s", self.avatar_path)
            await self._publish_avatar()
            self._schedule_avatar_republish()

    def _schedule_avatar_republish(self) -> None:
        """Schedule a one-time avatar republish in case the first attempt did not propagate."""
        if self._avatar_republish_task and not self._avatar_republish_task.done():
            return

        async def _republish_after_delay() -> None:
            await asyncio.sleep(60.0)
            if self.is_connected and self.avatar_path:
                logger.info("XMPP: republishing avatar from %s", self.avatar_path)
                await self._publish_avatar()

        self._avatar_republish_task = asyncio.create_task(_republish_after_delay())

    async def _keepalive_loop(self) -> None:
        while self.is_connected:
            await asyncio.sleep(self._ping_interval)
            if not self.is_connected or self.client is None:
                break
            try:
                ping = self.client.plugin.get("xep_0199", None)
                if ping is not None:
                    logger.debug("XMPP: sending keepalive ping")
                    await asyncio.wait_for(
                        ping.send_ping(jid=self.client.boundjid.bare),
                        timeout=self._ping_timeout,
                    )
                    self._last_activity = asyncio.get_event_loop().time()
                else:
                    # Fallback: send a whitespace keepalive.
                    self.client.send_raw(" ")
                    self._last_activity = asyncio.get_event_loop().time()
            except Exception as exc:
                # A single ping timeout is NOT fatal: on a slow link a ping can
                # exceed the timeout while the stream is still healthy. Fall back
                # to a whitespace keepalive and keep the loop alive. Only a real
                # stream drop (the slixmpp "disconnected" event) should trigger
                # a reconnect.
                logger.warning("XMPP: keepalive ping failed (%s); using whitespace keepalive", exc)
                try:
                    if self.client is not None:
                        self.client.send_raw(" ")
                        self._last_activity = asyncio.get_event_loop().time()
                except Exception:
                    pass

    def _schedule_internal_reconnect(self, code: str, message: str) -> None:
        """Schedule an internal reconnect attempt before escalating to the gateway.

        This handles transient TCP/XMPP stream drops without requiring the
        gateway-level reconnect watcher to wake up.
        """
        if self._internal_reconnect_task and not self._internal_reconnect_task.done():
            return

        async def _reconnect_attempts() -> None:
            delay = 5.0
            for attempt in range(1, 4):
                if self.is_connected:
                    logger.info("XMPP: connection already restored, aborting internal reconnect")
                    return
                logger.info(
                    "XMPP: internal reconnect attempt %d/3 after %s in %.0fs",
                    attempt, code, delay,
                )
                await asyncio.sleep(delay)
                if self.is_connected:
                    logger.info("XMPP: connection restored while waiting, aborting internal reconnect")
                    return
                try:
                    success = await self.connect(is_reconnect=True)
                    if success:
                        logger.info("XMPP: internal reconnect succeeded on attempt %d", attempt)
                        return
                except Exception as exc:
                    logger.warning("XMPP: internal reconnect attempt %d failed: %s", attempt, exc)
                delay = min(delay * 2, 60.0)
            logger.error(
                "XMPP: internal reconnect exhausted after %s (%s); escalating to gateway retry",
                code, message,
            )
            self._set_fatal_error(code, message, retryable=True)

        self._internal_reconnect_task = asyncio.create_task(_reconnect_attempts())

    async def _on_disconnected(self, event):
        logger.warning("XMPP: disconnected event received; event=%s", event)
        self._mark_disconnected()
        # Do not schedule reconnect if we are already trying, or if the
        # disconnect was caused by a deliberate shutdown/cleanup.
        if self.client is None:
            return
        self._schedule_internal_reconnect("disconnected", "XMPP stream disconnected")

    async def _on_stream_negotiated(self, event):
        logger.info("XMPP: stream_negotiated event received")

    async def _on_failed_auth(self, event):
        logger.error("XMPP: failed_auth event received; event=%s", event)

    async def disconnect(self) -> None:
        await self._cleanup_client()
        self._mark_disconnected()
        await self._http.aclose()

    async def _cleanup_client(self) -> None:
        """Cancel background tasks and disconnect the current slixmpp client."""
        for task_name in ("_keepalive_task", "_avatar_republish_task", "_internal_reconnect_task"):
            task = getattr(self, task_name, None)
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        # Cancel per-chat typing refresh loops and pending voice-reply debounce
        # timers so they do not outlive the client on a reconnect/shutdown.
        for task in list(self._typing_refresh_tasks.values()):
            if task and not task.done():
                task.cancel()
        self._typing_refresh_tasks.clear()
        for task in list(self._voice_reply_debounce_tasks.values()):
            if task and not task.done():
                task.cancel()
        self._voice_reply_debounce_tasks.clear()
        self._voice_reply_chats.clear()
        # Cancel any slixmpp connection-future watchers.
        for task in list(self._xmpp_background_tasks):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                self._xmpp_background_tasks.discard(task)
        if self.client:
            old_client = self.client
            self.client = None
            try:
                await old_client.disconnect()
            except Exception:
                pass

    # -- Sending ---------------------------------------------------------------

    def _is_room(self, chat_id: str) -> bool:
        """True when ``chat_id`` is a tracked MUC room bare JID (TASK-7)."""
        return chat_id in self._muc_rooms

    def _resolve_recipient(self, chat_id: str) -> tuple[JID, str]:
        """Resolve ``chat_id`` to the JID to send to, plus its bare form.

        OMEMO-active chats send to the bare JID so slixmpp-omemo encrypts for
        every published device; otherwise a cached resource is preferred so the
        reply lands on the device that last messaged us (matching how Dino /
        Conversations route replies). Raises ``ValueError`` for an unparseable
        JID.
        """
        recipient = JID(chat_id)
        recipient_bare = str(recipient.bare)
        if self._is_room(recipient_bare):
            # MUC room (TASK-7): always address the room bare JID (never a
            # cached nick resource) so the groupchat stanza reaches the room.
            recipient = JID(recipient_bare)
        elif recipient_bare in self._omemo_chats:
            recipient = JID(recipient_bare)
            logger.debug("XMPP: using bare JID for OMEMO chat %s", recipient_bare)
        else:
            cached_resource = self._last_resources.get(recipient_bare)
            if cached_resource:
                try:
                    recipient = JID(cached_resource)
                    logger.debug("XMPP: using cached resource %s", cached_resource)
                except Exception as exc:
                    logger.warning("XMPP: could not use cached resource %s: %s", cached_resource, exc)
        return recipient, recipient_bare

    async def send(
        self,
        chat_id: str,
        content: str,
        reply_to: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SendResult:
        # reply_to is the stanza id of the inbound message this send answers
        # (base-class contract). TASK-22 / XEP-0461: it is wired through to
        # _send_text(), which threads the FIRST chunk as a reply on the
        # plaintext path when the xep_0461 plugin is available.
        logger.debug("XMPP: send() called chat_id=%s len=%d", chat_id, len(content))
        if self.client is None:
            logger.error("XMPP: cannot send, client not connected")
            return SendResult(success=False, error="not connected")

        try:
            recipient, recipient_bare = self._resolve_recipient(chat_id)
        except Exception as exc:
            logger.error("XMPP: invalid recipient JID %s: %s", chat_id, exc)
            return SendResult(success=False, error="invalid recipient jid")

        text = content
        is_tool_progress = self._is_tool_progress_message(content, metadata)
        # TASK-55/56 / decision-27: treatment of class-A status messages,
        # piloted by the tri-mode XMPP_STATUS_MODE. Classification happens
        # HERE because _send_text() receives no metadata (reviewer handoff
        # note recorded in TASK-54); only the resulting booleans are passed
        # down and the "/me " prefix itself is applied inside _send_text()
        # before chunking.
        status_mode = _get_status_mode()
        is_class_a = self._is_class_a_status_message(content, metadata)
        render_me = status_mode == "me" and is_class_a
        # TASK-56 / decision-27 point 8: in mode "masked" a class-A status
        # message is NOT sent at all — no stanza is emitted, in DM and MUC
        # alike. The drop sits upstream of _send_text() (no chunking,
        # XEP-0461 threading or OMEMO attempt) and upstream of the
        # voice-reply buffer below (a class-A message always classifies as
        # tool-progress too — same flags, same emoji fallback — so it never
        # wrote that buffer anyway). Classes B and C are unaffected.
        # send() returns SendResult(success=True, message_id=None): the core
        # retries and finally posts a delivery-failure notice on
        # success=False (base._send_with_retry), and every consumer guards
        # on message_id being present — a deliberate drop is a handled
        # send, not a transport failure.
        if status_mode == "masked" and is_class_a:
            logger.debug(
                "XMPP: send() dropped class-A status message to %s (XMPP_STATUS_MODE=masked)",
                recipient_bare,
            )
            return SendResult(success=True)

        # If this chat has a pending voice reply, update the buffered text
        # instead of sending immediately. Tool progress messages are ignored;
        # every other message restarts the debounce timer so the voice reply
        # fires only after the agent turn has settled.
        if recipient_bare in self._voice_reply_chats:
            if is_tool_progress:
                return await self._send_text(
                    recipient, text, reply_to=reply_to, render_me=render_me
                )
            self._voice_reply_chats[recipient_bare]["text"] = text
            self._schedule_voice_reply(recipient_bare, recipient)
            return await self._send_text(
                recipient, text, reply_to=reply_to, render_me=render_me
            )

        return await self._send_text(recipient, text, reply_to=reply_to, render_me=render_me)

    @staticmethod
    def _is_tool_progress_message(
        content: str, metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Return True if this send must not consume the pending voice reply.

        Tool progress messages are ephemeral updates like "💻 Running...",
        "📖 Reading...", or "🐍 Running code..." that should not consume the
        pending voice reply. Two signals, in priority order:

        1. Gateway metadata. Core already marks every non-turn-final send
           (commentary, heartbeats, status, approvals) with
           ``metadata["_interim_send"] = True``; a future core may stamp the
           tool-progress drain with that same flag or a dedicated
           ``is_tool_progress`` key. Honoring the flag first means the gate
           stops depending on message text as soon as core emits it.
        2. Emoji-prefix fallback. Core's tool-progress renderer prefixes every
           line with the tool's emoji, so an emoji-first message is tool
           progress in practice. The tool-progress drain is sent WITHOUT the
           interim flag today, so this covers it until core emits the flag. It
           is more robust than a fixed verb list, which missed most verbs
           (Searching, Browsing, Writing, Editing, Generating, Delegating,
           Scheduling, Asking, Updating, Listing, Clicking, Typing, etc.). Its
           one known weakness (a real reply that starts with an emoji) is the
           reason signal 1 is preferred whenever present.
        """
        if metadata:
            if metadata.get("is_tool_progress") or metadata.get("tool_progress"):
                return True
            if metadata.get("_interim_send"):
                return True
        if not content:
            return False
        first = content[0]
        return not first.isalnum() and not first.isspace()

    @staticmethod
    def _is_class_a_status_message(
        content: str, metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Return True if this send is a class-A status message (decision-27, TASK-54).

        Class A is the pure-paraverbal family (tool progress, memory/Hindsight
        reminders, context compression, background notices, provider fallback,
        lifecycle, session/startup/shutdown) — the only family candidate for
        the XEP-0245 /me rendering and the masked mode. The "still working"
        heartbeat and the stuck warning are NOT asserted class A here: both
        core sends carry ``_interim_send`` and are excluded (see
        "Accepted-risk exclusions" below). TASK-55/56 consume this classifier;
        this task only classifies: it renders and drops nothing, and it does
        not read XMPP_STATUS_MODE (classification is mode-independent).

        Same two-signal mechanism as ``_is_tool_progress_message`` (metadata
        flags first, emoji-prefix heuristic as fallback) but with the
        decision-27 invariants enforced, in priority order:

        1. ``notify=True`` marks a turn-final (``finish(final_text)``) or
           otherwise user-visible real payload — voice replies
           (``gateway/run_voice.py:681``), notify-worthy media/footers
           (``gateway/run_turn_persistence.py:875``), session ingress
           (``gateway/session_ingress.py:587``), restart ack
           (``gateway/restart_ack.py:20``): never class A, even with an emoji
           prefix (AC#1). Checked first, above every other signal.
        2. Class-B veto: ``is_approval_prompt`` marks approvals and
           clarifications (user action required) — never class A (AC#5).
           Other warnings rely on signal 1 when sent as the turn-final
           payload; otherwise they fall through to signal 5 (residual
           fragility, decision-27 risk (a)): ``emit_warning`` forwards caller
           metadata verbatim (``gateway/platforms/base.py:2874-2888``) and
           some callers pass plain thread metadata
           (``gateway/run_background.py:178-181``,
           ``gateway/run_turn_hygiene.py:337``).
        3. ``is_tool_progress`` / ``tool_progress`` are explicit positive
           markings: class A regardless of the emoji heuristic (AC#3).
           Checked before ``_interim_send`` because the core stamps
           ``_interim_send`` on every mid-turn send (``_interim_metadata``),
           so a future core marking the tool-progress drain with both keys
           must still classify it A.
        4. ``_interim_send`` alone never classifies a message as class A
           (AC#2): the flag conflates stream fragments of the real answer
           with status sends and approximately means "fragment of the real
           answer" on XMPP. Its presence therefore also vetoes the emoji
           fallback — a real answer chunk starting with an emoji or
           punctuation must never be rendered /me (decision-27's main trap).
           The main status lane (``gateway/run_turn_progress.py``) carries no
           flag at all, so it remains covered by signal 5.
        5. Emoji-prefix fallback (same heuristic as
           ``_is_tool_progress_message``): a first character that is neither
           alphanumeric nor whitespace marks the typical status shape (AC#4).
           Residual fragility (an unflagged, non-final, non-interim message
           starting with an emoji) is the risk accepted by decision-27.

        Accepted-risk exclusions (do not "fix" signal 4 to include them —
        that would re-open decision-27's main trap): the stuck warning
        (``gateway/run_turn.py:1286-1292``, sent via ``_interim_metadata``)
        and the "still working" heartbeat fallback send
        (``gateway/run_turn.py:1937-1941``) both carry ``_interim_send``, so
        they are excluded from class A and rendered as normal text in all
        modes (including masked) until the core stamps a public role flag;
        revisable then.

        ``non_conversational`` is deliberately NOT honored as a signal:
        Discord-only (``gateway/run.py:465-473``), structurally absent from
        the XMPP ``send()`` contract.

        Deliberately distinct from ``_is_tool_progress_message``: that gate
        treats ``_interim_send`` as a positive signal (voice-reply debounce
        semantics), which the decision-27 invariants forbid here. Sharing the
        classification source of truth with the voice-reply gate is an open
        point of decision-27, out of this task's scope.
        """
        if metadata:
            if metadata.get("notify"):
                return False
            if metadata.get("is_approval_prompt"):
                return False
            if metadata.get("is_tool_progress") or metadata.get("tool_progress"):
                return True
            if metadata.get("_interim_send"):
                return False
        if not content:
            return False
        first = content[0]
        return not first.isalnum() and not first.isspace()

    def _schedule_voice_reply(self, recipient_bare: str, recipient: JID) -> None:
        """Restart the debounce timer for a pending voice reply (per chat)."""
        existing = self._voice_reply_debounce_tasks.get(recipient_bare)
        if existing is not None and not existing.done():
            existing.cancel()
            self._voice_reply_debounce_tasks.pop(recipient_bare, None)

        async def _debounced_send() -> None:
            try:
                await asyncio.sleep(self._voice_reply_debounce_delay)
            except asyncio.CancelledError:
                return
            self._voice_reply_debounce_tasks.pop(recipient_bare, None)
            pending = self._voice_reply_chats.pop(recipient_bare, None)
            if pending is None or not pending.get("text"):
                return
            try:
                await self._send_voice_reply_text(recipient, pending["text"])
            except Exception as exc:
                logger.warning("XMPP: TTS voice reply failed (%s); text already sent", exc)

        self._voice_reply_debounce_tasks[recipient_bare] = asyncio.create_task(_debounced_send())

    async def _send_voice_reply_text(self, recipient: JID, text: str) -> SendResult:
        """Generate TTS audio for the first chunk of text and send as a voice message.

        The full text response has already been delivered by send(); this only
        adds the audio reply. Falls back to doing nothing if TTS fails.
        """
        # Private seam (no public consume-side TTS API at Hermes v1.0.7; same pattern as the bundled discord adapter). Gated by scripts/audit_plugin_imports.py.
        from tools.tts_tool import check_tts_requirements, text_to_speech_tool

        if not check_tts_requirements():
            logger.warning("XMPP: TTS requirements not met; skipping voice reply")
            return SendResult(success=False, error="TTS requirements not met")

        # Only TTS the first chunk; XMPP voice messages are short.
        tts_text = self.prepare_tts_text(text[:4000])
        if not tts_text:
            logger.warning("XMPP: no TTS text after cleanup; skipping voice reply")
            return SendResult(success=False, error="empty TTS text")

        import json as _json
        tts_result_str = await asyncio.to_thread(text_to_speech_tool, text=tts_text)
        tts_data = _json.loads(tts_result_str)
        audio_path = tts_data.get("file_path")

        if audio_path and Path(audio_path).exists():
            logger.info("XMPP: sending TTS voice reply to %s", recipient.bare)
            voice_result = await self.send_voice(str(recipient.bare), audio_path)
            try:
                os.remove(audio_path)
            except OSError:
                pass
            return voice_result

        logger.warning("XMPP: TTS audio generation failed or empty; skipping voice reply")
        return SendResult(success=False, error="TTS audio generation failed")

    def _next_outbound_target_id(self) -> str:
        """Return the next opaque, XML-safe, instance-local outbound target id.

        Format: ``hx-<secrets.token_hex(8)>-<monotonic instance counter>``.
        The per-instance random prefix isolates this adapter and the counter
        never resets, so an ordinary targetable id is never reused even after
        bounded tracking entries are evicted.
        """
        self._outbound_target_counter += 1
        return f"{self._outbound_target_prefix}-{self._outbound_target_counter}"

    def _is_instance_outbound_target_id(self, stanza_id: Optional[str]) -> bool:
        """Return True when ``stanza_id`` carries this instance's target-id prefix."""
        if not isinstance(stanza_id, str) or not stanza_id:
            return False
        prefix = f"{self._outbound_target_prefix}-"
        if not stanza_id.startswith(prefix):
            return False
        suffix = stanza_id[len(prefix):]
        return suffix.isdigit() and int(suffix) > 0

    @staticmethod
    def _safe_stanza_id(stanza: Any) -> Optional[str]:
        """Return a non-empty string stanza id, or None without raising."""
        try:
            value = stanza["id"]
        except Exception:
            return None
        return value if isinstance(value, str) and value else None

    def _outbound_target_id_observed(self, recipient_bare: str, stanza_id: str) -> bool:
        """Return True if ``stanza_id`` is already present in this chat's outbound tracking."""
        if not recipient_bare or not stanza_id:
            return False
        if self._last_sent_id.get(recipient_bare) == stanza_id:
            return True
        retractable = self._retractable_ids.get(recipient_bare)
        if retractable is not None:
            try:
                if stanza_id in retractable:
                    return True
            except TypeError:
                pass
        for table_name in (
            "_outbound_plaintext_ids",
            "_outbound_protected_ids",
            "_outbound_ambiguous_ids",
            "_outbound_independent_ids",
        ):
            table = getattr(self, table_name, None)
            if not isinstance(table, dict):
                continue
            chat_table = table.get(recipient_bare)
            if isinstance(chat_table, dict) and stanza_id in chat_table:
                return True
        links = self._outbound_chain_root_of.get(recipient_bare)
        if isinstance(links, dict) and (
            stanza_id in links or stanza_id in links.values()
        ):
            return True
        return stanza_id in self._active_outbound_ids(recipient_bare)

    def _record_retractable_id(self, recipient_bare: str, stanza_id: str) -> None:
        """Record ``stanza_id`` as retractable for ``recipient_bare`` (TASK-23).

        Single fill point for ``_retractable_ids`` (reviewer task23 F5):
        the per-chat window is a ``deque(maxlen=_RETRACTABLE_IDS_CAP)``, so
        the oldest id is trimmed automatically once the window is full —
        recent ids stay retractable, older ones are refused by
        ``delete_message`` like any unknown id. All fill sites go through
        this helper so the cap cannot be bypassed.
        """
        ids = self._retractable_ids.get(recipient_bare)
        if not isinstance(ids, deque):
            # Defensive: replace any non-deque entry (e.g. a plain set
            # injected directly by a test fake) with a capped window.
            ids = deque(maxlen=_RETRACTABLE_IDS_CAP)
            self._retractable_ids[recipient_bare] = ids
        ids.append(stanza_id)

    def _record_omemo_sent_id(self, recipient_bare: str, stanza_id: str) -> None:
        """Record ``stanza_id`` as OMEMO-protected on the wire for ``recipient_bare``.

        decision-19 TARGET-scoped fail-closed (reviewer r11 F1, BLOCKING):
        ``_omemo_chats`` is mutated only by INBOUND stanzas, while outbound
        DMs encrypt OPPORTUNISTICALLY whenever the plugin is enabled — so
        chat-level membership cannot tell whether a given SENT stanza went
        out encrypted. Single-store wrapper around the bounded chat-scoped
        ``_outbound_protected_ids`` tombstone so retractability eviction or
        retraction cleanup can never drop protected provenance.
        """
        self._record_outbound_target_state(
            recipient_bare, stanza_id, _REPLY_TARGET_PROTECTED
        )

    def _active_outbound_ids(self, recipient_bare: str) -> set[str]:
        """Return currently active outbound root/fresh/last-sent ids for ``recipient_bare``."""
        active: set[str] = set()
        for value in (
            self._last_sent_id.get(recipient_bare),
            self._correction_root.get(recipient_bare),
            self._correction_fresh_id.get(recipient_bare),
        ):
            if value:
                active.add(value)
        return active

    def _select_outbound_lru_key(
        self,
        recipient_bare: str,
        table: OrderedDict[str, Any],
        *,
        is_link: bool = False,
    ) -> str:
        """Select the oldest inactive LRU key from ``table`` without removing it."""
        active = self._active_outbound_ids(recipient_bare)
        for key, value in table.items():
            if key in active:
                continue
            if is_link and value in active:
                continue
            return key
        return next(iter(table))

    def _evict_outbound_lru_entry(
        self,
        recipient_bare: str,
        table: OrderedDict[str, Any],
        *,
        is_link: bool = False,
    ) -> str:
        """Evict the oldest inactive LRU entry from ``table`` (oldest overall if all active)."""
        evicted_key = self._select_outbound_lru_key(
            recipient_bare, table, is_link=is_link
        )
        table.pop(evicted_key, None)
        return evicted_key

    def _is_outbound_id_contaminated(self, recipient_bare: str, stanza_id: str) -> bool:
        """Return True if ``stanza_id`` directly carries protected or ambiguous evidence."""
        protected = self._outbound_protected_ids.get(recipient_bare)
        if isinstance(protected, OrderedDict) and stanza_id in protected:
            return True
        ambiguous = self._outbound_ambiguous_ids.get(recipient_bare)
        return isinstance(ambiguous, OrderedDict) and stanza_id in ambiguous

    def _outbound_chain_contaminated(self, recipient_bare: str, message_id: str) -> bool:
        """Return True if any currently resolvable chain/member is protected or ambiguous."""
        _, chain_ids, _ = self._outbound_chain_members(recipient_bare, message_id)
        protected = self._outbound_protected_ids.get(recipient_bare)
        ambiguous = self._outbound_ambiguous_ids.get(recipient_bare)
        for cid in chain_ids:
            if isinstance(protected, OrderedDict) and cid in protected:
                return True
            if isinstance(ambiguous, OrderedDict) and cid in ambiguous:
                return True
        return False

    def _contaminate_outbound_chain(self, recipient_bare: str, message_id: str) -> None:
        """Apply non-clear state to every currently resolvable chain member.

        Purges all clear authorizations of the resolved root, message id and
        every reachable alias/cycle member BEFORE any link is dropped, then
        marks each non-protected member ambiguous (protected dominates
        ambiguous). Markers are trimmed separately after the plaintext purge
        so storage stays bounded without recursive eviction cascades.
        """
        if not recipient_bare or not message_id:
            return
        _, chain_ids, _ = self._outbound_chain_members(recipient_bare, message_id)
        plaintext = self._outbound_plaintext_ids.get(recipient_bare)
        if isinstance(plaintext, OrderedDict):
            for cid in chain_ids:
                plaintext.pop(cid, None)
        protected = self._outbound_protected_ids.get(recipient_bare)
        ambiguous = self._outbound_ambiguous_ids.get(recipient_bare)
        if not isinstance(ambiguous, OrderedDict):
            ambiguous = OrderedDict()
            self._outbound_ambiguous_ids[recipient_bare] = ambiguous
        for cid in chain_ids:
            if isinstance(protected, OrderedDict) and cid in protected:
                continue
            if cid in ambiguous:
                ambiguous.move_to_end(cid)
            else:
                ambiguous[cid] = True
        while len(ambiguous) > _OUTBOUND_AMBIGUOUS_TARGETS_CAP:
            ambiguous.popitem(last=False)

    def _deauthorize_evicted_outbound_id(
        self,
        recipient_bare: str,
        evicted_id: str,
        *,
        contaminated: Optional[bool] = None,
    ) -> None:
        """Deauthorize ``evicted_id`` and any dependent aliases so no orphan stays plain.

        When the evicted id carried protected/ambiguous evidence (explicitly
        passed by callers that already popped the marker, or detected here),
        all currently resolvable chain members are first made non-clear while
        links are still tracked, so dropping the link can never downgrade a
        root to clear.
        """
        if contaminated is None:
            contaminated = self._is_outbound_id_contaminated(
                recipient_bare, evicted_id
            )
        if contaminated:
            self._contaminate_outbound_chain(recipient_bare, evicted_id)
        plaintext = self._outbound_plaintext_ids.get(recipient_bare)
        links = self._outbound_chain_root_of.get(recipient_bare)
        to_drop: set[str] = {evicted_id}
        if isinstance(links, OrderedDict):
            changed = True
            while changed:
                changed = False
                for alias_id, mapped_root in list(links.items()):
                    if alias_id in to_drop or mapped_root in to_drop:
                        links.pop(alias_id, None)
                        if alias_id not in to_drop:
                            to_drop.add(alias_id)
                            changed = True
        if isinstance(plaintext, OrderedDict):
            for stale_id in to_drop:
                plaintext.pop(stale_id, None)

    def _mark_outbound_ambiguous(self, recipient_bare: str, stanza_id: str) -> None:
        """Mark ``stanza_id`` and its resolvable chain ambiguous, purging clear state."""
        if not recipient_bare or not stanza_id:
            return
        self._contaminate_outbound_chain(recipient_bare, stanza_id)

    def _record_outbound_independent_id(
        self, recipient_bare: str, stanza_id: str
    ) -> None:
        """Record an independent enqueued outbound message id; flag reuse of an alias."""
        if not recipient_bare or not stanza_id:
            return
        links = self._outbound_chain_root_of.get(recipient_bare)
        if isinstance(links, OrderedDict) and stanza_id in links:
            self._mark_outbound_ambiguous(recipient_bare, stanza_id)
            return
        independent = self._outbound_independent_ids.get(recipient_bare)
        if not isinstance(independent, OrderedDict):
            independent = OrderedDict()
            self._outbound_independent_ids[recipient_bare] = independent
        if stanza_id in independent:
            independent.move_to_end(stanza_id)
            return
        while len(independent) >= _OUTBOUND_INDEPENDENT_TARGETS_CAP:
            evicted_id = self._evict_outbound_lru_entry(recipient_bare, independent)
            if evicted_id == stanza_id:
                continue
        independent[stanza_id] = True

    def _record_outbound_target_state(
        self, recipient_bare: str, stanza_id: str, state: str
    ) -> None:
        """Record an outbound stanza's actual send protection state.

        Reuses the inbound reply target state tokens (``known_plaintext`` /
        ``known_protected``). Protected tombstones always dominate and purge
        all clear authorizations of every currently resolvable chain member
        (protected dominates ambiguous) before any link can be dropped, so an
        evicted or ambiguous alias can never downgrade its root to clear.
        Any clear observation inside an already contaminated chain is refused
        with a fixed content-free local warning. Bounded per-chat LRU
        eviction deauthorizes only the evicted id (and any dependent orphan
        aliases) without saturating the whole chat.
        """
        if not recipient_bare or not stanza_id:
            return
        if state not in (_REPLY_TARGET_PLAINTEXT, _REPLY_TARGET_PROTECTED):
            return
        if state == _REPLY_TARGET_PROTECTED:
            plaintext = self._outbound_plaintext_ids.get(recipient_bare)
            if isinstance(plaintext, OrderedDict):
                plaintext.pop(stanza_id, None)
            protected = self._outbound_protected_ids.get(recipient_bare)
            if not isinstance(protected, OrderedDict):
                protected = OrderedDict()
                self._outbound_protected_ids[recipient_bare] = protected
            if stanza_id in protected:
                protected.move_to_end(stanza_id)
                self._contaminate_outbound_chain(recipient_bare, stanza_id)
                return
            while len(protected) >= _OUTBOUND_PROTECTED_TARGETS_CAP:
                evicted_id = self._select_outbound_lru_key(recipient_bare, protected)
                protected.pop(evicted_id, None)
                self._deauthorize_evicted_outbound_id(
                    recipient_bare, evicted_id, contaminated=True
                )
            protected[stanza_id] = True
            self._contaminate_outbound_chain(recipient_bare, stanza_id)
            return

        # state == _REPLY_TARGET_PLAINTEXT
        # Any clear observation within a currently contaminated chain is
        # refused fail-closed, purging nothing and logging only.
        if self._outbound_chain_contaminated(recipient_bare, stanza_id):
            logger.warning(
                "XMPP: refusing clear outbound target observation (decision-19 "
                "fail-closed: correction chain is protected or ambiguous)"
            )
            return
        plaintext = self._outbound_plaintext_ids.get(recipient_bare)
        if not isinstance(plaintext, OrderedDict):
            plaintext = OrderedDict()
            self._outbound_plaintext_ids[recipient_bare] = plaintext
        if stanza_id in plaintext:
            plaintext.move_to_end(stanza_id)
            return
        while len(plaintext) >= _OUTBOUND_PLAINTEXT_TARGETS_CAP:
            evicted_id = self._evict_outbound_lru_entry(recipient_bare, plaintext)
            self._deauthorize_evicted_outbound_id(recipient_bare, evicted_id)
        plaintext[stanza_id] = True

    def _record_outbound_chain_link(
        self, recipient_bare: str, fresh_id: str, root_id: str
    ) -> None:
        """Record an outbound correction alias ``fresh_id -> root_id``.

        Kept in a separate bounded per-chat ``OrderedDict`` independent of
        ``_retractable_ids``. Never overwrites a
        previously assigned alias root: reusing an alias for a different root
        or reusing an independent enqueued id marks it ambiguous and purges
        its plaintext entry. Eviction uses bounded LRU preferring inactive
        links, deauthorizes the evicted alias (and any orphan dependents),
        and never latches the chat into saturation.
        """
        if not recipient_bare or not fresh_id or not root_id:
            return
        if fresh_id == root_id:
            self._mark_outbound_ambiguous(recipient_bare, fresh_id)
            return
        independent = self._outbound_independent_ids.get(recipient_bare)
        if isinstance(independent, OrderedDict) and fresh_id in independent:
            self._mark_outbound_ambiguous(recipient_bare, fresh_id)
            return
        links = self._outbound_chain_root_of.get(recipient_bare)
        if not isinstance(links, OrderedDict):
            links = OrderedDict()
            self._outbound_chain_root_of[recipient_bare] = links
        if fresh_id in links:
            if links[fresh_id] == root_id:
                links.move_to_end(fresh_id)
                self._refresh_outbound_record(recipient_bare, root_id)
                return
            # Never overwrite an existing alias root; mark ambiguous instead.
            self._mark_outbound_ambiguous(recipient_bare, fresh_id)
            return

        # Reject cycle-forming links without inserting them.
        cursor = root_id
        seen: set[str] = {fresh_id}
        while cursor:
            if cursor in seen:
                self._mark_outbound_ambiguous(recipient_bare, fresh_id)
                return
            seen.add(cursor)
            next_root = links.get(cursor)
            if not next_root:
                break
            cursor = next_root

        while len(links) >= _OUTBOUND_CORRECTION_LINKS_CAP:
            evicted_alias = self._select_outbound_lru_key(
                recipient_bare, links, is_link=True
            )
            # Contaminate the chain BEFORE dropping the link so a
            # protected/ambiguous alias disappearing can never clear its root.
            self._deauthorize_evicted_outbound_id(
                recipient_bare,
                evicted_alias,
                contaminated=self._is_outbound_id_contaminated(
                    recipient_bare, evicted_alias
                ),
            )
            links.pop(evicted_alias, None)
        links[fresh_id] = root_id
        self._refresh_outbound_record(recipient_bare, root_id)

    def _refresh_outbound_record(self, recipient_bare: str, stanza_id: str) -> None:
        """Keep an active/referenced outbound id hot in its LRU table(s)."""
        plaintext = self._outbound_plaintext_ids.get(recipient_bare)
        if isinstance(plaintext, OrderedDict) and stanza_id in plaintext:
            plaintext.move_to_end(stanza_id)
        protected = self._outbound_protected_ids.get(recipient_bare)
        if isinstance(protected, OrderedDict) and stanza_id in protected:
            protected.move_to_end(stanza_id)

    def _outbound_chain_members(
        self, recipient_bare: str, message_id: str
    ) -> tuple[str, set[str], bool]:
        """Return ``(root_id, chain_ids, has_cycle)`` from chat-scoped chain links.

        Single chat-scoped source of truth: reads only
        ``_outbound_chain_root_of`` for ``recipient_bare``.
        """
        links = self._outbound_chain_root_of.get(recipient_bare)
        root_id = message_id
        seen: set[str] = {root_id}
        has_cycle = False
        while True:
            next_root = None
            if isinstance(links, OrderedDict):
                next_root = links.get(root_id)
            if not next_root:
                break
            if next_root in seen:
                has_cycle = True
                break
            seen.add(next_root)
            root_id = next_root

        chain_ids: set[str] = {root_id, message_id}
        chain_ids.update(seen)
        if isinstance(links, OrderedDict):
            changed = True
            while changed:
                changed = False
                for alias_id, mapped_root in links.items():
                    if alias_id not in chain_ids and (
                        mapped_root == root_id or mapped_root in chain_ids
                    ):
                        chain_ids.add(alias_id)
                        changed = True
        return root_id, chain_ids, has_cycle

    def _resolve_outbound_target(
        self, recipient_bare: str, message_id: str
    ) -> _OutboundTargetResolution:
        """Resolve root, live chain members, protection state, and reason for ``(recipient_bare, message_id)``.

        Protected evidence (``_outbound_protected_ids``) always dominates.
        Cycles and ambiguous/reused aliases fail closed as ``unknown``.
        ``known_plaintext`` is returned only when ``message_id``, its resolved
        ``root_id``, and every live chain member are positively recorded as
        plaintext.
        """
        if not recipient_bare or not message_id:
            return _OutboundTargetResolution(
                None, frozenset(), _REPLY_TARGET_UNKNOWN, "invalid_target"
            )
        root_id, chain_ids, has_cycle = self._outbound_chain_members(
            recipient_bare, message_id
        )
        frozen_chain = frozenset(chain_ids)
        protected = self._outbound_protected_ids.get(recipient_bare)
        for cid in frozen_chain:
            if isinstance(protected, OrderedDict) and cid in protected:
                return _OutboundTargetResolution(
                    root_id, frozen_chain, _REPLY_TARGET_PROTECTED, "protected_member"
                )
        if has_cycle:
            return _OutboundTargetResolution(
                root_id, frozen_chain, _REPLY_TARGET_UNKNOWN, "cycle"
            )
        ambiguous = self._outbound_ambiguous_ids.get(recipient_bare)
        if isinstance(ambiguous, OrderedDict) and any(
            cid in ambiguous for cid in frozen_chain
        ):
            return _OutboundTargetResolution(
                root_id, frozen_chain, _REPLY_TARGET_UNKNOWN, "ambiguous_alias"
            )
        plaintext = self._outbound_plaintext_ids.get(recipient_bare)
        if (
            isinstance(plaintext, OrderedDict)
            and message_id in plaintext
            and root_id in plaintext
            and all(cid in plaintext for cid in frozen_chain)
        ):
            return _OutboundTargetResolution(
                root_id, frozen_chain, _REPLY_TARGET_PLAINTEXT, "known_plaintext"
            )
        return _OutboundTargetResolution(
            root_id, frozen_chain, _REPLY_TARGET_UNKNOWN, "unrecorded"
        )

    def _resolve_outbound_target_state(
        self, recipient_bare: str, message_id: str
    ) -> str:
        """Compatibility seam returning only the protection state token."""
        return self._resolve_outbound_target(recipient_bare, message_id).protection

    def _has_protected_reply_target_id(self, chat_id: str, stanza_id: str) -> bool:
        """Return True if ``stanza_id`` is protected in ANY namespace for ``chat_id``."""
        protected = self._protected_reply_targets.get(chat_id)
        if not isinstance(protected, OrderedDict):
            return False
        return any(
            (ns, stanza_id) in protected
            for ns in (
                _REPLY_TARGET_NS_DM,
                _REPLY_TARGET_NS_ROOM_CANONICAL,
                _REPLY_TARGET_NS_RAW,
            )
        )

    def _purge_plaintext_reply_target_id(self, chat_id: str, stanza_id: str) -> None:
        """Remove any plaintext authorization matching ``stanza_id`` across all namespaces."""
        plaintext = self._plaintext_reply_targets.get(chat_id)
        if not isinstance(plaintext, OrderedDict):
            return
        for ns in (
            _REPLY_TARGET_NS_DM,
            _REPLY_TARGET_NS_ROOM_CANONICAL,
            _REPLY_TARGET_NS_RAW,
        ):
            plaintext.pop((ns, stanza_id), None)

    def _record_inbound_reply_target(
        self,
        chat_id: str,
        stanza_id: str,
        state: str,
        namespace: str = _REPLY_TARGET_NS_DM,
    ) -> None:
        """Record an inbound reply target classification for ``(chat_id, namespace, stanza_id)``.

        Protected tombstones and plaintext authorizations live in separate
        bounded per-chat ``OrderedDict``s (``_PROTECTED_REPLY_TARGETS_CAP`` /
        ``_PLAINTEXT_REPLY_TARGETS_CAP``). Protected evidence always dominates
        identical id strings across namespaces and purges matching plaintext
        authorizations. On first protected eviction, ``chat_id`` is latched in
        ``_reply_targets_saturated`` so no new plaintext authorizations are
        added thereafter. Plaintext eviction yields ``unknown`` and never
        affects protected records.
        """
        if not chat_id or not stanza_id:
            return
        if state not in (_REPLY_TARGET_PLAINTEXT, _REPLY_TARGET_PROTECTED):
            return
        key = (namespace, stanza_id)
        if state == _REPLY_TARGET_PROTECTED:
            self._purge_plaintext_reply_target_id(chat_id, stanza_id)
            protected = self._protected_reply_targets.get(chat_id)
            if not isinstance(protected, OrderedDict):
                protected = OrderedDict()
                self._protected_reply_targets[chat_id] = protected
            if key in protected:
                protected.move_to_end(key)
                return
            while len(protected) >= _PROTECTED_REPLY_TARGETS_CAP:
                protected.popitem(last=False)
                self._reply_targets_saturated.add(chat_id)
            protected[key] = True
            return

        # state == _REPLY_TARGET_PLAINTEXT
        if chat_id in self._reply_targets_saturated:
            return
        if self._has_protected_reply_target_id(chat_id, stanza_id):
            return
        plaintext = self._plaintext_reply_targets.get(chat_id)
        if not isinstance(plaintext, OrderedDict):
            plaintext = OrderedDict()
            self._plaintext_reply_targets[chat_id] = plaintext
        if key in plaintext:
            plaintext.move_to_end(key)
            return
        while len(plaintext) >= _PLAINTEXT_REPLY_TARGETS_CAP:
            plaintext.popitem(last=False)
        plaintext[key] = True

    def _resolve_inbound_reply_target(
        self, chat_id: str, stanza_id: str, is_room: bool
    ) -> tuple[str, bool]:
        """Resolve ``(state, can_link)`` for ``(chat_id, stanza_id)``.

        Protected evidence in ANY namespace dominates and returns
        ``(known_protected, False)``. In a room, only ``room_canonical`` may
        link (``True``); a known ``raw`` clear room id returns
        ``(known_plaintext, False)`` so ordinary clear text may be emitted
        without an XEP-0461 ``<reply/>`` link.
        """
        if not chat_id or not stanza_id:
            return _REPLY_TARGET_UNKNOWN, False
        if self._has_protected_reply_target_id(chat_id, stanza_id):
            return _REPLY_TARGET_PROTECTED, False
        plaintext = self._plaintext_reply_targets.get(chat_id)
        if not isinstance(plaintext, OrderedDict):
            return _REPLY_TARGET_UNKNOWN, False
        if is_room:
            if (_REPLY_TARGET_NS_ROOM_CANONICAL, stanza_id) in plaintext:
                return _REPLY_TARGET_PLAINTEXT, True
            if (_REPLY_TARGET_NS_RAW, stanza_id) in plaintext:
                return _REPLY_TARGET_PLAINTEXT, False
            return _REPLY_TARGET_UNKNOWN, False
        if (_REPLY_TARGET_NS_DM, stanza_id) in plaintext:
            return _REPLY_TARGET_PLAINTEXT, True
        return _REPLY_TARGET_UNKNOWN, False

    def _get_inbound_reply_target_state(
        self, chat_id: str, stanza_id: str, is_room: Optional[bool] = None
    ) -> str:
        """Return ``known_plaintext``, ``known_protected``, or ``unknown``."""
        if not chat_id or not stanza_id:
            return _REPLY_TARGET_UNKNOWN
        if is_room is None:
            is_room = self._is_room(chat_id)
        return self._resolve_inbound_reply_target(chat_id, stanza_id, is_room)[0]

    @staticmethod
    def _extract_inbound_message_id(msg: Message) -> Optional[str]:
        """Return the stanza id or direct-child XEP-0359 ``origin:<id>``."""
        event_message_id = msg.get("id") or None
        if not event_message_id:
            for ns in ("{urn:xmpp:sid:0}origin-id", "{urn:xmpp:origin-id:0}origin-id"):
                origin_el = msg.xml.find(ns)
                if origin_el is not None and origin_el.get("id"):
                    event_message_id = f"origin:{origin_el.get('id')}"
                    break
        return event_message_id

    def _record_inbound_reply_target_aliases(
        self,
        chat_id: str,
        msg: Message,
        is_groupchat: bool,
        room_bare: str,
        state: str,
        event_message_id: Optional[str] = None,
    ) -> None:
        """Record inbound message id aliases in their disjoint namespace(s).

        In addition to the stanza/message id (or its ``origin:<id>`` fallback),
        a direct-child XEP-0359 origin-id is recorded under its prefixed
        ``origin:<id>`` provenance key even when a plain message id also
        exists. The alias lands in the actual inbound namespace: ``raw`` for
        groupchat stanzas, ``dm`` for DMs and MUC private messages.
        """
        if event_message_id is None:
            event_message_id = self._extract_inbound_message_id(msg)
        origin_id: Optional[str] = None
        for ns in ("{urn:xmpp:sid:0}origin-id", "{urn:xmpp:origin-id:0}origin-id"):
            origin_el = msg.xml.find(ns)
            if origin_el is not None and origin_el.get("id"):
                origin_id = origin_el.get("id")
                break
        if is_groupchat:
            if event_message_id:
                self._record_inbound_reply_target(
                    chat_id,
                    event_message_id,
                    state,
                    namespace=_REPLY_TARGET_NS_RAW,
                )
            if origin_id:
                self._record_inbound_reply_target(
                    chat_id,
                    f"origin:{origin_id}",
                    state,
                    namespace=_REPLY_TARGET_NS_RAW,
                )
            room_stanza_id = self._room_assigned_stanza_id(msg, room_bare)
            if room_stanza_id:
                self._record_inbound_reply_target(
                    chat_id,
                    room_stanza_id,
                    state,
                    namespace=_REPLY_TARGET_NS_ROOM_CANONICAL,
                )
        else:
            if event_message_id:
                self._record_inbound_reply_target(
                    chat_id,
                    event_message_id,
                    state,
                    namespace=_REPLY_TARGET_NS_DM,
                )
            if origin_id:
                self._record_inbound_reply_target(
                    chat_id,
                    f"origin:{origin_id}",
                    state,
                    namespace=_REPLY_TARGET_NS_DM,
                )

    def _compute_force_omemo(self, recipient_bare: str, is_room: bool) -> bool:
        """Return True when chat/room policy forbids plaintext emission."""
        if is_room:
            return self.omemo_enabled and _parse_bool(
                _get_scoped_secret("XMPP_ROOM_OMEMO"), False
            )
        return self.omemo_enabled and recipient_bare in self._omemo_chats

    def _record_enqueued_id(
        self,
        recipient_bare: str,
        stanza: Any,
        omemo: bool = False,
        expected_id: Optional[str] = None,
    ) -> Optional[str]:
        """Record a successfully ENQUEUED stanza's id as the chat's last-sent id.

        PR #9 last blocking finding (review round 5): the id is written ONLY
        here, after ``send()`` returned — never at stanza creation — and any
        open correction chain is invalidated at the same point. Two concurrent
        sends therefore leave the id of the stanza enqueued LAST (ordering by
        enqueue, not creation), and a send that fails before enqueueing
        preserves the previous valid id. No await sits between ``send()`` and
        this write, so the critical section is atomic on the event loop.

        The ``stanza`` parameter is typed ``Any`` deliberately (reviewer r7
        F1): production call sites pass slixmpp ``Message`` stanzas, but this
        helper only relies on the mapping interface (``stanza["id"]``) and
        test fakes pass dict-like stanzas without the full Message interface.

        TASK-23: also records the id in ``_retractable_ids`` (via
        ``_record_retractable_id``, which bounds the per-chat window) so
        the stanza becomes retractable via XEP-0424 (``delete_message``).

        ``omemo=True`` (decision-19 target scope, reviewer r11 F1): the
        enqueued stanza went out OMEMO-ENCRYPTED, so its id is also recorded
        in ``_outbound_protected_ids`` — ``delete_message`` then refuses a
        PLAINTEXT retraction of it even when the chat is not in
        ``_omemo_chats`` (opportunistic DM encryption).

        ``expected_id`` is the narrow optional authority check used by
        ``_send_text`` and ``_send_media_stanza`` (``edit_message`` keeps its
        explicit correction-chain registration). Legacy direct callers that
        omit it keep the compatibility clear-provenance path below. For clear
        text/media, known-clear provenance is granted
        only when the actual wire id equals ``expected_id``, matches this
        instance prefix, and was not already observed in this chat's outbound
        tracking; otherwise a fixed content-free warning is logged and the id
        is marked non-clear. For OMEMO, an expected id different from the
        actual wire id is protected as a non-wire alias without overwriting
        ``_last_sent_id``. Returns the actual wire id recorded (or None).
        """
        stanza_id = self._safe_stanza_id(stanza)
        if not stanza_id:
            if expected_id is not None:
                logger.warning(_OUTBOUND_TARGET_ID_CLEAR_REFUSED_WARNING)
            else:
                # Reviewer r7 F2: an enqueued stanza without id was a silent
                # no-op; log it so it stays observable. Behavior unchanged.
                logger.debug(
                    "XMPP: enqueued stanza for %s carries no id; last-sent id left unchanged",
                    recipient_bare,
                )
            return None
        observed_collision = self._outbound_target_id_observed(
            recipient_bare, stanza_id
        )
        self._last_sent_id[recipient_bare] = stanza_id
        # TASK-23: the enqueued stanza is now retractable via XEP-0424
        # (delete_message refuses any id not recorded here).
        self._record_retractable_id(recipient_bare, stanza_id)
        self._record_outbound_independent_id(recipient_bare, stanza_id)
        if omemo:
            if expected_id and expected_id != stanza_id:
                # Library substituted a different wire id: protect the
                # non-wire expected alias too, but never let it overwrite the
                # actual wire stanza id as last-sent authority.
                self._record_omemo_sent_id(recipient_bare, expected_id)
            # decision-19 target scope (reviewer r11 F1): an ENCRYPTED stanza
            # id is recorded as OMEMO-protected on the wire (and tombstoned
            # in _outbound_protected_ids via _record_omemo_sent_id).
            self._record_omemo_sent_id(recipient_bare, stanza_id)
        elif expected_id is None:
            # Compatibility for media/edit call sites until the next unit.
            # Record exact accepted plaintext send provenance separately from
            # _retractable_ids so known-clear edit/retract checks do not rely
            # on absence of protection records.
            self._record_outbound_target_state(
                recipient_bare, stanza_id, _REPLY_TARGET_PLAINTEXT
            )
        else:
            clear_authoritative = (
                stanza_id == expected_id
                and self._is_instance_outbound_target_id(expected_id)
                and self._is_instance_outbound_target_id(stanza_id)
                and not observed_collision
            )
            if clear_authoritative:
                self._record_outbound_target_state(
                    recipient_bare, stanza_id, _REPLY_TARGET_PLAINTEXT
                )
            else:
                logger.warning(_OUTBOUND_TARGET_ID_CLEAR_REFUSED_WARNING)
                self._mark_outbound_ambiguous(recipient_bare, stanza_id)
        self._correction_root.pop(recipient_bare, None)
        self._correction_fresh_id.pop(recipient_bare, None)
        return stanza_id

    async def _send_text(
        self,
        recipient: JID,
        text: str,
        reply_to: Optional[str] = None,
        render_me: bool = False,
    ) -> SendResult:
        """Send ``text`` to ``recipient``, split into wire-sized chunks.

        ``render_me`` (TASK-55 / decision-27, XEP-0245): when True, the body
        is prefixed with ``"/me "`` at position 0 BEFORE the chunking below,
        so the first chunk starts with the prefix (receiving clients
        string-match the first 4 characters). Reply threading (XEP-0461) is
        unchanged — the prefix lives in the body, not in the threading
        attributes — and the OMEMO path encrypts the prefixed body exactly
        like any other text. Callers compute the flag from
        ``_get_status_mode() == "me"`` and ``_is_class_a_status_message()``;
        ``_send_text`` itself reads no env var and does no classification.

        ``reply_to`` is the stanza id of the inbound message this send answers
        (TASK-22 / XEP-0461, ported from fastfinge@7e627d9 and re-expressed on
        our lineage): the FIRST chunk threads as a reply via the xep_0461
        plugin's ``make_reply()`` when the chunk is emitted on the PLAINTEXT
        path and the plugin is available; later chunks are always plain
        follow-up messages. A chunk emitted via the OMEMO-encrypted path is
        never threaded (see the loop below). The stanza id is recorded only
        after each chunk's ``send()`` succeeded (PR #9 enqueue-time semantics),
        reply stanzas included.

        OpenCode PR #15 comments 1702/1703 (W3 / defensive reply-target policy):
        a targeted reply (truthy ``reply_to``) is gated on the target's
        explicit classification in ``_inbound_reply_targets``:
        ``known_plaintext``, ``known_protected``, or ``unknown`` (unobserved
        or evicted). For ``known_protected`` and ``unknown`` targets, the
        body is NEVER emitted in plaintext (even if OMEMO is disabled or
        unavailable): if encryption succeeds the encrypted body goes out
        unthreaded (no cleartext ``<reply/>``), otherwise the send is dropped
        with a WARNING log and no network notice or placeholder. Before any
        clear emission (including fallback branches and subsequent chunks
        after ``await``), chat/room policy and target classification are
        revalidated with no intervening ``await``.
        """
        logger.debug("XMPP: _send_text() called for %s: %d chars omemo_chats=%s", recipient.bare, len(text), self._omemo_chats)
        if render_me:
            # XEP-0245: the prefix must sit at body position 0 BEFORE the
            # _WIRE_CHUNK_SIZE chunking so the FIRST chunk starts with
            # "/me " (receiving clients string-match the first 4 characters).
            text = "/me " + text
        chunks = [text[i : i + _WIRE_CHUNK_SIZE] for i in range(0, len(text), _WIRE_CHUNK_SIZE)]

        recipient_bare = str(recipient.bare)
        is_room = self._is_room(recipient_bare)
        # TASK-7: replies to a tracked MUC room go out as groupchat stanzas.
        mtype = "groupchat" if is_room else "chat"

        last_msg_id: Optional[str] = None
        try:
            for i, chunk in enumerate(chunks):
                # One instance-local expected id per chunk, assigned BEFORE
                # any library encryption call (TASK-22 follow-up).
                expected_id = self._next_outbound_target_id()
                omemo = self._omemo_plugin()
                # TASK-9 / decision-1: MUC rooms are PLAINTEXT by default — no
                # OMEMO encrypt attempt unless XMPP_ROOM_OMEMO=true opts the
                # room in, and the opt-in path FAILS CLOSED on encryption
                # error. DM behavior is unchanged: force_omemo for
                # _omemo_chats DMs, fail-closed.
                force_omemo = self._compute_force_omemo(recipient_bare, is_room)
                # Rooms never attempt OMEMO unless opted in (decision-1); DMs
                # keep the existing opportunistic encrypt-when-possible path.
                omemo_attempt = (
                    omemo is not None and self.omemo_enabled and (not is_room or force_omemo)
                )
                reply_target_state, reply_can_link = (
                    self._resolve_inbound_reply_target(
                        recipient_bare, reply_to, is_room
                    )
                    if reply_to
                    else (_REPLY_TARGET_UNKNOWN, False)
                )
                reply_requires_omemo = bool(reply_to) and (
                    reply_target_state != _REPLY_TARGET_PLAINTEXT
                )
                # Refuse early when a protected/unknown reply target cannot be
                # encrypted: never emit the potentially derived body in clear.
                if reply_requires_omemo and not omemo_attempt:
                    logger.warning(
                        _REPLY_PLAINTEXT_REFUSED_WARNING, reply_target_state
                    )
                    return SendResult(
                        success=False,
                        error=f"refusing plaintext reply for target state={reply_target_state}",
                    )
                # TASK-22 / XEP-0461 reply threading. ONLY the first chunk can
                # thread, and ONLY when it is emitted on the PLAINTEXT path
                # for a ``known_plaintext`` target in a linkable namespace
                # (DM or MUC room_canonical):
                # * a chunk that goes out via the OMEMO-encrypted path is never
                #   threaded — encrypt_message() clears the stanza payload (it
                #   would wipe <reply/> exactly like it wipes <replace/> in
                #   edit_message), and fastfinge's _send_encrypted does not
                #   thread replies either;
                # * when an OMEMO attempt FAILS on a non-forced chat and the
                #   chunk falls back to the plaintext emission, the stanza is
                #   built as a reply stanza at that emission point below ONLY
                #   after revalidating that the target is still known_plaintext
                #   and linkable.
                # The reply stanza itself is built by _make_reply_stanza()
                # (no fallback argument — see its docstring for the rationale).
                thread_plugin = None
                if i == 0 and reply_to:
                    thread_plugin = self._xep_0461_plugin()
                    if thread_plugin is None:
                        logger.debug(
                            "XMPP: reply_to set but xep_0461 unavailable; chunk 1 sent unthreaded"
                        )
                if (
                    thread_plugin is not None
                    and not omemo_attempt
                    and not reply_requires_omemo
                    and reply_can_link
                ):
                    msg = self._make_reply_stanza(recipient, reply_to, chunk, mtype)
                else:
                    msg = self.client.make_message(mto=recipient, mtype=mtype)
                    msg["body"] = chunk
                msg["id"] = expected_id
                # PR #9 last blocking finding (round 5): the chunk id is NOT
                # recorded here at creation — _record_enqueued_id() records it
                # only AFTER this chunk's send() has successfully enqueued it
                # (see the two send points below), so a chunk that is never
                # sent never overwrites the previous last-sent id, and
                # concurrent sends are ordered by enqueue, not creation.
                # NOTE: no chat-state is set on the outgoing chunks here, and no
                # trailing <active/> stanza is sent. If a client shows a stuck
                # "composing" indicator, that is a known gap (see the follow-up
                # comment at the end of this method).

                if omemo_attempt:
                    try:
                        # Match slixmpp-omemo echo client: set explicit to/from on the stanza
                        msg.set_to(recipient)
                        msg.set_from(self.client.boundjid)
                        encrypted, _errors = await omemo.encrypt_message(
                            msg,
                            recipient_jids={recipient},
                            identifier=str(recipient.bare),
                        )
                        logger.debug(
                            "XMPP: encrypt_message returned encrypted=%s has_errors=%s",
                            encrypted is not None,
                            bool(_errors),
                        )
                        if encrypted is not None:
                            # `encrypted` is the original Message stanza with its payload
                            # replaced by the OMEMO <encrypted/> element. Try to tag it
                            # with XEP-0380 EME; if that fails, just send it.
                            try:
                                if hasattr(encrypted, "xml"):
                                    ns_eme = "urn:xmpp:eme:0"
                                    eme_el = ET.Element("{" + ns_eme + "}encryption")
                                    eme_el.set("namespace", "eu.siacs.conversations.axolotl")
                                    eme_el.set("name", "OMEMO")
                                    encrypted.xml.append(eme_el)
                                else:
                                    encrypted["eme"]["namespace"] = "eu.siacs.conversations.axolotl"
                                    encrypted["eme"]["name"] = "OMEMO"
                            except Exception:
                                logger.debug("XMPP: failed to set EME namespace")
                            # A library that drops the stanza id must not leave
                            # an id-less wire stanza: fill the missing id with
                            # the expected one before send(). A substituted id
                            # is left untouched and handled as a fail-closed
                            # alias below.
                            if self._safe_stanza_id(encrypted) is None:
                                try:
                                    encrypted["id"] = expected_id
                                except Exception:
                                    logger.debug(
                                        "XMPP: could not assign expected id to encrypted stanza"
                                    )
                            encrypted.send()
                            # Record the id only now: the chunk was successfully
                            # ENQUEUED (PR #9 round 5, enqueue-time semantics).
                            # omemo=True (decision-19 target scope, reviewer
                            # r11 F1): the chunk went out OMEMO-encrypted, so
                            # its id is recorded as OMEMO-protected.
                            wire_id = self._record_enqueued_id(
                                recipient_bare,
                                encrypted,
                                omemo=True,
                                expected_id=expected_id,
                            )
                            if wire_id is not None:
                                last_msg_id = wire_id
                            if i == 0 and reply_to:
                                if reply_requires_omemo:
                                    logger.warning(
                                        _THREAD_BROKEN_OMEMO_WARNING,
                                        reply_target_state,
                                    )
                                elif thread_plugin is not None:
                                    # TASK-22: threading is plaintext-path only —
                                    # this chunk went out OMEMO-encrypted, so it is
                                    # sent unthreaded.
                                    logger.debug(
                                        "XMPP: reply_to set but chunk 1 goes out OMEMO-encrypted; sent unthreaded"
                                    )
                            logger.debug("XMPP: OMEMO message chunk %d/%d sent to %s", i+1, len(chunks), recipient)
                            if i < len(chunks) - 1:
                                await asyncio.sleep(0.2)
                            continue
                        elif force_omemo or reply_requires_omemo:
                            if reply_requires_omemo and not force_omemo:
                                logger.warning(
                                    _REPLY_PLAINTEXT_REFUSED_WARNING,
                                    reply_target_state,
                                )
                                return SendResult(
                                    success=False,
                                    error=f"refusing plaintext reply for target state={reply_target_state}",
                                )
                            logger.error("XMPP: OMEMO encryption required for %s but failed; not falling back to plaintext", recipient)
                            return SendResult(success=False, error="OMEMO encryption required but failed")
                    except Exception:
                        if force_omemo:
                            logger.error("XMPP: OMEMO encryption required for %s but failed", recipient)
                            return SendResult(success=False, error="OMEMO encryption required but failed")
                        if reply_requires_omemo:
                            logger.warning(
                                _REPLY_PLAINTEXT_REFUSED_WARNING,
                                reply_target_state,
                            )
                            return SendResult(
                                success=False,
                                error=f"refusing plaintext reply for target state={reply_target_state}",
                            )
                        logger.warning("XMPP: OMEMO send failed; falling back to plaintext")

                # Revalidate chat/room policy and reply-target classification
                # immediately before ANY clear emission with NO intervening
                # await (covers direct plaintext, failed-OMEMO fallback, and
                # subsequent chunks after asyncio.sleep).
                if self._compute_force_omemo(recipient_bare, is_room):
                    logger.error("XMPP: OMEMO encryption required for %s but no encrypted stanza produced", recipient)
                    return SendResult(success=False, error="OMEMO encryption required but no encrypted stanza produced")
                current_reply_can_link = False
                if reply_to:
                    current_reply_state, current_reply_can_link = (
                        self._resolve_inbound_reply_target(
                            recipient_bare, reply_to, is_room
                        )
                    )
                    if current_reply_state != _REPLY_TARGET_PLAINTEXT:
                        logger.warning(
                            _REPLY_PLAINTEXT_REFUSED_WARNING, current_reply_state
                        )
                        return SendResult(
                            success=False,
                            error=f"refusing plaintext reply for target state={current_reply_state}",
                        )

                if is_room and recipient_bare not in self._room_plaintext_warned:
                    # decision-1: rooms are plaintext by default; warn once per room.
                    self._room_plaintext_warned.add(recipient_bare)
                    logger.warning(
                        "XMPP: room %s is plaintext by default (OMEMO for rooms is "
                        "opt-in via XMPP_ROOM_OMEMO=true)",
                        recipient_bare,
                    )
                if (
                    i == 0
                    and reply_to
                    and omemo_attempt
                    and thread_plugin is not None
                    and current_reply_can_link
                ):
                    # TASK-22: an OMEMO encryption was attempted for this chunk
                    # and failed (non-forced chat, target revalidated as
                    # known_plaintext and linkable immediately above), so it
                    # falls back to the plaintext emission — build the reply
                    # stanza here.
                    reply_msg = self._make_reply_stanza(recipient, reply_to, chunk, mtype)
                    if reply_msg is not None:
                        msg = reply_msg
                        msg["id"] = expected_id
                logger.debug("XMPP: sending plaintext chunk %d/%d to %s", i+1, len(chunks), recipient)
                msg.send()
                # Record the id only now: the chunk was successfully ENQUEUED.
                wire_id = self._record_enqueued_id(
                    recipient_bare,
                    msg,
                    expected_id=expected_id,
                )
                if wire_id is not None:
                    last_msg_id = wire_id
                logger.debug("XMPP: plaintext message chunk %d/%d sent to %s", i+1, len(chunks), recipient)
                if i < len(chunks) - 1:
                    await asyncio.sleep(0.2)

            # NOTE: no standalone <active/> chat-state stanza is sent after the
            # chunks here, and the chunks do not set msg["chat_state"]. Sending
            # <active/> after EVERY send would prematurely end the agent's turn
            # for a streaming client like EchoTalk. The end-of-turn <active/> is
            # instead sent once by stop_typing() at the true end of the turn
            # (to the bare JID so every resource sees it).
            # _last_sent_id already tracks the last chunk ACTUALLY ENQUEUED:
            # every chunk records its id right after its successful send()
            # (see the loop above), so no post-loop write is needed here — and
            # a mid-loop failure leaves the id of the last enqueued chunk.
            return SendResult(success=True, message_id=last_msg_id)
        except Exception:
            logger.error("XMPP: failed to send message to %s", recipient.bare)
            return SendResult(success=False, error="send failed")

    def _make_reply_stanza(self, recipient: JID, reply_to: str, chunk: str, mtype: str):
        """Build one XEP-0461 reply stanza for ``chunk`` (TASK-22), or None
        when the xep_0461 plugin is unavailable.

        Wraps the plugin's make_reply(): reply id = ``reply_to``,
        mto/mbody/mtype passed through, and NO fallback argument — no quoted
        fallback is prepended to the body, matching the fastfinge reference
        (which also passes no fallback), so the body stays clean for every
        client while XEP-0461-capable clients render the thread from the
        <reply/> element. The optional <reply/> "to" author hint (slixmpp:
        "Full JID of the quoted author") is kept for DMs — the chat partner
        IS the quoted author, so it is the conversation JID — and OMITTED for
        groupchat: there the conversation JID is the room, not the quoted
        author (an occupant full JID we do not track for outbound sends), so
        per XEP-0461 the optional hint is dropped and clients resolve the
        replied-to message by id (orchestrator ruling, review r2 F2).
        Callers gate on _xep_0461_plugin() first; with no await in between,
        this lookup returns the same plugin. The caller sets the stanza id
        and records it only after send() succeeded (PR #9 enqueue-time
        semantics).
        """
        plugin = self._xep_0461_plugin()
        if plugin is None:
            return None
        stanza = plugin.make_reply(
            str(recipient), reply_to,
            mto=str(recipient), mbody=chunk, mtype=mtype,
        )
        if mtype == "groupchat":
            # Omit the optional "to" author hint (see docstring). Setting the
            # interface to "" removes the attribute — slixmpp _set_attr
            # semantics, probed against the .venv slixmpp 1.18.
            stanza["reply"]["to"] = ""
        return stanza

    async def send_voice(
        self,
        chat_id: str,
        audio_path: str,
        caption: Optional[str] = None,
        reply_to: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> SendResult:
        """Send an audio file as a voice/audio message over XMPP.

        Used by the Hermes core auto-TTS path. The file at ``audio_path`` is
        uploaded and delivered with an XEP-0066 out-of-band reference when
        applicable.
        """
        try:
            recipient = JID(chat_id)
        except Exception as exc:
            logger.error("XMPP: invalid recipient JID %s: %s", chat_id, exc)
            return SendResult(success=False, error="invalid recipient jid")

        audio_path_obj = Path(audio_path)
        if not audio_path_obj.exists():
            return SendResult(success=False, error=f"audio file not found: {audio_path}")

        audio_bytes = audio_path_obj.read_bytes()
        ext = audio_path_obj.suffix.lower() or ".mp3"
        content_type = _mime_from_extension(ext)
        filename = f"voice_{uuid.uuid4().hex}{ext}"

        url = await self._upload_media_for_chat(recipient, audio_bytes, filename, content_type)
        if not url:
            return SendResult(success=False, error="HTTP file upload failed")

        # TASK-7: media for a tracked MUC room goes out as a groupchat stanza.
        mtype = "groupchat" if self._is_room(str(recipient.bare)) else "chat"
        msg = self.client.make_message(mto=recipient, mtype=mtype)
        msg["body"] = caption if caption else url
        msg["id"] = self._next_outbound_target_id()

        self._attach_oob_url(msg, url)
        self._attach_file_sharing(
            msg, url, filename, len(audio_bytes), content_type,
            encrypted=url.startswith("aesgcm://"),
        )
        return await self._send_media_stanza(msg, recipient, "voice message")

    async def send_image_file(
        self,
        chat_id: str,
        image_path: str,
        caption: Optional[str] = None,
        reply_to: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> SendResult:
        """Send an image file over XMPP using HTTP File Upload.

        Reuses the same encrypted upload and XEP-0066 out-of-band reference as
        send_voice, but sends an image file suitable for inline display.
        """
        try:
            recipient = JID(chat_id)
        except Exception as exc:
            logger.error("XMPP: invalid recipient JID %s: %s", chat_id, exc)
            return SendResult(success=False, error="invalid recipient jid")

        image_path_obj = Path(image_path)
        if not image_path_obj.exists():
            return SendResult(success=False, error=f"image file not found: {image_path}")

        image_bytes = image_path_obj.read_bytes()
        ext = image_path_obj.suffix.lower() or ".png"
        content_type = _mime_from_extension(ext)
        filename = f"image_{uuid.uuid4().hex}{ext}"

        url = await self._upload_media_for_chat(recipient, image_bytes, filename, content_type)
        if not url:
            return SendResult(success=False, error="HTTP file upload failed")

        # TASK-7: media for a tracked MUC room goes out as a groupchat stanza.
        mtype = "groupchat" if self._is_room(str(recipient.bare)) else "chat"
        msg = self.client.make_message(mto=recipient, mtype=mtype)
        msg["body"] = caption if caption else url
        msg["id"] = self._next_outbound_target_id()

        self._attach_oob_url(msg, url)
        self._attach_file_sharing(
            msg, url, filename, len(image_bytes), content_type,
            encrypted=url.startswith("aesgcm://"),
        )
        return await self._send_media_stanza(msg, recipient, "image")



    def _attach_oob_url(self, msg, url: str) -> None:
        """Attach an XEP-0066 Out-of-Band Data element to a media stanza.

        Marks the http(s) URL in the body as a media attachment (rather than a
        clickable link) so clients inline it. ``aesgcm://`` URLs are left alone
        for the OOB element (XEP-0454 specifies no such annotation for them) but
        still get the XEP-0447 file-sharing block. Best-effort; failures fall
        back to the plain URL body.
        """
        if not url.startswith(("http://", "https://")):
            return
        try:
            ns_oob = "jabber:x:oob"
            x = ET.Element("{" + ns_oob + "}x")
            ET.SubElement(x, "{" + ns_oob + "}url").text = url
            msg.xml.append(x)
        except Exception as exc:
            logger.debug("XMPP: could not attach OOB URL: %s", exc)

    def _attach_file_sharing(
        self,
        msg,
        url: str,
        filename: str,
        size: int,
        content_type: str,
        *,
        encrypted: bool = False,
    ) -> None:
        """Attach a XEP-0447 stateless-file-sharing block so clients that support
        SIMS (Conversations, Dino, ...) render the media inline (voice bubble for
        audio) instead of showing the body as a plain link.

        For plain http(s) URLs the source is a url-data element; for aesgcm://
        (XEP-0454 OMEMO media) the url-data target is the aesgcm URL itself, which
        carries the IV+key in its fragment. A XEP-0428 fallback indicator is added
        when the body is the URL, plus the XEP-0372 reference wrapper recommended by
        XEP-0447. Best-effort: any failure leaves the plain body.
        """
        try:
            ns_sfs = "urn:xmpp:sfs:0"
            fs = ET.Element("{" + ns_sfs + "}file-sharing", {"disposition": "inline"})
            file_el = ET.SubElement(fs, "{urn:xmpp:file:metadata:0}file")
            ET.SubElement(file_el, "{urn:xmpp:file:metadata:0}media-type").text = content_type
            ET.SubElement(file_el, "{urn:xmpp:file:metadata:0}name").text = filename
            ET.SubElement(file_el, "{urn:xmpp:file:metadata:0}size").text = str(size)
            sources = ET.SubElement(fs, "{urn:xmpp:sfs:0}sources")
            ET.SubElement(
                sources, "{http://jabber.org/protocol/url-data}url-data", {"target": url}
            )
            ref = ET.Element("{urn:xmpp:reference:0}reference", {"type": "data"})
            ref.append(fs)
            msg.xml.append(ref)
            # XEP-0428 fallback: the body carries the URL as legacy fallback.
            try:
                fb = ET.Element("{urn:xmpp:fallback:0}fallback", {"for": ns_sfs})
                ET.SubElement(fb, "{urn:xmpp:fallback:0}body")
                msg.xml.append(fb)
            except Exception:
                pass
        except Exception as exc:
            logger.debug("XMPP: could not attach file-sharing block: %s", exc)

    async def _send_media_stanza(self, msg, recipient: JID, kind_label: str) -> SendResult:
        """Send a media stanza, encrypting for OMEMO-required chats and refusing a plaintext downgrade.

        Uses the shared ``_omemo_required`` policy (DMs in ``_omemo_chats``,
        rooms opted in via ``XMPP_ROOM_OMEMO``) so opted-in rooms and scope
        changes during the encryption await are covered. A stanza carrying an
        encrypted-media scheme (``aesgcm://``, case-insensitive, in the body or
        in an attached out-of-band/file-sharing URL) is NEVER emitted in
        plaintext, even if encryption fails or the policy scope changes. The
        requirement and the scheme presence are rechecked immediately before
        any plaintext ``send()``. Non-OMEMO, non-scheme media falls back to
        plaintext (normal XEP-0454 transport for peers that do not use OMEMO),
        while ordinary MUC rooms stay plaintext by default.

        The stanza id is recorded in ``_last_sent_id`` (and any open
        correction chain invalidated) only AFTER the stanza is successfully
        ENQUEUED (``send()`` returned), never at creation — mirroring
        ``_send_text`` (PR #9 last blocking finding, round 5, superseding the
        eager-at-creation recording of reviewer r5 N1): a media send that
        fails before enqueueing preserves the previous last-sent id, and
        concurrent sends leave the id of the stanza enqueued last.
        """
        recipient_bare = str(recipient.bare)
        is_room = self._is_room(recipient_bare)
        force_omemo = self._omemo_required(recipient_bare, is_room)
        # Instance-local expected id assigned by the media entry point
        # (TASK-22 follow-up): carried into both accepted paths so expected
        # and actual wire ownership are tracked without claiming unverified
        # clear provenance.
        expected_id = self._safe_stanza_id(msg)

        def _has_encrypted_media_scheme() -> bool:
            """Detect an ``aesgcm://`` scheme (case-insensitive) in the body or
            any attached out-of-band/file-sharing URL as actually constructed."""
            values = []
            try:
                body = msg["body"]
                if isinstance(body, str):
                    values.append(body)
            except Exception:
                pass
            xml = getattr(msg, "xml", None)
            if xml is not None:
                try:
                    for element in xml.iter():
                        tag = element.tag if isinstance(element.tag, str) else ""
                        if tag.endswith("}url") or tag == "url":
                            if element.text:
                                values.append(element.text)
                        target = element.get("target")
                        if target:
                            values.append(target)
                except Exception:
                    pass
            return any("aesgcm://" in value.lower() for value in values)

        scheme_present = _has_encrypted_media_scheme()

        # PR #9 round 5: the stanza id is NOT recorded here at creation —
        # _record_enqueued_id() records it only AFTER this stanza's send() has
        # successfully enqueued it (see the two send points below), so a media
        # send that fails mid-flow preserves the previous last-sent id.
        omemo = self._omemo_plugin()
        # decision-1: rooms never attempt OMEMO unless opted in (force_omemo).
        omemo_attempt = (
            omemo is not None
            and self.omemo_enabled
            and (not is_room or force_omemo)
        )
        if omemo_attempt:
            try:
                encrypted, _errors = await omemo.encrypt_message(
                    msg,
                    recipient_jids={recipient},
                    identifier=recipient_bare,
                )
                if encrypted:
                    # A library that drops the stanza id must not leave an
                    # id-less wire stanza: restore the expected id before
                    # send(). A substituted id is left untouched and handled
                    # fail-closed by _record_enqueued_id (both actual and
                    # expected protected).
                    if self._safe_stanza_id(encrypted) is None:
                        try:
                            encrypted["id"] = expected_id
                        except Exception:
                            logger.debug(
                                "XMPP: could not assign expected id to encrypted media stanza"
                            )
                    encrypted.send()
                    # Record the id only now: the stanza was successfully
                    # ENQUEUED (PR #9 round 5, enqueue-time semantics).
                    # omemo=True (decision-19 target scope, reviewer r11 F1):
                    # the stanza went out OMEMO-encrypted, so its id is
                    # recorded as OMEMO-protected.
                    wire_id = self._record_enqueued_id(
                        recipient_bare,
                        encrypted,
                        omemo=True,
                        expected_id=expected_id,
                    )
                    logger.info("XMPP: OMEMO %s sent to %s", kind_label, recipient.bare)
                    # Reviewer r7 F3: report the ACTUAL id just recorded
                    # (record/return symmetry with the plaintext branch below).
                    return SendResult(success=True, message_id=wire_id)
            except Exception:
                # Fixed warning: never log the exception, key, URL or content.
                logger.warning("XMPP: OMEMO %s send failed", kind_label)

        # Recheck policy/scope and scheme presence immediately before any
        # plaintext emission (no intervening await): a policy change during
        # the encryption await or a failed encryption must never let an
        # aesgcm:// key or an OMEMO-required media URL leave in the clear.
        is_room_now = self._is_room(recipient_bare)
        if (
            self._omemo_required(recipient_bare, is_room_now)
            or force_omemo
            or scheme_present
            or _has_encrypted_media_scheme()
        ):
            logger.error(
                "XMPP: refusing to send %s to %s in plaintext: OMEMO protection required",
                kind_label,
                recipient_bare,
            )
            return SendResult(success=False, error="OMEMO encryption required but failed")

        msg.send()
        # Record the id only now: the stanza was successfully ENQUEUED.
        wire_id = self._record_enqueued_id(
            recipient_bare,
            msg,
            expected_id=expected_id,
        )
        logger.info("XMPP: %s sent to %s", kind_label, recipient.bare)
        return SendResult(success=True, message_id=wire_id)

    async def _upload_media_for_chat(
        self, recipient: JID, data: bytes, filename: str, content_type: str
    ) -> Optional[str]:
        """Upload outbound media, encrypting when OMEMO is required for the chat.

        Uses the shared ``_omemo_required`` policy (DMs in ``_omemo_chats``,
        rooms opted in via ``XMPP_ROOM_OMEMO``). When protection is required the
        ``aesgcm://`` URL (whose fragment carries the AES-256-GCM key) is the
        only acceptable upload: if the encrypted upload fails this returns
        ``None`` with NO plain-upload fallback, so a raw URL can never be
        produced for a chat that later sends it in clear. Non-OMEMO chats
        upload plain and send a normal ``http(s)://`` URL.
        """
        recipient_bare = str(recipient.bare)
        is_room = self._is_room(recipient_bare)
        if self._omemo_required(recipient_bare, is_room):
            # Fail closed: no raw/plain upload fallback while protection is
            # required.
            return await self._upload_encrypted_media(data, filename, content_type)
        return await self._upload_file(data, filename, content_type)

    async def _upload_encrypted_media(self, plaintext: bytes, filename: str, content_type: str) -> Optional[str]:
        """Encrypt plaintext with AES-256-GCM and upload via HTTP File Upload.

        Returns an aesgcm:// URL with the IV+key in the fragment, suitable for
        OMEMO media sharing / Conversations inline playback.
        """
        try:
            upload = self.client.plugin.get("xep_0363", None)
            if upload is None:
                return None

            key = AESGCM.generate_key(bit_length=256)
            iv = os.urandom(12)
            aesgcm = AESGCM(key)
            ciphertext = aesgcm.encrypt(iv, plaintext, None)

            enc_filename = f"{Path(filename).stem}.aesgcm{Path(filename).suffix}"
            get_url = await upload.upload_file(
                filename=enc_filename,
                size=len(ciphertext),
                content_type="application/octet-stream",
                input_file=io.BytesIO(ciphertext),
                domain=JID(self.client.boundjid.bare).domain,
                timeout=60.0,
            )
            if not get_url:
                return None

            # Convert https://upload... to aesgcm://upload... and append IV+key.
            # Handles http:// too so a non-TLS upload host still yields a valid
            # aesgcm:// URL rather than being silently left as a plain http URL.
            fragment = (iv + key).hex()
            if get_url.startswith("https://"):
                aesgcm_url = get_url.replace("https://", "aesgcm://", 1) + "#" + fragment
            elif get_url.startswith("http://"):
                aesgcm_url = get_url.replace("http://", "aesgcm://", 1) + "#" + fragment
            else:
                aesgcm_url = "aesgcm://" + get_url + "#" + fragment
            return aesgcm_url
        except Exception as exc:
            logger.warning("XMPP: encrypted media upload failed: %s", exc)
            return None

    async def _upload_file(self, data: bytes, filename: str, content_type: str) -> Optional[str]:
        try:
            upload = self.client.plugin.get("xep_0363", None)
            if upload is None:
                logger.warning("XMPP: xep_0363 plugin not available")
                return None

            # Use the helper that handles service discovery and upload.
            get_url = await upload.upload_file(
                filename=filename,
                size=len(data),
                content_type=content_type,
                input_file=io.BytesIO(data),
                domain=JID(self.client.boundjid.bare).domain,
                timeout=60.0,
            )
            return get_url
        except Exception as exc:
            logger.warning("XMPP: file upload failed: %s", exc)
            return None

    async def _keep_typing(self, chat_id: str, interval: float = 2.0, metadata=None, stop_event: asyncio.Event | None = None) -> None:
        """
        XMPP-owned typing lifecycle.

        The base adapter's generic refresh loop passes an ``interrupt_event``
        that gets swapped out by ``/new`` and other session-reset commands, so
        the base loop can become orphaned and keep calling ``send_typing()``
        forever.  For XMPP we ignore that loop and drive typing state directly:
        this method resets the anti-resurrection cooldown for a fresh turn and
        sends one ``<composing/>`` stanza, which starts a self-owned 2-second
        refresh task that we cancel deterministically from ``stop_typing()``.
        """
        if not self.typing_indicator or self.client is None:
            return
        try:
            recipient_str = self._last_resources.get(chat_id, chat_id)
            chat_key = str(JID(recipient_str).bare)
        except Exception:
            chat_key = chat_id
        # A fresh turn is starting; clear any stale stop cooldown so the user
        # sees the composing indicator for this new genuine turn.
        self._typing_stop_until.pop(chat_key, None)
        self._typing_state.pop(chat_key, None)
        await self.send_typing(chat_id, metadata=metadata)

    async def send_typing(self, chat_id: str, metadata=None) -> None:
        if not self.typing_indicator or self.client is None:
            logger.debug("XMPP: send_typing skipped (disabled or no client)")
            return
        try:
            # Use the bare JID as the canonical chat key for state tracking.
            # Send chat-state notifications to the bare JID so every resource
            # (phone, desktop, web) sees the composing indicator.
            recipient_str = self._last_resources.get(chat_id, chat_id)
            recipient_full = JID(recipient_str)
            recipient_bare = JID(recipient_full.bare)
            chat_key = str(recipient_bare)
            now = asyncio.get_event_loop().time()
            # If we recently stopped typing for this chat, ignore stray refresh
            # ticks from any orphaned loop.
            if self._typing_stop_until.get(chat_key, 0.0) > now:
                logger.debug("XMPP: send_typing suppressed for %s (cooldown active)", chat_key)
                return
            # Don't resurrect composing if we already deliberately stopped.
            if self._typing_state.get(chat_key) == "active":
                logger.debug("XMPP: send_typing suppressed for %s (state is active)", chat_key)
                return
            msg = self.client.make_message(mto=recipient_bare, mtype="chat")
            msg["chat_state"] = "composing"
            msg.send()
            self._typing_state[chat_key] = "composing"
            logger.debug("XMPP: typing indicator sent to %s", recipient_bare)
            # Start a self-owned refresh loop for XEP-0085 chat states.  This is
            # the only refresh loop we rely on; the base adapter's generic loop
            # is overridden above to a single send + this refresh.
            self._ensure_typing_refresh_task(chat_key, recipient_bare)
        except Exception as exc:
            logger.warning("XMPP: typing indicator send failed: %s", exc)

    def _ensure_typing_refresh_task(self, chat_key: str, recipient: JID) -> None:
        """Start a 2s refresh loop for <composing/> that we can kill locally."""
        task = self._typing_refresh_tasks.get(chat_key)
        if task is not None and not task.done():
            return

        async def _refresh() -> None:
            try:
                while True:
                    await asyncio.sleep(2.0)
                    try:
                        await self.send_typing(str(recipient.bare))
                    except Exception:
                        break
            except asyncio.CancelledError:
                pass

        self._typing_refresh_tasks[chat_key] = asyncio.create_task(_refresh())

    def _cancel_typing_refresh_task(self, chat_key: str) -> None:
        """Cancel the self-owned composing refresh loop, if running."""
        task = self._typing_refresh_tasks.pop(chat_key, None)
        if task is not None and not task.done():
            task.cancel()
        # Once we cancel, reset state so a future genuine turn can type again.
        # We deliberately do NOT clear _typing_stop_until here; that cooldown is
        # managed by stop_typing() and protects against orphaned ticks.
        if self._typing_state.get(chat_key) == "composing":
            self._typing_state.pop(chat_key, None)

    async def _send_active_to_bare(self, recipient_bare: str) -> None:
        """Send a standalone <active/> chat-state stanza to a bare JID.

        Sent to the BARE JID (not a specific resource) so every connected
        resource - including EchoTalk's /EchoTalk and desktop clients like
        Gajim - observes the composing->active transition and clears its
        "thinking" indicator. A redundant <active/> is harmless (chat-state is
        idempotent), so this is safe even when the base adapter also sends one.
        """
        if self.client is None:
            return
        try:
            msg = self.client.make_message(mto=JID(recipient_bare), mtype="chat")
            msg["chat_state"] = "active"
            msg.send()
            logger.debug("XMPP: sent standalone <active/> to %s", recipient_bare)
        except Exception as exc:
            logger.warning("XMPP: failed to send <active/> to %s: %s", recipient_bare, exc)

    async def stop_typing(self, chat_id: str, metadata=None) -> None:
        if not self.typing_indicator or self.client is None:
            logger.debug("XMPP: stop_typing skipped (disabled or no client)")
            return
        try:
            recipient_str = self._last_resources.get(chat_id, chat_id)
            recipient = JID(recipient_str)
            chat_key = str(recipient.bare)
            # Kill our own refresh loop first so it cannot resurrect composing
            # while we are sending the active stanza or right after.
            self._cancel_typing_refresh_task(chat_key)
            # Send the end-of-turn <active/> to the BARE JID (not the last-seen
            # resource) so every connected resource - including EchoTalk's
            # /EchoTalk and desktop clients like Gajim - observes the
            # composing->active transition. The base adapter calls stop_typing()
            # once at the true end of the agent turn, which is the correct
            # timing for a streaming client: composing stays true through the
            # turn and flips to active exactly once at the end.
            await self._send_active_to_bare(str(recipient.bare))
            self._typing_state[chat_key] = "active"
            # Cooldown: suppress composing refreshes for 3s after a deliberate stop.
            # The base adapter's _keep_typing loop refreshes every 2s and may
            # outlive the stop signal on the /new path, so this prevents the
            # composing bubble from popping back up.
            self._typing_stop_until[chat_key] = asyncio.get_event_loop().time() + 3.0
            logger.debug("XMPP: stop typing sent to %s", recipient.bare)
        except Exception as exc:
            logger.warning("XMPP: stop typing send failed: %s", exc)

    def _omemo_required(self, recipient_bare: str, is_room: bool) -> bool:
        """Return whether OMEMO is REQUIRED for this chat right now (decision-1).

        MUC rooms require OMEMO only when opted in via ``XMPP_ROOM_OMEMO=true``;
        DMs require it when their bare JID is in ``_omemo_chats`` (and the
        plugin is enabled). The requirement can CHANGE while an encryption
        await is parked (e.g. ``_omemo_chats`` gains the bare JID, or the
        room opt-in flips), so callers must re-evaluate it immediately before
        emission — a decision taken at entry may be stale at emission time
        (PR #9 review comment 1625, blocking 2).
        """
        if not self.omemo_enabled:
            return False
        if is_room:
            return _parse_bool(_get_scoped_secret("XMPP_ROOM_OMEMO"), False)
        return recipient_bare in self._omemo_chats

    def _target_omemo_protected(self, recipient_bare: str, target_id: str) -> bool:
        """True when the TARGET message — or any member of its correction
        chain — is known OMEMO-protected (W2, OpenCode PR #15 comments
        1701/1703; decision-19).
        """
        return (
            self._resolve_outbound_target_state(recipient_bare, target_id)
            == _REPLY_TARGET_PROTECTED
        )

    def _resolve_correction_target(self, recipient_bare: str, message_id: str) -> Optional[str]:
        """Resolve the XEP-0308 ``<replace/>`` target for ``message_id``.

        Returns the ORIGINAL message id the correction must target, or None
        when the message is no longer the last stanza sent in this chat (the
        caller must then fall back to a fresh send). Successive corrections
        of the same message ALL target the original id (XEP-0308 §4 rules;
        PR #9 review comment 1622): the caller may pass either the original
        id — what the hermes-agent gateway keeps across edits
        (run_turn_progress only replaces its stored id after a fresh SEND) —
        or the fresh id of the previous correction (``SendResult.message_id``
        chaining); both resolve to the same original id while the corrected
        message is still the chat's last-sent stanza.
        """
        last_id = self._last_sent_id.get(recipient_bare)
        if last_id is None:
            return None
        fresh_id = self._correction_fresh_id.get(recipient_bare)
        if fresh_id is not None and last_id == fresh_id:
            # The last stanza is one of our corrections: only the chain root
            # (or the latest correction id, which resolves to it) is valid.
            root = self._correction_root.get(recipient_bare)
            if root is not None and message_id in (root, fresh_id):
                return root
            return None
        # The last stanza is a fresh send: it is correctable via its own id.
        if message_id == last_id:
            return last_id
        return None

    def _is_outbound_id_in_chat_use(self, recipient_bare: str, stanza_id: str) -> bool:
        """Return True when ``stanza_id`` is already tracked for ``recipient_bare``.

        Chat-scoped collision check for freshly generated stanza ids: checks
        every per-chat outbound tracker and pointer (including chain roots)
        without consulting global legacy mappings. Never mutates state.
        """
        if not recipient_bare or not stanza_id:
            return False
        if stanza_id in self._retractable_ids.get(recipient_bare, ()):
            return True
        for table in (
            self._outbound_plaintext_ids,
            self._outbound_protected_ids,
            self._outbound_ambiguous_ids,
            self._outbound_independent_ids,
        ):
            entries = table.get(recipient_bare)
            if isinstance(entries, OrderedDict) and stanza_id in entries:
                return True
        links = self._outbound_chain_root_of.get(recipient_bare)
        if isinstance(links, OrderedDict) and (
            stanza_id in links or stanza_id in links.values()
        ):
            return True
        if self._last_sent_id.get(recipient_bare) == stanza_id:
            return True
        if self._correction_root.get(recipient_bare) == stanza_id:
            return True
        if self._correction_fresh_id.get(recipient_bare) == stanza_id:
            return True
        return False

    async def edit_message(
        self,
        chat_id: str,
        message_id: str,
        content: str,
        *,
        finalize: bool = False,
    ) -> SendResult:
        """Edit a sent message via XEP-0308 Last Message Correction.

        XEP-0308 can only replace the *immediately previous* message, and
        successive corrections of the same message ALL target the ORIGINAL
        message id in ``<replace id=...>`` (XEP-0308 §4 rules; PR #9 review
        comment 1622). Each correction stanza carries a FRESH id, returned in
        ``SendResult.message_id``.

        OMEMO confidentiality policy (PR #15 / decision-19): the installed
        slixmpp-omemo (oldmemo) protects only the ``<body/>`` and cannot
        protect the semantic action/target (``<replace id=...>``). Therefore
        ``edit_message`` NEVER encrypts or re-attaches ``<replace/>`` onto an
        OMEMO stanza. It permits only a known-clear correction targeting an
        explicitly recorded plaintext message/chain in a chat that does not
        require OMEMO. Protected targets, unknown targets/chains, and
        OMEMO-required chats are refused fail-closed with a fixed non-content
        WARNING log, no stanza emitted, and no local correction/retention
        state mutation. Session readiness, current scope, and exact resolved
        target/chain state are rechecked synchronously immediately before
        plaintext emission (no intervening ``await``), together with a
        fail-closed fresh-id collision guard: an empty or already-known
        chat/chain stanza id is refused without sending or mutating state.
        """
        if self.client is None:
            return SendResult(success=False, error="not connected")

        try:
            recipient, recipient_bare = self._resolve_recipient(chat_id)
        except Exception as exc:
            return SendResult(success=False, error=f"invalid recipient jid: {exc}")

        if not self._session_ready():
            logger.warning(
                "XMPP: refusing XEP-0308 correction (session not ready; decision-19 fail-closed)"
            )
            return SendResult(success=False, error="session not ready")

        # XEP-0308 only corrects the immediately previous message.
        target_id = self._resolve_correction_target(recipient_bare, message_id)
        if target_id is None:
            logger.warning(
                "XMPP: refusing XEP-0308 correction (target unresolved or not the last-sent message; decision-19 fail-closed)"
            )
            return SendResult(success=False, error="not the last message")

        is_room = self._is_room(recipient_bare)
        target_state = self._resolve_outbound_target_state(recipient_bare, target_id)
        alias_state = (
            self._resolve_outbound_target_state(recipient_bare, message_id)
            if message_id != target_id
            else target_state
        )
        if (
            self._omemo_required(recipient_bare, is_room)
            or target_state != _REPLY_TARGET_PLAINTEXT
            or alias_state != _REPLY_TARGET_PLAINTEXT
        ):
            logger.warning(
                "XMPP: refusing XEP-0308 correction (decision-19 fail-closed: full "
                "action/target protection unavailable for protected, unknown, or "
                "OMEMO-required target)"
            )
            return SendResult(
                success=False,
                error="OMEMO action protection unavailable for target",
            )

        try:
            mtype = "groupchat" if is_room else "chat"
            msg = self.client.make_message(mto=recipient, mtype=mtype)
            msg["body"] = content
            expected_id = self._next_outbound_target_id()
            msg["id"] = expected_id
            msg["replace"]["id"] = target_id

            # Synchronously recheck session readiness, target chain, current
            # chat scope, and exact resolved target/chain protection state
            # immediately before plaintext send (no intervening await).
            is_room_now = self._is_room(recipient_bare)
            target_resolution_now = self._resolve_outbound_target(
                recipient_bare, target_id
            )
            alias_resolution_now = (
                self._resolve_outbound_target(recipient_bare, message_id)
                if message_id != target_id
                else target_resolution_now
            )
            chain_ids_now = (
                target_resolution_now.chain_ids | alias_resolution_now.chain_ids
            )
            if (
                not self._session_ready()
                or self._resolve_correction_target(recipient_bare, message_id) != target_id
                or self._omemo_required(recipient_bare, is_room_now)
                or target_resolution_now.protection != _REPLY_TARGET_PLAINTEXT
                or alias_resolution_now.protection != _REPLY_TARGET_PLAINTEXT
            ):
                logger.warning(
                    "XMPP: refusing XEP-0308 correction immediately before send "
                    "(decision-19 fail-closed)"
                )
                return SendResult(
                    success=False,
                    error="OMEMO action protection unavailable for target",
                )

            # Fail-closed fresh-id collision guard: never emit a correction
            # carrying an empty id, a non-instance-form id, or one already
            # known in this chat's outbound state or target/alias chain. No
            # state is mutated.
            fresh_id = msg["id"]
            if (
                not fresh_id
                or not self._is_instance_outbound_target_id(fresh_id)
                or fresh_id in chain_ids_now
                or self._is_outbound_id_in_chat_use(recipient_bare, fresh_id)
            ):
                logger.warning(
                    "XMPP: refusing XEP-0308 correction (fresh stanza id empty "
                    "or collides with known chat outbound/chain id; decision-19 "
                    "fail-closed)"
                )
                return SendResult(
                    success=False,
                    error="fresh stanza id collides with known message id",
                )

            if is_room_now and recipient_bare not in self._room_plaintext_warned:
                # decision-1: rooms are plaintext by default; warn once per room.
                self._room_plaintext_warned.add(recipient_bare)
                logger.warning(
                    "XMPP: room %s is plaintext by default (OMEMO for rooms is "
                    "opt-in via XMPP_ROOM_OMEMO=true)",
                    recipient_bare,
                )
            msg.send()

            # Ensure the ACTUAL wire id before registering any state (the
            # stanza must carry a non-empty instance-form id).
            new_id = self._safe_stanza_id(msg)
            if not new_id:
                logger.warning(_OUTBOUND_TARGET_ID_CLEAR_REFUSED_WARNING)
                return SendResult(
                    success=False,
                    error="correction stanza has no stanza id",
                )
            observed_collision = self._is_outbound_id_in_chat_use(
                recipient_bare, new_id
            ) or new_id in chain_ids_now
            self._last_sent_id[recipient_bare] = new_id
            self._record_retractable_id(recipient_bare, new_id)
            clear_authoritative = (
                new_id == expected_id
                and self._is_instance_outbound_target_id(new_id)
                and not observed_collision
            )
            if clear_authoritative:
                self._record_outbound_target_state(
                    recipient_bare, new_id, _REPLY_TARGET_PLAINTEXT
                )
            else:
                logger.warning(_OUTBOUND_TARGET_ID_CLEAR_REFUSED_WARNING)
                self._mark_outbound_ambiguous(recipient_bare, new_id)
            self._correction_root[recipient_bare] = target_id
            self._correction_fresh_id[recipient_bare] = new_id
            # Explicit correction-chain link; never force the new alias into
            # independent-ID registration.
            self._record_outbound_chain_link(recipient_bare, new_id, target_id)
            return SendResult(success=True, message_id=new_id)
        except Exception as exc:
            logger.warning("XMPP: edit_message failed for %s: %s", recipient_bare, exc)
            return SendResult(success=False, error=str(exc))

    # -----------------------------------------------------------------
    # XEP-0424 Message Retraction (delete_message) — TASK-23
    # -----------------------------------------------------------------

    def _session_ready(self) -> bool:
        """True when the XMPP session can emit stanzas on the wire NOW.

        PR #12 review comment 1649 (blocking B3): client PRESENCE is not
        session READINESS. While a (re)connect is in flight ``self.client``
        already exists but its XMPP session is not started yet, and
        slixmpp's ``XMLStream.send()`` PARKS outgoing stanzas until the next
        ``session_start`` (xmlstream.py: ``if not self._always_send_everything
        and not self._session_started`` -> ``__queued_stanzas``, flushed by
        ``_set_session_start``) — on a client that a further reconnect
        replaces, a parked retraction is lost while ``delete_message`` would
        still return True, so the gateway never retries. Readiness therefore
        requires the adapter's own connected state (``is_connected`` — only
        True after ``connect()`` awaited ``session_start``, False again on
        every disconnect) AND the ``session_start`` event to have fired for
        the CURRENT client (``_session_started_event``, cleared at the top of
        every ``connect()``), plus — when the client exposes it — slixmpp's
        own ``_session_started`` flag that gates ``XMLStream.send()``.
        slixmpp binds that flag on ``session_start`` before the adapter's own
        handler runs, so the adapter event already implies it; the flag is
        honored as defense-in-depth when present.
        """
        client = self.client
        if client is None:
            return False
        if not self.is_connected or not self._session_started_event.is_set():
            return False
        return bool(getattr(client, "_session_started", True))

    async def delete_message(self, chat_id: str, message_id: str) -> bool:
        """Delete a previously sent message via XEP-0424 Message Retraction.

        Platform contract (hermes-agent ``gateway/platforms/base.py``,
        ``BasePlatformAdapter.delete_message``): returns True on success,
        False when the message cannot be retracted — callers then leave the
        message in place. Ported from fastfinge@314dde3 (delete_message
        half) and fastfinge@c04530e (MUC guard), re-expressed on our
        lineage (histories disjoint, decision-4).

        Refusal semantics — NO stanza is emitted on any refusal path:
        * unknown / foreign ``message_id``: only stanzas THIS adapter sent
          are retractable (tracked per bare JID in ``_retractable_ids``,
          filled by ``_record_enqueued_id`` and ``edit_message`` at their
          post-enqueue recording points via ``_record_retractable_id``);
          any other id is refused so we never emit a retraction for a
          message we do not own. Checked BEFORE the OMEMO gates (reviewer
          r11 F3) so foreign ids keep this accurate diagnostic. Reviewer
          task23 F5: the per-chat window
          is bounded to the last ``_RETRACTABLE_IDS_CAP`` ids, so an id
          older than the window is refused like any unknown id;
        * MUC rooms: a room retraction must reference the room-assigned
          XEP-0359 ``<stanza-id>`` (XEP-0424 §5.1), not our client-generated
          id. We capture room stanza-ids only for INBOUND messages
          (reaction routes, ``_room_assigned_stanza_id``), never for our own
          reflected outgoing stanzas, so group retractions return False
          until that mapping exists (fastfinge@c04530e guard kept —
          ``_last_sent_id`` / ``_retractable_ids`` track client-generated
          ids only, which is NOT sufficient for XEP-0424 in MUC);
        * OMEMO target (decision-19, accepted — OpenCode PR #15 comment
          1690; partially replaces decision-17 §1; TARGET-scoped since
          reviewer r11 F1): slixmpp-omemo cannot
          encrypt body-less stanzas, so a retraction on an OMEMO target is
          refused fail-closed with an explicit warning (distinct from the
          decision-7 room-plaintext warning); the id stays in
          ``_retractable_ids`` (no local modification, retry allowed).
          The OMEMO scope is checked at TWO levels: the chat-level check
          (``_omemo_chats``) AND the per-message check
          (``_outbound_protected_ids`` — the RESOLVED target message itself
          went out OMEMO-encrypted,
          e.g. a bot-first DM encrypted opportunistically before any
          inbound encrypted stanza marked the chat). W2 (OpenCode PR #15
          comments 1701/1703): the per-message check bears on the whole
          correction CHAIN of the targeted message — the resolved target
          plus every tracked id resolving to the same root — so a plaintext
          root later corrected by an ENCRYPTED correction is protected as a
          whole, and retracting any chain id is refused;
        * xep_0424 plugin unavailable;
        * session not ready (PR #12 comment 1649, B3): client presence is
          not session readiness — while a (re)connect is in flight slixmpp
          would PARK the retraction on a client that a further reconnect
          replaces (a lost retraction reported as success). The refusal
          returns False WITHOUT consuming the id: it stays in
          ``_retractable_ids`` so the caller's retry can succeed once the
          session is back (see ``_session_ready``).

        Target id (PR #12 comment 1649, B1; PR #15 decision-19): XEP-0424 §5
        requires the ORIGINAL message id. A correction stanza carries a fresh
        id, so the given id is resolved ONLY through the chat-scoped
        ``_resolve_outbound_target`` — its ``root_id`` is the wire id and its
        ``chain_ids`` is the retraction chain, re-resolved and revalidated
        (same root, known-plaintext protection, retained retraction
        membership) immediately before emission.

        OMEMO policy (decision-19, accepted — OpenCode PR #15 comment 1690;
        partially replaces decision-17 §1 / decision-6 item 2): the
        retraction stanza is BODY-LESS (no ``<body/>``, no fallback text),
        and slixmpp-omemo cannot encrypt body-less stanzas
        (``encrypt_message()`` returns None for them; twomemo SCE is
        unimplemented) — so a retraction whose target is OMEMO-scoped
        CANNOT be OMEMO-protected and is REFUSED fail-closed (no stanza, no
        local modification, explicit warning; the id stays in
        ``_retractable_ids`` so a retry can succeed if the target ever
        leaves OMEMO scope). The scope is TARGET-scoped (reviewer r11 F1,
        extended to the whole correction chain by W2 — OpenCode PR #15
        comments 1701/1703): an OMEMO-active chat (``_omemo_chats``) OR any
        message of the target's correction chain that went out OMEMO-encrypted
        (``_outbound_protected_ids``) — outbound DMs encrypt opportunistically,
        independently of ``_omemo_chats``. No cleartext action is ever mixed
        into an OMEMO exchange. Retractions in genuinely plaintext chats
        (decision-1 / decision-7) are unaffected: the stanza is built
        directly and never routed through the OMEMO encryption path.

        On success (PR #12 comment 1649, B2; PR #15 decision-19) the SAME
        chat-scoped resolved chain is pruned from this conversation's
        eligible outbound clear/chain/retractable tracking and pointers:
        ``_outbound_plaintext_ids``, ``_outbound_chain_root_of``,
        ``_retractable_ids``, and — when they belong
        to the chain — ``_last_sent_id`` / ``_correction_root`` /
        ``_correction_fresh_id`` are cleared so duplicate retractions and
        following edits of the retracted message are refused; other
        messages' chains stay intact. Retained protected evidence
        (``_outbound_protected_ids``) is NEVER removed
        by retraction cleanup. On FAILURE (the retraction stanza's ``send()``
        raising) the state is preserved — every id stays retractable (retry
        allowed). The retraction stanza itself NEVER becomes the last-sent
        id: it is not a correctable message, and pointing ``_last_sent_id``
        at it would break the edit chain of the message that follows it.
        """
        if not self._session_ready():
            # B3: refuse WITHOUT consuming the id — it stays in
            # ``_retractable_ids`` so the caller's retry can succeed once
            # the session is back.
            logger.debug(
                "XMPP: refusing retraction of id %s in %s (session not ready)",
                message_id,
                chat_id,
            )
            return False

        try:
            recipient, recipient_bare = self._resolve_recipient(chat_id)
        except Exception as exc:
            logger.warning("XMPP: delete_message invalid recipient %s: %s", chat_id, exc)
            return False

        # MUC guard (fastfinge@c04530e): room retractions need the
        # room-assigned stanza-id, which we do not track for our own
        # outgoing stanzas yet.
        if self._is_room(recipient_bare):
            logger.debug(
                "XMPP: refusing MUC retraction for %s (no room stanza-id mapping yet)",
                recipient_bare,
            )
            return False

        # Refuse unknown / foreign ids: only retract stanzas we sent. This
        # ownership check runs BEFORE the decision-19 OMEMO gates (reviewer
        # r11 F3) so foreign ids keep the accurate "not sent by this
        # adapter" diagnostic instead of an OMEMO refusal.
        if message_id not in self._retractable_ids.get(recipient_bare, ()):
            logger.warning(
                "XMPP: refusing retraction (target unknown or not tracked by this adapter; decision-19 fail-closed)"
            )
            return False

        # B1 / PR #15: emit the ORIGINAL id (XEP-0424 §5) derived ONLY from
        # the chat-scoped outbound resolver (never the legacy global mapping).
        # Resolved here, before the decision-19 gates, so the target-scoped
        # gate below checks the same root and chain the retraction emits.
        resolution = self._resolve_outbound_target(recipient_bare, message_id)
        retract_target = resolution.root_id
        if not retract_target:
            logger.warning(
                "XMPP: refusing retraction (chat-scoped outbound root unresolved; "
                "decision-19 fail-closed)"
            )
            return False

        # decision-19 fail-closed gate (accepted; OpenCode PR #15 comment
        # 1690; partially replaces decision-17 §1): a retraction targeting an
        # OMEMO-active chat is REFUSED — no stanza, no local modification
        # (the id stays in _retractable_ids so a retry can succeed if the
        # chat ever leaves OMEMO), explicit warning distinct from the
        # decision-7 room-plaintext warning. slixmpp-omemo cannot encrypt
        # body-less stanzas, so the retraction cannot be OMEMO-protected and
        # must never go out plaintext.
        if self.omemo_enabled and recipient_bare in self._omemo_chats:
            logger.warning(
                "XMPP: refusing retraction (decision-19 fail-closed: chat policy "
                "requires OMEMO and body-less retraction stanzas cannot be protected)"
            )
            return False

        # decision-19 target/chain-scoped fail-closed gate: require explicit
        # known-plaintext provenance for the chat-scoped resolved root AND
        # every member of its correction chain (the resolver covers the
        # provided alias and every chain member). Protected or unknown
        # targets/chains are refused non-destructively (no stanza, no state
        # change, fixed non-content WARNING).
        if resolution.protection != _REPLY_TARGET_PLAINTEXT:
            logger.warning(
                "XMPP: refusing retraction (decision-19 fail-closed: target or "
                "correction chain is protected or unknown — no plaintext retraction)"
            )
            return False

        try:
            retract_plugin = self.client.plugin.get("xep_0424", None)
        except Exception:
            retract_plugin = None
        if retract_plugin is None:
            logger.warning("XMPP: xep_0424 plugin not available; retraction disabled")
            return False

        try:
            # Body-less signaling stanza: built directly and sent plaintext —
            # only reachable for genuinely plaintext targets (the decision-19
            # gates above refuse OMEMO-scoped, protected, and unknown targets
            # fail-closed).
            msg = self.client.make_message(mto=recipient, mtype="chat")
            msg["id"] = self.client.new_id()
            msg["retract"]["id"] = retract_target
            try:
                # XEP-0334 <store/> hint (urn:xmpp:hints; slixmpp's
                # send_retraction sets it): asks the server to archive the
                # retraction so MAM clients see it. Best-effort.
                msg.enable("store")
            except Exception as exc:
                logger.debug("XMPP: could not set store hint on retraction: %s", exc)
            # Synchronously re-resolve and revalidate session readiness,
            # room/chat scope, retained retraction membership, the SAME
            # chat-scoped root, and known-plaintext state immediately before
            # plaintext send.
            final_resolution = self._resolve_outbound_target(
                recipient_bare, message_id
            )
            if (
                not self._session_ready()
                or self._is_room(recipient_bare)
                or (self.omemo_enabled and recipient_bare in self._omemo_chats)
                or message_id not in self._retractable_ids.get(recipient_bare, ())
                or final_resolution.root_id != retract_target
                or final_resolution.protection != _REPLY_TARGET_PLAINTEXT
            ):
                logger.warning(
                    "XMPP: refusing retraction immediately before send "
                    "(decision-19 fail-closed)"
                )
                return False
            msg.send()
        except Exception as exc:
            logger.warning("XMPP: delete_message failed for %s: %s", recipient_bare, exc)
            # Failure: state preserved — every id of the message stays
            # retractable (retry allowed).
            return False

        # State update — no await between send() and here, so the critical
        # section is atomic on the event loop.
        # B2 / PR #15: prune this conversation's eligible chain entries
        # (from the SAME chat-scoped resolution validated before send) from
        # clear/chain/retractable tracking and pointers. Retained protected
        # evidence (outbound protected table) is never removed.
        protected = self._outbound_protected_ids.get(recipient_bare)
        protected_ids = set(protected) if isinstance(protected, OrderedDict) else set()
        eligible = {
            cid
            for cid in final_resolution.chain_ids
            if cid and cid not in protected_ids
        }

        plaintext = self._outbound_plaintext_ids.get(recipient_bare)
        if isinstance(plaintext, OrderedDict):
            for cid in eligible:
                plaintext.pop(cid, None)

        links = self._outbound_chain_root_of.get(recipient_bare)
        if isinstance(links, OrderedDict):
            for alias_id in list(links):
                if alias_id in eligible or links.get(alias_id) in eligible:
                    links.pop(alias_id, None)

        retractable = self._retractable_ids.get(recipient_bare)
        if retractable is not None:
            for tracked_id in list(retractable):
                if tracked_id not in eligible:
                    continue
                # Tolerant drop: deque.remove raises ValueError and
                # set.remove raises KeyError when the id is absent (test
                # fakes may inject a plain set). The ids were
                # membership-checked above with no await in between, so they
                # are present on the production path.
                try:
                    retractable.remove(tracked_id)
                except (ValueError, KeyError):
                    pass

        # Close ONLY pointers that belong to the retracted chain so a
        # following edit_message of the retracted message is refused (the
        # gateway falls back to a fresh send); other messages' chains stay
        # intact.
        if self._last_sent_id.get(recipient_bare) in eligible:
            self._last_sent_id.pop(recipient_bare, None)
        if self._correction_root.get(recipient_bare) in eligible:
            self._correction_root.pop(recipient_bare, None)
        if self._correction_fresh_id.get(recipient_bare) in eligible:
            self._correction_fresh_id.pop(recipient_bare, None)
        return True

    async def get_chat_info(self, chat_id: str) -> Dict[str, Any]:
        # TASK-7: tracked MUC rooms report as group chats.
        return {"name": chat_id, "type": "group" if self._is_room(chat_id) else "dm"}

    async def _download_url(self, url: str) -> Optional[bytes]:
        try:
            if url.startswith("aesgcm://"):
                return await self._download_aesgcm(url)
            if await asyncio.to_thread(_media_download_blocked, url):
                logger.warning(
                    "XMPP: refusing media download from internal address: %s",
                    _log_safe_url(url),
                )
                return None
            resp = await self._http.get(url)
            resp.raise_for_status()
            return resp.content
        except Exception as exc:
            logger.warning("XMPP: failed to download %s: %s", _log_safe_url(url), exc)
            return None

    async def _download_aesgcm(self, url: str) -> Optional[bytes]:
        try:
            parsed = urlparse(url)
            fragment = parsed.fragment
            if not fragment or len(fragment) != 88:
                logger.warning("XMPP: invalid aesgcm fragment length")
                return None
            iv = bytes.fromhex(fragment[:24])
            key = bytes.fromhex(fragment[24:])
            https_url = f"https://{parsed.netloc}{parsed.path}"
            if await asyncio.to_thread(_media_download_blocked, https_url):
                logger.warning(
                    "XMPP: refusing aesgcm media download from internal address: %s",
                    _log_safe_url(url),
                )
                return None
            resp = await self._http.get(https_url)
            resp.raise_for_status()
            ciphertext = resp.content
            aesgcm = AESGCM(key)
            plaintext = aesgcm.decrypt(iv, ciphertext, None)
            return plaintext
        except Exception as exc:
            logger.warning("XMPP: failed to decrypt aesgcm %s: %s", _log_safe_url(url), exc)
            return None

    def _extract_url(self, text: str) -> Optional[str]:
        # Match a URL, then strip trailing punctuation (.,;:!?) and closing
        # brackets/quotes that are not part of the URL. The period is kept in
        # the match because it is a legitimate URL character (domain names and
        # file extensions); only a trailing period is removed afterward.
        match = re.search(r"https?://[^\s<>\"')\]}]+|aesgcm://[^\s<>\"')\]}]+", text)
        if not match:
            return None
        url = match.group(0)
        # Divergence from _redact_aesgcm_urls' wider rstrip set
        # (".,;:!?)]}\"'") is INTENTIONAL: this download-path extraction
        # keeps more URL characters; redaction is the secrecy-first site.
        # Do not "align" the two sets.
        return url.rstrip(".,;:!?")

    # -- Avatar --------------------------------------------------------------

    @staticmethod
    def _avatar_sha1(data: bytes) -> str:
        """sha1 of the avatar bytes, matching slixmpp's XEP-0084 ``generate_id``."""
        return hashlib.sha1(data).hexdigest()

    async def _server_has_avatar(self, data: bytes) -> bool:
        """True when the server already stores this exact avatar for the bot.

        Queries the server's current vCard (XEP-0054) and compares its PHOTO
        BINVAL sha1 to the local bytes. This is the same call slixmpp's
        ``set_avatar`` makes internally, so it is authoritative: when it matches,
        the avatar is already published and there is nothing to re-send (and no
        ``send_last_presence`` that would surface as a duplicate "online" blip).

        Best-effort: any failure returns False so the caller publishes rather
        than incorrectly skipping.
        """
        client = self.client
        if client is None:
            return False
        try:
            vcard = await asyncio.wait_for(
                client.plugin["xep_0054"].get_vcard(
                    client.boundjid.bare, cached=False
                ),
                timeout=15.0,
            )
            stored = vcard["vcard_temp"]["PHOTO"]["BINVAL"]
            if not stored:
                return False
            return hashlib.sha1(bytes(stored)).hexdigest() == self._avatar_sha1(data)
        except Exception as exc:
            logger.debug("XMPP: could not read server vCard to compare avatar: %s", exc)
            return False

    async def _publish_avatar(self) -> None:
        # Fix 2026-10-22: capture the client reference locally to avoid a race
        # where self.client becomes None (via _cleanup_client) during await
        # to_thread. Without this, self.client.plugin.get() raised
        # AttributeError 'NoneType', and on Prosody with
        # c2s_stanza_size_limit=256KiB (default), an oversized vCard stanza
        # made the server close the stream -> infinite reconnect loop.
        client = self.client
        if not self.avatar_path or client is None:
            return
        try:
            path = Path(self.avatar_path)
            if not path.exists():
                logger.warning("XMPP: avatar path does not exist: %s", self.avatar_path)
                return

            # Image processing is blocking CPU work; run it off the event loop so
            # a large source image cannot stall the gateway loop during startup.
            data, width, height = await asyncio.to_thread(self._prepare_avatar_bytes, path)

            # Re-check: the client may have been replaced/nulled during to_thread.
            if self.client is not client:
                logger.info("XMPP: client changed during avatar prep; aborting publish")
                return

            # Fix 2026-10-22: size guard. If the base64 avatar exceeds 200 KiB,
            # the server (Prosody default 256 KiB c2s_stanza_size_limit) will
            # reject the stanza and close the stream -> reconnect loop. Log and
            # skip publishing rather than risk it.
            import base64 as _b64
            b64_size = len(_b64.b64encode(data))
            if b64_size > 200 * 1024:
                logger.warning(
                    "XMPP: avatar too large (%d KiB base64 > 200 KiB), "
                    "skipping publish to avoid server policy-violation",
                    b64_size // 1024,
                )
                return

            # Ask the server whether it already has this exact avatar. When it
            # does there is nothing to publish: republishing on every start is
            # what produced the duplicate "bot is online" toast (set_avatar's
            # send_last_presence re-broadcast presence ~1s after the initial one).
            if await self._server_has_avatar(data):
                logger.info("XMPP: avatar already on server; skipping publish")
                return

            # Re-check: client may have been replaced during the server query.
            if self.client is not client:
                logger.info("XMPP: client changed during server avatar check; aborting publish")
                return

            # Always publish vCard avatar (XEP-0153); most clients use this.
            vcard_avatar = client.plugin.get("xep_0153", None)
            if vcard_avatar is not None:
                try:
                    await asyncio.wait_for(
                        vcard_avatar.set_avatar(avatar=data, mtype="image/png"),
                        timeout=15.0,
                    )
                    logger.info("XMPP: published vCard avatar (%d bytes, %dx%d)", len(data), width, height)
                except Exception as exc:
                    logger.warning("XMPP: vCard avatar publish failed: %s", exc)
            else:
                logger.warning("XMPP: xep_0153 plugin not available")

            # Re-check client identity before PEP publish (avoid crash if None).
            if self.client is not client:
                logger.info("XMPP: client changed during vCard publish; aborting PEP")
                return

            # Try PEP/XEP-0084 second (best effort, can hang on some servers).
            pep_avatar = client.plugin.get("xep_0084", None)
            if pep_avatar is not None:
                try:
                    avatar_id = pep_avatar.generate_id(data)
                    await asyncio.wait_for(pep_avatar.publish_avatar(data), timeout=5.0)

                    # Re-check: client may have been replaced during the PEP publish.
                    if self.client is not client:
                        logger.info("XMPP: client changed during PEP avatar publish; aborting metadata")
                        return

                    await asyncio.wait_for(pep_avatar.publish_avatar_metadata({
                        "id": avatar_id,
                        "type": "image/png",
                        "bytes": len(data),
                        "width": width,
                        "height": height,
                    }), timeout=5.0)
                    logger.info("XMPP: published PEP avatar id=%s (%d bytes, %dx%d)", avatar_id[:16], len(data), width, height)
                except Exception as exc:
                    logger.warning("XMPP: PEP avatar publish failed: %s", exc)
            else:
                logger.debug("XMPP: xep_0084 plugin not available")
        except Exception as exc:
            logger.warning("XMPP: failed to publish avatar: %s", exc, exc_info=True)

    def _prepare_avatar_bytes(self, path: Path):
        """Open, crop, resize, and PNG-encode the avatar (blocking; run off-loop).

        Returns (png_bytes, width, height). Runs inside asyncio.to_thread so the
        synchronous PIL work never blocks the gateway event loop.
        """
        img = Image.open(path)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")

        # Avatars should be square. Crop to center square and resize.
        width, height = img.size
        side = min(width, height)
        left = (width - side) // 2
        top = (height - side) // 2
        img = img.crop((left, top, left + side, top + side))
        # Fix 2026-10-22: 256x256 instead of 480x480. An XMPP avatar does not
        # need to be larger, and the resulting base64 size (~30-120 KiB) fits
        # comfortably within Prosody's c2s_stanza_size_limit even with the
        # server default (256 KiB).
        try:
            img = img.resize((256, 256), Image.Resampling.LANCZOS)
        except AttributeError:
            # Pillow < 9.1 uses the Image.LANCZOS constant.
            img = img.resize((256, 256), Image.LANCZOS)

        png_buffer = io.BytesIO()
        img.save(png_buffer, format="PNG", optimize=True)
        return png_buffer.getvalue(), img.width, img.height

    # -- Receiving -----------------------------------------------------------

    async def _session_start(self, event):
        logger.info("XMPP: session_start handler fired for %s", self.user_jid)
        try:
            if self.client:
                self.client.send_presence()
                self._roster_request = self.client.get_roster()
        except Exception:
            pass
        self._session_started_event.set()
        # Proactively request presence subscriptions from allowlisted users so
        # fresh installs show online (green) in the contact's client without a
        # manual re-add. Users who already have an established subscription are
        # skipped so every connect does not re-issue a redundant `subscribe`.
        asyncio.create_task(self._send_subscription_requests())

    def _allowed_users_set(self) -> set[str]:
        """Bare-JID allowlist set from env/config (empty when none configured)."""
        raw = _get_scoped_secret("XMPP_ALLOWED_USERS")
        if not raw:
            extra = getattr(getattr(self, "config", None), "extra", None) or {}
            value = extra.get("allowed_users", "")
            raw = value if isinstance(value, str) else ""
        entries = raw.split(",") if isinstance(raw, str) else list(raw or [])
        return {e.strip().lower() for e in entries if e and e.strip()}

    def _allow_all_users(self) -> bool:
        return (_get_scoped_secret("XMPP_ALLOW_ALL_USERS", "") or "").strip().lower() in {
            "true", "1", "yes",
        }

    def _has_established_subscription(self, bare: str) -> bool:
        """True when the roster already records a subscription to ``bare``.

        A subscription is "established" when the roster says we are subscribed
        to the contact (``to``) or mutually subscribed (``both``). In both cases
        re-sending a ``subscribe`` presence on every connect is redundant; only
        a contact with no subscription (or a one-way ``from``) warrants a
        request. Reads the in-memory roster slixmpp built from the server's
        roster push.
        """
        try:
            if self.client is None or self.client.client_roster is None:
                return False
            item = self.client.client_roster[bare]
            return item["subscription"] in ("to", "both")
        except Exception:
            return False

    async def _send_subscription_requests(self) -> None:
        """Proactively ask allowlisted JIDs for a subscription when one is missing.

        Skipped entirely when no allowlist is configured (allow-all or deny-all):
        there is no one to invite. Users who already have an established
        subscription are skipped so the bot does not re-issue a redundant
        ``subscribe`` presence on every connect. Errors are logged, never fatal.
        """
        try:
            allowed = self._allowed_users_set()
            if not allowed:
                return
            client = self.client
            if client is None:
                return
            await asyncio.wait_for(
                self._session_started_event.wait(), timeout=5.0
            )
            # Wait for the roster to load so we can tell which subscriptions are
            # already established; fall back to 3s so a slow server cannot make
            # this a hard stall.
            if self._roster_request is not None:
                try:
                    await asyncio.wait_for(self._roster_request, timeout=3.0)
                except Exception:
                    pass
            for bare in sorted(allowed):
                if bare == JID(self.user_jid).bare.lower():
                    continue  # never subscribe to ourselves
                if self._has_established_subscription(bare):
                    logger.debug(
                        "XMPP: subscription to %s already established; skipping", bare
                    )
                    continue
                try:
                    client.send_presence(pto=bare, ptype="subscribe")
                    logger.info(
                        "XMPP: sent presence subscription request to %s", bare
                    )
                except Exception as exc:
                    logger.warning(
                        "XMPP: subscription request to %s failed: %s", bare, exc
                    )
        except Exception:
            logger.exception("XMPP: subscription-request pass failed")

    def _sender_authorized(self, bare_jid: str) -> bool:
        """True when a bare JID may interact (allowlist or allow-all)."""
        if self._allow_all_users():
            return True
        return bare_jid in self._allowed_users_set()

    async def _on_presence_subscribe(self, presence):
        """Option 1: auto-approve subscription requests from allowed senders.

        Allowed senders get an immediate `subscribed` plus our own `subscribe`
        so the roster ends up mutual ("both") and the bot shows green.
        Requests from anyone else are silently ignored (same policy as denied
        messages). Runs on the event loop; handler bodies must not block.
        """
        try:
            from_jid = presence["from"]
            bare = str(from_jid.bare).lower()
            if not self._sender_authorized(bare):
                logger.info(
                    "XMPP: ignoring presence subscription request from non-allowlisted %s",
                    bare,
                )
                return
            client = self.client
            if client is None:
                return
            client.send_presence(pto=str(from_jid.bare), ptype="subscribed")
            client.send_presence(pto=str(from_jid.bare), ptype="subscribe")
            logger.info("XMPP: approved presence subscription for %s", bare)
        except Exception:
            logger.exception("XMPP: presence_subscribe handling failed")

    async def _omemo_initialized(self, event=None):
        logger.info("XMPP: OMEMO initialized and device list published")
        self._omemo_ready_event.set()

    async def _on_message(self, msg: Message):
        try:
            stanza_type = msg["type"]
            if stanza_type not in ("chat", "normal", "groupchat"):
                return
            # TASK-7: MUC groupchat stanzas route as "group" events — the chat
            # is the room bare JID and the user is the sender's nick (resource).
            is_groupchat = stanza_type == "groupchat"

            logger.debug("XMPP: _on_message fired type=%s from=%s", msg.get("type", ""), msg["from"])
            sender_jid = msg["from"]
            if not sender_jid:
                logger.debug("XMPP: _on_message returning - no sender_jid")
                return
            sender_full = JID(sender_jid)
            sender_bare = str(sender_full.bare)
            if is_groupchat:
                room_bare = sender_bare
                nick = str(sender_full.resource or "")
                chat_id = room_bare
                user_id = nick
                # Do not cache the nick as a routable resource for the room
                # bare JID: replies must address the room, not room/nick.
            else:
                self._last_resources[sender_bare] = str(sender_full)
                chat_id = sender_bare
                user_id = sender_bare
            # Review P2.1 (ticket #23): compute the tracked-room check ONCE
            # and reuse it at both gate sites (here and at the mention gate
            # after decryption) — behavior-preserving refactor.
            tracked_room = is_groupchat and self._is_room(room_bare)
            if tracked_room:
                # TASK-8: bot-loop prevention + mention gate. Applies to the
                # rooms this adapter joined (tracked in _muc_rooms by
                # _join_muc_rooms); groupchat stanzas from untracked rooms
                # keep the TASK-7 routing behavior. The MUC nick is resolved
                # lazily per message with the exact same expression
                # _join_muc_rooms uses (XMPP_MUC_NICK, default "hermes").
                # decision-21 (ticket #23 comment 1753): the gate RETURN
                # happens further below, AFTER dedup and the OMEMO
                # decryption attempt (decrypt-before-gate), and evaluates
                # the decrypted authenticated body for OMEMO-payload
                # stanzas; only the self-echo filter and the allow_bots
                # bypass are resolved here.
                our_nick = str(_get_scoped_secret("XMPP_MUC_NICK") or "").strip() or "hermes"
                # (a) Self-echo filter FIRST: drop our own room echo even when
                # the body mentions us (the bare-JID check below cannot catch
                # it: for groupchat, sender_bare is the room bare JID).
                if nick == our_nick:
                    logger.debug(
                        "XMPP: _on_message returning - self-echo from our MUC nick %s in %s",
                        nick, room_bare,
                    )
                    return
                # (b) XMPP_ALLOW_BOTS=all is the single mention-gate bypass
                # (decision-21 point 5, never enabled globally); the gate
                # itself runs after dedup + decryption (see below).
                allow_bots = str(_get_scoped_secret("XMPP_ALLOW_BOTS") or "").strip().lower()
            if sender_bare == JID(self.user_jid).bare:
                logger.debug("XMPP: _on_message returning - self-message from %s", sender_bare)
                return

            # OpenCode PR #15 comments 1702/1703 + decision-21: detect OMEMO
            # envelope and record ``known_protected`` BEFORE every subsequent
            # return (dedup, mention gate, decrypt-failure drop) — still after
            # the self-echo and self-message route checks — so an unmentioned,
            # duplicate or undecryptable room stanza carrying an OMEMO envelope
            # still upgrades protection without dispatching an extra event or
            # recording filtered plaintext.
            has_encrypted = (
                msg.xml.find(".//{eu.siacs.conversations.axolotl}encrypted") is not None
                or msg.xml.find(".//{urn:xmpp:omemo:2}encrypted") is not None
            )
            event_message_id = self._extract_inbound_message_id(msg)
            if has_encrypted:
                self._record_inbound_reply_target_aliases(
                    chat_id,
                    msg,
                    is_groupchat,
                    room_bare if is_groupchat else "",
                    _REPLY_TARGET_PROTECTED,
                    event_message_id=event_message_id,
                )

            # Inbound dedup (TASK-6): drop replayed stanzas (MAM replay after
            # reconnect, XEP-0280 carbons) BEFORE any OMEMO/auth/media work.
            # A stanza with no id and no XEP-0359 origin-id yields an empty
            # key; is_duplicate("") is always False, so id-less messages are
            # never deduplicated.
            stanza_id = msg.get("id") or ""
            if not stanza_id:
                origin_el = msg.xml.find(".//{urn:xmpp:origin-id:0}origin-id")
                if origin_el is not None and origin_el.get("id"):
                    stanza_id = f"origin:{origin_el.get('id')}"
            if is_groupchat:
                # TASK-7: include the nick so two users in the same room
                # sending the same stanza id are distinct, while a replay from
                # the same nick is dropped.
                dedup_key = f"{room_bare}|{nick}|{stanza_id}" if stanza_id else ""
            else:
                dedup_key = f"{sender_bare}|{stanza_id}" if stanza_id else ""

            if self._dedup.is_duplicate(dedup_key):
                logger.debug("XMPP: dropping duplicate/replayed message id=%s from %s", stanza_id, sender_bare)
                return

            wire_body = msg.get("body", "").strip()
            body = wire_body
            logger.debug("XMPP: _on_message body=%r has_encrypted check next", _redact_aesgcm_urls(body))
            encrypted = False
            # decision-21 (decrypt-before-gate): outcome of the OMEMO
            # decryption attempt below, consumed by the mention gate further
            # down. The decrypted body is only ever logged as a length,
            # never raw.
            decrypted_body_text = ""
            decrypt_error: Optional[Exception] = None
            # Reply-context extraction source (XEP-0461 + OMEMO): the wire
            # stanza by default; switched to the decrypted stanza when OMEMO
            # decryption succeeds below. NOTE (OpenCode PR #15 comment 1690,
            # finding 1; decision-19, amending decision-18): slixmpp_omemo's
            # decrypt_message() builds the decrypted stanza as
            # copy(wire stanza) — it deletes the body and the <encrypted/>
            # elements and sets the body to the decrypted plaintext, but it
            # RETAINS the wire <reply/> and <fallback/> elements (they are
            # not part of the authenticated payload; twomemo SCE unpacking
            # is NotImplementedError). The reply metadata on the decrypted
            # stanza is therefore still UNAUTHENTICATED wire metadata, so no
            # quote is ever taken from an OMEMO-carrying stanza (gate below);
            # only the replied-to id (an id is not content) is kept.
            reply_source = msg

            # Only attempt OMEMO decryption if the stanza actually contains an
            # OMEMO <encrypted> payload. If OMEMO is enabled but the message is
            # plaintext, slixmpp-omemo raises "No supported encrypted content";
            # in that case we keep the plaintext body.
            omemo = self._omemo_plugin()
            logger.debug("XMPP: _on_message has_encrypted=%s omemo=%s omemo_enabled=%s", has_encrypted, omemo is not None, self.omemo_enabled)
            if omemo is not None and self.omemo_enabled and has_encrypted:
                try:
                    decrypted, device_info = await omemo.decrypt_message(msg)
                    # Decryption succeeded: the decrypted BODY is
                    # AEAD-authenticated (OMEMO). The reply METADATA is not:
                    # decrypt_message() returns copy(wire stanza) with the
                    # body replaced by the plaintext, so the wire <reply/>
                    # and <fallback/> elements ride along UNAUTHENTICATED
                    # (OpenCode PR #15 comment 1690, finding 1; decision-19).
                    # The quote gate below therefore drops reply_to_text on
                    # ANY stanza carrying an OMEMO payload, whatever the
                    # sending device's trust level; only
                    # reply_to_message_id is kept.
                    reply_source = decrypted
                    body_text = str(decrypted.get("body", "") or "").strip()
                    decrypted_body_text = body_text
                    if body_text and body_text != body:
                        body = body_text
                        encrypted = True
                        logger.debug("XMPP: OMEMO decrypted message from %s: %s chars", sender_bare, len(body))
                except Exception as exc:
                    # decision-21 point 3: cache the failure and do NOT
                    # return here — the mention gate below runs first, and
                    # the recovery mechanics (recover_stale_session + notice)
                    # only run post-gate, i.e. only if the stanza passes it.
                    logger.warning("XMPP: OMEMO decrypt attempt failed: %s", exc, exc_info=True)
                    decrypt_error = exc

            # decision-21 (ticket #23 comment 1753): MUC mention gate AFTER
            # the OMEMO decryption attempt (decrypt-before-gate), scoped to
            # tracked rooms. For a stanza WITH an OMEMO payload the gate runs
            # on the DECRYPTED authenticated body only — never on the wire
            # body, never a wire fallback (decision-19/20: the wire body of a
            # mixed stanza does not authorize; on decryption failure there is
            # no decrypted body, so the gate fails closed). For a genuinely
            # plaintext stanza (no OMEMO payload) the gate keeps reading the
            # wire body. XMPP_ALLOW_BOTS=all remains the single bypass.
            if tracked_room and allow_bots != "all":
                gate_body = decrypted_body_text if has_encrypted else wire_body
                if not _is_mentioned(gate_body, our_nick):
                    logger.debug(
                        "XMPP: _on_message returning - room message from %s in %s does not mention @%s",
                        nick, room_bare, our_nick,
                    )
                    return

            # decision-21 point 3: on decryption failure the recovery
            # mechanics run only AFTER the gate — only if the stanza passed
            # it (a mention in the decrypted body, impossible on failure, or
            # XMPP_ALLOW_BOTS=all). An unmentioned undecryptable stanza was
            # already dropped silently at the gate (fail-closed:
            # known_protected recorded above, no notice, no session deletion).
            # DM and untracked-room stanzas have no mention gate, so their
            # recovery flow is unchanged (decision-1).
            if decrypt_error is not None:
                # Self-heal a desynced/stale session: drop the sending
                # device's session keys so the next outbound message
                # re-establishes the ratchet via a fresh key exchange.
                # Without this, every subsequent message from that device
                # keeps failing and we silently fall back to plaintext.
                sender_device_id: Optional[int] = None
                try:
                    sid_el = msg.xml.find(
                        ".//{eu.siacs.conversations.axolotl}header"
                    )
                    if sid_el is None:
                        sid_el = msg.xml.find(".//{urn:xmpp:omemo:2}header")
                    if sid_el is not None and sid_el.get("sid"):
                        sender_device_id = int(sid_el.get("sid"))
                        if hasattr(omemo, "recover_stale_session"):
                            await omemo.recover_stale_session(
                                sender_bare, sender_device_id
                            )
                except Exception as recover_exc:
                    logger.warning(
                        "XMPP: OMEMO session recovery failed: %s", recover_exc
                    )
                # The undecryptable body is ciphertext, not text; it must
                # never reach the agent (it once produced a confabulated
                # "my client has no OMEMO support" reply). Suppress the
                # stanza entirely, re-establish the session with a silent
                # key exchange, and ask the sender to resend.
                await omemo.build_recovery_message(sender_bare, "")
                notice = (
                    "[Hermes] Your last message used an outdated encryption "
                    "session, so it could not be decrypted. The session has "
                    "been re-established, please resend that message."
                )
                notice_msg = self.client.make_message(
                    mto=JID(sender_bare), mtype="chat"
                )
                notice_msg["body"] = notice
                notice_msg["id"] = self.client.new_id()
                notice_msg.set_to(JID(sender_bare))
                notice_msg.set_from(self.client.boundjid)
                try:
                    encrypted_notice, _errs = await omemo.encrypt_message(
                        notice_msg,
                        recipient_jids={JID(sender_bare)},
                        identifier=sender_bare,
                    )
                    if encrypted_notice is not None:
                        encrypted_notice.send()
                        logger.warning(
                            "XMPP: sent OMEMO recovery notice to %s", sender_bare
                        )
                    else:
                        notice_msg.send()
                        logger.warning(
                            "XMPP: sent plaintext OMEMO recovery notice to %s",
                            sender_bare,
                        )
                except Exception as notice_exc:
                    logger.warning(
                        "XMPP: failed to send OMEMO recovery notice: %s",
                        notice_exc,
                    )
                    try:
                        notice_msg.send()
                    except Exception:
                        pass
                # Do not process the undecryptable stanza further.
                return

            # Remember that this chat is OMEMO-active so all replies are encrypted.
            # TASK-9 / decision-1: for a groupchat stanza sender_bare is the ROOM
            # bare JID; an inbound encrypted room stanza is still decrypted
            # best-effort above but must NOT mark the room OMEMO-active unless
            # XMPP_ROOM_OMEMO=true (rooms are plaintext by default). DM
            # accounting is unchanged.
            #
            # PR #1 review B3 + counter-review B6 + final review (OpenCode
            # comment 1589, P2): metadata stanzas are transport noise, not
            # conversation content: they must leave the OMEMO-active set
            # untouched — but ONLY when they carry no text. XEP-0444
            # reactions, XEP-0085 chat states, XEP-0333 markers
            # (displayed/received/acknowledged) and the legacy chatstates
            # namespace are ALL isolated under the same no-text condition
            # (decision-1): a stanza WITH a body goes through normal OMEMO
            # accounting even when it carries markers, so a plaintext
            # text+marker message still downgrades an OMEMO-active chat.
            # Body-less metadata stanzas are never OMEMO-encrypted, so the
            # "plaintext received" branch below used to downgrade an
            # OMEMO-active chat on every inbound reaction / chat-state /
            # marker.
            reactions_or_chatstate = (
                msg.xml.find(".//{urn:xmpp:reactions:0}reactions") is not None
                or msg.xml.find(".//{urn:xmpp:chat-states:0}*") is not None
            )
            marker_or_legacy_chatstate = any(
                msg.xml.find(f".//{{urn:xmpp:chat-markers:0}}{name}") is not None
                for name in ("displayed", "received", "acknowledged")
            ) or msg.xml.find(".//{http://jabber.org/protocol/chatstates}*") is not None
            # P2 (decision-1): the no-text condition applies to ALL metadata
            # exemptions — a stanza WITH text is processed normally even when
            # it carries markers or chat states.
            metadata_isolated = (not body) and (
                reactions_or_chatstate or marker_or_legacy_chatstate
            )
            if not metadata_isolated:
                if encrypted and sender_bare not in self._omemo_chats:
                    if not is_groupchat or _parse_bool(
                        _get_scoped_secret("XMPP_ROOM_OMEMO"), False
                    ):
                        self._omemo_chats.add(sender_bare)
                        logger.debug("XMPP: chat %s added to OMEMO-active set", sender_bare)
                elif not encrypted and sender_bare in self._omemo_chats:
                    # If the contact downgrades to plaintext, stop forcing OMEMO.
                    self._omemo_chats.discard(sender_bare)
                    logger.debug("XMPP: chat %s removed from OMEMO-active set (plaintext received)", sender_bare)

            # NOTE: do NOT return early on an empty body here. Voice and image
            # messages are often sent as standalone media with an empty text
            # body; the URL lives in <oob>, which is extracted below. We only
            # drop the message later if there is no body AND no media URL.

            # Send read receipt for messages that request it.
            try:
                markable = msg.xml.find(".//{urn:xmpp:chat-markers:0}markable") is not None
                logger.debug("XMPP: _on_message markable=%s", markable)
                if markable:
                    await self._send_displayed_marker(sender_bare, msg.get("id", self.client.new_id()))
            except Exception as marker_exc:
                logger.warning("XMPP: failed to send displayed marker: %s", marker_exc)

            url: Optional[str] = None
            try:
                oob = msg.xml.find(".//{jabber:x:oob}x")
                if oob is not None:
                    url_el = oob.find("{jabber:x:oob}url")
                    if url_el is not None and url_el.text:
                        url = url_el.text.strip()
            except Exception:
                pass
            if not url:
                url = self._extract_url(body)

            # Drop only when there is no text AND no media URL. A standalone
            # media message (voice/image) has an empty body but a URL, so it
            # must not be dropped here.
            if not body and not url:
                logger.debug("XMPP: _on_message returning - empty body and no media URL")
                return

            # OpenCode PR #15 comments 1702/1703: classify genuine clear
            # inbound messages (no OMEMO envelope, not body-less metadata,
            # carrying text or media URL) as ``known_plaintext``. Monotonic
            # helper guarantees a ``known_protected`` id is never downgraded.
            if not has_encrypted and not metadata_isolated:
                self._record_inbound_reply_target_aliases(
                    chat_id,
                    msg,
                    is_groupchat,
                    room_bare if is_groupchat else "",
                    _REPLY_TARGET_PLAINTEXT,
                    event_message_id=event_message_id,
                )

            media_path: Optional[str] = None
            msg_type = MessageType.TEXT
            original_msg_type = MessageType.TEXT
            if url:
                logger.debug("XMPP: detected URL in message: %s", _log_safe_url(url))
                if url.startswith("aesgcm://") or _is_media_url(url):
                    if url.startswith("aesgcm://"):
                        data = await self._download_aesgcm(url)
                    else:
                        data = await self._download_url(url)
                    logger.debug("XMPP: downloaded %d bytes from %s", len(data) if data else 0, _log_safe_url(url))
                    if data:
                        content_type = _guess_content_type(data)
                        if content_type.startswith("image/"):
                            msg_type = MessageType.PHOTO
                            ext = _guess_extension_from_data(data)
                            media_path = self._cache_media(data, "image", ext=ext)
                        elif content_type.startswith("audio/"):
                            if _guess_audio_is_voice(url, body, data):
                                msg_type = MessageType.VOICE
                            else:
                                msg_type = MessageType.AUDIO
                            ext = _guess_audio_extension(url, data)
                            media_path = self._cache_media(data, "audio", ext=ext)
                        elif _is_audio_url(url):
                            # URL claims to be audio but content could not be sniffed;
                            # trust the URL extension and treat as plain audio.
                            msg_type = MessageType.AUDIO
                            ext = _guess_audio_extension(url, data)
                            media_path = self._cache_media(data, "audio", ext=ext)
                        else:
                            # Fallback for any other downloaded binary blob.
                            msg_type = MessageType.PHOTO
                            media_path = self._cache_media(data, "image")
                    else:
                        logger.warning("XMPP: failed to download media from %s", _log_safe_url(url))
                        msg_type = MessageType.TEXT
                else:
                    # Plain hyperlink, not media; leave as text.
                    logger.debug("XMPP: treating URL as text link: %s", _log_safe_url(url))
                    msg_type = MessageType.TEXT

                # Remember that this was a voice message before we convert it to TEXT
                # after transcription, so the adapter can still queue a TTS reply.
                original_msg_type = msg_type
                logger.debug("XMPP: cached media path=%s", media_path)

            # If media was cached, replace the URL in the body with the local
            # path so downstream tools analyse the actual file, not the link.
            display_text = body
            media_urls: list[str] = []
            media_types: list[str] = []
            if media_path and url:
                if msg_type == MessageType.VOICE:
                    # Voice messages should reach the LLM as plain text, not as a
                    # file attachment. Transcribe locally via Hermes core STT and
                    # replace the message content with the transcript.
                    stripped = body.replace(url, "").strip()
                    try:
                        # Private seam (no public consume-side STT API at Hermes v1.0.7; same pattern as the bundled discord adapter). Gated by scripts/audit_plugin_imports.py.
                        from speech.transcription.transcriber import transcribe_audio
                        result = await asyncio.to_thread(transcribe_audio, media_path)
                        if result.get("success"):
                            display_text = result.get("transcript", "(voice message)").strip() or "(voice message)"
                            logger.info(
                                "XMPP: transcribed voice message: %r",
                                display_text,
                            )
                            # Convert to TEXT after successful transcription so the
                            # gateway core doesn't also generate an auto-TTS reply.
                            # The adapter-level _voice_reply_chats queue handles the
                            # single outbound voice reply at turn end.
                            msg_type = MessageType.TEXT
                        else:
                            error = result.get("error", "unknown error")
                            logger.warning("XMPP: voice transcription failed: %s", error)
                            display_text = stripped or "(voice message could not be transcribed)"
                            msg_type = MessageType.TEXT
                    except Exception as exc:
                        logger.warning("XMPP: voice transcription error: %s", exc)
                        display_text = stripped or "(voice message could not be transcribed)"
                        msg_type = MessageType.TEXT
                else:
                    display_text = body.replace(url, media_path)
                    if display_text == body:
                        # URL not in body (e.g. only in oob); use a direct note.
                        display_text = f"{body}\n[Attached media: {media_path}]".strip()
                    media_urls = [media_path]
                    media_types = [content_type]

            source = self.build_source(
                chat_id=chat_id,
                chat_name=chat_id,
                chat_type="group" if is_groupchat else "dm",
                user_id=user_id,
                user_name=user_id,
                thread_id=None,
            )

            # Fix 2026-10-22: Hermes >=13:24 rejects any non-whatsapp
            # MessageEvent.metadata (session_envelope._native_metadata ->
            # invalid_params). The XMPP metadata (encrypted/media_url/media_path)
            # is not consumed by the Hermes core — log it and send an empty
            # dict to pass native admission validation.
            if encrypted or media_path or url:
                logger.info(
                    "XMPP: message metadata (not passed to gateway): encrypted=%s media_url=%s media_path=%s",
                    encrypted,
                    _log_safe_url(url) if url else None,
                    media_path,
                )
            # TASK-21 / PR #1 counter-review B5: ``event_message_id`` was
            # extracted earlier via ``_extract_inbound_message_id`` (stanza
            # id attribute, falling back to direct-child XEP-0359 origin-id
            # as ``origin:<id>``). Both ``known_protected`` and
            # ``known_plaintext`` reply-target aliases were already recorded
            # above.
            # XEP-0461: extract the reply context (replied-to message id +
            # quoted text) from the stanza onto the event for gateway context
            # injection. Best-effort, wrapped in try/except pass: the xep_0461
            # stanza plugin is optional, and slixmpp auto-vivifies
            # msg["reply"] even when no <reply/> element is on the wire —
            # presence is therefore checked on the raw XML. The extraction
            # source is reply_source: the DECRYPTED stanza when OMEMO
            # decryption succeeded, the wire stanza otherwise. NOTE (OpenCode
            # PR #15 comment 1690, finding 1; decision-19, amending
            # decision-18): slixmpp_omemo's decrypt_message() returns
            # copy(wire stanza) with the body replaced by the plaintext, so
            # the wire <reply/> + <fallback/> elements are RETAINED on the
            # decrypted stanza — they are unauthenticated wire metadata, and
            # neither decryption success nor a TRUSTED (manually verified)
            # device authenticates them. A quote is therefore transmitted
            # ONLY from a genuinely plaintext stanza (no OMEMO payload); on
            # any stanza carrying an OMEMO payload reply_to_text is None
            # (origin gate below) while reply_to_message_id is kept (an id
            # is not content), and there is never any fallback to the
            # unverified wire body of an OMEMO stanza.
            # The <reply/> element carries no body of its own
            # per XEP-0461 (Reply.interfaces == {"id", "to"}); the text is the
            # QUOTED portion of the stanza body — the XEP-0428 fallback region
            # body[start:end] sliced from the validated span (W1, comments
            # 1701/1703), i.e. the text of the REPLIED-TO message,
            # which is what the hermes contract documents reply_to_text as
            # (gateway/platforms/event.py) and what the gateway renders as a
            # 'Replying to:' pointer (gateway/run_inbound.py). When the sender
            # included no XEP-0428 fallback there is no quoted text available,
            # so reply_to_text stays None (the gateway then skips the pointer)
            # — we deliberately do NOT fall back to the raw body, which is the
            # reply's own text.
            reply_to_message_id: Optional[str] = None
            reply_to_text: Optional[str] = None
            # W1 (OpenCode PR #15 comments 1701/1703): ONE validated span
            # serves BOTH the quote extraction and the aesgcm overlap check
            # below — the quote is sliced from the same bounds that
            # _reply_fallback_span validated against the source body, and is
            # omitted on any doubt (invalid/absent span -> no quote), instead
            # of relying on slixmpp's get_fallback_body() whose unchecked
            # body[start:end] slice silently wraps on a negative start and
            # mis-slices on an oversized end.
            reply_span: Optional[tuple[int, int]] = None
            # Review r13: read the source body ONCE into a single local
            # before the guards — the same read feeds BOTH the quote slice
            # below and the aesgcm overlap scan further down (no divergent
            # re-reads between the two uses of the validated span).
            source_body = reply_source.get("body", "") or ""
            try:
                if reply_source.xml.find("{urn:xmpp:reply:0}reply") is not None:
                    reply_elem = reply_source.get("reply")
                    if reply_elem is not None:
                        reply_to_message_id = reply_elem.get("id")
                        reply_span = _reply_fallback_span(reply_source)
                        if reply_span is not None:
                            quote_start, quote_end = reply_span
                            quoted = source_body[quote_start:quote_end]
                            reply_to_text = quoted if quoted else None
            except Exception:
                pass
            # Origin gate (OpenCode PR #15 comment 1690, finding 1;
            # decision-19, amending decision-18): on ANY stanza carrying an
            # OMEMO payload the quote is dropped — after decryption the
            # library retains the wire (unauthenticated) <reply/> +
            # <fallback/> metadata, so the quoted text and its designating
            # metadata are never both authenticated, whatever the sending
            # device's trust level (decryption success + TRUSTED is NOT
            # sufficient). Plaintext stanzas (no OMEMO payload) keep the
            # quote extracted above. reply_to_message_id is kept (an id is
            # not content). Evaluated BEFORE the aesgcm quote-span guard
            # below (reviewer r11 F2): on an OMEMO stanza the fallback span
            # indices were computed from the WIRE body, which is not the
            # decrypted body the guard would scan — with the quote already
            # nulled here, the guards below only ever run on a plaintext
            # wire body whose indices match the fallback span.
            if has_encrypted:
                reply_to_text = None
            # XEP-0454 §3/§7: an aesgcm:// URL carries its AES-256-GCM key in
            # the URL fragment and must never reach the LLM through the reply
            # context. Two fail-closed guards (OpenCode PR #15 comment 1690,
            # finding 2):
            # (1) the quote itself contains the aesgcm:// scheme — an
            #     aesgcm:// URL in the reply's OWN text (outside the quoted
            #     fallback region) does not null the quote;
            # (2) the quoted fallback span OVERLAPS an aesgcm:// URL span in
            #     the source body — a fallback region that cut mid-URL can
            #     carry only the key-bearing URL TAIL (e.g. "]/img.png#KEY"
            #     or "#KEY", no scheme left), which guard (1) cannot see.
            #     W1 (comments 1701/1703): guards (1) and (2) now share ONE
            #     validated span — the quote is sliced from the same bounds
            #     the overlap check scans, and omitted on any doubt.
            if reply_to_text and "aesgcm://" in reply_to_text.lower():
                reply_to_text = None
            elif reply_to_text and reply_span is not None:
                # W1 (comments 1701/1703): the overlap check uses the SAME
                # validated (start, end) the quote was sliced from, and the
                # SAME single source_body read (review r13).
                quote_start, quote_end = reply_span
                for match in re.finditer(
                    _AESGCM_URL_PATTERN, source_body, flags=re.IGNORECASE
                ):
                    if quote_start < match.end() and match.start() < quote_end:
                        reply_to_text = None
                        break
            # XEP-0461 §4.1 + XEP-0359: a groupchat reply MUST anchor on the
            # room-assigned stanza-id, never on the stanza id attribute;
            # without one the message cannot be replied to, so the override is
            # "" (core do-not-quote semantics) and the send goes out
            # unthreaded (reply_to="" is falsy at the threading gate).
            # Non-groupchat events keep the None default (anchor =
            # message_id).
            reply_anchor_override: Optional[str] = None
            if is_groupchat:
                reply_anchor_override = (
                    self._room_assigned_stanza_id(msg, room_bare) or ""
                )
                if not reply_anchor_override:
                    logger.debug(
                        "XMPP: room %s assigned no XEP-0359 stanza-id to the"
                        " message from %s; any reply goes out unthreaded",
                        room_bare,
                        nick,
                    )
            # XEP-0454: every aesgcm:// URL is redacted from the model-facing
            # text in ALL cases — the URL fragment is the AES-256-GCM key.
            # This covers a failed media download (the raw body would
            # otherwise carry the key-bearing URL), residual occurrences
            # after a successful download, and voice transcripts. The
            # internal raw body is not touched; logs redact via
            # _log_safe_url / _redact_aesgcm_urls.
            display_text = _redact_aesgcm_urls(display_text)
            event = MessageEvent(
                text=display_text,
                message_type=msg_type,
                source=source,
                raw_message=msg,
                media_urls=media_urls,
                media_types=media_types,
                metadata={},
                message_id=event_message_id,
                reply_anchor_override=reply_anchor_override,
                reply_to_message_id=reply_to_message_id,
                reply_to_text=reply_to_text,
            )

            # PR #1 review B1/B2 + counter-review B4 + final review
            # (OpenCode comment 1589, P1): capture the XEP-0444 reaction
            # routing (target id, mtype, destination) ON THE EVENT itself
            # for the processing hooks — must happen BEFORE
            # handle_message(), which is what fires the hooks. The capture
            # must NOT be gated on the message-level id alone: a groupchat
            # message carrying ONLY a room-assigned XEP-0359 stanza-id (no
            # id attribute, no origin-id) still gets a route targeted at
            # that stanza-id.
            if event.message_id or (
                is_groupchat and self._room_assigned_stanza_id(msg, sender_bare)
            ):
                self._capture_reaction_route(
                    msg,
                    event=event,
                    is_groupchat=is_groupchat,
                    sender_full=sender_full,
                    sender_bare=sender_bare,
                    encrypted=has_encrypted,
                )

            logger.debug("XMPP: about to handle_message event text=%r type=%s", display_text, msg_type)

            # If the inbound message was a voice message, opt this DM chat into
            # the adapter-level voice reply queue so we reply with TTS audio plus
            # the full text response. This is independent of the global
            # voice.auto_tts setting, which controls auto-TTS for *all* replies.
            if original_msg_type == MessageType.VOICE:
                self._voice_reply_chats[sender_bare] = {"text": ""}
                logger.info(
                    "XMPP: queued voice reply for chat %s (voice input)",
                    sender_bare,
                )

            await self.handle_message(event)
            logger.debug("XMPP: handle_message completed")
        except Exception:
            logger.exception("XMPP: unhandled error in message handler")

    async def _send_displayed_marker(self, to_jid: str, message_id: str) -> None:
        try:
            marker_plugin = self.client.plugin.get("xep_0333", None)
            if marker_plugin is None:
                logger.debug("XMPP: xep_0333 plugin not available")
                return

            # Determine actual recipient. Prefer the last known full resource for
            # this bare JID; otherwise use the bare JID.
            recipient_str = self._last_resources.get(to_jid, to_jid)
            recipient = JID(recipient_str)

            # XEP-0333 markers are standalone chat markers and should not be
            # encrypted as message bodies. Send them in plaintext so the recipient
            # client displays the proper read receipt (second checkmark) instead of
            # treating the marker as a regular message.
            marker_plugin.send_marker(mto=recipient, id=message_id, marker="displayed", mtype="chat")
            logger.debug("XMPP: sent displayed marker to %s for %s", recipient, message_id)
        except Exception as exc:
            logger.debug("XMPP: failed to send displayed marker: %s", exc)

    # -- XEP-0444 message reactions (TASK-21) ---------------------------------
    #
    # Ported from the fastfinge lineage (7e627d9 registration, 8f00d7f pending
    # state + hook shape, 7021d58 _send_reaction) onto the Hermes v1.0.7
    # processing-hook contract. PR #1 counter-review B4: both hooks are
    # overridden here (on_processing_start sends the 👀 ack,
    # on_processing_complete swaps it for the outcome emoji) and all reaction
    # state lives on the MessageEvent itself — the base class default
    # on_processing_complete() cannot be used because it only passes
    # (chat_id, message_id) to _add_reaction/_remove_reaction, a key that is
    # not unique for room events.

    def _reactions_enabled(self) -> bool:
        """True when XEP-0444 processing reactions are on (XMPP_REACTIONS, default true).

        Evaluated on every call by our hook overrides, so toggling the env
        var takes effect without a reconnect. Must stay a METHOD (not a bool
        attribute): the base contract only honors it when callable.
        """
        return _parse_bool(_get_scoped_secret("XMPP_REACTIONS"), True)

    def _xep_0444_plugin(self) -> Any:
        """The loaded slixmpp xep_0444 plugin, or None when not registered."""
        if self.client is None:
            return None
        try:
            return self.client.plugin.get("xep_0444", None)
        except Exception:
            return None

    def _xep_0461_plugin(self) -> Any:
        """The loaded slixmpp xep_0461 plugin, or None when not registered.

        TASK-22: used by _send_text() for outbound reply threading. Accessed
        via client.plugin.get — the deprecated client["xep_0461"] accessor
        (which returns False, not None, when unloaded) is deliberately avoided.
        """
        if self.client is None:
            return None
        try:
            return self.client.plugin.get("xep_0461", None)
        except Exception:
            return None

    @staticmethod
    def _room_assigned_stanza_id(msg: Message, room_bare: str) -> Optional[str]:
        """The XEP-0359 stanza-id the room assigned to this message, or None.

        Read among the DIRECT children of the message only, with ``by``
        EXACTLY the room bare JID — a resourced JID (room/nick) is never
        folded onto the room (PR #1 counter-review B5). Shared by the
        _on_message() capture gate (final review P1: a room message
        carrying ONLY this stanza-id still gets a reaction route) and by
        _capture_reaction_route() for the reaction target id.
        """
        for el in msg.xml.findall("{urn:xmpp:sid:0}stanza-id"):
            if (el.get("by") or "") == room_bare and el.get("id"):
                return el.get("id")
        return None

    def _capture_reaction_route(
        self,
        msg: Message,
        *,
        event: MessageEvent,
        is_groupchat: bool,
        sender_full: JID,
        sender_bare: str,
        encrypted: bool,
    ) -> None:
        """Attach the XEP-0444 reaction routing to the inbound event (PR #1 B1/B2/B4/B5, final review P1).

        Called from _on_message() when the MessageEvent is built — BEFORE
        handle_message(), which is what fires the processing hooks. The
        _on_message() gate captures whenever the event has a message_id OR
        the groupchat stanza carries a room-assigned XEP-0359 stanza-id
        (final review P1), so a room message with no message-level id at
        all still gets a route targeted at that stanza-id. The
        routing lives on the event itself (event._xmpp_reaction_route), not
        in a (chat_id, message_id)-keyed map: that key is not unique for
        room events (two occupants can send the same stanza id in one room)
        and a bare-JID fallback can leak a MUC private message's
        confidentiality (counter-review B4). Hermes rejects non-whatsapp
        MessageEvent.metadata keys, hence a private attribute on the event
        object (same pattern as the core's own event._turn_marker_handoff).

        Target id (XEP-0444 §4.2, B1/B5):
        - groupchat: the XEP-0359 stanza-id assigned by the room, read among
          the DIRECT children of the message, whose `by` is EXACTLY the room
          bare JID — a resourced JID (room/nick) is never folded onto the
          room. When the room assigned none, target_id is None and
          _send_reaction() fails closed — no room reaction without a
          room-assigned stanza-id.
        - DM / private room message: the XEP-0359 origin-id when present
          (direct children only; both the final urn:xmpp:sid:0 and the
          legacy urn:xmpp:origin-id:0 namespace are accepted), else the
          event's message_id (the stanza id, or the dedup-style origin: key
          when the stanza carries no id attribute).

        Destination (PR #1 B2): the outgoing mtype and address preserve the
        incoming conversation type instead of being re-derived from the bare
        JID — groupchat messages react as groupchat to the room bare JID;
        DMs as chat to the sender bare JID; a PRIVATE room message (chat-type
        stanza from room/nick) reacts as chat to the occupant FULL JID,
        never as public groupchat.

        ``encrypted`` (decision-19, accepted; OpenCode PR #15 comment 1690):
        whether the TARGET stanza carries an OMEMO payload (the
        _on_message() ``has_encrypted`` flag) — i.e. whether the message
        being reacted to is OMEMO-protected. _send_reaction() refuses the
        reaction fail-closed when this is True (no plaintext action on an
        OMEMO target); it is recorded on the route because the chat-level
        OMEMO requirement (_omemo_chats / XMPP_ROOM_OMEMO) alone does not
        cover every OMEMO-carrying target (e.g. an OMEMO payload received
        while OMEMO is disabled, or in a plaintext-default room).

        Provenance (OpenCode PR #15 comments 1702/1703): the exact wire
        target (``target_id``) is captured separately from the provenance
        key/chat/namespace recorded by ``_record_inbound_reply_target_aliases``:
        ``origin:<id>`` in namespace ``dm`` for a DM/MUC-PM direct origin-id,
        the plain message id in ``dm`` when no origin-id exists, and the
        room-assigned stanza-id in ``room_canonical`` for groupchat. The
        provenance chat key is ``sender_bare`` — the same chat_id key
        ``_on_message`` uses, including MUC private messages whose inbound
        chat_id is the room bare JID. ``_send_reaction`` requires a positive
        known-clear classification for this exact provenance key.
        """
        if not self._reactions_enabled():
            return
        message_id = event.message_id or ""

        origin_id: Optional[str] = None
        for ns in ("{urn:xmpp:sid:0}origin-id", "{urn:xmpp:origin-id:0}origin-id"):
            # B5: direct children of the message only — an origin-id nested
            # inside another element does not identify THIS message.
            el = msg.xml.find(ns)
            if el is not None and el.get("id"):
                origin_id = el.get("id")
                break

        has_envelope = False
        try:
            xml = getattr(msg, "xml", None)
            if xml is not None:
                has_envelope = (
                    xml.find(".//{eu.siacs.conversations.axolotl}encrypted") is not None
                )
        except Exception:
            has_envelope = True
        is_encrypted = bool(encrypted) or has_envelope

        provenance_chat = sender_bare
        if is_groupchat:
            room_bare = sender_bare
            # B5: `by` must be the room bare JID EXACTLY; a resourced JID is
            # not folded onto the room (see _room_assigned_stanza_id).
            stanza_id = self._room_assigned_stanza_id(msg, room_bare)
            info: Dict[str, Any] = {
                "target_id": stanza_id,
                "provenance_key": stanza_id,
                "provenance_chat": provenance_chat,
                "provenance_namespace": _REPLY_TARGET_NS_ROOM_CANONICAL,
                "mtype": "groupchat",
                "to": room_bare,
                "encrypted": is_encrypted,
            }
        else:
            if origin_id:
                wire_target: Optional[str] = origin_id
                provenance_key: Optional[str] = f"origin:{origin_id}"
            else:
                wire_target = message_id or None
                provenance_key = wire_target
            if self._is_room(sender_bare) and sender_full.resource:
                # Private room message (MUC PM): chat-type stanza from a room
                # occupant's full JID. React to the occupant full JID as chat.
                to_jid = str(sender_full)
            else:
                to_jid = sender_bare
            info = {
                "target_id": wire_target,
                "provenance_key": provenance_key,
                "provenance_chat": provenance_chat,
                "provenance_namespace": _REPLY_TARGET_NS_DM,
                "mtype": "chat",
                "to": to_jid,
                "encrypted": is_encrypted,
            }
        event._xmpp_reaction_route = info

    async def _send_reaction(self, route: Optional[Dict[str, Any]], reactions: list[str]) -> bool:
        """Send one XEP-0444 reaction stanza using the route captured on the event.

        ``route`` is the dict attached by _capture_reaction_route() —
        {"target_id": str|None, "provenance_key": str|None,
        "provenance_chat": str, "provenance_namespace": str,
        "mtype": "chat"|"groupchat", "to": str, "encrypted": bool} — or None.
        FAIL CLOSED (PR #1 counter-review B4): with no route, or a route
        whose target_id is None (room message with no room-assigned XEP-0359
        stanza-id, XEP-0444 §4.2), NOTHING is emitted. There is deliberately
        NO bare-JID fallback: re-deriving the destination from chat_id would
        turn a reaction to a MUC private message into a public groupchat
        reaction — a confidentiality leak. In addition (OpenCode PR #15
        comments 1702/1703), the route must carry valid provenance matching
        its conversation classification, and the exact provenance key must
        have a positive ``known_plaintext`` record for ``provenance_chat``
        in the matching namespace — ``encrypted is False`` alone is NOT
        clearance. For groupchat the provenance namespace is
        ``room_canonical`` and the key equals the room-assigned wire target;
        for chat (DM and MUC-PM) it is ``dm``. Any protected record colliding
        with the wire target or provenance key in any namespace refuses.

        Returns True when the stanza went out. Adapted from fastfinge
        7021d58: the stanza type MUST be "chat" or "groupchat" (XEP-0444 §4 —
        Gajim silently drops type="normal" reactions), so the stanza is
        built with make_message + the plugin's set_reactions() instead of
        slixmpp's send_reactions() helper: make_message lets the stanza id
        be set explicitly (msg["id"] = new_id()) and guarantees the type is
        always set, whereas send_reactions() leaves mtype unset (None) by
        default. An empty ``reactions`` list is the retraction form (an
        empty <reactions id=.../> clears our reactions on the target) and
        the stanza carries the XEP-0334 store hint so MAM archives it for
        the sender's other devices.

        Routing (PR #1 review B1/B2, counter-review B4): the reaction target
        id, mtype and destination are the ones captured at inbound time on
        the event itself: room messages react with the room-assigned XEP-0359
        stanza-id as groupchat to the room bare JID (and are NOT sent at all
        when the room assigned no stanza-id, XEP-0444 §4.2); DMs react with
        the origin-id (stanza id fallback) as chat to the sender bare JID;
        private room messages react as chat to the occupant full JID, never
        as public groupchat.

        OMEMO policy (decision-19, accepted — OpenCode PR #15 comment 1690;
        partially replaces decision-6 items 1-2): a reaction targeting an
        OMEMO-protected message is REFUSED fail-closed — NO stanza, NO state
        change, an explicit warning (distinct from the decision-7
        room-plaintext warning: this is a refusal, not an assumed plaintext
        choice), and the session/reception of following messages is
        unaffected. Reaction stanzas carry no message body, and
        slixmpp-omemo's encrypt_message() returns None for body-less stanzas
        (oldmemo encrypts only the body; twomemo SCE is not implemented),
        so the action CANNOT be OMEMO-protected and must never go out
        plaintext (no cleartext/OMEMO mixing). The refusal fires when the
        route's ``encrypted`` flag is True (the target stanza carries an
        OMEMO payload) OR the destination chat is OMEMO-required
        (_omemo_required: OMEMO-active DM, or a room opted in via
        XMPP_ROOM_OMEMO=true). Genuinely plaintext targets are unaffected:
        plaintext rooms (decision-1) and non-OMEMO DMs keep reacting.
        """
        plugin = self._xep_0444_plugin()
        if plugin is None:
            logger.debug("XMPP: xep_0444 not registered; reaction not sent")
            return False
        if not isinstance(route, dict) or not route.get("target_id"):
            # B4/B1: no reliable route captured (or no room-assigned
            # stanza-id) — emit nothing rather than guess a destination.
            logger.warning(
                "XMPP: refusing reaction (missing or unresolved target route; decision-19 fail-closed)"
            )
            return False
        mtype = route.get("mtype")
        to = route.get("to")
        reaction_target = route["target_id"]
        if mtype not in ("chat", "groupchat") or not to:
            logger.warning(
                "XMPP: refusing reaction with invalid route (decision-19 fail-closed)"
            )
            return False
        recipient = JID(to)
        recipient_bare = str(recipient.bare)
        provenance_key = route.get("provenance_key")
        provenance_chat = route.get("provenance_chat")
        provenance_namespace = route.get("provenance_namespace")
        expected_namespace = (
            _REPLY_TARGET_NS_ROOM_CANONICAL
            if mtype == "groupchat"
            else _REPLY_TARGET_NS_DM
        )
        provenance_valid = (
            isinstance(reaction_target, str)
            and bool(reaction_target)
            and isinstance(provenance_key, str)
            and bool(provenance_key)
            and isinstance(provenance_chat, str)
            and bool(provenance_chat)
            and provenance_namespace == expected_namespace
            and (mtype != "groupchat" or provenance_key == reaction_target)
        )
        if not provenance_valid:
            logger.warning(
                "XMPP: refusing reaction (missing or invalid target provenance; decision-19 fail-closed)"
            )
            return False

        def _reaction_clearance_ok(is_room_now: bool) -> bool:
            """Return True only with positive known-clear provenance and no OMEMO/protection."""
            if route.get("encrypted") is not False:
                return False
            if self._omemo_required(recipient_bare, is_room_now):
                return False
            # DM identifier representations: the raw target id and its
            # ``origin:<id>`` form name the same wire id. Positive clearance
            # on one representation must never override retained protection
            # on the other, so check BOTH forms (plus the recorded
            # provenance key) for the exact recorded chat before emission and
            # on the final synchronous recheck. Protected evidence dominates
            # any namespace; canonical MUC routing stays unchanged.
            raw_wire_target = reaction_target
            if raw_wire_target.startswith("origin:"):
                raw_wire_target = raw_wire_target[len("origin:"):]
            target_forms = {
                reaction_target,
                provenance_key,
                raw_wire_target,
                f"origin:{raw_wire_target}",
            }
            for form in target_forms:
                if (
                    self._has_protected_reply_target_id(provenance_chat, form)
                    or self._has_protected_reply_target_id(recipient_bare, form)
                ):
                    return False
            plaintext = self._plaintext_reply_targets.get(provenance_chat)
            return (
                isinstance(plaintext, OrderedDict)
                and (provenance_namespace, provenance_key) in plaintext
            )

        is_room = self._is_room(recipient_bare)
        if not _reaction_clearance_ok(is_room):
            logger.warning(
                "XMPP: refusing plaintext reaction (decision-19 fail-closed: target "
                "protection or chat policy forbids body-less plaintext reaction)"
            )
            return False
        try:
            msg = self.client.make_message(mto=recipient, mtype=mtype)
            msg["id"] = self.client.new_id()
            plugin.set_reactions(msg, reaction_target, reactions)
            msg.enable("store")
            # Synchronously recheck session readiness, current chat policy, and
            # target provenance/protection state immediately before plaintext send.
            is_room_now = self._is_room(recipient_bare)
            if not self._session_ready() or not _reaction_clearance_ok(is_room_now):
                logger.warning(
                    "XMPP: refusing plaintext reaction immediately before send "
                    "(decision-19 fail-closed)"
                )
                return False
            msg.send()
            return True
        except Exception as exc:
            logger.debug(
                "XMPP: failed to send reaction %r for %s to %s: %s",
                reactions,
                reaction_target,
                recipient,
                exc,
            )
            return False

    async def on_processing_start(self, event: MessageEvent) -> None:
        """Send the 👀 in-progress ack for an inbound message (TASK-21).

        PR #1 counter-review B4: the ack and its routing are attached to the
        EVENT (event._xmpp_reaction_route / event._xmpp_pending_ack), not to
        a (chat_id, message_id)-keyed map — that key does not uniquely
        identify room events. Without a captured route nothing is emitted
        (fail closed). Like every processing hook, this is invoked by the
        gateway through _run_processing_hook, gated by
        sender_may_see_activity (unauthorized senders never see it).
        """
        if not self._reactions_enabled():
            return
        route = getattr(event, "_xmpp_reaction_route", None)
        if await self._send_reaction(route, [self._ACK_EMOJI]):
            event._xmpp_pending_ack = self._ACK_EMOJI

    async def on_processing_complete(self, event: MessageEvent, outcome: ProcessingOutcome) -> None:
        """Swap the 👀 ack for the outcome emoji (TASK-21, PR #1 counter-review B4).

        Overrides the base class default: the default drives
        _add_reaction/_remove_reaction with only (chat_id, message_id),
        which does not uniquely identify a room event and cannot preserve a
        MUC private message's route until the end of the processing. Here
        the whole lifecycle reads the route and the pending ack from the
        event itself; without a captured route nothing is emitted (fail
        closed). Remove-then-add is deterministic whether the platform
        replaces or stacks a sender's reactions; CANCELLED leaves the
        message unreacted.
        """
        if not self._reactions_enabled():
            return
        route = getattr(event, "_xmpp_reaction_route", None)
        if getattr(event, "_xmpp_pending_ack", None):
            if await self._send_reaction(route, []):
                event._xmpp_pending_ack = None
            else:
                # Acknowledged removal failed/refused: retain pending ack and
                # do not attempt the outcome emoji on this route.
                return
        emoji = {
            ProcessingOutcome.SUCCESS: self._OK_EMOJI,
            ProcessingOutcome.FAILURE: self._FAIL_EMOJI,
        }.get(outcome)
        if emoji:
            await self._send_reaction(route, [emoji])

    def _cache_media(self, data: bytes, kind: str = "image", ext: Optional[str] = None) -> Optional[str]:
        try:
            if ext is None:
                ext = ".ogg" if kind == "audio" else ".png"
            elif not ext:
                ext = ".ogg" if kind == "audio" else ".png"
            # Derive the MIME type from the actual extension so the cached file
            # is tagged correctly (e.g. .ogg -> audio/ogg, not audio/mpeg).
            mime = _mime_from_extension(ext)
            validate_inbound_media_size(len(data), media_type=kind)
            # Use a unique filename to prevent cache collisions
            filename = f"xmpp_{uuid.uuid4().hex}{ext}"
            cached = cache_media_bytes(data, filename=filename, mime_type=mime, default_kind=kind)
            return str(cached.path) if cached and getattr(cached, "path", None) else None
        except Exception as exc:
            logger.warning("XMPP: failed to cache media: %s", exc)
            return None

    # -- Helpers -------------------------------------------------------------

    async def _slixmpp_exception_handler(self, exc):
        logger.exception("XMPP: slixmpp internal exception: %s", exc)


def check_requirements() -> bool:
    """Return True when the adapter's top-level imports are all importable.

    adapter.py imports slixmpp, httpx, PIL, and cryptography unconditionally at
    module load, so probing only slixmpp reports "ready" even when one of the
    others is missing and the adapter would crash on import. slixmpp-omemo is
    deliberately not required here: it is optional and only imported when OMEMO
    is enabled.
    """
    for module in ("slixmpp", "httpx", "PIL", "cryptography"):
        try:
            __import__(module)
        except ImportError:
            return False
    return True


def validate_config(config) -> bool:
    extra = getattr(config, "extra", {}) or {}
    return bool(
        (_get_scoped_secret("XMPP_USER_JID") or extra.get("user_jid"))
        and (_get_scoped_secret("XMPP_PASSWORD") or extra.get("password"))
    )


def is_configured(config) -> bool:
    """Return True when the platform is configured (credentials present).

    The gateway's platform registry names this enablement hook ``is_connected``,
    but it is a configuration gate (has the user set credentials?), not a live
    connection-state probe. The running adapter's real connection state is the
    base class's ``self.is_connected``.
    """
    return validate_config(config)


def interactive_setup() -> None:
    """Collect the bot JID and password without echoing the password.

    Invoked by ``hermes setup`` as the platform's ``setup_fn``. Credentials are
    reported back to the user to persist (the installer writes them via
    ``post_install.py``, which uses ``getpass``); this prompt must never echo
    the password to the terminal.
    """
    import builtins
    import getpass

    jid = builtins.input("XMPP JID (e.g. hermes@example.com): ").strip()
    password = getpass.getpass("XMPP password: ").strip()
    if jid and password:
        print(f"Set XMPP_USER_JID={jid} and XMPP_PASSWORD=*** in ~/.hermes/.env")


def _env_enablement() -> Optional[dict]:
    user_jid = (_get_scoped_secret("XMPP_USER_JID", "") or "").strip()
    password = (_get_scoped_secret("XMPP_PASSWORD", "") or "").strip()
    server = (_get_scoped_secret("XMPP_SERVER", "") or "").strip()
    if not user_jid or not password:
        return None
    extra: dict = {"user_jid": user_jid, "password": password}
    if server:
        extra["server"] = server
    return extra


# TASK-26 / Gitea ticket #28 (decision-23, addendum to decision-1):
# standalone sends use opportunistic OMEMO with a dedicated per-account store
# and a cross-process fence. Lock acquisition and OMEMO plugin initialization
# are bounded; a pre-send failure logs the TLS-only fallback explicitly.
_STANDALONE_OMEMO_LOCK_TIMEOUT = 30.0
_STANDALONE_OMEMO_INIT_TIMEOUT = 30.0
_STANDALONE_OMEMO_TEARDOWN_TIMEOUT = 5.0


def _hermes_omemo_class():
    """Return the HermesOMEMO plugin class, flat-import aware for tests."""
    try:
        from .omemo_plugin import HermesOMEMO
    except ImportError:
        from omemo_plugin import HermesOMEMO
    return HermesOMEMO


def _standalone_omemo_store_path(user_jid: str) -> Path:
    """Dedicated per-account OMEMO store for standalone sends (decision-23).

    The path is derived from the lowercased bare JID hash and lives beside,
    never aliases, the gateway's ``omemo.json``: the standalone process and the
    live gateway are separate processes and must not share ratchet state.
    """
    try:
        bare = str(JID(user_jid).bare).lower()
    except Exception:
        bare = str(user_jid).lower()
    digest = hashlib.sha256(bare.encode("utf-8")).hexdigest()[:16]
    return plugin_data_dir("xmpp-platform") / f"omemo-standalone-{digest}.json"


def _ensure_private_file(path: Path) -> None:
    """Create or repair ``path`` with owner-only (0o600) permissions (best effort)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
        os.close(fd)
        os.chmod(path, 0o600)
    except Exception as exc:
        logger.debug(
            "XMPP: could not secure standalone OMEMO store permissions: %s", exc
        )


def _standalone_is_room(recipient_bare: str) -> bool:
    """True when a standalone recipient is a MUC room (decision-1: rooms plaintext).

    The standalone sender has no adapter instance (no joined-room set), so a
    recipient is treated as a room when its bare JID is listed in
    ``XMPP_ALLOWED_ROOMS``, or when the leftmost domain label is a
    conventional MUC subdomain (``conference`` or ``muc``). Both sides of the
    configured-room comparison are normalized to
    the lowercased bare JID (R-C3(ii)), mirroring ``_join_muc_rooms``: a room
    configured with a resource (``room@example.com/nick``) on a
    non-conference./muc. domain still matches its bare-JID recipients.
    """
    configured = _get_scoped_secret("XMPP_ALLOWED_ROOMS", "")
    rooms = set()
    for part in str(configured).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            rooms.add(str(JID(part).bare).lower())
        except Exception:
            rooms.add(part.lower())
    try:
        recipient_norm = str(JID(recipient_bare).bare).lower()
    except Exception:
        recipient_norm = recipient_bare.lower()
    if recipient_norm in rooms:
        return True
    try:
        domain = JID(recipient_bare).domain
    except Exception:
        return False
    return domain.split(".", 1)[0].lower() in ("conference", "muc")


async def _acquire_file_lock(lock_path: Path, timeout: float):
    """Acquire an exclusive cross-process ``flock`` on ``lock_path``.

    Polls non-blocking up to ``timeout`` seconds and returns an open file
    handle holding the lock, or ``None`` when the lock could not be taken in
    time. The lock is released on close or process exit. On non-POSIX
    interpreters (``fcntl`` unavailable, R-C5), logs a warning and returns
    ``None`` so the caller takes the ``lock_timeout`` fallback path instead
    of failing at import time.
    """
    if fcntl is None:
        logger.warning(
            "XMPP: fcntl indisponible sur cette plateforme ; verrou du store "
            "OMEMO autonome désactivé, repli lock_timeout (R-C5)"
        )
        return None
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    # Security hardening (PR #37 audit finding 5 / review finding 4): create
    # the lock file owner-only instead of open()'s 0666 & ~umask.
    fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        handle = os.fdopen(fd, "a+")
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    try:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return handle
            except OSError as exc:
                if exc.errno not in (
                    errno.EACCES,
                    errno.EAGAIN,
                    errno.EWOULDBLOCK,
                ):
                    raise
                if asyncio.get_running_loop().time() >= deadline:
                    handle.close()
                    return None
                await asyncio.sleep(0.1)
    except BaseException:
        try:
            handle.close()
        except Exception:
            pass
        raise


def _release_file_lock(handle) -> None:
    """Release and close a handle returned by ``_acquire_file_lock``."""
    if handle is None:
        return
    if fcntl is not None:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
    try:
        handle.close()
    except Exception:
        pass


def _standalone_register_omemo(client, storage_path: Path, allow_untrusted: bool):
    """Register HermesOMEMO on a standalone client and return the plugin instance."""
    register_plugin(_hermes_omemo_class(), name="xep_0384")
    # slixmpp_omemo loggers now exist: install the aesgcm redaction filter.
    _install_dependency_log_redaction()
    client.register_plugin(
        "xep_0384",
        pconfig={
            "allow_untrusted": allow_untrusted,
            "storage_path": str(storage_path),
        },
    )
    return client["xep_0384"]


def _tag_omemo_eme(stanza) -> None:
    """Tag an encrypted stanza with XEP-0380 EME OMEMO metadata (best effort)."""
    try:
        if hasattr(stanza, "xml"):
            ns_eme = "urn:xmpp:eme:0"
            eme_el = ET.Element("{" + ns_eme + "}encryption")
            eme_el.set("namespace", "eu.siacs.conversations.axolotl")
            eme_el.set("name", "OMEMO")
            stanza.xml.append(eme_el)
        else:
            stanza["eme"]["namespace"] = "eu.siacs.conversations.axolotl"
            stanza["eme"]["name"] = "OMEMO"
    except Exception:
        logger.debug("XMPP: failed to set EME namespace on standalone OMEMO stanza")


async def _standalone_omemo_final_save(omemo) -> None:
    """Flush and drain the standalone OMEMO store before releasing the flock.

    PR #37 security audit, blocking finding 1 (decision-23 §2): the flock must
    fence every store write, including a worker-thread write whose awaiting
    task was cancelled (the asyncio await is cancelled, not the OS write). The
    real ``JSONFileStorage`` exposes ``flush()`` (final save + drain) and
    ``drain_writes(timeout)``; ``drain_writes`` is joined in a worker thread so
    the join survives a cancellation of this teardown coroutine. If the drain
    times out, an explicit security error is logged; the write thread keeps
    running and that unfenced window is stated, never hidden.
    """
    timeout = _STANDALONE_OMEMO_TEARDOWN_TIMEOUT
    storage = getattr(omemo, "storage", None)
    if storage is None:
        return
    flush = getattr(storage, "flush", None)
    try:
        if callable(flush):
            await asyncio.wait_for(flush(), timeout=timeout)
        elif hasattr(storage, "_save"):
            await asyncio.wait_for(storage._save(), timeout=timeout)
    except asyncio.TimeoutError:
        logger.error(
            "XMPP: SECURITY standalone OMEMO store flush timed out after %.1fs; "
            "a store write may still be in flight while the lock is released",
            timeout,
        )
    except Exception as exc:
        logger.warning(
            "XMPP: standalone OMEMO final save failed: %s",
            _redact_aesgcm_urls(str(exc)),
        )
    drain = getattr(storage, "drain_writes", None)
    if callable(drain):
        try:
            drained = await asyncio.to_thread(drain, timeout)
        except Exception as exc:
            logger.error(
                "XMPP: SECURITY standalone OMEMO store drain failed: %s",
                _redact_aesgcm_urls(str(exc)),
            )
            drained = False
        if not drained:
            logger.error(
                "XMPP: SECURITY standalone OMEMO storage write thread did not "
                "join within %.1fs; a write may cross the store lock release",
                timeout,
            )


def _is_cancellable_task(value) -> bool:
    """True when ``value`` looks like an asyncio task/future handle."""
    return (
        value is not None
        and hasattr(value, "cancel")
        and hasattr(value, "done")
        and callable(getattr(value, "cancel", None))
    )


def _standalone_omemo_background_tasks(omemo) -> list:
    """Return the in-flight OMEMO plugin task handles exposed by ``omemo``.

    Security fix (PR #37 security audit, blocking finding 1 / decision-23 §2):
    slixmpp-omemo's ``XEP_0384.session_bind`` starts ``get_session_manager()``
    in a background task whose handle is kept in the private name-mangled
    ``__session_manager_task`` attribute while ``_prepare`` runs. Cancelling
    only the ``omemo_initialized`` waiter leaves that task writing the JSON
    store after the lock is released. ``session_manager_task``/``prepare_task``
    and the ``background_tasks`` iterable are documented seams for plugins and
    tests; duplicate handles are de-duplicated.
    """
    tasks = []
    candidates = [
        getattr(omemo, "_XEP_0384__session_manager_task", None),
        getattr(omemo, "session_manager_task", None),
        getattr(omemo, "prepare_task", None),
    ]
    extra = getattr(omemo, "background_tasks", None)
    if extra:
        try:
            candidates.extend(tuple(extra))
        except TypeError:
            pass
    for task in candidates:
        if _is_cancellable_task(task) and all(task is not seen for seen in tasks):
            tasks.append(task)
    return tasks


def _standalone_omemo_session_manager(omemo):
    """Locate the plugin's real ``omemo`` SessionManager without rebuilding it.

    slixmpp-omemo stores the manager in the name-mangled
    ``_XEP_0384__session_manager`` attribute once ``_prepare`` succeeded; the
    ``session_manager`` attribute is a documented seam for fakes/plugins.
    ``get_session_manager()`` is deliberately NOT called: it would spawn a new
    background build when no manager exists yet.
    """
    for attr in (
        "_XEP_0384__session_manager",
        "session_manager",
        "_session_manager",
    ):
        manager = getattr(omemo, attr, None)
        if manager is not None:
            return manager
    return None


def _standalone_omemo_nested_tasks(manager) -> list:
    """Return nested background task handles owned by a SessionManager.

    The omemo ``SessionManager`` starts its signed pre key rotation loop in
    ``_SessionManager__signed_pre_key_management_task`` (name-mangled) and
    exposes ``shutdown()``; oldmemo/twomemo variants and test fakes may expose
    other handles. Every task-like attribute value is collected as a fallback.
    """
    if manager is None:
        return []
    tasks = []
    candidates = []
    for attr in (
        "_SessionManager__signed_pre_key_management_task",
        "__signed_pre_key_management_task",
        "signed_pre_key_management_task",
        "_signed_pre_key_management_task",
        "background_tasks",
    ):
        value = getattr(manager, attr, None)
        if value is None:
            continue
        if _is_cancellable_task(value):
            candidates.append(value)
        else:
            try:
                candidates.extend(
                    item for item in tuple(value) if _is_cancellable_task(item)
                )
            except TypeError:
                pass
    try:
        for value in vars(manager).values():
            if _is_cancellable_task(value):
                candidates.append(value)
    except TypeError:
        pass
    for task in candidates:
        if all(task is not seen for seen in tasks):
            tasks.append(task)
    return tasks


def _standalone_omemo_leaked_rotation_tasks() -> list:
    """Find running signed pre key rotation tasks on the current event loop.

    When the init timeout cancels slixmpp-omemo's in-flight ``_prepare`` task
    after ``SessionManager.create`` already started the rotation loop (during
    ``ensure_data_consistency``), the manager instance is never published on
    the plugin, so the only remaining reference is the task itself. Matching
    on the coroutine name catches it so it cannot write the store later.
    """
    try:
        running = asyncio.all_tasks()
    except RuntimeError:
        return []
    try:
        current = asyncio.current_task()
    except RuntimeError:
        current = None
    found = []
    for task in running:
        if task is current or task.done():
            continue
        qualname = ""
        try:
            coro = task.get_coro()
            qualname = getattr(coro, "__qualname__", "") or ""
            if not qualname:
                code = getattr(coro, "cr_code", None)
                if code is not None:
                    qualname = code.co_name or ""
        except Exception:
            continue
        if "signed_pre_key" in qualname.lower():
            found.append(task)
    return found


async def _standalone_omemo_cancel_and_wait(tasks, timeout: float) -> None:
    """Cancel every task handle and await them with a bounded timeout."""
    if not tasks:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    pending = []
    for task in tasks:
        if task.done():
            continue
        try:
            get_loop = getattr(task, "get_loop", None)
            if callable(get_loop) and get_loop() is not loop:
                continue
        except Exception:
            pass
        try:
            task.cancel()
        except Exception:
            pass
        pending.append(task)
    if not pending:
        return
    try:
        await asyncio.wait_for(
            asyncio.gather(*pending, return_exceptions=True),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "XMPP: standalone OMEMO background task teardown timed out"
        )
    except Exception as exc:
        logger.warning(
            "XMPP: standalone OMEMO background task did not stop cleanly: %s",
            _redact_aesgcm_urls(str(exc)),
        )


async def _standalone_omemo_teardown(omemo) -> None:
    """Stop ALL OMEMO background work before releasing the store fence.

    decision-23 §2: the cross-process flock must fence EVERY store access,
    including the library's background signed pre key rotation loop. On every
    exit path (success, fallback, uncertain, init timeout, hard error) this:

    1. cancels and awaits the plugin-level prepare task (``_prepare``);
    2. shuts down the real ``SessionManager`` (published on the plugin once
       init succeeded, even though the prepare handle is then already None) via
       its ``shutdown()``/``stop()`` API, or cancels its nested task handles;
    3. cancels any signed pre key rotation task leaked by a cancelled
       ``_prepare`` that had already created the manager;
    4. always flushes the store AFTER quiescence (no early return), so the
       final save is serialized behind every pending storage save.
    """
    timeout = _STANDALONE_OMEMO_TEARDOWN_TIMEOUT

    plugin_tasks = _standalone_omemo_background_tasks(omemo)
    await _standalone_omemo_cancel_and_wait(plugin_tasks, timeout)

    manager = _standalone_omemo_session_manager(omemo)
    if manager is not None:
        shutdown = getattr(manager, "shutdown", None)
        if not callable(shutdown):
            shutdown = getattr(manager, "stop", None)
        if callable(shutdown):
            try:
                result = shutdown()
                if hasattr(result, "__await__"):
                    await asyncio.wait_for(result, timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "XMPP: standalone OMEMO session manager shutdown timed out"
                )
            except Exception as exc:
                logger.warning(
                    "XMPP: standalone OMEMO session manager shutdown failed: %s",
                    _redact_aesgcm_urls(str(exc)),
                )

    nested_tasks = _standalone_omemo_nested_tasks(manager)
    nested_tasks.extend(_standalone_omemo_leaked_rotation_tasks())
    await _standalone_omemo_cancel_and_wait(nested_tasks, timeout)

    # Always flush after quiescence — no early return: a pending storage save
    # queued on the JSONFileStorage save lock must complete while the flock
    # is still held (decision-23 §2).
    await _standalone_omemo_final_save(omemo)


def _standalone_tls_verified(client) -> bool:
    """Return True only when the standalone client's transport is TLS-protected.

    Security fix (PR #37 security audit, blocking finding 2): ``session_start``
    can fire without STARTTLS; sending anything then would travel cleartext
    while the result claims ``"tls-only"``. slixmpp's XMLStream exposes the
    TLS socket as ``client.socket`` (the ``ssl_object`` from the transport,
    xmlstream.py ``connection_made``) and via ``transport.get_extra_info``;
    an explicit ``ssl_object`` attribute (fake/test client seam) is honored
    first. Any exception or missing handle fails closed.
    """
    try:
        if getattr(client, "ssl_object", None) is not None:
            return True
    except Exception:
        return False
    transport = getattr(client, "transport", None)
    if transport is not None:
        try:
            if transport.get_extra_info("ssl_object") is not None:
                return True
        except Exception:
            pass
    sock = getattr(client, "socket", None)
    if sock is not None and isinstance(sock, ssl.SSLSocket):
        return True
    return False


def _classify_omemo_encrypt_error(exc: Exception) -> str:
    """Map an OMEMO encryption failure to a normalized fallback reason code."""
    try:
        from omemo.session_manager import NoEligibleDevices, StillUndecided
    except Exception:
        NoEligibleDevices = None  # type: ignore[assignment]
        StillUndecided = None  # type: ignore[assignment]
    if StillUndecided is not None and isinstance(exc, StillUndecided):
        return "untrusted_device"
    if NoEligibleDevices is not None and isinstance(exc, NoEligibleDevices):
        return "no_recipient_bundles"
    return "encrypt_failed"


def _classify_omemo_none_result(errors) -> str:
    """Pick a fallback reason when encrypt_message produced no encrypted stanza."""
    try:
        from omemo.session_manager import BundleDownloadFailed, BundleNotFound
    except Exception:
        return "no_recipient_bundles" if errors else "encrypt_failed"
    for error in errors or ():
        exc = getattr(error, "exception", error)
        if isinstance(exc, (BundleDownloadFailed, BundleNotFound)):
            return "no_recipient_bundles"
    return "encrypt_failed"


async def _standalone_send(
    pconfig,
    chat_id: str,
    message: str,
    *,
    thread_id=None,
    media_files=None,
    force_document=False,
) -> dict:
    """Send one message outside the gateway process (cron / CLI delivery).

    TASK-26 / decision-23: DM recipients get opportunistic OMEMO using a
    dedicated per-account store fenced by a cross-process ``flock``; a
    pre-send failure falls back to the TLS-only transport (explicitly labeled,
    never claimed as end-to-end encrypted). MUC rooms stay plaintext
    (decision-1) and are reported with the normalized code ``room_plaintext``
    (decision-25) — plaintext by policy, not a fallback — with an explicit
    policy log instead of the TLS-fallback WARNING. If the outcome is unknown
    after an encrypted stanza was handed to the wire, plaintext is NEVER
    resent (XEP-0384) and the result is reported as uncertain.
    """
    _install_dependency_log_redaction()
    extra = getattr(pconfig, "extra", {}) or {}
    user_jid = _get_scoped_secret("XMPP_USER_JID") or extra.get("user_jid", "")
    password = _get_scoped_secret("XMPP_PASSWORD") or extra.get("password", "")
    server = _get_scoped_secret("XMPP_SERVER") or extra.get("server", "")
    if not user_jid or not password:
        return {
            "success": False,
            "error": "XMPP_USER_JID and XMPP_PASSWORD must be configured",
        }

    omemo_enabled = _parse_bool(
        _get_scoped_secret("XMPP_OMEMO_ENABLED") or extra.get("omemo_enabled"),
        True,
    )
    # R-C4 (PR #37 targeted review): resolution order aligned on the gateway's
    # exactly (see self.omemo_allow_untrusted, ~line 619) — env
    # XMPP_OMEMO_ALLOW_UNTRUSTED -> env XMPP_OTR_ALLOW_UNTRUSTED ->
    # extra["omemo_allow_untrusted"] (default True per decision-23 §3). The
    # previous order consulted extra before XMPP_OTR_ALLOW_UNTRUSTED, so a
    # config-file true silently overrode an explicit env false; this is a
    # fail-closed direction change in the conflicting case.
    allow_untrusted = _parse_bool(
        _get_scoped_secret("XMPP_OMEMO_ALLOW_UNTRUSTED")
        or _get_scoped_secret("XMPP_OTR_ALLOW_UNTRUSTED")
        or extra.get("omemo_allow_untrusted"),
        True,
    )
    try:
        recipient = JID(chat_id)
        recipient_bare = str(recipient.bare)
    except Exception:
        recipient = None
        recipient_bare = chat_id

    is_room = _standalone_is_room(recipient_bare)
    fallback_reason = None
    if not omemo_enabled:
        logger.debug("XMPP: standalone send OMEMO disabled; TLS-only transport")
        fallback_reason = "omemo_disabled"
    elif is_room:
        # decision-25 (addendum to decision-23): a room recipient is plaintext
        # by policy (decision-1), not by fallback — report the dedicated
        # normalized code and log the policy explicitly; the TLS-fallback
        # WARNING below must NOT fire for this branch.
        logger.info(
            "XMPP: standalone send to MUC room %s: salon en clair par "
            "politique (decision-1), pas un repli",
            recipient_bare,
        )
        fallback_reason = "room_plaintext"

    lock_handle = None
    client = None
    omemo = None
    try:
        raw_port = (_get_scoped_secret("XMPP_PORT", "") or "").strip()
        try:
            port = int(raw_port) if raw_port else 5222
        except ValueError:
            port = 5222
        # decision-23: connect with a resource distinct from the live
        # gateway's /Hermes so the standalone session never evicts it.
        try:
            connect_jid = f"{JID(user_jid).bare}/standalone-{uuid.uuid4().hex[:12]}"
        except Exception:
            connect_jid = f"{user_jid}/standalone-{uuid.uuid4().hex[:12]}"
        client = ClientXMPP(connect_jid, password)
        client.use_message_ids = True
        session_started = asyncio.Event()
        client.add_event_handler("session_start", lambda _: session_started.set())

        omemo = None
        omemo_ready = asyncio.Event()
        if fallback_reason is None:
            if not _omemo_available():
                fallback_reason = "omemo_unavailable"
            else:
                store_path = _standalone_omemo_store_path(user_jid)
                lock_handle = await _acquire_file_lock(
                    Path(str(store_path) + ".lock"),
                    _STANDALONE_OMEMO_LOCK_TIMEOUT,
                )
                if lock_handle is None:
                    fallback_reason = "lock_timeout"
                else:
                    try:
                        _ensure_private_file(store_path)
                        omemo = _standalone_register_omemo(
                            client, store_path, allow_untrusted
                        )
                        if omemo is None:
                            raise RuntimeError("OMEMO plugin registration failed")
                        client.add_event_handler(
                            "omemo_initialized", lambda _: omemo_ready.set()
                        )
                    except Exception as exc:
                        logger.warning(
                            "XMPP: failed to initialize OMEMO for standalone "
                            "send to %s: %s",
                            recipient_bare,
                            exc,
                        )
                        omemo = None
                        fallback_reason = "init_failed"

        client.connect(host=server or None, port=port)
        await asyncio.wait_for(session_started.wait(), timeout=30.0)

        # Security fix (PR #37 security audit, blocking finding 2): never send
        # ANY stanza (encrypted or fallback) unless the transport is really
        # TLS-protected. The accepted TLS-only fallback applies only on a
        # verified TLS transport; an unverified session is disconnected without
        # sending anything (distinct from the OMEMO fallback).
        if not _standalone_tls_verified(client):
            logger.error(
                "XMPP: standalone send to %s aborted: TLS (STARTTLS) not "
                "negotiated; refusing to send unverified transport",
                recipient_bare,
            )
            return {
                "success": False,
                "error": (
                    "XMPP standalone send failed: TLS (STARTTLS) not "
                    "negotiated; refusing to send unverified transport"
                ),
            }

        if fallback_reason is None and omemo is not None:
            try:
                await asyncio.wait_for(
                    omemo_ready.wait(), timeout=_STANDALONE_OMEMO_INIT_TIMEOUT
                )
            except Exception as exc:
                logger.warning(
                    "XMPP: OMEMO did not initialize for standalone send to %s: %s",
                    recipient_bare,
                    exc,
                )
                fallback_reason = "init_failed"

        msg = client.make_message(
            mto=recipient if recipient is not None else JID(chat_id),
            mtype="chat",
        )
        msg["id"] = client.new_id()
        msg["body"] = message

        encrypted = None
        if fallback_reason is None and omemo is not None:
            errors = ()
            try:
                msg.set_to(recipient)
                msg.set_from(client.boundjid)
                encrypted, errors = await omemo.encrypt_message(
                    msg,
                    recipient_jids={recipient},
                    identifier=str(recipient.bare),
                )
            except Exception as exc:
                logger.warning(
                    "XMPP: OMEMO encryption failed for standalone send to %s: %s",
                    recipient_bare,
                    exc,
                )
                encrypted = None
                fallback_reason = _classify_omemo_encrypt_error(exc)
            if encrypted is None and fallback_reason is None:
                fallback_reason = _classify_omemo_none_result(errors)

        if encrypted is not None:
            _tag_omemo_eme(encrypted)
            try:
                encrypted.send()
            except Exception as exc:
                logger.warning(
                    "XMPP: standalone OMEMO send to %s result uncertain after "
                    "encrypted stanza handoff; NOT resending plaintext: %s",
                    recipient_bare,
                    exc,
                )
                # Security fix (PR #37 targeted review, blocking finding):
                # encrypt_message() may have persisted new key material through
                # JSONFileStorage — re-assert 0o600 on the standalone store
                # before this exit path (decision-23 §1).
                _ensure_private_file(_standalone_omemo_store_path(user_jid))
                return {
                    "success": False,
                    "encryption": "omemo",
                    "uncertain": True,
                    "error": (
                        "XMPP standalone send result uncertain after OMEMO "
                        "encryption; message may have been delivered encrypted"
                    ),
                }
            await _standalone_omemo_final_save(omemo)
            _ensure_private_file(_standalone_omemo_store_path(user_jid))
            return {"success": True, "encryption": "omemo"}

        if fallback_reason is None:
            fallback_reason = "encrypt_failed"
        if fallback_reason != "room_plaintext":
            # decision-25: the TLS-fallback WARNING must not fire for a room
            # recipient — plaintext there is policy (decision-1), not a
            # fallback; the policy log above already states it explicitly.
            logger.warning(
                "XMPP: repli transport TLS seul, pas de chiffrement de bout en "
                "bout pour l'envoi autonome vers %s (raison: %s)",
                recipient_bare,
                fallback_reason,
            )
        # Security fix (PR #37 targeted review, blocking finding): when OMEMO
        # was initialized, its store may hold newly persisted key material —
        # re-assert 0o600 before this exit path (decision-23 §1).
        if omemo is not None:
            _ensure_private_file(_standalone_omemo_store_path(user_jid))
        msg.send()
        return {
            "success": True,
            "encryption": "tls-only",
            "fallback_reason": fallback_reason,
        }
    except Exception as e:
        return {
            "success": False,
            "error": (
                "XMPP standalone send failed: "
                f"{_redact_aesgcm_urls(str(e))}"
            ),
        }
    finally:
        # Security fix (PR #37 security audit, blocking finding 1 /
        # decision-23 §2): teardown OMEMO background work BEFORE disconnect
        # and BEFORE releasing the flock, so no store write can happen after
        # the fence is dropped. All exit paths (success, fallback, uncertain,
        # init timeout, hard error) go through this finally block.
        try:
            if omemo is not None:
                await _standalone_omemo_teardown(omemo)
        except Exception as exc:
            logger.warning(
                "XMPP: standalone OMEMO teardown failed: %s",
                _redact_aesgcm_urls(str(exc)),
            )
        finally:
            if client:
                try:
                    await client.disconnect(wait=True)
                except Exception:
                    pass
            _release_file_lock(lock_handle)


_XMPP_YAML_KEYS = (
    "user_jid",
    "password",
    "server",
    "port",
    "omemo_enabled",
    "omemo_allow_untrusted",
    "home_channel",
    "allowed_users",
    "allow_all_users",
)


def _apply_yaml_config(yaml_cfg: dict, platform_cfg: dict) -> Optional[dict]:
    seeded = {k: platform_cfg[k] for k in _XMPP_YAML_KEYS if k in platform_cfg}
    # Bridge the allowlist / allow-all config keys to the env vars the gateway
    # authorization layer reads (XMPP_ALLOWED_USERS / XMPP_ALLOW_ALL_USERS), so
    # config.yaml is the source of truth for access control. Env vars win when
    # already set (env > YAML precedence). The shared setter skips the env write
    # under a secondary multiplex profile's scope so one profile's allowlist
    # never pins another's process-wide (first-writer-wins poisoning, #80099);
    # the values are still seeded into ``extra`` above so each profile reads its
    # own through the scoped getter.
    set_env = yaml_env_setter()
    if "allow_all_users" in platform_cfg:
        set_env("XMPP_ALLOW_ALL_USERS", str(platform_cfg["allow_all_users"]).lower())
    if "allowed_users" in platform_cfg:
        set_env("XMPP_ALLOWED_USERS", str(platform_cfg["allowed_users"]))
    return seeded if seeded else None


def register(ctx):
    ctx.register_platform(
        name="xmpp",
        label="XMPP",
        adapter_factory=lambda cfg: XMPPAdapter(cfg),
        check_fn=check_requirements,
        validate_config=validate_config,
        is_connected=is_configured,
        required_env=["XMPP_USER_JID", "XMPP_PASSWORD"],
        install_hint="Talk to Hermes over XMPP",
        setup_fn=interactive_setup,
        env_enablement_fn=_env_enablement,
        apply_yaml_config_fn=_apply_yaml_config,
        cron_deliver_env_var="XMPP_HOME_CHANNEL",
        standalone_sender_fn=_standalone_send,
        allowed_users_env="XMPP_ALLOWED_USERS",
        allow_all_env="XMPP_ALLOW_ALL_USERS",
        group_allowed_chats_env="XMPP_ALLOWED_ROOMS",
        allow_bots_env="XMPP_ALLOW_BOTS",
        max_message_length=2000,
        display_overrides={"tool_progress_grouping": "separate"},
        emoji="💬",
        pii_safe=False,
        allow_update_command=True,
        platform_hint=(
            "You are chatting via XMPP. Use plain text responses. "
            "XMPP does not render markdown reliably."
        ),
    )
