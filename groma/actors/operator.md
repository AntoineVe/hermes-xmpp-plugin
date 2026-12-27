---
type: C4 Actor
title: Operator
status: stable
groma:
  id: operator
description: Administrator managing plugin installation and profile configuration
---

Installs, configures, upgrades, and uninstalls the plugin inside a Hermes Agent profile, managing .env credentials, allowlists, config.yaml overrides, and optional bot avatar.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [operator](operator.md) | [hermes-xmpp-post-install](../systems/hermes-xmpp-plugin/containers/hermes-xmpp-post-install/container.md) | Configures optional bot avatar | CLI |
| [operator](operator.md) | [hermes-xmpp-plugin-post-uninstall](../systems/hermes-xmpp-plugin/containers/hermes-xmpp-plugin-post-uninstall/container.md) | Cleans config and OMEMO store | CLI |
