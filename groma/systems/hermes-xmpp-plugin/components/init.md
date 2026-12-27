---
type: C4 Component
title: Plugin entry point
status: stable
groma:
  id: init
  parent: hermes-xmpp-plugin
  code:
    - scanner: python
      file: __init__.py
  technology: Python
description: Exposes the plugin register hook and version
---

Package root module exposing __version__ and re-exporting adapter.register for Hermes Agent plugin discovery.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [__init__.py](../../../../__init__.py) | [adapter.py](../../../../adapter.py) | Re-exports register hook | Python |
