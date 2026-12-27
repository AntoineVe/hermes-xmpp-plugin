---
type: C4 Actor
title: XMPP User
status: stable
groma:
  id: xmpp-user
description: End user chatting with the bot over XMPP
---

Communicates with the Hermes bot over XMPP direct messages or MUC rooms, including media, voice messages, reactions, and threaded replies.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [xmpp-user](xmpp-user.md) | [xmpp-server](../externals/xmpp-server.md) | Exchanges messages and media | XMPP / OMEMO |
