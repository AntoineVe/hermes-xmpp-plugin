# Changelog

## [2.3.0] - 2026-12-27

### Added
- **Status message modes (PR #49, ticket #44, TASK-53 to TASK-58,
  decision-27).** The new `XMPP_STATUS_MODE` setting (declared in
  `plugin.yaml` `optional_env`) pilots how the bot's status messages (tool
  progress, memory/Hindsight reminders, context compression, background
  notices, provider fallback, lifecycle) are delivered: `normal` (default,
  current behavior strictly unchanged), `me` (rendered as XEP-0245 /me
  actions in DMs and MUC rooms), or `masked` (not sent at all). Real answers
  and approval/clarification requests are never affected in any mode; values
  are case-sensitive and invalid values fall back to `normal` with a WARNING
  log. The still-working heartbeat fallback and the stuck warning stay plain
  text in all modes (accepted risk, revisable if the core stamps a public
  role flag). Punctuation-first unflagged messages may be classified as
  status and therefore dropped in `masked` mode (accepted risk). Documented
  in README.md and README.fr.md; pinned by 45 regression tests (TASK-57)
  plus OMEMO DM coverage (TASK-60).

## [2.2.1] - 2026-12-23

### Fixed
- **Version alignment (ticket #41, TASK-52).** In release v2.2.0,
  `pyproject.toml` announced 2.2.0 while `plugin.yaml` and `__init__.py`
  still exposed 2.1.1, so Hermes displayed the wrong plugin version after
  install. The three version sources are now aligned on 2.2.1.

## [2.2.0] - 2026-12-23

### Added
- **OMEMO for standalone XMPP sends (PR #37, ticket #28, TASK-26,
  decision-23).** `hermes send` and other out-of-process deliveries now encrypt
  DMs with OMEMO (XEP-0384 + EME) when enabled and recipient bundles are
  available, using a dedicated persistent OMEMO device per account
  (`omemo-standalone-<hash>.json`, 0600) fenced cross-process by an flock;
  accepted pre-send failure falls back to TLS-only transport, explicitly logged
  and reported as `encryption: "tls-only"` with a `fallback_reason`, never as
  OMEMO success; after an encrypted send with unknown outcome the plaintext is
  never resent (XEP-0384 uncertainty, `uncertain: true`). Room recipients get
  `room_plaintext` (decision-25). The live gateway DM path stays fail-closed
  (decision-1 unchanged).
- **Live validation only on release versions (decision-26).** Real-world
  testing (real accounts/correspondents) now runs only on tagged releases; PR
  validation is automated tests + static review + security audit.

### Fixed
- **OMEMO key-store hardening (PR #37 review).** Key stores are created and
  kept 0600 on every write path incl. atomic tmp+replace (`_write_sync` fsync),
  standalone lock file 0600; `allow_untrusted` resolution aligned with the
  gateway; STARTTLS is verified before any standalone send (fail-closed refusal
  otherwise); slixmpp/slixmpp-omemo DEBUG logs and error returns are redacted of
  `aesgcm://` content; store writes are cancellation-safe and drained before the
  cross-process lock is released (no late writes past the flock).

## [2.1.1] - 2026-12-23

### Fixed
- **Canonical repository URLs (PR #25, TASK-36).** Installation and rollback
  commands now use https://git.antoineve.me/AntoineVe/hermes-xmpp-plugin
  instead of the former repository address; attribution and history are
  unchanged.
- **OMEMO MUC mention gate (PR #26, TASK-37, decision-21).** The mention
  filter now evaluates the authenticated decrypted body, with no plaintext
  fallback and deduplication before OMEMO work.
- **Removed OMEMO devices stay removed (PR #27, TASK-38, decision-22).**
  Startup pruning covers both namespaces and reconciles inactive devices
  without touching the bot device or trust keys; removed device ids no longer
  reappear in startup logs after the second restart.

## [2.1.0] - 2026-12-21

### Added
- **XEP-0444 message reactions (PR #1).** The adapter sends reactions while
  processing (👀 on start, ✅/❌ on completion), ported from the fastfinge
  lineage (TASK-21); `XMPP_REACTIONS=false` disables them.
- **XEP-0308 message editing (PR #9).** `edit_message` emits a Last Message
  Correction targeting the original message id, emitted only on recorded
  plaintext chains, and refused fail-closed on protected, unknown, or
  OMEMO-required targets (decision-19).
- **XEP-0424 message retraction (PR #12).** `delete_message` retracts the
  original id and closes the full correction chain, refusing while the OMEMO
  session is not ready (TASK-23, decision-17; §1 superseded on OMEMO targets
  by decision-19).
- **XEP-0461 threaded replies (PR #15).** Inbound replies carry a thread
  anchor and `reply_to_text` is the quoted fallback text per the Hermes
  contract, ported from the fastfinge lineage (TASK-22).
- **TASK-34 provenance tracking (backlog task opened only).** PR #19 opened
  the still-To-Do backlog task for tracking the Hermes provenance of each
  ported lineage; no code or docs for it shipped in this release.

### Fixed
- **OMEMO confidentiality hardening (decisions 18/19/20).** No quote is
  extracted from OMEMO-payload stanzas (wire reply/fallback metadata is
  unauthenticated after decryption); citations come only from genuinely
  plaintext stanzas; `aesgcm://` URLs are whole-token masked.
- **Whole-token `aesgcm://` masking.** Redaction masks the entire URL token,
  including bare IPv6 bracket hosts, and preserves trailing delimiters so
  surrounding closers are not swallowed.
- **Target-scoped fail-closed refusals on OMEMO targets.** Reactions, edits,
  and retractions aimed at an OMEMO-active target are refused instead of
  downgrading to plaintext; a threaded reply breaks the thread rather than
  emitting a cleartext reply link.
- **PR #20 follow-up (decision-20 accepted).** Trailing closers are preserved
  in the aesgcm redaction and the README decision citation is fixed.

### Changed
- **Refusals are log-only.** OMEMO policy refusals are recorded at
  WARNING/INFO level only; no user-facing error stanza is sent.

## [2.0.0] - 2026-09-20

This public release bundles the private-forge 1.4.0 through 1.12.1 iterations
into one 2.0.0 release. The major bump reflects a real compatibility boundary:
the adapter now requires a gateway core that provides the scoped-secret API
(`gateway.platforms._shared.get_scoped_secret` / `yaml_env_setter`), and several
configuration surfaces changed (see below). Net changes, oldest first.

### Fixed
- **Multiplexed profiles no longer collide on the bot JID.** Every `XMPP_*`
  credential and access-control read goes through the gateway's shared
  scoped-secret reader instead of a raw `os.getenv`, so a secondary profile's
  adapter no longer connects with the default profile's JID and flaps on a
  resource conflict.
- **XEP-0308 corrections no longer target a stale message.** `edit_message`
  tracks the adapter's own last-sent stanza id per chat and refuses to emit a
  Last Message Correction when the target is not the most recent message.

### Added
- **`edit_message` via XEP-0308 Last Message Correction.** The adapter returns
  the stanza id from `send()` and edits the live heartbeat bubble in place.
- **`post_uninstall.py`.** Run after `hermes plugins remove` to drop the
  `display.platforms.xmpp.tool_progress_grouping` key, the stale
  `xmpp-platform`/`platforms/xmpp` plugin entries, and (with `--omemo`) the
  OMEMO store, while leaving the `XMPP_*` `.env` vars and pairing grants alone.

### Changed
- **Delivers each reply whole, with one message per tool call.** The gateway
  stream consumer is disabled for XMPP (`SUPPORTS_MESSAGE_EDITING = False`):
  the final answer arrives as one clean message (split into ~2000-char chunks)
  and tool progress renders as a separate message per tool call instead of a
  single growing bubble. Live progress (typing, tool calls, the still-working
  heartbeat) still shows mid-turn.
- **Declares its transport shape to the gateway.** `splits_long_messages =
  True` and `MAX_MESSAGE_LENGTH = 2000` let the cron-delivery and tool-progress
  paths use the real ceiling instead of assuming the 4096 default.
- **Media metadata moved from XEP-0447 to XEP-0066 Out-of-Band Data.** Outbound
  media attaches a plain `<x xmlns='jabber:x:oob'><url/></x>` for http(s) URLs
  and leaves `aesgcm://` unannotated per XEP-0454; the inbound file-sharing
  parser was removed.
- **Dropped the vendored `deps/` tree.** Dependencies are declared in
  `pyproject.toml` and installed into the Hermes venv by the native installer.
- **OMEMO is on by default** (adapter default, no config key required); an
  explicit `XMPP_OMEMO_ENABLED=false` still disables it.
- **`post_install.py` shrank** to setting the tool-progress key and prompting
  for an optional avatar; it no longer prompts for JID/password, the allowlist,
  the home channel, or voice/STT defaults (all handled natively). It also no
  longer needs a `--non-interactive` flag.
- **Avatar is env-only** (`XMPP_AVATAR_PATH`); the `platforms.xmpp.avatar_path`
  config key is no longer read.

### Removed
- The `platforms.xmpp.avatar_path` config key and the vendored dependency
  directory are gone; the OMEMO/docs settings now come from `.env`.

## [1.3.9] - 2026-09-17

### Fixed
- **The bot no longer re-issues a `subscribe` presence to every allowlisted user
  on every connect.** `_send_subscription_requests` now waits for the roster and
  skips any JID that already has an established subscription (`to` or `both`),
  which removes the redundant subscription presence the new native install path
  re-sent on each gateway start. A fresh JID with no subscription still gets the
  proactive invite.

## [1.3.8] - 2026-09-17

### Security
- **Inbound media can no longer be used for SSRF.** URLs in incoming messages
  are now resolved and refused when they point at a loopback, private,
  link-local, reserved, multicast, or unspecified address (the cloud-metadata
  and internal-network cases included). Set `XMPP_ALLOW_PRIVATE_DOWNLOADS=true`
  to permit private-network upload hosts (self-hosted XMPP upload services).
- **The OMEMO media key is no longer written to logs or the agent context.** An
  `aesgcm://` URL carries its AES-256-GCM key in the URL fragment, and it was
  being logged at WARNING/DEBUG and recorded in event metadata. It is now
  redacted (`#<redacted>`) everywhere.
- **Media is no longer sent in plaintext to an OMEMO-active chat.** `send_voice`
  and `send_image_file` now fail closed (matching `_send_text`) instead of
  downgrading to plaintext and exposing the decryption key in the body.

### Fixed
- **The avatar is now checked against the server before publishing.** On
  connect the adapter fetches the bot's current vCard (XEP-0054) and compares
  its PHOTO sha1 to the local image; it publishes only when the server is
  missing or differs. This replaces the earlier local file-fingerprint cache,
  which republished on every restart and (via slixmpp's `send_last_presence`)
  produced a duplicate "bot is online" toast. A failed server read falls back
  to publishing rather than skipping.
- `_standalone_send` now honors `XMPP_PORT` instead of hardcoding 5222.
- `_upload_encrypted_media` handles `http://` upload URLs, not just `https://`.
- `interactive_setup` uses `getpass` so the password is not echoed on
  `hermes setup`.

### Changed
- `send_voice` and `send_image_file` share extracted helpers for the
  XEP-0447 file-sharing metadata and the OMEMO-aware send path.

## [1.3.7] - 2026-09-14

### Fixed
- `post_install.py` no longer re-downloads the full dependency tree on every
  run: it probes each dependency with the plugin's vendored `deps/` on
  `sys.path` (the way the gateway actually imports them) instead of against
  the bare venv, so satisfied dependencies are skipped.
- JID and password are prompted before the allowed-users allowlist.
- The allowed-users prompt shows the existing allowlist as the default and
  Enter keeps it; at least one allowed user is now required (the bot is
  unusable without one), and the non-interactive path fails instead of
  silently writing deny-all.

## [1.3.6] - 2026-09-14

### Fixed
- The installer re-prompts for the bot JID and password (with the existing
  value as the default) instead of only asking when they were missing, so a
  change can be made on reinstall.
- A corrected avatar path now overwrites a stale one in `.env`
  (`append_env_credentials` upserts `XMPP_AVATAR_PATH` instead of skipping
  when the key already existed, which had silently dropped the corrected
  value).
- The installer validates the avatar path (must exist and be a file) and
  re-asks until a valid path or blank is entered.

### Removed
- Dropped an unused `hashlib` import in `adapter.py`.

## [1.3.5] - 2026-09-14

### Changed
- Avatar publishing skips re-publishing an unchanged avatar across gateway
  restarts by caching a fingerprint (file size + mtime) of the source image in
  `sessions/avatar_state.json`. The synchronous Pillow processing (open, crop,
  resize, encode) now runs in a thread via `asyncio.to_thread` so it cannot
  block the event loop during startup.

## [1.3.4] - 2026-09-13

### Changed
- `scripts/release.sh` pushes only the remote of the clone it runs in, so it works in either working copy. Each clone must carry only its own forge remote; never add a public remote to the private clone. (Since moved out of the repo: the release script is now a shared forge-aware tool that lives in the skill, not in either forge's tree.)


## [1.3.3] - 2026-09-13

### Changed
- Repository URLs updated after the GitHub account was renamed. The install
  commands in the README, the `Repository`/`Issues` links, the author metadata,
  and the release script now point at the new location.

### Notes
- Commits are now authored
  `rebelcommand <37156920+rebelcommand@users.noreply.github.com>` (the ID-based
  form, which keeps attribution across a rename).

## [1.3.2] - 2026-09-11

### Removed
- **`scripts/install-wrapper.sh` and the `xmpp-upgrade` command it installed.**
  It was unnecessary: installing and upgrading are already one native command
  each (`hermes plugins install ... --enable`, `hermes plugins update
  xmpp-platform`). It also did not work as documented: its before/after version
  report read the first line of `hermes plugins show`, which is blank, so it
  always printed "unknown".

### Changed
- `deps/` is gitignored. It is an artifact of a plugin install (vendored
  dependencies inside the installed plugin directory), never repository content.

## [1.3.1] - 2026-09-11

### Fixed
- **`post_install.py` silently disabled OMEMO on an existing config.** When
  `platforms.xmpp` already existed the installer only flipped `enabled` to true
  and set `allow_all_users`; it never restored `omemo_enabled` or
  `omemo_allow_untrusted`. Uninstalling removes those keys and reinstalling left
  them absent, so the plugin came up with OMEMO off while a client that encrypts
  by default kept sending encrypted stanzas. The result was an undecryptable
  inbound message (empty body, dropped) followed by the recovery notice. The
  default keys are now restored on an existing block. An explicit
  `omemo_enabled: false` is a user choice and is still preserved: only absent
  keys are added.


## [1.3.0] - 2026-09-11

### Changed
- **The repository root is now the plugin.** `plugin.yaml`, `__init__.py`,
  `adapter.py`, `omemo_plugin.py`, and `post_install.py` moved out of
  `xmpp_plugin_source/` to the repository root, so Hermes manages the plugin
  with its own commands:

  ```
  hermes plugins install rebelcommand/hermes-xmpp-plugin --enable
  hermes plugins update xmpp-platform
  ```

  A subdirectory layout could not be installed without a `#subdir` fragment and
  could never be updated at all, because `hermes plugins update` needs a `.git`
  directory inside the installed plugin and a subdirectory copy never has one.
  Upgrades now work natively; no checkout to maintain.

- **Retired the copy-based installer.** `install_xmpp_plugin.py`,
  `uninstall_xmpp_plugin.py`, and the duplicate root/plugin copy of
  `hermes_xmpp_plugin_common.py` are gone. `post_install.py` (run after the
  native install) covers what the core installer intentionally leaves alone:
  dependencies, the default `platforms.xmpp` block and voice/STT defaults, the
  allowlist, and the home channel.

- **The canonical `plugins.enabled` key is `xmpp-platform`**, which is what the
  native installer derives from the manifest name. `post_install.py` migrates a
  legacy `platforms/xmpp` entry away instead of adding a second key, and a
  config carrying only the legacy key still counts as enabled.

### Added
- `after-install.md`, shown by `hermes plugins install` with the two steps left
  to do (post-install, gateway restart).
- `scripts/install-wrapper.sh`, which installed an optional `xmpp-upgrade`
  command. **Removed in 1.3.2**: it was unnecessary (the native commands are
  already one line each) and its version report read a blank line from
  `hermes plugins show`. Use `hermes plugins update xmpp-platform` directly.

### Fixed
- `post_install.py` no longer prints the allowed-users line twice.

## [1.2.6] - 2026-09-11

### Fixed
- **Duplicate reply delivery on XMPP (partial preview + full final).** The
  gateway's stream consumer ran on XMPP turns even though XMPP has no
  message-editing transport (`edit_message` always fails and `send()` cannot
  return a message id). The consumer therefore sent a partial first message
  it could never update, and when its finalize confirmation did not land
  before the gateway's short wait expired, the gateway also sent the complete
  response, so the same text arrived twice. The adapter now declares
  `SUPPORTS_MESSAGE_EDITING = False`, which is the gateway's documented gate
  for non-editable platforms (the same declaration QQ, Signal, BlueBubbles,
  and WeChat already make): streaming is skipped entirely and every reply is
  delivered exactly once. Tool progress, commentary, typing indicators, and
  voice replies are unaffected; they are delivered through separate paths.

## [1.2.5] - 2026-09-10

### Fixed
- **Silent OMEMO recovery key exchange now actually sends (v1.2.4 bug).**
  `build_recovery_message` built its key-exchange stanza with an empty body,
  but under oldmemo only the body gets encrypted, so slixmpp-omemo returned no
  stanza at all ("produced no encrypted stanza") and the fresh key exchange
  was never sent. A peer whose session was just dropped only recovered if it
  happened to be online when the "please resend" notice (which carries key
  material for the new session) arrived; otherwise every resend failed the
  same way, producing the observed resend loop. The recovery message now
  carries a short body ("[Hermes] re-establishing our encryption session.")
  so the key exchange is always built and sent. Verified against
  slixmpp-omemo 2.2.0: `encrypt_message` documents that messages without a
  body are not considered for oldmemo encryption.

## [1.2.4] - 2026-09-10

### Fixed
- **First message after a restart/upgrade now triggers transparent OMEMO
  recovery instead of reaching the model as garbage.** When an inbound OMEMO
  message fails to decrypt (desynced double-ratchet after the peer or the bot
  restarted/reinstalled), `_on_message` now:
  1. drops the stale session keys (v1.2.2 self-heal),
  2. immediately sends a fresh key exchange the way real OMEMO clients do
     (`HermesOMEMO.build_recovery_message`), so the peer's next message
     decrypts,
  3. sends an encrypted "please resend" notice instead of letting the
     undecryptable ciphertext body reach the agent (the ciphertext body once
     made the model reply "my client has no OMEMO support", which is never a
     truthful explanation),
  4. suppresses the stanza entirely (no agent event, no reply built from it).
  The v1.2.2 behavior (self-heal by the next message) is preserved; this
  closes the gap where the triggering message itself was always lost.

## [1.2.3] - 2026-09-09

### Fixed
- **Installer no longer corrupts config.yaml when `platform_toolsets.xmpp`
  precedes `platforms.xmpp`.** `_upsert_xmpp_allow_all_users` searched for the
  first `xmpp:` line anywhere in the file, so it could match the `xmpp:` key
  inside `platform_toolsets:` (a list of tool names) and inject
  `allow_all_users` into the middle of that list. That produced invalid YAML
  (`while parsing a block collection`) and forced Hermes to fall back to
  default config, ignoring every user override. The upsert is now scoped to the
  `platforms:` block only, which is the only block the installer creates.

## [1.2.2] - 2026-09-09

### Fixed
- **OMEMO decrypt failures now self-heal instead of silently falling back to
  plaintext.** When a message fails to decrypt (`NoSession` or
  `DecryptionFailed`, a desynced double-ratchet), the plugin now drops the
  sending device's stale session keys so the next outbound message re-establishes
  the ratchet via a fresh key exchange. Previously every subsequent message from
  that device kept failing and the plugin silently fell back to plaintext, which
  is why messages kept arriving unencrypted. This is the durable fix for the
  recurring session desyncs (no surgical resets).

## [1.2.1] - 2026-09-02

### Added
- **`post_install.py` ships inside the plugin** for users who install via
  `hermes plugins install rebelcommand/hermes-xmpp-plugin/xmpp_plugin_source`.
  That core command copies files, scans, and prompts for JID/password but
  intentionally skips dependencies and defaults; the post-install script
  completes the setup: deps into the plugin's own `deps/` dir, default
  `platforms.xmpp` block (OMEMO on) + voice/STT defaults, allowlist prompt
  (deny-all by default, `--allow-all-users`/`--allowed-users` flags), home
  channel seeding. Idempotent, safe to re-run. Documented in a new README
  "Advanced" section.
- `hermes_xmpp_plugin_common` now ships inside `xmpp_plugin_source/` so the
  post-install script shares the exact tested config/env mutation code with
  the root installer (single implementation; the repo-root module is now a
  re-export shim).

### Changed
- Env-credential helpers (`append_env_credentials`, allowlist normalization,
  env upsert) moved from `install_xmpp_plugin.py` into the shared common
  module. No behavior change for the canonical installer.

## [1.2.0] - 2026-09-01

### Added
- **The installer now seeds `XMPP_HOME_CHANNEL` in `.env` from the first
  allowed user**, so cron delivery and restart notifications have a target
  without running `/sethome`. An existing `XMPP_HOME_CHANNEL` (set by a
  previous install or by `/sethome`) is never overwritten; an empty
  allowlist seeds nothing. Documented in both READMEs.

## [1.1.9] - 2026-09-01

### Added
- **Presence subscription automation so fresh installs show online (green).**
  At startup the bot now sends a subscription request (`subscribe`) to every
  JID on the allowlist, so the contact's client shows the standard
  "wants to add you" prompt once; accepting yields a mutual ("both")
  subscription. Inbound subscription requests are auto-approved (with a
  reciprocal `subscribe`) when the sender is allowlisted or allow-all is
  enabled; requests from non-allowlisted senders are silently ignored, the
  same policy as denied messages. When no allowlist is configured there is
  nothing to enumerate, so the proactive pass is a no-op and only the
  auto-approve path applies.

## [1.1.8] - 2026-09-01

### Changed
- **Installer now explains the allowlist security implication and requires an
  explicit opt-in to allow all users.** The allowed-users prompt now states
  that leaving the allowlist empty lets ANY user who can reach the agent over
  XMPP talk to it. When no allowlist is entered, the installer asks a
  yes/no "Allow ALL users to talk to this agent?" question; only an explicit
  "yes" sets `allow_all_users: true` in `config.yaml` and
  `XMPP_ALLOW_ALL_USERS=true` in `.env`. Answering "no" (or leaving it blank)
  keeps the bot deny-all by default. A `--allow-all-users` flag covers
  non-interactive installs.
- **`allow_all_users` / `allowed_users` config keys are now bridged to the
  gateway authorization env vars.** The adapter's `_apply_yaml_config` maps
  `allow_all_users` → `XMPP_ALLOW_ALL_USERS` and `allowed_users` →
  `XMPP_ALLOWED_USERS` (env wins when already set), so `config.yaml` is the
  source of truth for access control.
- **Reinstall clears a stale allow-all flag.** When the user now provides an
  allowlist (or opts out of allow-all), a leftover `XMPP_ALLOW_ALL_USERS=true`
  from a previous install is reset to `false` so the new choice takes effect.

## [1.1.7] - 2026-08-31

### Fixed
- **Uninstaller failed to disable the plugin on configs with duplicate
  `plugins:` blocks.** `disable_plugin()` only inspected the first
  `plugins:` block, so a stale empty `enabled: []` block left by profile
  creation shadowed the installer-written one: the enabled list kept
  `platforms/xmpp` (piling up duplicates across reinstall cycles) even though
  the config looked clean. `enable_plugin()`, `is_plugin_enabled()` and
  `disable_plugin()` now iterate every `plugins:` block: the enabled item is
  added to / removed from the block that actually wins (last-wins), stale
  empty-list blocks are dropped, and uninstall leaves no empty duplicates.

## [1.1.6] - 2026-08-31

### Added
- **Installer now asks for allowed users.** During interactive install, a new
  prompt collects the comma-separated XMPP JIDs allowed to talk to the bot and
  writes them to `XMPP_ALLOWED_USERS` in the profile `.env`. Without this
  variable the gateway denies every sender ("No env user allowlists
  configured" warning). A `--allowed-users` flag covers non-interactive
  installs; an existing `XMPP_ALLOWED_USERS` is offered as the default and
  upserted in place when changed. A warning is printed if the list stays
  empty.

### Fixed
- Installer no longer duplicates the `plugins:` block when the profile config
  uses a flow-style `enabled: []` list (as written by fresh profile creation).
- Installer now flips a pre-existing `platforms.xmpp.enabled: false` to `true`
  instead of leaving the freshly installed plugin disabled.

## [1.1.5] - 2026-08-29

### Fixed
- **OMEMO startup crash caused by the 1.1.2 pruning fix.** The pruning added
  in 1.1.2 removed the bot's stale own-device *keys* but left their IDs in the
  device list. The OMEMO library's `SessionManager.create` iterates every
  listed device and requires its `/namespaces` key, so any listed-but-keyless
  device crashed OMEMO startup with `NothingException: Maybe.fromJust: Nothing`,
  after which every encrypt/decrypt in that gateway process re-raised the
  same cached failure and replies silently fell back to plaintext.
  - `prune_stale_sessions()` now also removes stale IDs from the device list,
    keeping the list and per-device keys consistent.
  - New `sanitize_device_lists()` repair runs at plugin construction, before
    the session manager builds: it drops dangling device-list entries that are
    missing their per-device keys (repairing stores corrupted by 1.1.2-1.1.4)
    and removes orphaned per-device keys that belong to no listed device.
    Verified against a copy of the real corrupted store; idempotent.

## [1.1.4] - 2026-08-27

### Fixed
- **Keepalive ping timeout no longer triggers a reconnect.** A single XEP-0199
  ping that exceeds the timeout on a slow link is no longer treated as fatal.
  The adapter now falls back to a whitespace keepalive and keeps the loop
  alive; only a real stream drop (the slixmpp "disconnected" event) triggers a
  reconnect.
- **Background tasks cancelled on client cleanup.** `_cleanup_client()` now
  cancels per-chat typing refresh loops and pending voice-reply debounce
  timers (and clears the voice-reply queue) so they do not outlive the client
  on a reconnect or shutdown.
- **Removed dead `typing_indicator` config bridge.** `typing_indicator` was
  still listed in `_XMPP_YAML_KEYS` and bridged by `_apply_yaml_config`, but
  the adapter hardcodes it to `True` and ignores config. The dead bridge is
  removed.

## [1.1.3] - 2026-08-27

### Fixed
- **Media URL detection with query strings/fragments.** `_is_media_url()` and
  `_is_audio_url()` now strip the query string and fragment before the
  extension check, so URLs like `photo.jpg?size=large` or `audio.mp3#frag` are
  recognized as media instead of being treated as plain text links.
- **OMEMO replies delivered to all devices.** `send()` now routes OMEMO-active
  chats to the bare JID so slixmpp-omemo encrypts for every published device
  and all the user's clients receive the reply, instead of only the single
  cached resource that last messaged the bot.
- **Removed dead ffmpeg dependency.** The unused `SYSTEM_DEPENDENCIES` ffmpeg
  dict and its stale "convert MP3 to M4A" comment were removed from the
  installer (MP3 voice replies work directly; ffmpeg is not used).

## [1.1.2] - 2026-08-27

### Fixed
- **OMEMO session/device accumulation.** The OMEMO store grew without bound:
  every exchange with a peer device persisted a double-ratchet session, and
  sessions for devices removed from the peer's device list were never cleaned
  up. Over time this ballooned into hundreds of stale keys and could leave a
  desynced ratchet that failed to decrypt ("Authentication tags do not
  match"). Added `HermesOMEMO.prune_stale_sessions()`, called after OMEMO is
  ready at startup, which removes double-ratchet sessions for peer devices no
  longer in the current device list and cleans up the bot's own stale device
  entries (keeping only the active one).

## [1.1.1] - 2026-08-27

### Changed
- **Dashboard card text.** The plugin `install_hint` (shown as the channel description on
  the Hermes dashboard Channels page) is now the user-facing sentence "Talk to Hermes
  over XMPP" instead of the pip dependency command (changed in `plugin.yaml` and the
  `PlatformEntry` registration in `adapter.py`).
- **Logging cleanup.** Reduced verbosity of routine XMPP connection, send, and chat-state
  log lines in `adapter.py`.
- **OMEMO state persistence.** OMEMO `JSONFileStorage` now writes asynchronously under a
  lock and offloads disk I/O to a worker thread to avoid blocking the gateway event loop.

## [1.1.0] - 2026-08-20

### Added
- **Versioning.** The plugin now carries a version number (`__version__` in
  `xmpp_plugin_source/__init__.py`, mirrored in `pyproject.toml` and
  `plugin.yaml`) so the installed build can be identified.

### Fixed
- **Standalone voice/image messages were dropped.** Messages with an empty text
  body (the normal case for voice messages) were discarded before the media URL
  was extracted from `<oob>`/`<file-sharing>`. The adapter now only drops a
  message when there is no body AND no media URL.
- **XEP-0447 file-sharing namespace.** The `<file>` child is in
  `urn:xmpp:share:1`, not `urn:xmpp:sfs:0` (matching the outbound side), so
  inbound file-sharing URLs are now extracted correctly.
- **Concurrent voice replies.** Replaced the single global debounce task with
  per-chat tasks, so a second chat's voice message no longer cancels the first
  chat's pending reply.
- **Tool-progress detection.** Now matches any emoji-first message instead of a
  narrow verb list (running/reading/executing) that missed most gateway verbs.
- **Removed raw XML logging at WARNING level** (leftover debug instrumentation
  that logged every stanza including plaintext bodies).
- **Cached-media MIME type** is now derived from the actual file extension
  instead of being hardcoded to `audio/mpeg`.
- **URL extraction** now strips trailing punctuation instead of greedily
  matching it into the URL.
- **Pillow deprecation.** Uses `Image.Resampling.LANCZOS` with a fallback for
  Pillow < 9.1.

### Changed
- **Dependencies reconciled.** `slixmpp-omemo` is now a required dependency in
  `pyproject.toml` (matching `requirements.txt` and the installer), and the
  forbidden `edge-tts` TTS extra was removed.
- **Dead code removed.** `media.py`, `xmpp_utils.py`, `_is_voice_url`,
  `_python_env`, `_ensure_stt_config`, and the unused `required` field in the
  installer's `DEPENDENCIES` list.
- **Corrected `_guess_audio_is_voice` docstring** to match the code (a bare
  audio URL with no caption is treated as voice regardless of container).
