---
type: Groma Flow
title: Handle an inbound XMPP message
groma:
  id: handle-an-inbound-xmpp-message
---

An XMPP user sends a DM or room message through the XMPP server; the adapter decrypts OMEMO if needed, optionally fetches media, forwards the MessageEvent to Hermes Agent, and sends the reply back.

## Steps

| From | To | Action |
| --- | --- | --- |
| [XMPP User](../actors/xmpp-user.md) | [XMPP Server](../externals/xmpp-server.md) | Send DM or room message |
| [XMPP Server](../externals/xmpp-server.md) | [XMPP Gateway Adapter](../systems/hermes-xmpp-plugin/components/adapter.md) | Deliver inbound stanza |
| [XMPP Gateway Adapter](../systems/hermes-xmpp-plugin/components/adapter.md) | [OMEMO Plugin & Store](../systems/hermes-xmpp-plugin/components/omemo-plugin.md) | Decrypt OMEMO payload and update session state |
| [XMPP Gateway Adapter](../systems/hermes-xmpp-plugin/components/adapter.md) | [Hermes Agent](../externals/hermes-agent.md) | Route MessageEvent and request STT/TTS if needed |
| [XMPP Gateway Adapter](../systems/hermes-xmpp-plugin/components/adapter.md) | [XMPP Server](../externals/xmpp-server.md) | Send encrypted or plaintext reply and reactions |
