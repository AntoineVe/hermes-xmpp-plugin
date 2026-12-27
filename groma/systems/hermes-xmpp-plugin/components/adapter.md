---
type: C4 Component
title: XMPP Gateway Adapter
status: stable
groma:
  id: adapter
  parent: hermes-xmpp-plugin
  code:
    - scanner: python
      file: adapter.py
  technology: Python / slixmpp / httpx / Pillow / cryptography
description: Core XMPP platform adapter and standalone sender
---

Implements XMPPAdapter (BasePlatformAdapter), configuration/enablement hooks, register(ctx), and the standalone cron sender with per-account flock-fenced OMEMO. Handles DM and MUC messaging, OMEMO fail-closed guards, XEP-0085 typing, XEP-0333 chat markers, XEP-0444 reactions, XEP-0461 replies, XEP-0424 retraction, XEP-0084 avatars, SSRF-guarded media downloads, aesgcm:// decryption, and Hermes STT/TTS integration.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [adapter.py](../../../../adapter.py) | [xmpp-server](../../../externals/xmpp-server.md) | Sends replies and presence | XMPP / TLS / OMEMO |
| [adapter.py](../../../../adapter.py) | [omemo_plugin.py](../../../../omemo_plugin.py) | Encrypts and manages OMEMO state | Python / slixmpp-omemo |
| [adapter.py](../../../../adapter.py) | [media-upload-host](../../../externals/media-upload-host.md) | Downloads inbound media safely | HTTPS / httpx / AES-GCM |
| [adapter.py](../../../../adapter.py) | [hermes-agent](../../../externals/hermes-agent.md) | Routes events and calls STT/TTS | Python plugin API |
