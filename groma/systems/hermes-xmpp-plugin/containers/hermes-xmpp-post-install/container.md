---
type: C4 Container
title: hermes-xmpp-post-install
status: stable
groma:
  id: hermes-xmpp-post-install
  parent: hermes-xmpp-plugin
  technology: Python 3 CLI (stdlib)
description: Post-install configuration CLI
---

Runs after hermes plugins install to prompt for an optional bot avatar image and persist XMPP_AVATAR_PATH in the active Hermes profile .env file. Safe to re-run and silent in non-interactive mode.
