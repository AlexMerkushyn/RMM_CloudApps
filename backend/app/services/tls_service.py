"""
SSL of the portal's own site (docs/PROJECT_STATE.md §5.14).

Certificates are kept in backend/data/tls/store/<id>/{fullchain.pem,privkey.pem} (key 0600, never sent by
the API). Let's Encrypt runs through certbot as the app user (config under backend/data/tls/letsencrypt),
HTTP-01 through the webroot that nginx serves, or DNS-01 through a Cloudflare integration. Putting a
certificate live is done only by the root helper /usr/local/sbin/servicedesk-nginx (sudo, see
scripts/install_tls_helper.sh), which writes nginx from its own template and rolls back on failure.
"""
import asyncio
import datetime as dt
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import ssl
import sys
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtensionOID, NameOID

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parents[2] / "data" / "tls"
STORE = DATA / "store"
WEBROOT = DATA / "webroot"
LE_DIR = DATA / "letsencrypt"
HELPER = "/usr/local/sbin/servicedesk-nginx"
NGINX_SITE = "/etc/nginx/sites-available/servicedesk"
CERTBOT = str(Path(sys.executable).parent / "certbot")
NAME_RE = re.compile(r"^(?=.{1,253}$)(\*\.)?([a-z0-9-]{1,63}\.)*[a-z0-9-]{1,63}$")
MAX_PEM = 200_000


class TlsError(ValueError):
    pass


# --- certificate parsing -------------------------------------------------------------------------

def _names(cert: x509.Certificate) -> list[str]:
    names = []
    try:
        san = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
        names += [n.lower() for n in san.get_values_for_type(x509.DNSName)]
        names += [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
    except x509.ExtensionNotFound:
        pass
    cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    if cn and cn[0].value.lower() not in names:
        names.insert(0, cn[0].value.lower())
    return names


def _key_desc(key) -> str:
    if isinstance(key, rsa.RSAPublicKey):
        return f"RSA {key.key_size}"
    if isinstance(key, ec.EllipticCurvePublicKey):
        return f"EC {key.curve.name}"
    return type(key).__name__


def cert_info(fullchain: bytes) -> dict:
    leaf = x509.load_pem_x509_certificates(fullchain)[0]
    issuer = leaf.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME) or leaf.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
    subject = leaf.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    return {
        "domains": _names(leaf),
        "issuer": (issuer[0].value if issuer else None) if leaf.issuer != leaf.subject else "חתימה עצמית",
        "subject": subject[0].value if subject else None,
        "not_before": leaf.not_valid_before_utc.replace(tzinfo=None),
        "not_after": leaf.not_valid_after_utc.replace(tzinfo=None),
        "serial": format(leaf.serial_number, "x")[:100],
        "fingerprint": leaf.fingerprint(hashes.SHA256()).hex(),
        "key_type": _key_desc(leaf.public_key()),
    }


def _pub(key) -> bytes:
    return key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def _order_chain(certs: list[x509.Certificate], key) -> list[x509.Certificate]:
    """Leaf (matching the key) first, then each issuer; unrelated certificates are dropped."""
    leaf = next((c for c in certs if _pub(c.public_key()) == _pub(key.public_key())), None)
    if leaf is None:
        raise TlsError("המפתח הפרטי אינו תואם לאף תעודה שהועלתה")
    chain, rest = [leaf], [c for c in certs if c is not leaf]
    while rest:
        nxt = next((c for c in rest if c.subject == chain[-1].issuer and c.subject != chain[-1].subject), None)
        if not nxt:
            break
        chain.append(nxt)
        rest.remove(nxt)
    return chain


def _load_key(data: bytes, password: str | None):
    pw = password.encode() if password else None
    for loader in (serialization.load_pem_private_key, serialization.load_der_private_key):
        try:
            return loader(data, password=pw)
        except TypeError:
            raise TlsError("המפתח הפרטי מוצפן — יש להזין סיסמה")
        except ValueError:
            continue
    raise TlsError("לא ניתן לקרוא את המפתח הפרטי (PEM/DER), או שהסיסמה שגויה")


def _load_certs(data: bytes) -> list[x509.Certificate]:
    try:
        return x509.load_pem_x509_certificates(data)
    except ValueError:
        try:
            return [x509.load_der_x509_certificate(data)]
        except ValueError:
            raise TlsError("לא ניתן לקרוא את התעודה (PEM/DER)")


