"""
OMEMO plugin subclass for the Hermes XMPP platform adapter.

This file provides a concrete implementation of slixmpp-omemo's XEP_0384
plugin, adapted for a server-side bot that is expected to run unattended.
"""

import asyncio
import concurrent.futures
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import FrozenSet, Optional

from omemo.storage import JSONType, Just, Maybe, Nothing, Storage
from slixmpp import JID, Message
from slixmpp_omemo import XEP_0384, TrustLevel

logger = logging.getLogger(__name__)


class JSONFileStorage(Storage):
    """
    OMEMO Storage implementation backed by a single JSON file in the Hermes home.

    The OMEMO library reads/writes small JSON blobs for identity keys, sessions,
    device lists, and trust decisions. We keep a simple in-memory cache with a
    synchronous atomic file write so that a gateway restart doesn't lose state.
    """

    def __init__(self, path: Path):
        # Caching is disabled because the underlying file is the source of truth
        # and we don't want stale in-memory values across code reloads / restarts.
        super().__init__(disable_cache=True)
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            # Security (PR #37 targeted review, blocking finding): create the
            # store owner-only from the start. Path.write_text() would apply
            # 0666 & ~umask (typically 0644), leaving the key store readable
            # by other local users; os.open(..., 0o600) can never yield a mode
            # more permissive than 0o600, whatever the umask (decision-23 §1
            # mandates 0o600 on the OMEMO stores).
            fd = os.open(
                str(self._path), os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600
            )
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write("{}")
        else:
            # Repair a store degraded to 0644 by an earlier version: re-assert
            # 0o600 at load time (best effort — a read-only filesystem must not
            # prevent the plugin from starting).
            try:
                os.chmod(self._path, 0o600)
            except OSError as exc:
                logger.warning(
                    "OMEMO: could not enforce mode 0o600 on %s: %s", self._path, exc
                )
        try:
            self._data = json.loads(self._path.read_text())
        except (json.JSONDecodeError, OSError):
            self._data = {}
            self._write_sync("{}")
        self._save_lock = asyncio.Lock()
        # Dedicated single worker thread for store writes (PR #37 security
        # audit, blocking finding 1 / decision-23 §2): the flock must fence
        # EVERY store write, including a write whose awaiting task was
        # cancelled. A single owned thread lets drain_writes() wait for the
        # real end of the disk write before teardown releases the flock.
        self._io_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="omemo-store-io"
        )
        self._pending_lock = threading.Lock()
        self._pending_futures: set[concurrent.futures.Future] = set()

    async def _load(self, key: str) -> Maybe[JSONType]:
        if key in self._data:
            return Just(self._data[key])
        return Nothing()

    async def _store(self, key: str, value: JSONType) -> None:
        self._data[key] = value
        await self._save()

    async def _delete(self, key: str) -> None:
        self._data.pop(key, None)
        await self._save()

    def _write_sync(self, data: str) -> None:
        # Security (PR #37 targeted review, blocking finding): the tmp file must
        # be created owner-only — Path.write_text() applies 0666 & ~umask
        # (typically 0644) and tmp.replace() transfers that mode to the store.
        # os.open(..., 0o600) can never yield a mode more permissive than 0o600,
        # whatever the umask; the fchmod also fixes a stale tmp left behind by
        # a crashed older version (O_CREAT's mode only applies at creation),
        # and the chmod after replace repairs stores already degraded to 0644
        # (decision-23 §1 mandates 0o600 on the OMEMO stores).
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(str(tmp), os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(self._path)
        os.chmod(self._path, 0o600)
        try:
            dir_fd = os.open(str(self._path.parent), os.O_RDONLY)
        except OSError:
            dir_fd = None
        if dir_fd is not None:
            try:
                os.fsync(dir_fd)
            except OSError:
                pass
            finally:
                os.close(dir_fd)

    def _submit_write(self, data: str) -> concurrent.futures.Future:
        """Offload one atomic write to the owned single worker thread."""
        future = self._io_executor.submit(self._write_sync, data)
        with self._pending_lock:
            self._pending_futures.add(future)
        future.add_done_callback(self._discard_future)
        return future

    def _discard_future(self, future: concurrent.futures.Future) -> None:
        with self._pending_lock:
            self._pending_futures.discard(future)

    def drain_writes(self, timeout: float = 5.0) -> bool:
        """Wait until every in-flight worker-thread write has finished.

        Returns True when no write is running, False if ``timeout`` expired
        first. Synchronous so it can be awaited via ``asyncio.to_thread``
        without releasing the caller's guarantee on cancellation.
        """
        with self._pending_lock:
            pending = list(self._pending_futures)
        if not pending:
            return True
        _done, not_done = concurrent.futures.wait(pending, timeout=timeout)
        return not not_done

    async def _save(self) -> None:
        # Serialize under the lock (a consistent snapshot), then offload the
        # blocking disk write to the owned worker thread so the gateway's
        # event loop never stalls on I/O. The OMEMO state file grows over time
        # (sessions, device keys) and was being rewritten synchronously on
        # every encrypt, blocking the loop long enough to trip the liveness
        # watchdog.
        #
        # PR #37 security audit, blocking finding 1 (decision-23 §2): if the
        # awaiting task is cancelled, the lock MUST stay held until the worker
        # thread has actually finished writing; otherwise a late
        # tmp.replace() could cross the flock boundary after teardown released
        # it and race the next sender.
        async with self._save_lock:
            data = json.dumps(self._data, sort_keys=True, indent=2)
            future = self._submit_write(data)
            wrapped = asyncio.wrap_future(future, loop=asyncio.get_running_loop())
            try:
                await asyncio.shield(wrapped)
            except asyncio.CancelledError:
                # Keep holding _save_lock until the write completes. Shielded
                # sleeps so a repeated cancel cannot escape the drain.
                while not future.done():
                    try:
                        await asyncio.shield(asyncio.sleep(0.005))
                    except asyncio.CancelledError:
                        continue
                if not wrapped.cancelled():
                    wrapped.exception()
                raise

    async def flush(self) -> None:
        """Drain in-flight worker writes and persist the final snapshot.

        Idempotent helper used by the standalone adapter teardown before
        releasing the flock (decision-23 §2): it waits for any save still
        holding ``_save_lock`` (including a cancelled save draining its write),
        writes the final state, then confirms no worker write remains.
        """
        await self._save()
        await asyncio.to_thread(self.drain_writes, 5.0)

    def sanitize_device_lists(self) -> int:
        """Drop device IDs from device lists whose per-device keys are missing.

        The OMEMO library's SessionManager.create iterates every device ID in
        each /devices/<jid>/list and hard-crashes ("Maybe.fromJust: Nothing")
        on any entry whose /namespaces key does not exist. An earlier version
        of the pruning code removed per-device keys but left the IDs in the
        list, which broke OMEMO startup. This runs synchronously at plugin
        construction (before the session manager builds), repairs such
        corruption, and also drops stray per-device keys that belong to no
        listed device.

        Returns the number of keys removed.
        """
        removed = 0
        for key in list(self._data.keys()):
            if not (key.startswith("/devices/") and key.endswith("/list")):
                continue
            jid = key.split("/")[2]
            device_ids = list(self._data[key] or [])
            if not device_ids:
                continue
            # An entry is valid only if it has at least the /namespaces key,
            # which is the one the library requires with a hard from_just().
            valid = [
                device_id
                for device_id in device_ids
                if f"/devices/{jid}/{device_id}/namespaces" in self._data
            ]
            if len(valid) != len(device_ids):
                dropped = [d for d in device_ids if d not in valid]
                logger.warning(
                    "OMEMO: dropping %d dangling device-list entries for %s "
                    "(missing per-device keys): %s",
                    len(dropped), jid, dropped,
                )
                self._data[key] = valid
                removed += len(dropped)

        # Drop per-device keys that belong to no listed device (orphaned keys).
        listed: dict[str, set[int]] = {}
        for key in list(self._data.keys()):
            if key.startswith("/devices/") and key.endswith("/list"):
                jid = key.split("/")[2]
                listed[jid] = set(self._data[key] or [])
        for key in list(self._data.keys()):
            if not key.startswith("/devices/"):
                continue
            parts = key.split("/")
            # /devices/<jid>/<device_id>/<attr> - the JID itself contains
            # slashes only as a domain separator, so parts[2] is always the
            # full bare JID and parts[3] the device id.
            if len(parts) < 5:
                continue
            jid = parts[2]
            try:
                device_id = int(parts[3])
            except ValueError:
                continue
            if jid in listed and device_id not in listed[jid]:
                del self._data[key]
                removed += 1

        if removed:
            self._write_sync(json.dumps(self._data, sort_keys=True, indent=2))
            logger.info("OMEMO: sanitized device lists, removed %d keys", removed)
        return removed


class HermesOMEMO(XEP_0384):
    """
    Concrete OMEMO plugin for the Hermes XMPP adapter.

    Trust model:
      - XMPP_OMEMO_ALLOW_UNTRUSTED=true (default for BTBV): new devices are
        "blindly trusted" automatically. This is appropriate for a personal bot
        where you control both endpoints.
      - XMPP_OMEMO_ALLOW_UNTRUSTED=false: new devices must be manually approved.
        For an unattended server bot, this means replies to unknown devices will
        fail until you trust them. A tool/UI for managing trust is outside the
        scope of this adapter.
    """

    name = "xep_0384"
    description = "Hermes OMEMO Encryption"

    def __init__(self, xmpp, config: dict):
        super().__init__(xmpp, config)

        from plugins.plugin_storage import plugin_data_dir

        self._allow_untrusted = bool(config.get("allow_untrusted", True))
        self._storage_path = (
            Path(config["storage_path"])
            if config.get("storage_path")
            else plugin_data_dir("xmpp-platform") / "omemo.json"
        )
        self._storage = JSONFileStorage(self._storage_path)
        # Repair the store before the OMEMO session manager builds: an
        # earlier version of the pruning code removed per-device keys but left
        # their IDs in the device lists, and the library's SessionManager.create
        # hard-crashes ("Maybe.fromJust: Nothing") on any listed device whose
        # /namespaces key is missing. Dropping such dangling entries up front
        # both repairs that corruption and guards against future mismatches.
        self._storage.sanitize_device_lists()
        self._pending_manual_trust: asyncio.Queue[FrozenSet] = asyncio.Queue()

    @property
    def storage(self) -> Storage:
        return self._storage

    @property
    def _btbv_enabled(self) -> bool:
        return self._allow_untrusted

    async def prune_stale_sessions(self) -> int:
        """Remove OMEMO session state for devices that are no longer active.

        The OMEMO store grows without bound: every time we talk to a peer
        device we persist a double-ratchet session, and sessions for devices
        that have since been removed from the peer's device list are never
        cleaned up. Over time this balloons into hundreds of stale keys and
        can leave a desynced ratchet that fails to decrypt.

        This prunes, for every peer we have a device list for:
          - double-ratchet session keys for device IDs no longer in the list,
            under both the oldmemo and newmemo namespaces
          - the bot's own stale device entries (keep only the active device)

        Returns the number of keys removed.
        """
        storage = self._storage
        removed = 0

        try:
            own_device_id = (await storage.load_primitive("/own_device_id", int)).from_just()
        except Exception:
            own_device_id = None

        # Collect all bare JIDs that have a device list.
        jids = set()
        for key in list(storage._data.keys()):
            if key.startswith("/devices/") and key.endswith("/list"):
                jids.add(key.split("/")[2])

        for jid in jids:
            current = set(storage._data.get(f"/devices/{jid}/list", []) or [])
            # Prune double-ratchet sessions for devices no longer in the list,
            # under BOTH namespaces (oldmemo and newmemo). Session keys live
            # under /{namespace}/{jid}/{device_id}/{attr}, so the device id is
            # parts[3] of the split key (parts[4] is the attribute name).
            for namespace in ("eu.siacs.conversations.axolotl", "urn:xmpp:omemo:2"):
                prefix = f"/{namespace}/{jid}/"
                for key in list(storage._data.keys()):
                    if not key.startswith(prefix):
                        continue
                    parts = key.split("/")
                    if len(parts) < 5:
                        continue
                    try:
                        device_id = int(parts[3])
                    except ValueError:
                        continue
                    if device_id not in current:
                        del storage._data[key]
                        removed += 1

        # Prune the bot's own stale device entries, keeping only the active one.
        # IMPORTANT: the device ID must also be removed from the device list,
        # not just its per-device keys. The library's SessionManager.create
        # iterates every listed device and requires its /namespaces key; a
        # listed-but-keyless device crashes OMEMO startup with
        # "Maybe.fromJust: Nothing".
        if own_device_id is not None:
            own_jid = None
            for key in list(storage._data.keys()):
                if key.startswith("/devices/") and key.endswith("/list"):
                    if own_device_id in (storage._data.get(key, []) or []):
                        own_jid = key.split("/")[2]
                        break
            if own_jid:
                own_prefix = f"/devices/{own_jid}/"
                for key in list(storage._data.keys()):
                    if not key.startswith(own_prefix):
                        continue
                    parts = key.split("/")
                    if len(parts) < 4:
                        continue
                    device_id = parts[3]
                    if device_id == "list":
                        continue
                    try:
                        device_id = int(device_id)
                    except ValueError:
                        continue
                    if device_id != own_device_id:
                        del storage._data[key]
                        removed += 1
                # Remove the stale IDs from the device list itself.
                own_list_key = f"/devices/{own_jid}/list"
                own_list = storage._data.get(own_list_key, [])
                if own_list:
                    pruned_list = [d for d in own_list if d == own_device_id]
                    if len(pruned_list) != len(own_list):
                        storage._data[own_list_key] = pruned_list
                        removed += len(own_list) - len(pruned_list)

        if removed:
            await storage._save()
            logger.info("OMEMO: pruned %d stale session/device keys", removed)
        return removed

    async def reconcile_device_lists(self) -> int:
        """Drop peer device IDs that are inactive in every namespace (decision-22).

        The OMEMO library stores /devices/<jid>/list as an append-only union
        (new + old, omemo/session_manager.py:1115) and only marks a
        server-deleted device as active[namespace]=False (:1109), so a deleted
        device ID keeps resurfacing in the startup WARNINGs of
        get_device_information(). This pass removes, for PEER device lists
        only, any listed ID whose explicit /devices/<jid>/<id>/active record
        is a dict with ALL its namespaces False, together with its per-device
        keys /devices/<jid>/<id>/*.

        Invariants (fail-closed):
          - the bot's own JID list is NEVER touched (own JID detected via the
            /own_device_id storage key, like prune_stale_sessions' own branch);
          - an ID is kept on any doubt: active record absent, not a dict, an
            EMPTY dict, or any namespace still True;
          - /trust/... keys are never touched (trust is keyed by identity
            key, not device ID);
          - local store only, no re-publication to the server;
          - session keys /{ns}/{jid}/{id}/... are NOT deleted here: they are
            pruned by prune_stale_sessions now that the ID is no longer
            listed;
          - no exception ever propagates: startup must never crash on cleanup;
          - the kept list is assigned BEFORE the per-device subkeys are
            deleted, so a mid-pass exception cannot leave the list pointing
            at IDs whose active record is already gone (review P3.6, ticket
            #23; the __init__ sanitize remains the repair net for orphans).

        Returns the number of device IDs removed from peer lists. Returns 0
        (with a distinct WARNING) when the removals were computed but the
        storage save failed (review P3.5, ticket #23).
        """
        storage = self._storage
        removed = 0
        try:
            try:
                own_device_id = (
                    await storage.load_primitive("/own_device_id", int)
                ).from_just()
            except Exception:
                own_device_id = None

            # Detect the bot's own JID(s): any device list containing the own
            # device ID, plus the client's bound JID when available. These
            # lists are never reconciled.
            own_jids = set()
            if own_device_id is not None:
                for key in list(storage._data.keys()):
                    if key.startswith("/devices/") and key.endswith("/list"):
                        if own_device_id in (storage._data.get(key, []) or []):
                            own_jids.add(key.split("/")[2])
            try:
                if self.xmpp is not None and self.xmpp.boundjid:
                    own_jids.add(str(self.xmpp.boundjid.bare))
            except Exception:
                pass

            for key in list(storage._data.keys()):
                if not (key.startswith("/devices/") and key.endswith("/list")):
                    continue
                jid = key.split("/")[2]
                if jid in own_jids:
                    continue
                current = list(storage._data.get(key, []) or [])
                kept = []
                dropped = []
                for device_id in current:
                    active = storage._data.get(f"/devices/{jid}/{device_id}/active")
                    if (
                        isinstance(active, dict)
                        and active
                        and all(value is False for value in active.values())
                    ):
                        # Explicitly inactive in every namespace: drop the ID
                        # from the list; its per-device keys are deleted AFTER
                        # the kept list is assigned (review P3.6, ticket #23).
                        removed += 1
                        dropped.append(device_id)
                        logger.info(
                            "OMEMO: reconcile removed device %s/%s from the "
                            "device list (inactive in all namespaces)",
                            jid, device_id,
                        )
                    else:
                        # Fail-closed keep on any doubt (active record absent,
                        # malformed, or any namespace still active).
                        kept.append(device_id)
                        if active is not None and not isinstance(active, dict):
                            logger.warning(
                                "OMEMO: reconcile kept device %s/%s despite a "
                                "malformed active record (fail-closed)",
                                jid, device_id,
                            )
                if len(kept) != len(current):
                    # Review P3.6 (ticket #23): assign the kept list BEFORE
                    # deleting the per-device subkeys, so an exception during
                    # the deletion cannot leave the list pointing at IDs whose
                    # active record is already gone (fail-closed ordering; the
                    # __init__ sanitize remains the repair net for orphans).
                    storage._data[key] = kept
                    for device_id in dropped:
                        prefix = f"/devices/{jid}/{device_id}/"
                        for sub_key in list(storage._data.keys()):
                            if sub_key.startswith(prefix):
                                del storage._data[sub_key]
            if removed:
                try:
                    await storage._save()
                except Exception as exc:
                    # Review P3.5 (ticket #23): the removals were computed but
                    # not persisted — distinct WARNING and report 0 so callers
                    # do not log a false success.
                    logger.warning(
                        "OMEMO: reconcile computed %d removals but they were "
                        "not persisted (storage save failed): %s",
                        removed, exc,
                    )
                    return 0
                logger.info(
                    "OMEMO: reconciled device lists, removed %d inactive device IDs",
                    removed,
                )
        except Exception:
            logger.exception("OMEMO: device-list reconciliation failed (absorbed)")
        return removed

    async def recover_stale_session(
        self,
        sender_bare_jid: str,
        sender_device_id: int,
    ) -> bool:
        """Drop a desynced/stale session and re-establish it via a fresh key exchange.

        When a message fails to decrypt (NoSession or DecryptionFailed), the
        double-ratchet session with the sending device is broken. Real OMEMO
        clients recover by deleting the stale session and sending a fresh key
        exchange, so the next outbound message builds a new session actively
        (sends a prekey) and the peer's reply carries its own key exchange,
        putting both sides back in sync. Without this, every subsequent message
        from that device keeps failing and the plugin silently falls back to
        plaintext.

        This deletes the stored session keys for the device (both the oldmemo
        and newmemo namespaces) so the next encrypt() call for that device
        builds a fresh session. Returns True if any session keys were removed.
        """
        storage = self._storage
        removed = 0
        for namespace in ("eu.siacs.conversations.axolotl", "urn:xmpp:omemo:2"):
            prefix = f"/{namespace}/{sender_bare_jid}/{sender_device_id}/"
            for key in list(storage._data.keys()):
                if key.startswith(prefix):
                    del storage._data[key]
                    removed += 1
        if removed:
            await storage._save()
            logger.info(
                "OMEMO: dropped stale session for %s/%s (%d keys); "
                "next message will re-establish it",
                sender_bare_jid, sender_device_id, removed,
            )
        return removed > 0

    async def build_recovery_message(
        self,
        recipient_bare_jid: str,
        notice_text: str,
    ) -> Optional[Message]:
        """Send a fresh key exchange to a peer whose session was just dropped.

        Real OMEMO clients recover a desynced session by sending a new key
        exchange immediately, instead of waiting for the peer's next message.
        The message needs a non-empty body: under oldmemo only the body gets
        encrypted, so an empty body makes slixmpp-omemo return no stanza at
        all and the key exchange is never sent (the "produced no encrypted
        stanza" warning). The recipient client auto-processes the key
        material and silently re-establishes the ratchet; the body text may
        surface in some clients, which is acceptable for a recovery path.

        Returns the sent Message (for the caller to send a follow-up notice
        as a separate stanza), or None when encryption is unavailable.
        """
        client = self.xmpp
        if client is None or not client.is_connected():
            return None
        try:
            msg = client.make_message(mto=JID(recipient_bare_jid), mtype="chat")
            msg["body"] = "[Hermes] re-establishing our encryption session."
            msg["id"] = client.new_id()
            msg.set_to(JID(recipient_bare_jid))
            msg.set_from(client.boundjid)
            encrypted, _errors = await self.encrypt_message(
                msg,
                recipient_jids={JID(recipient_bare_jid)},
                identifier=recipient_bare_jid,
            )
            if encrypted is None:
                logger.warning(
                    "OMEMO: recovery key exchange for %s produced no encrypted stanza",
                    recipient_bare_jid,
                )
                return None
            encrypted.send()
            logger.info(
                "OMEMO: sent recovery key exchange to %s", recipient_bare_jid
            )
            return encrypted
        except Exception:
            logger.exception(
                "OMEMO: recovery key exchange to %s failed", recipient_bare_jid
            )
            return None

    async def _devices_blindly_trusted(
        self,
        blindly_trusted: FrozenSet,
        identifier: Optional[str] = None,
    ) -> None:
        """
        BTBV just accepted some devices. Log them so the operator can audit.
        """
        for device in blindly_trusted:
            logger.info(
                "OMEMO: device %s/%s blindly trusted (BTBV)",
                device.bare_jid,
                device.device_id,
            )

    async def _prompt_manual_trust(
        self,
        manually_trusted: FrozenSet,
        identifier: Optional[str] = None,
    ) -> None:
        """
        Manual trust fallback. For an unattended bot we cannot ask the user,
        so we either:
          - blindly trust if allow_untrusted is enabled, or
          - queue and warn so the operator knows replies to this device failed.
        """
        session_manager = await self.get_session_manager()
        for device in manually_trusted:
            if self._allow_untrusted:
                logger.info(
                    "OMEMO: auto-trusting %s/%s because XMPP_OMEMO_ALLOW_UNTRUSTED=true",
                    device.bare_jid,
                    device.device_id,
                )
                await session_manager.set_trust(
                    device.bare_jid,
                    device.device_id,
                    TrustLevel.BLINDLY_TRUSTED.value,
                )
            else:
                logger.warning(
                    "OMEMO: untrusted device %s/%s needs manual approval; "
                    "messages to it will fail until trusted",
                    device.bare_jid,
                    device.device_id,
                )
                await session_manager.set_trust(
                    device.bare_jid,
                    device.device_id,
                    TrustLevel.UNDECIDED.value,
                )
