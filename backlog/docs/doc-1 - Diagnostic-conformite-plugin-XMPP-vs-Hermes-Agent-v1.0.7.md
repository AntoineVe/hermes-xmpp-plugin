---
id: doc-1
title: Diagnostic conformite plugin XMPP vs Hermes Agent v1.0.7
type: other
created_date: '2026-12-19T14:24:00Z'
updated_date: '2026-12-19T14:24:00Z'
---
Diagnostic de conformite du plugin xmpp-platform 2.0.0 (branche main, HEAD 1619291) avec Hermes Agent v1.0.7 stable (tag v1.0.7, release 2026-12-18).

== CONFORME ==
- Contrat adapter: XMPPAdapter(BasePlatformAdapter) implemente connect(*, is_reconnect=False), disconnect, send, get_chat_info; decouverte via register(ctx) exporte par __init__.py.
- Tous les kwargs passes a ctx.register_platform (setup_fn, env_enablement_fn, apply_yaml_config_fn, cron_deliver_env_var, standalone_sender_fn, allowed_users_env, allow_all_env, max_message_length, platform_hint, emoji, allow_update_command, pii_safe, is_connected, install_hint, validate_config, check_fn, required_env) sont des champs valides de PlatformEntry a v1.0.7 (gateway/platform_registry.py:47-208).
- Secrets lus via get_scoped_secret (gateway/platforms/_shared.py:61), jamais os.getenv pour les credentials.
- Dependances Python declarees via pyproject.toml [project].dependencies, lu par pm/plugin_declarations.py a v1.0.7.
- Securite: allowlist default-deny (XMPP_ALLOWED_USERS / XMPP_ALLOW_ALL_USERS), guard SSRF maison sur resolution DNS, OMEMO fail-closed, redaction de la cle aesgcm:// dans les logs, verification server-side de l avatar.

== BLOQUANT ==
- B1: adapter.py:36 importe en top-level "from tools.transcription_tools import transcribe_audio". Ce module n existe plus a v1.0.7 (404); transcribe_audio est deplace dans speech/transcription/transcriber.py:610. Consequence: ImportError au chargement du plugin par le gateway.

== RISQUES MAJEURS ==
- R1: imports de chemins internes non garantis (gateway.platforms._shared, gateway.platforms.base, gateway.config, tools.tts_tool, hermes_constants). Contrat plugins/AGENTS.md v1.0.7: les chemins internes ne sont pas API; PR #102117 a deja casse des chemins et la couche de compat a ete supprimee (fenetre terminee 2026-09-14). Allowlist officielle: hermes_cli/data/plugin_api.json; verifier avec "hermes plugins validate" / "hermes plugins doctor".
- R2: adapter.py:381 httpx.AsyncClient(follow_redirects=True) + guard SSRF applique sur l URL initiale seulement: un redirect HTTP vers une IP privee/loopback/link-local serait suivi sans re-verification (redirect-based SSRF). v1.0.7 fournit ssrf_redirect_guard / platform_http_client (gateway/platforms/helpers.py, tools.url_safety).
- R3: aucun dedup inbound (pas de MessageDeduplicator, gateway/platforms/helpers.py:30, ttl_seconds recommande 600): un replay de message apres reconnect (MAM, carbons, retry) serait traite et repondu une seconde fois.

== AMELIORATIONS (bonnes pratiques v1.0.7) ==
- A1: plugin.yaml contient install_hint et omemo_install_hint, champs inconnus du manifest v2 (warning + ignores). install_hint effectif est bien passe dans register(); nettoyer le manifest (mettre l info OMEMO dans description).
- A2: etat OMEMO stocke dans <hermes_home>/sessions/omemo.json; la convention sanctionnee v1.0.7 est plugin_data_dir("xmpp-platform") / plugin_db() (plugins/plugin_storage.py:27,37) -> <hermes_home>/plugin-data/xmpp-platform/.
- A3: display_tier / display_overrides existent dans PlatformEntry (gateway/platform_registry.py:129,133) avec display.platforms.<name> en override utilisateur; preferer la declaration a l ecriture manuelle de display.platforms.xmpp.tool_progress_grouping par post_install.py. Noter que post_install.py/post_uninstall.py ne sont PAS des hooks reconnus par le core v1.0.7: ils doivent etre lances a la main (comme documente dans le README).
- A4: incoherence max_message_length=4096 (register, adapter.py:2335) vs chunking wire MAX_MESSAGE_LENGTH=2000 (adapter.py:336). Clarifier: 0 = no limit + chunking adapter, ou declarer la vraie limite wire.
- A5: requirements.txt n est PAS lu par l installateur v1.0.7 (aucune reference dans pm/plugin_declarations.py / plugins_cmd_install.py); s appuyer sur pyproject [project].dependencies ou pip_dependencies dans plugin.yaml. Garder requirements.txt pour le dev uniquement.
- A6: couverture tests: 20 tests sur hermes_xmpp_plugin_common uniquement (passent, 1.14s); adapter.py, omemo_plugin.py, post_install.py, post_uninstall.py sans tests. Ajouter "hermes plugins validate" et "hermes plugins doctor" en CI.

Sources: tag v1.0.7 de NousResearch/hermes-agent (raw.githubusercontent.com), gateway/platforms/base.py, gateway/platform_registry.py, hermes_cli/plugins_context.py, pm/plugin_declarations.py, plugins/AGENTS.md, apps/docs/content/en/developer-guide/adding-platform-adapters.md et plugins/index.md.
