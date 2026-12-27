> **Canonical repository:** https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin — the GitHub mirror is read-only (synced automatically). Please open issues and PRs on the canonical repo; external GitHub PRs are reviewed and integrated on the canonical Gitea, never merged on the mirror.
>
> Language: [French](README.fr.md)

# Hermes XMPP Platform Plugin

![Version](https://img.shields.io/badge/version-2.2.1-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

XMPP gateway adapter for [Hermes Agent](https://github.com/NousResearch/hermes-agent). Connects the agent to an XMPP server, routes messages, supports inbound/outbound media, OMEMO end-to-end encryption by default for direct messages (DMs), and voice/audio messages via the Hermes core TTS/STT configuration. (MUC rooms are plaintext by default unless `XMPP_ROOM_OMEMO=true`, and standalone sends through the plugin's standalone sender are not OMEMO-encrypted by the plugin — see the OMEMO section.)

This repository IS a Hermes plugin: the plugin manifest (`plugin.yaml`), the adapter, and its dependencies live at the repository root, so Hermes installs and updates it with its own plugin commands. No checkout to maintain and nothing to run by hand.

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Upgrading](#upgrading)
- [Configuration](#configuration)
- [OMEMO End-to-End Encryption](#omemo-end-to-end-encryption)
- [MUC Rooms (multi-agent salons)](#muc-rooms-multi-agent-salons)
- [Voice and Audio](#voice-and-audio)
- [Avatar](#avatar)
- [Read Receipts (Chat Markers)](#read-receipts-chat-markers)
- [Threaded Replies (XEP-0461)](#threaded-replies-xep-0461)
- [Inbound Images and Files](#inbound-images-and-files)
- [Typing Indicator](#typing-indicator)
- [Streaming Behavior](#streaming-behavior)
- [Uninstallation](#uninstallation)
- [Development](#development)
- [License](#license)

## Features

- OMEMO-encrypted messaging (default in direct messages/DMs; genuine plaintext remains allowed. MUC rooms are plaintext by default unless `XMPP_ROOM_OMEMO=true`)
- XEP-0085 typing indicators
- XEP-0333 read receipts / chat markers
- XEP-0444 message reactions (👀 while processing, ✅/❌ on completion)
- XEP-0424 message retraction (delete a previously sent message; DMs only)
- XEP-0461 threaded replies (inbound reply context + outbound reply threading)
- XEP-0066 / XEP-0363 inbound images, files, and voice messages
- `aesgcm://` OMEMO media sharing decryption
- XEP-0084 avatar publishing
- Outgoing voice/audio messages via Hermes core TTS
- Inbound voice-message transcription via Hermes core STT

## Requirements

- Python 3.10+
- A running [Hermes Agent](https://github.com/NousResearch/hermes-agent) installation
- An XMPP account for the bot

## Installation

Installation is three steps: install the plugin, run post-install, then restart the gateway.

### 1. Install the plugin

```bash
hermes plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --enable
hermes plugins enable xmpp-platform   # only if you installed without --enable
```

The installer clones the repository into a temporary directory, copies the plugin into your Hermes home (`~/.hermes/plugins/xmpp-platform/`), runs its security scan, and removes the temporary clone. You never keep a working copy of this repository.

### 2. Run post-install

```bash
python3 ~/.hermes/plugins/xmpp-platform/post_install.py
```

`post_install.py` completes what the core installer intentionally leaves alone: it prompts for an optional bot avatar path and writes `XMPP_AVATAR_PATH` to `~/.hermes/.env`.

The tool-progress grouping (one message per tool call) is declared by the plugin itself via `display_overrides={"tool_progress_grouping": "separate"}` in `register_platform`, so no `config.yaml` write is needed. Everything else is handled natively by `hermes plugins install` (credentials and Python dependencies) or by Hermes core (access control via the allowlist env var or DM pairing codes).

It is safe to re-run: an existing avatar is preserved.

### 3. Restart the gateway

```bash
hermes gateway restart
```

### Installing into a specific profile

Hermes profiles are independent. Install into the profile you want the bot in, running post-install against that profile before restarting:

```bash
hermes -p my-bot plugins install https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin --enable
python3 ~/.hermes/plugins/xmpp-platform/post_install.py --profile my-bot
hermes -p my-bot gateway restart
```

Post-install reads the active profile's config and `.env`; pass `--profile my-bot` (or `--hermes-home`) if you want it explicit.

When there is no terminal, post-install skips the optional avatar prompt silently (keeping any existing avatar), so the same command works for headless installs with no extra flag.

## Upgrading

```bash
hermes plugins update xmpp-platform
hermes gateway restart
```

That is the whole upgrade. `hermes plugins update` pulls the latest revision from this repository into your Hermes plugin directory, refreshes the installed files, and re-runs the security scan; the gateway restart loads the new code. Check what you are running with:

```bash
hermes plugins list
```

Because this repository is a plugin root, upgrades work natively.

Nothing in your configuration is touched by an upgrade. Settings live in `config.yaml` and credentials in `.env`, both outside the plugin directory, so upgrades never ask you to re-enter anything.

## Configuration

The plugin needs no `platforms.xmpp` block in `config.yaml` by default. OMEMO is enabled in the adapter (no config key required), the platform self-enables from your credentials (enablement is environment-driven), and `allow_all_users` defaults to deny-all (off). The tool-progress display default is declared by the plugin itself (`display_overrides` in `register_platform`); override it in `config.yaml` only if you want a different value. If you add the block below, merge it into the existing root `display:` structure — never create a second root-level `display:` block (duplicate keys can silently override each other; see the full warning in the notifications section below):

```yaml
display:
  platforms:
    xmpp:
      tool_progress_grouping: separate
```

If you want an explicit `platforms.xmpp` block, its supported keys are `user_jid`, `password`, `server`, `port`, `omemo_enabled`, `omemo_allow_untrusted`, `home_channel`, `allowed_users`, and `allow_all_users` (the adapter's `_XMPP_YAML_KEYS`), though the OMEMO and access-control settings are normally set with the `.env` variables below instead.

All install-specific settings (credentials, allowlist, home channel, avatar path) are stored in your Hermes `.env` file:

```bash
# ~/.hermes/.env
XMPP_USER_JID="hermes@example.com"
XMPP_PASSWORD="hermes-password"
XMPP_ALLOWED_USERS="you@example.com,friend@example.net"
XMPP_HOME_CHANNEL="you@example.com"
XMPP_AVATAR_PATH="/path/to/avatar.png"
```

### Reducing XMPP notifications (native Hermes Agent v1.0.8 configuration)

The block below is **native Hermes Agent v1.0.8 configuration**, to be merged directly into your `config.yaml`: it is neither a new plugin key nor a code change. `display.platforms.xmpp` applies to XMPP only and overrides the global (or plugin) display values for this platform. **Merge these keys into the existing `display` structure of your `config.yaml` (and into `platforms.xmpp` if that structure already exists): never add a second root-level `display:` block**, because duplicate keys can silently override each other.

```yaml
display:
  platforms:
    xmpp:
      tool_progress: "off"
      show_reasoning: false
      thinking_progress: false
      interim_assistant_messages: false
```

What each key means:

- `tool_progress: "off"` disables tool-progress messages; the quotes around `off` make the value explicit: a bare `off` is parsed as the boolean `false`, which Hermes maps back to `off`; the quoted form is explicit and immune to YAML 1.1 parsers.
- `show_reasoning: false` and `thinking_progress: false` hide the reasoning and thinking progress respectively.
- `interim_assistant_messages: false` removes interim assistant messages: only the final response of the turn is kept, apart from the long-task reminders described below. (Hermes v1.0.8 defaults `interim_assistant_messages` and `long_running_notifications` to `true` globally, with per-platform overrides possible.)

The plugin's own default, `tool_progress_grouping: separate`, is **preserved**: when tool progress is enabled, the plugin declares `display_overrides={"tool_progress_grouping": "separate"}` in `register_platform`, which produces one message per tool call, because XEP-0308 message correction is a full one-shot replacement of an already-sent message, not a way to continuously edit a growing, unsent bubble. No change to this default is included.

`long_running_notifications` stays **outside** the base block. If you also do not want "long task in progress" reminders, add only this key in the **same** `display.platforms.xmpp` structure:

```yaml
long_running_notifications: false
```

The base block leaves those long-task reminders **enabled by default**.

**Real-world validation procedure (written, not yet executed — proof pending).** Back up your `config.yaml`, then run the same short multi-tool query **before** applying the block and count the notifications received on your phone; then apply/merge the block, restart the Hermes gateway, repeat the same query, and compare. Check that only one final response message arrives per turn, with no tool-progress, reasoning, or interim messages. Then test a long task and an approval request, keeping another platform as a control. Record the date, the Hermes version, the configuration excerpt, and the notification evidence. **This real-world validation has not been performed yet; the proof is pending** — no live validation is claimed here.

Official v1.0.8 sources: [gateway/display_config.py](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/gateway/display_config.py), [gateway/run_turn.py](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/gateway/run_turn.py), [cli-config.yaml.example](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/cli-config.yaml.example), and the [official messaging guide](https://raw.githubusercontent.com/NousResearch/hermes-agent/v1.0.8/apps/docs/content/en/user-guide/messaging/index.md). Editing `config.yaml` directly is an accepted practice and is read at runtime.

### Environment variables

| Variable | Purpose |
|---|---|
| `XMPP_USER_JID` | Bot XMPP address |
| `XMPP_PASSWORD` | Bot account password |
| `XMPP_ALLOWED_USERS` | Comma-separated JIDs allowed to message the bot (default: none, deny all) |
| `XMPP_ALLOW_ALL_USERS` | Allow any user to message the bot (default: false) |
| `XMPP_SERVER` | Server hostname override (default: the JID domain) |
| `XMPP_PORT` | Server port (default: 5222) |
| `XMPP_OMEMO_ENABLED` | Enable OMEMO (default: true) |
| `XMPP_OMEMO_ALLOW_UNTRUSTED` | Auto-trust new OMEMO devices (default: true). Legacy alias: `XMPP_OTR_ALLOW_UNTRUSTED` is still read as a fallback |
| `XMPP_AVATAR_PATH` | Path to an avatar image (optional) |
| `XMPP_HOME_CHANNEL` | Default JID for cron / notifications. Set with `/sethome` in a chat with the bot, or in `.env` yourself. |
| `XMPP_ALLOW_PRIVATE_DOWNLOADS` | Allow inbound media to be fetched from private/link-local/loopback addresses (default: false). Set `true` only if your XMPP upload service is self-hosted on a private network. |
| `XMPP_ALLOWED_ROOMS` | Comma-separated room JIDs the bot joins at connect (default: none) |
| `XMPP_MUC_NICK` | Nickname the bot uses in MUC rooms (default: `hermes`) |
| `XMPP_MUC_JOIN_TIMEOUT` | Per-room MUC join timeout in seconds (float, default: 300); an invalid value logs a warning and falls back to 300 (worst case ~2x per room, see MUC section). Supported by the adapter even though `plugin.yaml` does not list it |
| `XMPP_ALLOW_BOTS` | In rooms, answer every message instead of only mentions (default: mentions only; set `all` to answer everything in a room) |
| `XMPP_ROOM_OMEMO` | Enable OMEMO in MUC rooms, fail-closed (default: false, rooms are plaintext) |
| `XMPP_REACTIONS` | Send XEP-0444 message reactions while a message is processed (👀 on start, ✅/❌ on completion; default: true). On a genuinely plaintext/known-clear target, the body-less reaction is sent in plaintext as usual. On a **protected or unknown target without complete action protection**, the reaction is refused fail-closed: no stanza is sent, a `WARNING`/`INFO` entry is written to the client software log (no network notice), no state changes occur, and the session/reception of following messages is unaffected. Target id per XEP-0444 §4.2: in rooms the room-assigned XEP-0359 stanza-id (no reaction is sent at all when the room assigned none), in DMs the origin-id with the stanza id as fallback. A reaction to a private room message is sent as a chat stanza to the occupant's full JID, never as public groupchat. Inbound body-less reaction / chat-state stanzas never change the OMEMO state of a conversation |
| `XMPP_STATUS_MODE` | Treatment of status (paraverbal) messages: `normal` (default — unchanged behavior), `me` (XEP-0245 /me actions) or `masked` (not sent at all). Values are case-sensitive. See [Status messages](#status-messages-xmpp_status_mode) |

> **Home channel note:** cron delivery and restart notifications need a home target. It is not seeded automatically. Use `/sethome` in a chat with the bot, or set `XMPP_HOME_CHANNEL` in `.env` yourself. `/sethome` records the home channel in `config.yaml` (core Hermes behavior for every platform); the `.env` value is what the env fallback reads.

> **Security note:** without `XMPP_ALLOWED_USERS` and without `allow_all_users`, the bot denies every sender until you approve them. Approve a new user by DMing the bot from an unapproved account and running `hermes pairing approve <code>` on the host, or set `XMPP_ALLOWED_USERS` in `.env`.

#### Status messages (`XMPP_STATUS_MODE`)

`XMPP_STATUS_MODE` is declared in `plugin.yaml` (`optional_env`); set it like any other plugin variable, as an environment variable or a scoped secret in `.env`. It controls how **status messages** (paraverbal messages that are not the real answer) are treated, with three modes whose literal values are **case-sensitive**:

- `normal` (default): current behavior strictly unchanged — status messages are sent as ordinary text messages.
- `me`: class-A status messages are rendered as XEP-0245 "/me" actions.
- `masked`: class-A status messages are not sent at all.

If the variable is unset or empty, the mode is `normal`. Any other value falls back to `normal` with a `WARNING` in the log. Values are **case-sensitive**: `ME` or `MASKED` also fall back to `normal` + `WARNING`.

**What "class-A status messages" means:** tool progress, memory/Hindsight reminders, context compression notices, background notices, provider fallback, and lifecycle/session notices. **Real answers are never affected in any mode**, and action-required messages (approvals, clarifications) are always sent too.

**Accepted-risk exclusion:** the "still working" heartbeat fallback and the "stuck" warning are rendered as **normal text in all modes** (never /me, never dropped), because they carry the core's `_interim_send` flag. This is revisable if the core ever stamps a public role flag.

**Mode `me` details:**

- The `/me ` prefix is at the very start of the body; **only the first chunk** carries it (a status longer than ~1996 characters renders as an action followed by plain-text continuations).
- Applies in DMs and MUC rooms alike.
- Clients that do not support XEP-0245 display the literal `/me ` prefix (MUC messages are plaintext by default).
- A class-A body already starting with `/me ` gets a double prefix (accepted risk).
- Unflagged messages starting with punctuation (e.g. `/help`) may be classified as status (accepted risk). This also applies in `masked` mode, where such a message is dropped instead of sent.

**Mode `masked` details:**

- Class-A statuses are not emitted; real answers and action-required messages (approvals, clarifications) are always sent. This applies in DMs and MUC rooms alike.
- A dropped status returns success (no error notice to the user).
- Known limits: the mode is read on each send — a mid-conversation change does not retract already-sent statuses, and message edits are not mode-gated; core delivery metrics count dropped statuses as deliveries (cosmetic).

**Recommendation:** leave the variable unset (`normal`) unless you want the /me rendering or the silence.

## OMEMO End-to-End Encryption

OMEMO (XEP-0384) is enabled by default. When OMEMO is used between the bot and a supporting XMPP client, message bodies are end-to-end encrypted; genuinely plaintext messages remain allowed.

OMEMO is a **preference, not an obligation**. The plugin does not force STARTTLS or direct TLS: transport encryption depends on your server and connection configuration, and without OMEMO and without transport encryption, messages travel in cleartext. OMEMO adds end-to-end encryption on top of whatever transport protection applies.

The standalone send path (`_standalone_send`, used for sends outside a live agent session) does not initialize OMEMO: bodies sent on this path are not OMEMO/end-to-end encrypted by the plugin, and their transport protection likewise depends on the server/connection configuration.

### Protection scope and known limitation

The defensive changes focus on known anchored operations: reply quotations are validated and redacted, protected or unknown anchored response bodies are not sent clear, and edits, retractions, and reactions require full action protection for protected or unknown targets. Known-clear targets remain eligible for genuinely plaintext replies and actions where already supported.

Security signaling follows two precise scopes. On genuinely plaintext/known-clear targets, body-less XEP-0444 reactions, XEP-0333 chat markers/chat-state notifications, and XEP-0424 retractions are sent in plaintext as usual. On protected or unknown targets without complete protection, edit/reaction/retraction actions are refused fail-closed: no stanza is sent, no local state change is made, `WARNING`/`INFO` entries are written to the client software log only (never a network notice). Protected or unknown message bodies are never sent clear.

Hermes does not reliably pass provenance for outputs with an absent or vacant anchor, for some streaming, voice, media, or tool flows, and for persisted or redirected turns. There is no guarantee for unanchored or cross-chat output; dropping a link or quotation does not by itself make an answer secure. Returning to a genuinely clear DM remains allowed and does not create a sticky OMEMO lock. Refusals are recorded only as `WARNING`/`INFO` client software log entries, never as network notices.

### Trust model

By default the bot uses **Blind Trust Before Verification (BTBV)**: new OMEMO devices are automatically trusted so the bot can reply immediately. This is appropriate for a personal bot where you control both endpoints.

To require manual trust before replying to a new device, set `XMPP_OMEMO_ALLOW_UNTRUSTED=false` in `.env`. With manual trust, the bot logs a warning and replies to untrusted devices fail until you approve the device from your XMPP client.

### Key storage

OMEMO identity keys, sessions, device bundles, and trust decisions are stored in a single JSON file created automatically at `~/.hermes/plugin-data/xmpp-platform/omemo.json`. Older installs used `~/.hermes/sessions/omemo.json`; on first run the adapter copies that legacy file to the new location, and the legacy file remains in place.

### Disabling OMEMO

Set `XMPP_OMEMO_ENABLED=false` in `.env`. The adapter then uses plain-text XMPP messages and keeps working with clients that do not support OMEMO.

### Standalone sends (cron / CLI / out-of-process deliveries)

Messages sent outside the live gateway process (`hermes send` and other out-of-process deliveries) use a dedicated standalone send path with its own XMPP connection and its own OMEMO device per account. This path was delivered by PR #37 and tracked in ticket #28 (issues/28). It returns an explicit result contract: `success`, `encryption` (`omemo` or `tls-only`), `fallback_reason` (normalized code), and an `uncertain` flag when an encrypted send's outcome is unknown.

- **Opportunistic OMEMO for DMs.** When OMEMO is enabled and the recipient has published device bundles, the message is end-to-end encrypted and reported as `encryption: "omemo"`.
- **TLS-transport-only fallback.** If encryption fails *before* sending (OMEMO disabled, unavailable, lock timeout, init or encryption failure), the message goes out on the TLS transport only, explicitly logged as a TLS-only fallback, and reported as `encryption: "tls-only"` with a `fallback_reason` — it is never presented as OMEMO success.
- **Rooms are plaintext by policy.** Standalone sends to a MUC room are always plaintext (decision-1) and reported with the normalized code `room_plaintext` — plaintext by policy, not by fallback.
- **XEP-0384 rule.** When an encrypted send's result is unknown after the stanza was handed to the wire, the message is **never retransmitted in plaintext**; the result is reported with `uncertain: true`.

Each XMPP account gets its own persistent OMEMO device for standalone sends: a dedicated store file `omemo-standalone-<sha256(bare JID)[:16]>.json` under `plugin-data/xmpp-platform/`, kept at mode `0600` and fenced by a cross-process `flock` on a distinct `.lock` file. This store is fully separate from the gateway's `omemo.json`, and the standalone connection uses a distinct resource (`standalone-<12 hex chars>`) so it never evicts the live gateway's `/Hermes` session. Trust resolution for standalone sends follows the same order as the gateway: env `XMPP_OMEMO_ALLOW_UNTRUSTED` → env `XMPP_OTR_ALLOW_UNTRUSTED` → config extra `omemo_allow_untrusted` (default true).

> **Known limitation:** `XMPP_ROOM_OMEMO` is **not honored** by the standalone path. Even with the gateway opt-in `XMPP_ROOM_OMEMO=true`, standalone sends to a room are always plaintext by policy (decision-1). Honoring the opt-in in the standalone path is tracked as follow-up work.

> **POSIX note:** the standalone path uses `fcntl` for its cross-process lock. On non-POSIX platforms the module still imports and the lock degrades gracefully to a bounded `lock_timeout` fallback (logged).

## MUC Rooms (multi-agent salons)

The bot can join multi-user chat rooms (XEP-0045) so several agents (or several humans) can share one salon. Set the room JIDs at connect time:

```bash
# ~/.hermes/.env
XMPP_ALLOWED_ROOMS="lounge@conference.example.com, bots@conference.example.com"
XMPP_MUC_NICK="hermes"            # optional, this is the default
```

Each room join is awaited with a per-room timeout of `XMPP_MUC_JOIN_TIMEOUT` seconds (float, default: 300); an invalid value logs a warning and falls back to 300. Caveat: slixmpp's internal `_await_join` applies this timeout twice per room (self-presence wait, then subject wait), so a single room can block for up to ~2x the configured timeout.

In rooms the bot only answers when mentioned (`@hermes`, case-insensitive); set `XMPP_ALLOW_BOTS=all` to make it answer every message in a room. Its own messages are filtered out and the mention gate prevents bot-to-bot loops. Outbound room messages are sent as `groupchat` stanzas (`chat_type=group`), and incoming ones are deduplicated by `room|nick|stanza-id`.

### OMEMO in rooms

Rooms are **plaintext by default**: the first time the bot sends a plaintext message to a room it writes one warning to the local client software log only (not at join) — no stanza is posted to the room and other occupants are not notified — then stays quiet. Set `XMPP_ROOM_OMEMO=true` to opt into OMEMO in rooms with fail-closed behavior — if encryption fails, nothing is sent in plaintext. Direct messages follow the same target-scoped policy: protected or unknown anchored response bodies are never sent clear, while genuinely plaintext DMs remain allowed and a return to clear is not a sticky OMEMO lock.

Edits (XEP-0308), retractions (XEP-0424), and reactions (XEP-0444) are checked against the exact target message, including after a correction. A protected or unknown target is not sent without full action protection; the installed legacy library protects the message body, not action metadata. If full protection is unavailable, the action is refused fail-closed: no stanza is sent, no local change is made, and a `WARNING`/`INFO` entry is written only to the client software log (no network notice). Genuinely clear targets remain eligible where already supported. Retraction is **DM-only** for now: a room retraction must reference the room-assigned XEP-0359 `<stanza-id>` (XEP-0424 §5.1), which the adapter does not track for its own outbound stanzas yet, so room retractions are refused (fastfinge@c04530e guard).

Known limitation: a XEP-0453 `<reference type="mention">` without the `@nick` text in the body is not detected — only messages that literally contain `@nick` count as mentions.

## Voice and Audio

Voice replies and transcription use the Hermes core TTS/STT configuration; the plugin adds no TTS/STT configuration defaults of its own. Per the official Hermes v1.0.8 sources, the core defaults are `voice.auto_tts: false`, `voice.auto_tts_mode: "all"`, and `stt.enabled: true`, with per-chat `/voice off|on|tts` overrides available.

With the default configuration, an inbound voice message is transcribed using Hermes core STT (`faster-whisper`) and receives **both** the full text response **and** an adapter-level TTS voice reply; text messages receive text-only replies. This adapter-level voice reply to voice input is independent of the global `voice.auto_tts` setting and is not disabled by its default `false`.

`voice.auto_tts: false` (the default) controls automatic TTS for replies generally: with this setting, only voice input gets a voice reply. If you set `voice.auto_tts` to `true`, **every** reply (voice or text input, per `voice.auto_tts_mode: "all"`) is sent as a TTS voice message in addition to the text response.

Change the STT model or TTS provider by editing the corresponding blocks in `~/.hermes/config.yaml`.

## Avatar

The adapter publishes a bot avatar using XEP-0084 (User Avatar) and XEP-0153 (vCard-based Avatars). Most XMPP clients show this as the bot's profile picture.

Provide a PNG or JPEG; the adapter crops to a centered square, resizes to 256x256 with LANCZOS, converts to PNG, and publishes through both PEP (XEP-0084) and vCard (XEP-0153) for maximum client compatibility. Avatars whose base64 encoding exceeds 200 KiB are skipped entirely: publishing them would exceed the server's stanza size limit and close the stream. `post_install.py` prompts for it and stores it as `XMPP_AVATAR_PATH` in `.env` (or set it there yourself):

```bash
# ~/.hermes/.env
XMPP_AVATAR_PATH="/path/to/avatar.png"
```

On connect the adapter checks the server's current avatar and only publishes when it is missing or different, so restarting the gateway does not re-publish an unchanged avatar (or re-announce presence). Change the file and restart the gateway to update it.

## Read Receipts (Chat Markers)

The adapter supports XEP-0333 Chat Markers. When the bot receives a markable message, it sends a `displayed` marker, which gives you the second checkmark in clients such as Conversations.

## Threaded Replies (XEP-0461)

The adapter supports XEP-0461 message replies (threaded replies), ported from the fastfinge lineage:

- **Inbound:** when a message carries a `<reply/>` element, the adapter extracts the replied-to message id (`reply_to_message_id`, the `<reply/>` id attribute) and the quoted text of the replied-to message onto the Hermes `MessageEvent` (`reply_to_text`), so the gateway can inject the reply context into the prompt. The replied-to id is extracted from the **decrypted stanza when the message was OMEMO-encrypted and decryption succeeded**, and from the **wire stanza otherwise**; a stanza whose decryption fails is dropped entirely (no event is dispatched). Quoted text comes **only from genuinely plaintext stanzas (no OMEMO payload)**: slixmpp-omemo's `decrypt_message()` returns a copy of the wire stanza with the body replaced by the plaintext, so the wire `<reply/>`/`<fallback/>` metadata is retained **unauthenticated** on the decrypted stanza — on any stanza carrying an OMEMO payload the quote is omitted (`reply_to_text` stays None) whatever the sending device's trust level (decryption success + TRUSTED is not sufficient), while the replied-to id is kept, an id not being content. `reply_to_text` is the **raw XEP-0428 fallback region of the source body, untrimmed** — including the `> ` quote prefixes and any nickname header (e.g. `> Bob:\n> original question\n`) — sliced as `body[start:end]` from the **same validated span used by the overlap check below** (one set of bounds for both extraction and overlap check), and None when the sender included no XEP-0428 fallback (the raw body — the reply's own text — is deliberately not used). The span bounds are **validated against the source body**: `start` and `end` must each be present exactly once as explicit, nonempty, unsigned ASCII integers, with `0 <= start < end <= len(body)` (an empty span is rejected); the same validated span is used for extraction and overlap checking. Missing, uncertain, reversed, out-of-range, or non-ASCII bounds **omit the quote on doubt** — slixmpp's `get_fallback_body()` slices `body[start:end]` with only `start <= end` checked, so an invalid span would otherwise silently wrap, clamp, or coerce. An `aesgcm://` URL **inside the quoted text** nulls the quote (XEP-0454: the URL fragment is the AES-256-GCM decryption key — it must never reach the model), and so does any quote whose fallback span **overlaps** an `aesgcm://` URL in the source body (a fallback region that cut mid-URL can carry only the key-bearing URL tail, e.g. `]/img.png#KEY`, with no scheme left); an `aesgcm://` URL in the reply's own text outside the quoted region does not. Independently of the reply context, `aesgcm://` URLs are **fully masked** — the entire URL token, IPv6 bracket hosts included — and replaced by a neutral placeholder in the message text given to the model (trailing sentence punctuation and closing brackets/quotes are kept outside the placeholder; the key fragment itself is always inside the mask), even when the media cannot be downloaded.
- **Outbound:** the gateway's `reply_to` is honored by `send()` for a **known-clear target**: the **first** chunk of a reply threads via the xep_0461 plugin's `make_reply()` on the plaintext path only, and later chunks may go out as plain follow-up messages only while the response remains genuinely clear. No quoted fallback is prepended to the body — matching the fastfinge reference, which also passes no fallback argument — so the body stays clean for every client while XEP-0461-capable clients render the thread from the `<reply/>` element (which carries only `id`/`to`). In rooms (groupchat) the reply id is the **canonical room-assigned XEP-0359 stanza-id** of the message being answered — anchored via the event's reply anchor (`reply_anchor_override`), never the stanza id attribute (XEP-0461 §4.1); a raw clear room without that stanza-id is sent **unthreaded**. The optional `to` author hint is omitted in rooms — clients resolve the replied-to message by id; in DMs the hint is the conversation JID, which XEP-0461 allows in 1:1 but which may not match the exact quoting device when the sender uses several devices (documented caveat). Protected or unknown anchored responses follow the fail-closed rule in the OMEMO note below.
- The xep_0461 slixmpp plugin is **optional**: if it is unavailable, the bot connects and sends normally, just without reply threading (a warning is logged at connect, and outbound sends for genuinely clear targets fall back to plain stanzas with a debug log; protected or unknown anchored responses still follow the OMEMO note below). Inbound extraction degrades too: without the plugin the `<reply/>` stanza interface is unregistered, so `reply_to_message_id`/`reply_to_text` stay None and slixmpp logs an `Unknown stanza interface: reply` warning for each reply-carrying stanza (any error is absorbed by the extraction's try/except).
- **OMEMO note:** a **known-clear target** may receive a clear threaded reply on the plaintext path; reply threading is never used to mix clear and OMEMO content. In rooms, a clear threaded reply uses only the **canonical room-assigned XEP-0359 stanza-id**; a raw clear room without that anchor is sent unthreaded. For a **protected or unknown anchored target**, the response body is **never sent clear**: it is encrypted and unthreaded when possible, otherwise it is refused fail-closed. An encrypted stanza never carries clear reply metadata. Refusals produce `WARNING`/`INFO` entries in the client software log only, never a network notice. Inbound citations follow the plaintext-only rule above. Edits (XEP-0308), retractions (XEP-0424), and reactions (XEP-0444) check the exact target, including after a correction: protected or unknown targets require full action protection; without it, they are refused without a clear stanza or local change. The installed legacy library protects the message body, not action metadata. Known-clear targets remain eligible where already supported. Genuinely plaintext messages remain allowed, including a mixed DM returning to clear; there is no sticky OMEMO lock.
- **Known duplication (no behavior change in this port):** the XEP-0428 fallback quote also stays inside the event text (pre-existing body handling), so the model sees the quoted message twice — inline with `> ` markers in the message text and in the gateway's `[Replying to: "…"]` pointer. Stripping the fallback from the event text is a possible follow-up.

## Inbound Images and Files

The adapter receives images and other files sent from XMPP clients:

- Plain `https://` URLs in the message body are downloaded directly.
- `aesgcm://` URLs (OMEMO-encrypted media sharing used by Conversations) are downloaded over HTTPS and decrypted with the AES-256-GCM key in the URL fragment.
- Downloaded files are cached in the Hermes image cache and passed to the agent as `media_urls` so tools like `vision_analyze` can inspect them.

No extra configuration is required.

## Typing Indicator

The adapter supports XEP-0085 Chat State Notifications. While the agent generates a response your client shows a composing state; it clears when the response is sent. Enabled by default.

## Streaming Behavior

XMPP has no live-streaming transport, so replies arrive whole rather than streaming in as they are generated (long replies are split into ~2000-character chunks). XEP-0308 message correction (`edit_message`) is a full one-shot replacement of an already-sent message, not continuous editing of a growing, unsent bubble, so it is not used for streaming either. While the agent works you still see live progress: a typing indicator, one short line per tool call, and a "still working" heartbeat on long tasks.

## Uninstallation

The cleanup is independent of the plugin code state — it only edits profile-level files. The cleanup itself is order-independent, but when running the script from the plugin directory, run it before removing the plugin so the script remains available:

```bash
python3 ~/.hermes/plugins/xmpp-platform/post_uninstall.py
hermes plugins remove xmpp-platform
hermes gateway restart
```

`post_uninstall.py` removes the `display.platforms.xmpp.tool_progress_grouping` key (left behind by older installs), the stale `xmpp-platform` entries in `plugins.enabled`/`plugins.disabled`, and (with `--omemo`) the OMEMO key store at `plugin-data/xmpp-platform/omemo.json` (plus the legacy `sessions/omemo.json`). It deliberately leaves the `XMPP_*` variables in `.env` and any core pairing grants; it prints the commands to delete those by hand if you want them fully gone.

## Development

```bash
python3 -m pip install pytest ruff pyyaml
ruff check .
python3 -m pytest
```

Layout: `plugin.yaml`, `__init__.py`, `adapter.py`, and `omemo_plugin.py` at the repository root are the plugin Hermes installs. `hermes_xmpp_plugin_common.py` holds shared config/`.env` helpers used by `post_install.py` and the tests.

CI also runs a `plugin-guard-v107` job that installs Hermes Agent v1.0.7 via `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash -s -- --branch v1.0.7 --non-interactive --no-gateway-service` and gates the plugin on the public plugin API: it runs `scripts/audit_plugin_imports.py` (audits every Hermes-core import against `hermes_cli/data/plugin_api.json`, with an explicit justified-exceptions list), `hermes plugins validate . --json --install-deps`, and `hermes plugins doctor . --ci`. Locally, inside a Hermes Agent install, run `python3 scripts/audit_plugin_imports.py` (use `--root` / `--api-json` to override the scan directory or the API file).

## License

MIT License - see [LICENSE](LICENSE).

Copyright (c) 2026 rebelcommand.
