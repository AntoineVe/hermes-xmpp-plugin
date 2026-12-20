---
id: TASK-7
title: >-
  feat: MUC plumbing - join XMPP_ALLOWED_ROOMS, groupchat inbound/outbound
  (chat_type=group)
status: Done
assignee: []
created_date: '2026-12-19T16:18:00Z'
updated_date: '2026-12-19T16:32:00Z'
labels:
  - backend
  - feature
dependencies: []
priority: high
type: feature
ordinal: 7000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Support XMPP MUC rooms (XEP-0045) so several agents/users can talk in a salon. Plumbing unit: register the slixmpp xep_0045 plugin (available in repo .venv), join the rooms listed in XMPP_ALLOWED_ROOMS (comma-separated room JIDs) on connect with nick from XMPP_MUC_NICK (default hermes), handle type=groupchat in _on_message (adapter.py ~1876-2150) producing chat_id = room bare JID, user_id = nick resource, chat_type=group via build_source (gateway/platforms/base.py ~4505), and route send()/_send_text (adapter.py ~811-1000) plus media to the room JID with type groupchat. Declare optional_env entries XMPP_ALLOWED_ROOMS and XMPP_MUC_NICK in plugin.yaml, and pass register() kwargs group_allowed_chats_env=XMPP_ALLOWED_ROOMS and allow_bots_env=XMPP_ALLOW_BOTS (adapter.py ~2368) per the core v1.0.7 group contract (gateway/platform_registry.py:145-160: allow_bots_env, group_allowed_chats_env, own_policy_env semantics; base.py _is_sender_authorized ~2203 and chat_type handling ~128/172/1520; bundled discord adapter chat_type=group usage ~1261/4128 as reference). Room-level authz rides the core group contract.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A type=groupchat stanza produces exactly one MessageEvent with chat_type group, chat_id = room bare JID and user_id = nick resource
- [x] #2 send() to a room JID emits a groupchat stanza (text and media paths)
- [x] #3 DM path unchanged: the existing 68 tests still pass
- [x] #4 hermes plugins validate exits 0
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
commit e07699b on main (adapter.py + plugin.yaml + tests/test_muc.py, +526/-13); verified: .venv pytest 76 passed, system 24 passed + 6 skipped, ruff clean, py_compile ok, LOAD_OK (23 register kwargs incl. group_allowed_chats_env=XMPP_ALLOWED_ROOMS, allow_bots_env=XMPP_ALLOW_BOTS, max_message_length=2000, display_overrides), plugins validate exit 0 ok=true, doctor --ci exit 0; functional MUC_PROOF_OK (outbound mtype=groupchat mto=room, inbound chat_type=group chat_id=room user_id=alice, events=1); DM path unchanged (68 pre-existing tests green); OMEMO untouched per decision-1 (room policy = TASK-9).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
commit e07699b on main (adapter.py + plugin.yaml + tests/test_muc.py, +526/-13); verified: .venv pytest 76 passed, system 24 passed + 6 skipped, ruff clean, py_compile ok, LOAD_OK (23 register kwargs incl. group_allowed_chats_env=XMPP_ALLOWED_ROOMS, allow_bots_env=XMPP_ALLOW_BOTS, max_message_length=2000, display_overrides), plugins validate exit 0 ok=true, doctor --ci exit 0; functional MUC_PROOF_OK (outbound mtype=groupchat mto=room, inbound chat_type=group chat_id=room user_id=alice, events=1); DM path unchanged (68 pre-existing tests green); OMEMO untouched per decision-1 (room policy = TASK-9).
<!-- SECTION:FINAL_SUMMARY:END -->
