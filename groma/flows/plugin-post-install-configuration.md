---
type: Groma Flow
title: Plugin post-install configuration
groma:
  id: plugin-post-install-configuration
---

After installing the plugin, the operator runs post_install.py to validate an optional bot avatar path and save XMPP_AVATAR_PATH in the active Hermes profile .env.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Operator](../actors/operator.md) | [hermes-xmpp-post-install](../systems/hermes-xmpp-plugin/containers/hermes-xmpp-post-install/container.md) | Run post-install CLI |
| [Post-install Script](../systems/hermes-xmpp-plugin/containers/hermes-xmpp-post-install/components/post-install.md) | [Lifecycle Common Helpers](../systems/hermes-xmpp-plugin/components/hermes-xmpp-plugin-common.md) | Resolve Hermes profile and validate avatar path |
| [Post-install Script](../systems/hermes-xmpp-plugin/containers/hermes-xmpp-post-install/components/post-install.md) | [Hermes Agent](../externals/hermes-agent.md) | Write XMPP_AVATAR_PATH to profile .env |