def build_bundle(cert_data: bytes | None, key_data: bytes | None, chain_data: bytes | None = None,
                 pfx_data: bytes | None = None, password: str | None = None) -> tuple[bytes, bytes, dict]:
    """(fullchain PEM, unencrypted PKCS#8 key PEM, info) from PEM/DER files or a PFX/P12; raises TlsError."""
    for d in (cert_data, key_data, chain_data):
        if d and len(d) > MAX_PEM:
            raise TlsError("קובץ גדול מדי")
    if pfx_data:
        try:
            key, leaf, extra = pkcs12.load_key_and_certificates(pfx_data, password.encode() if password else None)
        except ValueError:
            raise TlsError("לא ניתן לפתוח את קובץ ה-PFX — סיסמה שגויה או קובץ פגום")
        if not key or not leaf:
            raise TlsError("בקובץ ה-PFX חסרים מפתח או תעודה")
        certs = [leaf, *(extra or [])]
    else:
        if not cert_data or not key_data:
            raise TlsError("נדרשים קובץ תעודה וקובץ מפתח פרטי (או קובץ PFX)")
        certs = _load_certs(cert_data) + (_load_certs(chain_data) if chain_data else [])
        key = _load_key(key_data, password)
    if not isinstance(key, (rsa.RSAPrivateKey, ec.EllipticCurvePrivateKey)):
        raise TlsError("סוג מפתח לא נתמך (נדרש RSA או EC)")
    chain = _order_chain(certs, key)
    fullchain = b"".join(c.public_bytes(serialization.Encoding.PEM) for c in chain)
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    info = cert_info(fullchain)
    if info["not_after"] < dt.datetime.utcnow():
        raise TlsError(f"התעודה פגה ב-{info['not_after']:%d/%m/%Y}")
    info["chain_length"] = len(chain)
    return fullchain, key_pem, info


def self_signed(names: list[str], days: int) -> tuple[bytes, bytes, dict]:
    key = ec.generate_private_key(ec.SECP256R1())
    alt = []
    for n in names:
        try:
            alt.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            alt.append(x509.DNSName(n))
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0]),
                         x509.NameAttribute(NameOID.ORGANIZATION_NAME, "RMM CloudApps (self-signed)")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256()))
    fullchain = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return fullchain, key_pem, cert_info(fullchain)


def validate_names(raw: list[str]) -> list[str]:
    out = []
    for n in raw:
        n = (n or "").strip().lower().rstrip(".")
        if not n:
            continue
        try:
            ipaddress.ip_address(n)
            out.append(n)
            continue
        except ValueError:
            pass
        if not NAME_RE.match(n):
            raise TlsError(f"שם לא תקין: {n}")
        out.append(n)
    if not out:
        raise TlsError("יש להזין לפחות שם אחד")
    if len(out) > 20:
        raise TlsError("עד 20 שמות")
    return list(dict.fromkeys(out))


