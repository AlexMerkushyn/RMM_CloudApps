"""Telephony (PBX) — the daily look at the web certificate and its renewal (services/pbx/cert.py, docs/asterisc/INTEGRATION_PLAN.md §4.1).
- pbx_cert_daily (beat, 04:40 UTC): refreshes the PBX status (for the bell) and renews the certificate when 30 days are left — only when
  the automatic renewal was switched on (it can be switched on only after a person's renewal succeeded).
- pbx_cert_renew: «חידוש עכשיו» from the page (the person's name is the argument)."""
import logging
from datetime import datetime, timedelta, timezone

from app.celery_app import celery_app
from app.tasks.async_runner import run_async

log = logging.getLogger(__name__)


async def _token() -> str:
    from app.core.security import decrypt_password
    from app.services import remote_access
    cfg = await remote_access.load(force=True)
    enc = cfg.get("cf_token_enc")
    return decrypt_password(enc.encode()) if enc else ""


async def _email(db, row) -> str:
    from sqlalchemy import select
    from app.models.tls import TlsCertificate
    if row.cert_email:
        return row.cert_email
    found = (await db.execute(select(TlsCertificate.acme_email).where(TlsCertificate.acme_email.isnot(None)).order_by(TlsCertificate.id.desc()).limit(1))).scalar()
    return found or ""


async def run_renewal(by: str, manual: bool) -> dict:
    from app.db.session import AsyncSessionLocal
    from app.services.pbx import cert, store
    from app.utils.audit_logger import log_audit_event
    async with AsyncSessionLocal() as db:
        row = await store.get_or_create(db)
        if not store.configured(row):
            return {"ok": False, "error": "החיבור לשרת הטלפוניה לא הוגדר"}
        try:
            token = "" if row.simulate else await _token()
        except Exception:
            token = ""
        email = await _email(db, row)
        if not row.simulate and not token:
            res = {"at": datetime.now(timezone.utc).isoformat(), "ok": False, "step": "token", "by": by, "manual": manual, "not_after": None, "before": None,
                   "error": "לא הוגדר טוקן Cloudflare בפורטל (ניהול ← גישה מרחוק)"}
        elif not row.simulate and not email:
            res = {"at": datetime.now(timezone.utc).isoformat(), "ok": False, "step": "email", "by": by, "manual": manual, "not_after": None, "before": None,
                   "error": "לא הוגדרה כתובת מייל לחשבון Let's Encrypt"}
        else:
            res = await cert.renew(db, row, store.build_client(row), token=token, email=email or "demo@example.invalid", by=by, manual=manual,
                                   issue=cert.demo_issue if row.simulate else cert.issue_by_csr, verify=None if row.simulate else cert.verify_served)
        row.cert_last = res
        await db.commit()
    await log_audit_event(user_name=by, action="PBX_CERT_RENEW", module="telephony", status=200 if res.get("ok") else 500,
                          details={"ok": res.get("ok"), "step": res.get("step"), "manual": manual, "not_after": res.get("not_after")})
    return res


async def _daily() -> dict:
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.pbx import cert, store
    from app.services.pbx.contract import PbxError
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "telephony"):
            return {"skipped": "module off"}
        row = await store.get_or_create(db)
        if not (store.configured(row) and row.enabled) or row.simulate:
            return {"skipped": "not connected"}
        try:
            status = await store.build_client(row).status()
        except PbxError as e:
            row.last_check_ok, row.last_error, row.last_check_at = False, e.message, datetime.now(timezone.utc)
            await db.commit()
            return {"ok": False, "error": e.code}
        row.last_check_ok, row.last_error, row.last_status, row.last_check_at = True, None, status, datetime.now(timezone.utc)
        await db.commit()
        left = cert.days_left(((status.get("cert") or {}) or {}).get("not_after"))
        last = row.cert_last or {}
        recent_fail = False
        if last.get("ok") is False and last.get("at"):
            try:
                recent_fail = datetime.fromisoformat(last["at"]) > datetime.now(timezone.utc) - timedelta(hours=cert.RETRY_AFTER_FAILURE_H)
            except ValueError:
                pass
        due = row.cert_auto and row.cert_manual_ok_at is not None and left is not None and left < cert.RENEW_BEFORE_DAYS and not recent_fail
    if not due:
        return {"checked": True, "days_left": left, "renewed": False}
    res = await run_renewal("system", manual=False)
    return {"checked": True, "days_left": left, "renewed": bool(res.get("ok")), "error": res.get("error")}


