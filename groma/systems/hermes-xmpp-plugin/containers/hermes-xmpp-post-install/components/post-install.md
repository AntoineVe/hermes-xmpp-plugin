---
type: C4 Component
title: Post-install Script
status: stable
groma:
  id: post-install
  parent: hermes-xmpp-post-install
  code:
    - scanner: python
      file: post_install.py
  technology: Python 3 (stdlib)
description: Prompts for and writes XMPP_AVATAR_PATH to profile .env
---

Implements the interactive and headless post-install CLI that validates an optional avatar path and upserts XMPP_AVATAR_PATH into the active profile .env.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [post_install.py](../../../../../../post_install.py) | [hermes_xmpp_plugin_common.py](../../../../../../hermes_xmpp_plugin_common.py) | Resolves profile and validates avatar | Python |
| [post_install.py](../../../../../../post_install.py) | [hermes-agent](../../../../../externals/hermes-agent.md) | Writes XMPP_AVATAR_PATH to .env | Filesystem |
