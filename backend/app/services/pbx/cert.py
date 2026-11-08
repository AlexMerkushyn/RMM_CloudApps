"""Renewal of the PBX web certificate (pbx.cloudapps.co.il, Apache :8443 — Linphone provisioning) — docs/asterisc/INTEGRATION_PLAN.md §4.1.

The key never leaves the PBX: the helper makes a new key and gives only a CSR (`cert.csr`); the portal gets the certificate for that CSR from Let's
Encrypt through DNS-01 with its Cloudflare token (the token never goes to the PBX); the helper installs it (`cert.install`: matches the key, the name,
the term, the chain; backup; reload; rollback) and the portal checks from outside that :8443 serves it. The daily run renews only when 30 days are
left and only after a person's renewal has succeeded once (`pbx_settings.cert_auto`, `cert_manual_ok_at`)."""
import asyncio
import logging
import os
import re
import secrets
import shutil
import ssl
from datetime import date, datetime, timezone
from typing import Awaitable, Callable, Optional

from app.services.pbx.contract import PbxError

logger = logging.getLogger(__name__)

DOMAIN = "pbx.cloudapps.co.il"
RENEW_BEFORE_DAYS = 30
WARN_DAYS = 14
RETRY_AFTER_FAILURE_H = 20          # a failed automatic run is not repeated sooner (Let's Encrypt limits failures)
LOCK_KEY, LOCK_TTL = "pbx:cert:lock", 1500


class CertError(Exception):
    """`step` says where it stopped; `message` is Hebrew and never holds a token or a key."""

    def __init__(self, step: str, message: str):
        self.step, self.message = step, message
        super().__init__(f"{step}: {message}")


def days_left(not_after: Optional[str]) -> Optional[int]:
    try:
        return (date.fromisoformat(str(not_after)[:10]) - datetime.now(timezone.utc).date()).days
    except ValueError:
        return None


# ---------- the lock (one renewal at a time, also across the worker and the beat) ----------

def _redis():
    import redis
    from app.core.config import settings
    return redis.from_url(settings.REDIS_URL, socket_timeout=5)


def take_lock() -> bool:
    try:
        return bool(_redis().set(LOCK_KEY, "1", nx=True, ex=LOCK_TTL))
    except Exception as exc:
        logger.error("PBX certificate lock unavailable (%s) — no renewal", type(exc).__name__)
        return False


def release_lock() -> None:
    try:
        _redis().delete(LOCK_KEY)
    except Exception:
        pass


def is_running() -> bool:
    try:
        return bool(_redis().exists(LOCK_KEY))
    except Exception:
        return False


# ---------- the certificate from Let's Encrypt for the PBX's CSR ----------

def csr_names(csr_pem: str) -> list[str]:
    from cryptography import x509
    csr = x509.load_pem_x509_csr(csr_pem.encode())
    san = csr.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return [n.lower() for n in san.get_values_for_type(x509.DNSName)]


def _reason(output: str, token: str) -> str:
    text = output.replace(token, "***") if token else output
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    hit = next((ln for ln in reversed(lines) if "Detail:" in ln or "rror" in ln or "ailed" in ln), lines[-1] if lines else "")
    return re.sub(r"\s+", " ", hit)[:300] or "certbot failed"


