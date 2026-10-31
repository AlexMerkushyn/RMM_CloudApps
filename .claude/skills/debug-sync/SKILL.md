---
name: debug-sync
description: Diagnose a stuck or failing background sync in serviceSupport (M365, Acronis, Priority, C-Data, ScreenConnect, firewall, AD) from our own state only — Celery logs, Redis locks, last runs. Read-only; never calls the outside system.
---

# Diagnose a sync (read-only)

Never call Priority / Acronis / C-Data / ScreenConnect / Microsoft from here, never write to them, never delete a lock without the owner's word.

1. Services: `systemctl is-active servicedesk-api servicedesk-worker servicedesk-beat`; logs `journalctl -u servicedesk-worker -n 200 --no-pager` (the user's journal may need `sudo`; `backend/worker.log`, `beat.log`, `uvicorn.log` are the fallback).
2. Locks in Redis (read only): `redis-cli --scan --pattern '*:sync*'`, `... 'wr:lock'`, `... 'diag:full'`, `... 'PUSH_COMPANY*'`; `redis-cli ttl <key>` and `get <key>`. A lock with a TTL ends by itself — report it, do not delete.
3. Last runs from the DB (read-only SQL through a python one-liner using `app.db.session`, never an update): `m365_sync_runs`, `acr_sync_runs`, `priority_sync_runs` (+ `runs` endpoint), `cdata_sync_*`, `sc_*` sync status, `fw_pushes` / `fw_push_rejects`, `ad_sync_sources.last_push_at`. For each: started / finished / status / error / counts, and whether a run is «running» for hours.
4. Module switch and settings: is the module on (`module_status`), is the integration configured, did the last token / consent fail (`m365_tenants.status`, `last_error`), shrink guards (`SHRINK_GUARD`) that refused a much shorter list.
5. Name the cause with evidence (log line, row, TTL) and propose the fix: a retry through the module's own «סנכרון עכשיו», a restart of the worker (needs the sudo password from the session — ask if missing), or a code fix with a test. Report in Russian.
