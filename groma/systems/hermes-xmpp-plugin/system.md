---
type: C4 System
title: hermes-xmpp-plugin
status: stable
groma:
  id: hermes-xmpp-plugin
  technology: Python 3.10+ / slixmpp
description: XMPP gateway adapter plugin for Hermes Agent
---

Connects Hermes Agent to an XMPP server for direct and MUC room messaging with OMEMO end-to-end encryption enabled by default for DMs, fail-closed security policies (SSRF, reactions, reply threading, room OMEMO), and voice/media support. Also ships lightweight stdlib-only lifecycle CLI scripts for post-install avatar setup and post-uninstall cleanup.
