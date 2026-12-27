---
type: C4 Component
title: Lifecycle Common Helpers
status: stable
groma:
  id: hermes-xmpp-plugin-common
  parent: hermes-xmpp-plugin
  code:
    - scanner: python
      file: hermes_xmpp_plugin_common.py
  technology: Python 3 (stdlib)
description: Shared stdlib helpers for Hermes home/profile resolution and YAML cleanup
---

Provides dependency-free utilities used by post_install.py and post_uninstall.py: Hermes home/profile resolution, numbered backups, avatar path validation, and regex-based cleanup of display.platforms.xmpp.tool_progress_grouping and stale plugins entries in config.yaml.