@celery_app.task(name="pbx_cert_daily")
def pbx_cert_daily():
    res = run_async(_daily())
    log.info("PBX certificate daily: %s", res)
    return res


@celery_app.task(name="pbx_cert_renew")
def pbx_cert_renew(by: str):
    res = run_async(run_renewal(by, manual=True))
    log.info("PBX certificate renewal by %s: ok=%s step=%s", by, res.get("ok"), res.get("step"))
    return {"ok": res.get("ok"), "step": res.get("step")}


async def _monitor() -> dict:
    """Every 5 minutes: one status call; who is registered goes to `pbx_ext_state` (the bell reads it). Only for a real connection that is switched on."""
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.pbx import monitor, store
    from app.services.pbx.contract import PbxError
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "telephony"):
            return {"skipped": "module off"}
        row = await store.get_or_create(db)
        if not (store.configured(row) and row.enabled) or row.simulate or not monitor.normalize(row.monitor)["enabled"]:
            return {"skipped": "not connected or monitor off"}
        now = datetime.now(timezone.utc)
        try:
            status = await store.build_client(row).status()
        except PbxError as e:
            row.check_fails, row.last_check_ok, row.last_error, row.last_check_at = (row.check_fails or 0) + 1, False, e.message, now
            await db.commit()
            return {"ok": False, "error": e.code, "fails": row.check_fails}
        row.check_fails, row.last_check_ok, row.last_error, row.last_status, row.last_check_at = 0, True, None, status, now
        await monitor.record(db, status, now)
        from app.services.pbx import security
        cfg = security.normalize(row.security)
        n = await security.scan_registrations(db, status, cfg, now)
        await db.commit()                     # the protection state (security.status, bans) is read every minute by pbx_bans_tick
        if n:
            await _security_mail(db, cfg)
        return {"ok": True, "security": n}


@celery_app.task(name="pbx_monitor_tick")
def pbx_monitor_tick():
    return run_async(_monitor())


SKIP_TEXT = {"module off": "מודול הטלפוניה כבוי", "not connected": "החיבור לשרת הטלפוניה לא הוגדר או כבוי", "demo": "מצב הדגמה",
             "security off": "מעקב האבטחה כבוי"}


async def _bans() -> dict:
    """Every minute (owner 2026-11-18: the office was banned by fail2ban and nobody knew for 30 minutes): the protection state of the PBX
    (`security.status`, helper v4+: fail2ban bans, ports, configuration hashes, admins, the firewall from v8) against the rules — a ban of OUR
    address is critical (e-mail at once, its own bell item). Only for a real connection that is switched on; the helper answers it at most once
    per 20 s. Every run leaves its result in `security_state.check` ({at, ok, reason}) — the «אבטחה» tab and the bell show a check that does not
    run (the PBX agent saw no security.status call from production since 2026-11-12, and nobody could tell why)."""
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.pbx import devices, security, store
    from app.services.pbx.contract import PbxError
    async with AsyncSessionLocal() as db:
        now = datetime.now(timezone.utc)
        row = await store.get_or_create(db)
        cfg = security.normalize(row.security)
        reason = None
        if not module_enabled(await get_module_settings(db), "telephony"):
            reason = "module off"
        elif not (store.configured(row) and row.enabled):
            reason = "not connected"
        elif row.simulate:
            reason = "demo"
        elif not cfg["enabled"]:
            reason = "security off"                     # NOT the desk-phone monitor: switching that off silenced this check before 2.38.1

        def mark(ok: bool, why: str) -> None:
            prev = row.security_state or {}
            last_ok = now.isoformat() if ok else (prev.get("check") or {}).get("last_ok")
            row.security_state = {**prev, "check": {"at": now.isoformat(), "ok": ok, "reason": why, "last_ok": last_ok}}

        if reason:
            if reason not in ("module off",):
                mark(False, SKIP_TEXT[reason])
                await db.commit()
            log.info("pbx_bans_tick skipped: %s", reason)
            return {"skipped": reason}
        client = store.build_client(row)
        try:
            data = await client.security_status()
        except PbxError as e:
            mark(False, "גרסת ה-helper במרכזייה ישנה (צריך 4 ומעלה)" if e.code == "bad_request" else f"המרכזייה לא ענתה: {e.message}")
            await db.commit()
            log.warning("security.status failed: %s", e.code)
            return {"ok": False, "error": e.code}
        prev = row.security_state or {}
        n, cur = await security.scan_status(db, data, cfg, prev, now, await devices.our_addresses(db, cfg, now))
        row.security_state = {**cur, **{k: prev[k] for k in ("lockdown", "check", "ports_mail") if k in prev}}
        mark(True, "")
        await security.settle_noise(db, now)                      # RTP / ephemeral «new ports» of before 2.38.2 — checked by the portal itself
        await db.commit()                                         # the events and the baseline first: nothing below may lose them
        try:
            version = int(((data.get("versions") or {}).get("helper")) or (row.last_status or {}).get("helper_version") or 0)
        except (TypeError, ValueError):
            version = 0
        if version >= 7:                                          # the red button state (helper v7): shown in the bell while it is on
            try:
                lock = (await client.restrictions()).get("lockdown") or {"on": False}
                row.security_state = {**row.security_state, "lockdown": lock}
                await db.commit()
            except PbxError as e:                                 # rate-limited (someone has «הגבלות» open) — next minute
                log.info("restrictions.get skipped: %s", e.code)
        if n:
            await _security_mail(db, cfg)
        try:                                                      # ports: one short e-mail a day, never per port (owner 2026-11-19)
            from app.services import portal_address
            link = f"{((await portal_address.direct_base(db)) or '').rstrip('/')}/telephony?tab=security"
            day = await security.ports_digest(db, cfg, row.security_state, link, now)
            if day:
                row.security_state = {**row.security_state, "ports_mail": day}
                await db.commit()
        except Exception as e:                                    # the mail never breaks the check
            await db.rollback()
            log.warning("PBX ports digest failed: %s", type(e).__name__)
        return {"ok": True, "security": n, "our_bans": len(row.security_state.get("our_bans") or [])}