def is_ip(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def covers(cert_domains: list[str], name: str) -> bool:
    for d in cert_domains:
        if d == name or (d.startswith("*.") and name.count(".") == d.count(".") and name.endswith(d[1:])):
            return True
    return False


# --- store ---------------------------------------------------------------------------------------

def store_dir(cert_id) -> Path:
    return STORE / str(cert_id)


def save(cert_id, fullchain: bytes, key_pem: bytes):
    STORE.mkdir(parents=True, exist_ok=True)
    os.chmod(STORE, 0o700)
    folder = store_dir(cert_id)
    folder.mkdir(mode=0o700, exist_ok=True)
    for name, data, mode in (("fullchain.pem", fullchain, 0o644), ("privkey.pem", key_pem, 0o600)):
        tmp = folder / f".{name}.{secrets.token_hex(4)}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, folder / name)


def read_fullchain(cert_id) -> bytes:
    return (store_dir(cert_id) / "fullchain.pem").read_bytes()


def remove(cert_id):
    shutil.rmtree(store_dir(cert_id), ignore_errors=True)


# --- certbot -------------------------------------------------------------------------------------

def _certbot_base() -> list[str]:
    return [CERTBOT, "--non-interactive", "--config-dir", str(LE_DIR / "config"), "--work-dir", str(LE_DIR / "work"),
            "--logs-dir", str(LE_DIR / "logs")]


async def _run(cmd: list[str], timeout: int = 600, stdin: bytes | None = None) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE if stdin is not None else None,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        outb, _ = await asyncio.wait_for(proc.communicate(stdin), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, "timeout"
    return proc.returncode, outb.decode("utf-8", "replace")


async def certbot_issue(cert_id, domains: list[str], email: str, challenge: str, staging: bool,
                        cloudflare_token: str | None = None, force: bool = False) -> tuple[bool, str]:
    """certonly for lineage <cert_id>; on success the files are copied into the store. Returns (ok, log)."""
    for d in (LE_DIR / "config", LE_DIR / "work", LE_DIR / "logs", WEBROOT / ".well-known" / "acme-challenge"):
        d.mkdir(parents=True, exist_ok=True)
    cmd = _certbot_base() + ["certonly", "--agree-tos", "--email", email, "--cert-name", str(cert_id),
                             "--key-type", "ecdsa", "--elliptic-curve", "secp256r1", "--no-eff-email"]
    cmd += ["--force-renewal"] if force else ["--keep-until-expiring"]
    if staging:
        cmd.append("--staging")
    creds = None
    if challenge == "dns-cloudflare":
        if not cloudflare_token:
            return False, "לא נבחר חשבון Cloudflare"
        creds = DATA / f".cf-{secrets.token_hex(6)}.ini"
        fd = os.open(creds, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(f"dns_cloudflare_api_token = {cloudflare_token}\n")
        cmd += ["--authenticator", "dns-cloudflare", "--dns-cloudflare-credentials", str(creds),
                "--dns-cloudflare-propagation-seconds", "30"]
    else:
        cmd += ["--webroot", "-w", str(WEBROOT)]
    for d in domains:
        cmd += ["-d", d]
    try:
        code, output = await _run(cmd)
    finally:
        if creds:
            creds.unlink(missing_ok=True)
    output = output[-8000:]
    if code != 0:
        return False, output
    live = LE_DIR / "config" / "live" / str(cert_id)
    try:
        save(cert_id, (live / "fullchain.pem").read_bytes(), (live / "privkey.pem").read_bytes())
    except OSError as e:
        return False, output + f"\n\ncopy failed: {e}"
    return True, output


async def certbot_delete(cert_id):
    await _run(_certbot_base() + ["delete", "--cert-name", str(cert_id)], timeout=60)


async def http01_selftest(domain: str) -> tuple[bool, str]:
    """Puts a file into the ACME webroot and fetches it over http://<domain>/ — what Let's Encrypt will do."""
    folder = WEBROOT / ".well-known" / "acme-challenge"
    folder.mkdir(parents=True, exist_ok=True)
    token = f"selftest-{secrets.token_hex(8)}"
    (folder / token).write_text(token)
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as c:
            r = await c.get(f"http://{domain}/.well-known/acme-challenge/{token}")
        if r.status_code == 200 and r.text.strip() == token:
            return True, f"http://{domain}/.well-known/acme-challenge/ נגיש"
        return False, f"http://{domain}/.well-known/acme-challenge/ החזיר {r.status_code}"
    except Exception as e:
        return False, f"http://{domain}/ לא נגיש מהשרת: {str(e)[:200]}"
    finally:
        (folder / token).unlink(missing_ok=True)


# --- root helper ---------------------------------------------------------------------------------

SPOOL = Path("/var/lib/servicedesk-tls")
SPOOL_WAIT = 120
SPOOL_PICKUP = 8        # the helper takes a request within milliseconds; not taken in 8 s = the queue is not running


def spool_available() -> bool:
    return os.access(SPOOL / "in", os.W_OK) and os.access(SPOOL / "out", os.R_OK | os.X_OK)


async def _helper_running() -> bool:
    """The oneshot servicedesk-nginx.service is processing the queue right now (no root needed to ask)."""
    code, out = await _run(["systemctl", "is-active", "servicedesk-nginx.service"], timeout=5)
    return out.strip() in ("active", "activating", "reloading")


async def _via_spool(command: str, request: dict | None) -> dict:
    """Queue mode (installed by install_tls_helper.sh): works under systemd NoNewPrivileges=yes, where sudo cannot."""
    name = f"{secrets.token_hex(16)}.json"
    tmp = SPOOL / "in" / f".{name}.tmp"
    tmp.write_text(json.dumps({"command": command, "request": request or {}}))
    os.replace(tmp, SPOOL / "in" / name)        # the .path unit reacts only to the complete file
    answer = SPOOL / "out" / name
    request = SPOOL / "in" / name
    for i in range(SPOOL_WAIT * 4):
        if i == SPOOL_PICKUP * 4 and request.exists() and not answer.exists() and not await _helper_running():
            break               # not picked up: fail fast instead of keeping the page waiting two minutes
        if answer.exists():
            try:
                data = json.loads(answer.read_text())
            except ValueError:
                await asyncio.sleep(0.25)
                continue
            try:
                answer.unlink()
            except OSError:
                pass            # 0640 root: the helper removes old answers itself
            data["installed"] = True
            return data
        await asyncio.sleep(0.25)
    try:
        (SPOOL / "in" / name).unlink()
    except OSError:
        pass
    return {"ok": False, "installed": True, "error": "רכיב הניהול של nginx לא ענה — התור servicedesk-nginx.path לא פעיל. "
            "תיקון על השרת: sudo bash scripts/install_tls_helper.sh (או: sudo systemctl reset-failed servicedesk-nginx.service "
            "servicedesk-nginx.path && sudo systemctl restart servicedesk-nginx.path)"}


# the oldest servicedesk-nginx this code works with (scripts/tls/servicedesk-nginx HELPER_VERSION); the helper is
# installed by hand (sudo bash scripts/install_tls_helper.sh) — a deploy does not update it
MIN_HELPER_VERSION = 3
HELPER_FIX = "sudo bash scripts/install_tls_helper.sh (בתיקיית הפורטל בשרת), ואז «החל על האתר»"


def helper_outdated(answer: dict, request: dict | None = None) -> str | None:
    """Hebrew reason when the installed helper is older than this code, or when it applied less than was asked."""
    if not answer.get("ok") or not answer.get("installed", True):
        return None
    v = answer.get("version")
    if not isinstance(v, int) or v < MIN_HELPER_VERSION:
        return (f"רכיב ה-nginx בשרת ישן (גרסה {v or 'לא ידועה'}, נדרשת {MIN_HELPER_VERSION}) — הוא לא מכיר חלק מההגדרות "
                f"(כניסת המנהרה של Cloudflare, הסרת כותרות Cloudflare בכניסה הישירה). לעדכון: {HELPER_FIX}")
    want = (request or {}).get("tunnel") or {}
    got = (answer.get("state") or {}).get("tunnel") or {}
    if want.get("enabled") and (not got.get("enabled") or got.get("port") != want.get("port")):
        return f"nginx הוחל בלי כניסת המנהרה שהתבקשה (פורט {want.get('port')}). לעדכון רכיב ה-nginx: {HELPER_FIX}"
    return None


async def helper(command: str, request: dict | None = None) -> dict:
    if spool_available():
        return await _via_spool(command, request)
    if not os.path.exists(HELPER):
        return {"ok": False, "installed": False, "error": "העוזר servicedesk-nginx לא מותקן (sudo bash scripts/install_tls_helper.sh)"}
    code, output = await _run(["sudo", "-n", HELPER, command], timeout=90,
                              stdin=json.dumps(request).encode() if request is not None else b"")
    if "no new privileges" in output:
        return {"ok": False, "installed": True, "error": "השירות רץ עם NoNewPrivileges ולכן sudo חסום — יש להריץ שוב "
                "sudo bash scripts/install_tls_helper.sh (מתקין מצב תור שעובד בלי sudo) ולהפעיל מחדש את השירות"}
    try:
        data = json.loads(output.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "installed": True, "error": output.strip()[-500:] or f"exit {code}"}
    data["installed"] = True
    return data


def nginx_server_names() -> list[str]:
    try:
        text = Path(NGINX_SITE).read_text()
    except OSError:
        return []
    m = re.search(r"^\s*server_name\s+([^;]+);", text, re.M)
    return [n for n in m.group(1).split() if n != "_"] if m else []


def nginx_unmanaged_https() -> bool:
    """The current (not yet portal-managed) site already serves HTTPS — e.g. set up by hand with certbot."""
    try:
        text = Path(NGINX_SITE).read_text()
    except OSError:
        return False
    return "servicedesk-nginx" not in text[:300] and bool(re.search(r"^\s*listen\s+[^;]*443", text, re.M))


async def live_check(server_name: str, port: int = 443) -> dict:
    """What nginx on this host really serves for <server_name> (connects to 127.0.0.1 with SNI)."""
    from app.services.domain_intel.tls import _handshake, _unverified_ctx, parse_cert
    try:
        der, proto, _ = await _handshake("127.0.0.1", port, _unverified_ctx(), server_name, 6)
    except Exception as e:
        return {"ok": False, "error": f"אין HTTPS בפורט {port}: {str(e)[:200] or type(e).__name__}"}
    cert = parse_cert(der)
    trusted = True
    try:
        ctx = ssl.create_default_context()
        await _handshake("127.0.0.1", port, ctx, server_name, 6)
    except Exception:
        trusted = False
    return {"ok": True, "protocol": proto, "trusted": trusted, "cert": cert}
