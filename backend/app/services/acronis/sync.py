"""
Read-only copy of Acronis data into acr_* tables (docs/acronis/README.md). Runs in Celery (tasks/acronis_tasks.py).

Only GET calls through AcronisClient. Steps:
  tenants   GET /api/2/tenants?subtree_root_id=&lod=full (all pages) → tree, path, nearest customer
  usages    GET /api/2/tenants/usages?tenants=<≤100> → numeric (v1) id ↔ UUID, storage / workloads per tenant
  devices   GET /api/resource_management/v4/resource_statuses (all) → protection status, plans, last/next backup,
            CyberFit, OS, hardware, IP, online
  agents    GET /api/agent_manager/v2/agents → agent version
  storage   per customer, with a token scoped to it: GET /api/vault_manager/v1/vaults + /archives (sizes, counts)
  alerts    GET /api/alert_manager/v1/alerts?updated_at=gt(<ns>) — incremental
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.acronis import AcrAlert, AcrArchive, AcrDevice, AcrInfra, AcrSyncRun, AcrTenant, AcrUsage, AcrVault
from app.services.acronis.client import AcronisClient, AcronisError

log = logging.getLogger(__name__)

SKIP_TYPES = ("resource.group", "virtual_folder", "_folder", "resource.datacenter", "hosts_and_clusters")
CONCURRENCY = 4
ALERTS_FIRST_DAYS = 30
ALERTS_MAX_PER_RUN = 30000


def ts(value: Any) -> Optional[datetime]:
    if not value or not isinstance(value, str) or value.startswith("0001-"):
        return None
    try:
        v = value.replace("Z", "+00:00")
        if "." in v:      # nanoseconds → microseconds
            head, _, rest = v.partition(".")
            n = 0
            while n < len(rest) and rest[n].isdigit():     # only the leading digits: "013580294+00:00"
                n += 1
            frac, tz = rest[:n], rest[n:]
            v = f"{head}.{frac[:6]}{tz}"
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def flat_attrs(context: dict) -> dict:
    out: dict = {}
    for a in context.get("attributes") or []:
        kv = a.get("kvs")
        if kv:
            out.setdefault(a.get("name") or "", {}).update({x.get("key"): x.get("value") for x in kv})
    return out


def _int(v) -> Optional[int]:
    try:
        return int(str(v).strip('"'))
    except (TypeError, ValueError):
        return None


async def _pages(client: AcronisClient, path: str, params: dict, tenant_id: Optional[str] = None, max_items: int = 100000,
                 cursor_only: bool = False) -> list:
    """All pages. cursor_only: the next pages send only after (+limit) — Task Manager refuses filters next to a cursor."""
    items, after = [], None
    while True:
        p = dict(params)
        if after:
            p = {"after": after, "limit": params.get("limit", 100)} if cursor_only else {**p, "after": after}
        d = await client.get(path, params=p, tenant_id=tenant_id) or {}
        batch = d.get("items") or []
        items += batch
        after = ((d.get("paging") or {}).get("cursors") or {}).get("after")
        if not batch or not after or len(items) >= max_items or len(batch) < int(p.get("limit", 100)):
            return items


class Sync:
    def __init__(self, db: AsyncSession, client: AcronisClient, root_uuid: str, conn_id: int, options: Optional[dict] = None):
        # every row written / replaced belongs to this connection (another connection's data is never touched)
        self.db, self.client, self.root, self.conn, self.options = db, client, root_uuid, conn_id, options or {}
        self.lines: list[str] = []
        self.errors: list[dict] = []
        self.counts: dict = {}
        self.by_uuid: dict = {}
        self.by_numeric: dict = {}

    def note(self, text: str):
        self.lines.append(f"{datetime.now(timezone.utc).strftime('%H:%M:%S')} {text}")

    async def snapshot(self):
        n = await take_snapshot(self.db, int(self.options.get("stale_days") or 2))
        self.counts["snapshot_rows"] = n
        self.note(f"snapshot: {n} rows for today")

    def fail(self, step: str, err: Exception):
        self.errors.append({"step": step, "error": str(err)[:500]})
        self.note(f"⚠ {step}: {err}")

    # ---------- tenants ----------
    async def tenants(self):
        items = await _pages(self.client, "/api/2/tenants", {"subtree_root_id": self.root, "lod": "full", "limit": 1000})
        root = await self.client.get(f"/api/2/tenants/{self.root}")
        items = [root] + [t for t in items if t.get("id") != self.root]
        self.by_uuid = {t["id"]: t for t in items}

        def path_of(t):
            names, cur, seen = [], t, set()
            while cur and cur["id"] not in seen:
                seen.add(cur["id"])
                names.append(cur.get("name") or "")
                cur = self.by_uuid.get(cur.get("parent_id"))
            return " / ".join(reversed(names))

        def customer_of(t):
            cur, seen = t, set()
            while cur and cur["id"] not in seen:
                seen.add(cur["id"])
                if cur.get("kind") == "customer":
                    return cur["id"]
                cur = self.by_uuid.get(cur.get("parent_id"))
            return None
        rows = []
        for t in items:
            raw = {k: t.get(k) for k in ("contact", "contacts", "customer_id", "customer_type", "pricing_mode", "mfa_status",
                                         "language", "created_at", "updated_at", "production_start_date", "has_children",
                                         "ancestral_access")}
            rows.append({"uuid": t["id"], "name": t.get("name") or t["id"], "kind": t.get("kind") or "?", "parent_uuid": t.get("parent_id"),
                         "customer_uuid": customer_of(t), "path": path_of(t), "enabled": t.get("enabled"), "raw": raw,
                         "synced_at": func.now(), "connection_id": self.conn})
        await self._replace_tenants(rows)
        self.counts["tenants"] = len(rows)
        self.note(f"tenants: {len(rows)}")

    async def _replace_tenants(self, rows):
        keep = {r["uuid"] for r in rows}
        for i in range(0, len(rows), 500):
            stmt = insert(AcrTenant).values(rows[i:i + 500])
            await self.db.execute(stmt.on_conflict_do_update(index_elements=["uuid"], set_={
                c: getattr(stmt.excluded, c) for c in ("name", "kind", "parent_uuid", "customer_uuid", "path", "enabled", "raw", "synced_at", "connection_id")}))
        await self.db.execute(delete(AcrTenant).where(AcrTenant.connection_id == self.conn, AcrTenant.uuid.not_in(keep)))
        await self.db.commit()

    # ---------- usages (+ numeric ids) ----------
    async def usages(self):
        # one request = tenants of the same parent (Acronis: "have more then one parent" → 400), ≤100 each
        groups: dict = {}
        for uid, t in self.by_uuid.items():
            groups.setdefault(t.get("parent_id") or "", []).append(uid)
        batches = [lst[i:i + 100] for lst in groups.values() for i in range(0, len(lst), 100)]
        rows, numeric = [], {}
        unresolved = []

        async def fetch(batch):
            try:
                return ((await self.client.get("/api/2/tenants/usages", params={"tenants": ",".join(batch)})) or {}).get("items") or []
            except AcronisError as e:
                if e.status == 404 and len(batch) > 1:      # a tenant of the batch can't be resolved: halves until it is found
                    mid = len(batch) // 2
                    return await fetch(batch[:mid]) + await fetch(batch[mid:])
                if e.status == 404:
                    unresolved.append(uid_name(batch[0]))
                    return []
                self.fail("usages", e)
                return []

        def uid_name(uid):
            return (self.by_uuid.get(uid) or {}).get("name") or uid
        entries = []
        for batch in batches:
            entries += await fetch(batch)
        if unresolved:
            self.note(f"usages: no usage data for {len(unresolved)} tenants ({', '.join(unresolved[:5])})")
        for entry in entries:
            for u in entry.get("usages") or []:
                if u.get("tenant_id") is not None:
                    numeric[u["tenant_uuid"]] = int(u["tenant_id"])
                if not u.get("value") and not ((u.get("offering_item") or {}).get("quota") or {}).get("value"):
                    continue
                rows.append({"tenant_uuid": u.get("tenant_uuid") or entry.get("tenant"), "name": u.get("name") or "",
                             "usage_name": u.get("usage_name"), "type": u.get("type"), "edition": u.get("edition"),
                             "value": _int(u.get("value")), "unit": u.get("measurement_unit"),
                             "quota": _int(((u.get("offering_item") or {}).get("quota") or {}).get("value")),
                             "range_start": ts(u.get("range_start")), "infra_id": u.get("infra_id"), "connection_id": self.conn})
        for uid, num in numeric.items():
            await self.db.execute(AcrTenant.__table__.update().where(AcrTenant.uuid == uid, AcrTenant.connection_id == self.conn).values(numeric_id=num))
        await self.db.execute(delete(AcrUsage).where(AcrUsage.connection_id == self.conn))
        for i in range(0, len(rows), 1000):
            await self.db.execute(insert(AcrUsage).values(rows[i:i + 1000]))
        await self.db.commit()
        await self._infra({r["infra_id"] for r in rows if r.get("infra_id")})
        # the day's usage into the billing history (services/acronis/billing.py) — one row a day, Israel date
        from zoneinfo import ZoneInfo
        from app.services.acronis import billing
        try:
            self.counts["usage_history"] = await billing.snapshot_api(self.db, datetime.now(ZoneInfo("Asia/Jerusalem")).date(), self.conn)
            await self.db.commit()
        except Exception as e:          # the history never breaks the sync
            await self.db.rollback()
            self.note(f"usage history: {type(e).__name__}: {e}")
        self.by_numeric = {num: uid for uid, num in numeric.items()}
        self.counts["usages"] = len(rows)
        self.note(f"usages: {len(rows)} (ids for {len(numeric)} tenants)")

    async def _infra(self, ids: set):
        """Names of storage locations not known yet (GET /api/2/infra/{id})."""
        known = set((await self.db.execute(select(AcrInfra.id))).scalars().all())
        for iid in ids - known:
            try:
                d = await self.client.get(f"/api/2/infra/{iid}") or {}
                self.db.add(AcrInfra(id=iid, name=d.get("name") or iid, capabilities=d.get("capabilities") or []))
            except AcronisError as e:
                self.note(f"infra {iid}: {e}")
        await self.db.commit()

    async def _load_maps(self):
        # numeric tenant ids are per data center: only this connection's tenants
        res = await self.db.execute(select(AcrTenant.uuid, AcrTenant.numeric_id, AcrTenant.customer_uuid, AcrTenant.name)
                                    .where(AcrTenant.connection_id == self.conn))
        self.tenant_rows = {u: (n, c, name) for u, n, c, name in res.all()}
        self.by_numeric = {n: u for u, (n, c, name) in self.tenant_rows.items() if n is not None}

    def resolve(self, numeric) -> tuple[Optional[str], Optional[str]]:
        uid = self.by_numeric.get(_int(numeric))
        if not uid:
            return None, None
        return uid, (self.tenant_rows.get(uid) or (None, None, None))[1]

    # ---------- devices ----------
    async def devices(self):
        await self._load_maps()
        statuses = await _pages(self.client, "/api/resource_management/v4/resource_statuses", {"limit": 1000, "include_attributes": "true"})
        try:
            agents = await _pages(self.client, "/api/agent_manager/v2/agents", {"limit": 1000})
        except AcronisError as e:
            agents = []
            self.fail("agents", e)
        versions = {}
        for a in agents:
            cur = ((a.get("core_version") or {}).get("current") or {})
            if a.get("id"):
                versions[a["id"]] = f"{cur.get('release_id', '')}.{cur.get('build', '')}".strip(".")
        rows = []
        for s in statuses:
            ctx = s.get("context") or {}
            typ = ctx.get("type") or ""
            if any(x in typ for x in SKIP_TYPES) or not ctx.get("id"):
                continue
            attrs = flat_attrs(ctx)
            agent, default, hwi = attrs.get("agent", {}), attrs.get("default", {}), attrs.get("hwi", {})
            backup = next((p for p in s.get("policies") or [] if (p.get("type") or "").startswith("policy.backup")), {})
            tenant_uuid, customer_uuid = self.resolve(ctx.get("tenant_id"))
            ips = default.get("ip_addresses") or agent.get("residental_addresses")
            rows.append({
                "resource_id": ctx["id"].lower(), "tenant_uuid": tenant_uuid, "customer_uuid": customer_uuid,
                "tenant_numeric": _int(ctx.get("tenant_id")), "tenant_name": ctx.get("tenant_name"),
                "name": ctx.get("user_defined_name") or ctx.get("name") or ctx["id"], "type": typ, "agent_id": ctx.get("agent_id"),
                "online": (str(agent.get("is_online")) == "1") if "is_online" in agent else None,
                "agent_version": versions.get(ctx.get("agent_id")) or agent.get("version"),
                "os_name": agent.get("os_name") or default.get("operating_system"),
                "ip": ", ".join(ips) if isinstance(ips, list) else ips,
                "status": (s.get("aggregate") or {}).get("status"), "plan_names": (s.get("aggregate") or {}).get("names"),
                "last_backup": ts(backup.get("last_run") or backup.get("last_run_time")),
                "last_success": ts(backup.get("last_success_run") or backup.get("last_success_run_time")),
                "next_backup": ts(backup.get("next_run") or backup.get("next_run_time")),
                "cyberfit": _int(attrs.get("cyberfit", {}).get("cyberfit_score_value")),
                "license": (s.get("licensing") or {}).get("current_offering_item"),
                "hardware": {k: v for k, v in {
                    "cpu": hwi.get("cpu"), "cores": _int(hwi.get("cores")), "memory": _int(agent.get("memory_size")),
                    "disk_size": _int(hwi.get("disk_size")), "used_disk_size": _int(hwi.get("used_disk_size")),
                    "domain": hwi.get("domain"), "serial": hwi.get("serial_number"), "os_version": hwi.get("os_version"),
                    "bios": hwi.get("bios_version"), "virtual": agent.get("vm_host_type"),
                    "mac": agent.get("mac_addresses")}.items() if v not in (None, "", "None", "Default string")},
                "policies": s.get("policies") or [], "attributes": {k: v for k, v in attrs.items() if k in ("agent", "hwi", "cyberfit")},
                "acr_updated_at": ts(ctx.get("updated_at")), "synced_at": func.now(), "connection_id": self.conn})
        await self.db.execute(delete(AcrDevice).where(AcrDevice.connection_id == self.conn))
        for i in range(0, len(rows), 500):
            await self.db.execute(insert(AcrDevice).values(rows[i:i + 500]))
        await self.db.commit()
        self.counts["devices"] = len(rows)
        self.counts["agents"] = len(agents)
        self.note(f"devices: {len(rows)} (of {len(statuses)} resources), agents: {len(agents)}")

    # ---------- storage: per customer ----------
    async def storage(self):
        await self._load_maps()
        res = await self.db.execute(select(AcrTenant.uuid, AcrTenant.raw).where(AcrTenant.kind == "customer", AcrTenant.connection_id == self.conn))
        customers, closed = [], []
        for uid, raw in res.all():
            # the customer disabled access for its partner (ancestral_access=false): Acronis refuses a scoped token
            (closed if (raw or {}).get("ancestral_access") is False else customers).append(uid)
        self.counts["customers_no_access"] = len(closed)
        sem = asyncio.Semaphore(CONCURRENCY)
        vault_rows, archive_rows, done = [], [], []

        async def one(cust: str):
            async with sem:
                try:
                    vaults = await _pages(self.client, "/api/vault_manager/v1/vaults",
                                          {"limit": 1000, "includeStats": "true", "includeLastBackupTime": "true"}, tenant_id=cust)
                    archives = await _pages(self.client, "/api/vault_manager/v1/archives", {"limit": 1000, "includeStats": "true"}, tenant_id=cust)
                except AcronisError as e:
                    self.fail(f"storage {self.tenant_rows.get(cust, (0, 0, cust))[2]}", e)
                    return
                done.append(cust)
                for v in vaults:
                    vault_rows.append({"id": v["id"], "customer_uuid": cust, "tenant_numeric": _int(v.get("tenant_id")),
                                       "tenant_name": v.get("tenant_name"), "name": v.get("name"), "storage_type": v.get("storage_type"),
                                       "archive_count": _int(v.get("archive_count")), "backups_count": _int(v.get("backups_count")),
                                       "occupied_size": _int(v.get("occupied_data_size")), "backed_up_size": _int(v.get("backed_up_data_size")),
                                       "original_size": _int(v.get("original_data_size")), "last_backup": ts(v.get("last_backup_time")),
                                       "status": (v.get("status") or {}).get("status") if isinstance(v.get("status"), dict) else v.get("status"),
                                       "raw": {k: v.get(k) for k in ("uri", "free_space", "total_space", "immutable_size", "logical_archive_size", "last_seen_at", "organizational")},
                                       "synced_at": func.now(), "connection_id": self.conn})
                for a in archives:
                    st = a.get("stats") or {}
                    archive_rows.append({
                        "id": a["id"], "customer_uuid": cust, "tenant_numeric": _int(a.get("tenant_id")), "vault_id": a.get("vault_id"),
                        "resource_id": (a.get("resource_id") or "").lower() or None, "resource_name": a.get("resource_name"),
                        "resource_type": a.get("resource_type"), "agent_name": a.get("agent_name"), "plan_id": a.get("backup_plan_id"),
                        "plan_name": a.get("backup_plan_name"), "name": a.get("display_name") or a.get("name"), "type": a.get("type"),
                        "size": _int(a.get("size")), "data_size": _int(a.get("data_size")), "original_size": _int(a.get("original_data_size")),
                        "backup_count": _int(st.get("backup_count")), "first_backup": ts(st.get("first_backup")),
                        "last_backup": ts(a.get("last_backup_created")) or ts(st.get("last_backup")),
                        "last_backup_size": _int(st.get("last_backup_size")),
                        "encrypted": (a.get("encryption_algorithm") or "none") != "none" or bool(a.get("protected_by_password")),
                        "malware_found": a.get("malware_found"), "deleted": a.get("deleted"),
                        "raw": {k: a.get(k) for k in ("format", "logical_size", "immutable_size", "centralized_plan_id", "orphanage",
                                                       "description", "owner_name", "tenant_locator", "consistent")},
                        "synced_at": func.now(), "connection_id": self.conn})
        await asyncio.gather(*(one(c) for c in customers))
        if done:
            await self.db.execute(delete(AcrVault).where(AcrVault.customer_uuid.in_(done)))
            await self.db.execute(delete(AcrArchive).where(AcrArchive.customer_uuid.in_(done)))
        uniq_v = {r["id"]: r for r in vault_rows}
        uniq_a = {r["id"]: r for r in archive_rows}
        for rows, model in ((list(uniq_v.values()), AcrVault), (list(uniq_a.values()), AcrArchive)):
            for i in range(0, len(rows), 500):
                await self.db.execute(insert(model).values(rows[i:i + 500]).on_conflict_do_nothing())
        await self.db.commit()
        self.counts.update(customers=len(customers), vaults=len(uniq_v), archives=len(uniq_a))
        self.note(f"storage: {len(done)}/{len(customers)} customers, {len(uniq_v)} vaults, {len(uniq_a)} archives"
                  + (f"; {len(closed)} customers closed to the partner (ancestral access off)" if closed else ""))

    # ---------- alerts (incremental) ----------
    async def alerts(self):
        await self._load_maps()
        last = (await self.db.execute(select(func.max(AcrAlert.updated_at)).where(AcrAlert.connection_id == self.conn))).scalar()
        since = (last - timedelta(minutes=5)) if last else datetime.now(timezone.utc) - timedelta(days=ALERTS_FIRST_DAYS)
        ns = int(since.timestamp() * 1_000_000_000)
        items = await _pages(self.client, "/api/alert_manager/v1/alerts",
                             {"limit": 1000, "updated_at": f"gt({ns})", "order": "asc(updated_at)"}, max_items=ALERTS_MAX_PER_RUN)
        rows = []
        for a in items:
            det = a.get("details") or {}
            tenant = a.get("tenant") or {}
            uid = tenant.get("uuid") or self.by_numeric.get(_int(tenant.get("id")))
            cust = (self.tenant_rows.get(uid) or (None, None, None))[1] if uid else None
            rows.append({
                "id": a["id"], "tenant_uuid": uid, "customer_uuid": cust, "type": (a.get("type") or "")[:500],
                "category": det.get("category") if a.get("category", "").startswith("cti.") else a.get("category"),
                "severity": a.get("severity"), "title": (det.get("title") or a.get("type") or "")[:500],
                "description": det.get("description") or det.get("message"),
                "resource_id": (det.get("resourceId") or "").lower() or None, "resource_name": det.get("resourceName"),
                "plan_name": det.get("planName"), "created_at": ts(a.get("createdAt")), "updated_at": ts(a.get("updatedAt")),
                "raw": a, "connection_id": self.conn})
        uniq = {r["id"]: r for r in rows}
        rows = list(uniq.values())
        for i in range(0, len(rows), 500):
            stmt = insert(AcrAlert).values(rows[i:i + 500])
            await self.db.execute(stmt.on_conflict_do_update(index_elements=["id"], set_={
                c: getattr(stmt.excluded, c) for c in ("tenant_uuid", "customer_uuid", "severity", "title", "description",
                                                       "resource_id", "resource_name", "plan_name", "updated_at", "raw", "category", "connection_id")}))
        # alerts that disappeared from Acronis (dismissed / resolved) are not visible incrementally; keep 90 days locally
        await self.db.execute(delete(AcrAlert).where(AcrAlert.updated_at < datetime.now(timezone.utc) - timedelta(days=90)))
        await self.db.commit()
        self.counts["alerts_new_or_updated"] = len(rows)
        self.note(f"alerts: {len(rows)} new/updated since {since:%Y-%m-%d %H:%M}")


FULL = ("tenants", "usages", "devices", "storage", "alerts", "snapshot")


async def take_snapshot(db: AsyncSession, stale_days: int = 2) -> int:
    """Today's row in acr_daily for the account ("") and each customer: device states, stale, offline, storage, backups."""
    from zoneinfo import ZoneInfo
    from app.models.acronis import AcrDaily
    from app.services.acronis.reports import device_kind
    now = datetime.now(timezone.utc)
    day = datetime.now(ZoneInfo("Asia/Jerusalem")).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    rows: dict = {}

    def row(key):
        return rows.setdefault(key, {"day": day, "customer_uuid": key, "devices": 0, "ok": 0, "warning": 0, "error": 0, "critical": 0,
                                     "no_plan": 0, "stale": 0, "offline": 0, "storage": 0, "backups": 0})
    for d in (await db.execute(select(AcrDevice))).scalars():
        if device_kind(d.type) not in ("machine", "vm"):
            continue
        for key in ("", d.customer_uuid or None):
            if key is None:
                continue
            r = row(key)
            r["devices"] += 1
            st = d.status
            if st in ("idle", "ok", "running", "scheduled"):
                r["ok"] += 1
            elif st in ("warning", "error", "critical"):
                r[st] += 1
            elif st == "no_policies_applied" or not d.plan_names:
                r["no_plan"] += 1
            if d.plan_names and (not d.last_success or (now - d.last_success).days >= stale_days):
                r["stale"] += 1
            if d.online is False:
                r["offline"] += 1
    for cust, size, count in (await db.execute(select(AcrArchive.customer_uuid, func.sum(AcrArchive.size), func.sum(AcrArchive.backup_count))
                                               .group_by(AcrArchive.customer_uuid))).all():
        for key in ("", cust):
            if key is None:
                continue
            r = row(key)
            r["storage"] += int(size or 0)
            r["backups"] += int(count or 0)
    values = list(rows.values())
    for i in range(0, len(values), 500):
        stmt = insert(AcrDaily).values(values[i:i + 500])
        await db.execute(stmt.on_conflict_do_update(index_elements=["day", "customer_uuid"], set_={
            c: getattr(stmt.excluded, c) for c in ("devices", "ok", "warning", "error", "critical", "no_plan", "stale", "offline", "storage", "backups")}
            | {"taken_at": func.now()}))
    await db.commit()
    return len(values)


async def run(db: AsyncSession, client: AcronisClient, root_uuid: str, trigger: str, parts: Optional[tuple] = None,
              conn_id: int = 1, options: Optional[dict] = None) -> AcrSyncRun:
    parts = parts or FULL
    rec = AcrSyncRun(status="running", trigger=trigger, connection_id=conn_id)
    db.add(rec)
    await db.commit()
    run_id = rec.id                 # a failed part rolls back and expires `rec` — never read it after that
    s = Sync(db, client, root_uuid, conn_id, options)
    started = time.monotonic()
    for part in parts:
        try:
            await getattr(s, part)()
        except AcronisError as e:
            await db.rollback()
            s.fail(part, e)
        except Exception as e:      # never leave the run "running"
            await db.rollback()
            log.exception("acronis sync %s", part)
            s.fail(part, e)
    rec = await db.get(AcrSyncRun, run_id)
    rec.finished_at = datetime.now(timezone.utc)
    rec.status = "ok" if not s.errors else ("partial" if len(s.errors) < len(parts) + 5 else "error")
    rec.counts = {**s.counts, "seconds": round(time.monotonic() - started, 1)}
    rec.errors = s.errors or None
    rec.log = "\n".join(s.lines)[-20000:]
    await db.commit()
    return rec
