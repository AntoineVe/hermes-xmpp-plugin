---
type: C4 Component
title: OMEMO Plugin & Store
status: stable
groma:
  id: omemo-plugin
  parent: hermes-xmpp-plugin
  code:
    - scanner: python
      file: omemo_plugin.py
  technology: Python / slixmpp-omemo
description: Unattended XEP-0384 OMEMO plugin with atomic 0o600 JSON storage
---

Provides JSONFileStorage (owner-only 0o600 atomic writes offloaded to a single worker thread with drain_writes/flush for safe flock teardown, plus device-list sanitization) and the HermesOMEMO XEP-0384 subclass adapted for unattended bot operation.
