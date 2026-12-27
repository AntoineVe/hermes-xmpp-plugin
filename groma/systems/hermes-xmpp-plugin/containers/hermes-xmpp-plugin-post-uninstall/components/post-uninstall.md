---
type: C4 Component
title: Post-uninstall Script
status: stable
groma:
  id: post-uninstall
  parent: hermes-xmpp-plugin-post-uninstall
  code:
    - scanner: python
      file: post_uninstall.py
  technology: Python 3 (stdlib)
description: Cleans config.yaml entries and optionally deletes OMEMO stores
---

Implements the post-uninstall CLI that backs up config.yaml, delegates key cleanup to hermes_xmpp_plugin_common, optionally deletes plugin-data/xmpp-platform/omemo.json and legacy sessions/omemo.json, and reports remaining XMPP environment variables.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [post_uninstall.py](../../../../../../post_uninstall.py) | [hermes_xmpp_plugin_common.py](../../../../../../hermes_xmpp_plugin_common.py) | Cleans config.yaml entries | Python |
| [post_uninstall.py](../../../../../../post_uninstall.py) | [hermes-agent](../../../../../externals/hermes-agent.md) | Removes config keys and OMEMO store | Filesystem |