async def issue_by_csr(csr_pem: str, token: str, email: str) -> str:
    """The fullchain PEM for the CSR (`certbot certonly --csr`, DNS-01 through Cloudflare). The token lives in a 0600 file for the run and is
    removed in every case."""
    from app.services import tls_service as tls
    work = tls.DATA / f".pbxcert-{secrets.token_hex(6)}"
    os.mkdir(work, 0o700)
    try:
        for d in (tls.LE_DIR / "config", tls.LE_DIR / "work", tls.LE_DIR / "logs"):
            d.mkdir(parents=True, exist_ok=True)
        csr, creds = work / "req.csr", work / "cf.ini"
        csr.write_text(csr_pem)
        fd = os.open(creds, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(f"dns_cloudflare_api_token = {token}\n")
        full = work / "fullchain.pem"
        cmd = tls._certbot_base() + ["certonly", "--agree-tos", "--email", email, "--no-eff-email", "--csr", str(csr),
                                     "--authenticator", "dns-cloudflare", "--dns-cloudflare-credentials", str(creds),
                                     "--dns-cloudflare-propagation-seconds", "30",
                                     "--cert-path", str(work / "cert.pem"), "--chain-path", str(work / "chain.pem"), "--fullchain-path", str(full)]
        code, output = await tls._run(cmd, timeout=900)
        if code != 0 or not full.exists():
            raise CertError("issue", f"Let's Encrypt לא הנפיק תעודה: {_reason(output, token)}")
        return full.read_text()
    finally:
        shutil.rmtree(work, ignore_errors=True)


async def demo_issue(csr_pem: str, token: str, email: str) -> str:
    return "-----BEGIN CERTIFICATE-----\nDEMO\n-----END CERTIFICATE-----\n"


async def verify_served(host: str, domain: str = DOMAIN, port: int = 8443) -> str:
    """What :8443 really serves, over a connection that checks the chain and the name (the portal cannot reach the public address — no hairpin NAT —
    so it connects to the PBX's own address with the name for TLS). Returns the date it expires."""
    ctx = ssl.create_default_context()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port, ssl=ctx, server_hostname=domain), 15)
    except (OSError, ssl.SSLError, asyncio.TimeoutError):
        raise CertError("verify", "אחרי ההתקנה :8443 לא מציג תעודה תקפה לשם pbx.cloudapps.co.il")
    try:
        cert = writer.get_extra_info("ssl_object").getpeercert()
    finally:
        writer.close()
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc).date().isoformat()


async def demo_verify(host: str, domain: str = DOMAIN, port: int = 8443) -> str:
    raise CertError("verify", "demo")


async def renew(db, row, client, *, token: str, email: str, by: str, manual: bool,
                issue: Callable[[str, str, str], Awaitable[str]] = issue_by_csr,
                verify: Optional[Callable[..., Awaitable[str]]] = verify_served) -> dict:
    """One whole renewal; the result is stored in `row.cert_last` (and returned). Never raises for the expected failures."""
    now = datetime.now(timezone.utc)
    result = {"at": now.isoformat(), "ok": False, "step": None, "error": None, "by": by, "manual": manual, "not_after": None, "before": None}
    if not take_lock():
        return {**result, "step": "lock", "error": "חידוש אחר רץ כרגע"}
    try:
        try:
            before = await client.call("cert.status")
            result["before"] = (before or {}).get("not_after") if isinstance(before, dict) else None
        except PbxError as e:
            raise CertError("status", e.message)
        try:
            data = await client.call("cert.csr")
            csr = str((data or {}).get("csr_pem") or "") if isinstance(data, dict) else ""
        except PbxError as e:
            raise CertError("csr", e.message)
        try:
            if DOMAIN not in csr_names(csr):
                raise ValueError("name")
        except Exception:
            raise CertError("csr", "ה-CSR של המרכזייה לא מכיל את השם pbx.cloudapps.co.il")
        fullchain = await issue(csr, token, email)
        try:
            out = await client.call("cert.install", {"fullchain_pem": fullchain})
        except PbxError as e:
            raise CertError("install", e.message)
        installed = str((out or {}).get("not_after") or "") if isinstance(out, dict) else ""
        result["not_after"] = installed
        if verify is not None:
            served = await verify(row.host or "", DOMAIN)
            if installed and abs((date.fromisoformat(served) - date.fromisoformat(installed[:10])).days) > 1:
                raise CertError("verify", "ב-:8443 עדיין מוצגת תעודה אחרת מזו שהותקנה")
        result["ok"] = True
        row.last_status = {**(row.last_status or {}), "cert": {"cn": DOMAIN, "not_after": installed[:10]}}
        if manual:
            row.cert_manual_ok_at = now
    except CertError as e:
        result["step"], result["error"] = e.step, e.message
    except Exception as exc:                        # never the inner text: it may hold a path or a token
        logger.exception("PBX certificate renewal failed")
        result["step"], result["error"] = "internal", f"שגיאה פנימית ({type(exc).__name__})"
    finally:
        release_lock()
    row.cert_last = result
    await db.commit()
    return result
