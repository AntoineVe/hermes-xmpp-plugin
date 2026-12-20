---
id: doc-2
title: 'Private core imports: justified exceptions (v1.0.7)'
type: guide
created_date: '2026-12-19T15:51:00Z'
updated_date: '2026-12-19T15:51:00Z'
---
# Imports core prives justifies (Hermes Agent v1.0.7)

Apres TASK-5, le plugin importe encore deux modules core NON presents dans hermes_cli/data/plugin_api.json :
- speech.transcription.transcriber.transcribe_audio (import lazy dans adapter.py, branche VOICE de _on_message)
- tools.tts_tool.check_tts_requirements / text_to_speech_tool (import lazy dans adapter.py, _send_voice_reply_text)

Justification : a v1.0.7, il n existe AUCUN seam public cote consommation pour STT/TTS (plugin_api.json n offre que agent.transcription_provider / agent.tts_provider, modules de DEFINITION de providers ; PluginContext n expose que register_tts_provider / register_transcription_provider). Les adapters first-party bundled (ex. discord) utilisent ces memes modules prives, en import lazy function-level (plugins/platforms/discord/adapter.py:3050 et 3383) - le plugin XMPP suit exactement ce pattern.

Risque : ces chemins internes ne sont pas API (contrat plugins/AGENTS.md ; PR #102117 a deja casse des chemins). Mitigation :
- imports UNIQUEMENT lazy (jamais au chargement du module),
- gate CI "plugin-guard-v107" (.github/workflows/ci.yml) : scripts/audit_plugin_imports.py compare chaque import core a plugin_api.json et ECHOUE sur tout nouvel import prive non justifie ; la liste JUSTIFIED_EXCEPTIONS dans ce script est la seule source de tolerance,
- re-audit a chaque upgrade de Hermes (mettre a jour la liste si un seam public apparait).

Tous les autres imports core du plugin (gateway.config, gateway.platforms._shared/base/helpers, plugins.plugin_storage, hermes_constants) sont dans plugin_api.json (API publique v1.0.7).
