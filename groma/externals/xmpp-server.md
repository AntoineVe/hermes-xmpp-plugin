---
type: C4 System
title: XMPP Server
status: stable
groma:
  id: xmpp-server
  technology: XMPP / TLS / OMEMO
description: XMPP transport, MUC, and XEP extension server
---

External XMPP server providing client-to-server transport, MUC rooms, XEP-0363 HTTP upload, XEP-0084 avatars, XEP-0444 reactions, XEP-0461 replies, XEP-0424 retraction, and OMEMO PEP key publication.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [xmpp-server](xmpp-server.md) | [adapter.py](../../adapter.py) | Delivers inbound stanzas | XMPP / TLS / OMEMO |