@celery_app.task(name="pbx_bans_tick")
def pbx_bans_tick():
    return run_async(_bans())


async def _purge() -> int:
    from app.db.session import AsyncSessionLocal
    from app.services.pbx import calls
    async with AsyncSessionLocal() as db:
        from app.services.pbx import security
        n = await calls.purge(db)
        await security.purge(db)
        await db.commit()
        return n


async def _close_stale() -> int:
    from app.db.session import AsyncSessionLocal
    from app.services.pbx import calls
    async with AsyncSessionLocal() as db:
        n = await calls.close_stale(db)
        await db.commit()
    if n:
        from app.services.pbx import events
        await events.publish()
    return n


@celery_app.task(name="pbx_calls_close_stale")
def pbx_calls_close_stale():
    """Every 10 minutes: a call «in progress» for more than 4 hours lost its end (restart of the listener, broken link) and is closed."""
    n = run_async(_close_stale())
    if n:
        log.info("PBX calls closed as stale: %s", n)
    return n


@celery_app.task(name="pbx_calls_purge")
def pbx_calls_purge():
    """The journal of calls keeps 12 months (personal data)."""
    n = run_async(_purge())
    log.info("PBX calls purge: %s removed", n)
    return n


async def _security_mail(db, cfg) -> dict:
    from app.services import portal_address
    from app.services.pbx import security
    link = f"{((await portal_address.direct_base(db)) or '').rstrip('/')}/telephony?tab=security"
    res = await security.mail_new(db, cfg, link)
    await db.commit()
    return res


async def _security_tick() -> dict:
    """Every minute: the outgoing calls of the last minutes against the rules (services/pbx/security.py). Reads only our journal; no PBX call."""
    from app.core.permissions import module_enabled
    from app.db.session import AsyncSessionLocal
    from app.dependencies import get_module_settings
    from app.services.pbx import security, store
    async with AsyncSessionLocal() as db:
        if not module_enabled(await get_module_settings(db), "telephony"):
            return {"skipped": "module off"}
        row = await store.get_or_create(db)
        cfg = security.normalize(row.security)
        if not row.enabled or row.simulate or not cfg["enabled"]:
            return {"skipped": "not connected or monitoring off"}
        n = await security.scan_calls(db, cfg)
        await db.commit()
        mailed = await _security_mail(db, cfg) if n or cfg["emails"] else {}
        return {"new": n, "mail": mailed}


@celery_app.task(name="pbx_security_tick")
def pbx_security_tick():
    return run_async(_security_tick())
