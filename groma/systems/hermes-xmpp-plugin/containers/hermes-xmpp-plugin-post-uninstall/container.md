---
type: C4 Container
title: post_uninstall
status: stable
groma:
  id: hermes-xmpp-plugin-post-uninstall
  parent: hermes-xmpp-plugin
  technology: Python 3 CLI (stdlib)
description: Post-uninstall cleanup CLI
---

Runs after hermes plugins remove xmpp-platform to back up config.yaml, remove plugin-owned display and plugins.enabled/disabled entries, optionally delete OMEMO JSON stores (--omemo), and report leftover XMPP environment variables.
