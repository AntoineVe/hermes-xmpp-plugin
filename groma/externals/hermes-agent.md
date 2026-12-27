---
type: C4 System
title: Hermes Agent
status: stable
groma:
  id: hermes-agent
  technology: Python
description: Host agent runtime loading and driving the plugin
---

Host agent framework that loads the plugin via register(ctx), routes MessageEvent traffic, manages access control/pairing/cron delivery, provides STT/TTS services, and hosts plugin data storage (~/.hermes).

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [hermes-agent](hermes-agent.md) | [__init__.py](../../__init__.py) | Loads platform plugin | Python plugin API |
