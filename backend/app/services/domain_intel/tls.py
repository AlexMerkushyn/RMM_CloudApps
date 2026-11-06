"""
TLS certificate checks. The certificate is always read with verification off, so an expired,
self-signed or mismatched certificate still gives its dates (the old checker returned nothing in
exactly that case, docs/DOMAIN_EVALUATION.md M1); trust is checked by a second handshake.
"""
import asyncio
import hashlib
import ssl

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import dsa, ec, ed25519, rsa
from cryptography.x509.oid import ExtensionOID, NameOID

from .common import iso, naive_utc, short_error, utcnow

TLS_VERSIONS = [("TLSv1.0", ssl.TLSVersion.TLSv1), ("TLSv1.1", ssl.TLSVersion.TLSv1_1),
                ("TLSv1.2", ssl.TLSVersion.TLSv1_2), ("TLSv1.3", ssl.TLSVersion.TLSv1_3)]


def _name_attr(name: x509.Name, oid) -> str | None:
    attrs = name.get_attributes_for_oid(oid)
    return attrs[0].value if attrs else None


def parse_cert(der: bytes) -> dict:
    cert = x509.load_der_x509_certificate(der)
    try:
        sans = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        sans = []
    key = cert.public_key()
    if isinstance(key, rsa.RSAPublicKey):
        key_desc, key_bits = "RSA", key.key_size
    elif isinstance(key, ec.EllipticCurvePublicKey):
        key_desc, key_bits = f"EC {key.curve.name}", key.curve.key_size
    elif isinstance(key, ed25519.Ed25519PublicKey):
        key_desc, key_bits = "Ed25519", 256
    elif isinstance(key, dsa.DSAPublicKey):
        key_desc, key_bits = "DSA", key.key_size
    else:
        key_desc, key_bits = type(key).__name__, None
    not_after = naive_utc(cert.not_valid_after_utc)
    not_before = naive_utc(cert.not_valid_before_utc)
    try:
        sig = cert.signature_hash_algorithm.name if cert.signature_hash_algorithm else None
    except Exception:
        sig = None
    return {
        "subject": _name_attr(cert.subject, NameOID.COMMON_NAME),
        "issuer": _name_attr(cert.issuer, NameOID.ORGANIZATION_NAME) or _name_attr(cert.issuer, NameOID.COMMON_NAME),
        "issuer_cn": _name_attr(cert.issuer, NameOID.COMMON_NAME),
        "self_signed": cert.issuer == cert.subject,
        "not_before": iso(not_before),
        "not_after": iso(not_after),
        "days_left": (not_after - utcnow()).days,
        "sans": sans[:100],
        "serial": format(cert.serial_number, "x"),
        "signature_hash": sig,
        "key": key_desc,
        "key_bits": key_bits,
        "sha256": hashlib.sha256(der).hexdigest(),
    }


def _verify_reason(exc: Exception) -> str:
    msg = str(exc)
    if isinstance(exc, ssl.SSLCertVerificationError):
        msg = exc.verify_message or msg
    low = msg.lower()
    if "expired" in low:
        return "expired"
    if "hostname mismatch" in low or "not valid for" in low:
        return "hostname_mismatch"
    if "self-signed" in low or "self signed" in low:
        return "self_signed"
    if "unable to get local issuer" in low:
        return "incomplete_chain"
    if "not yet valid" in low:
        return "not_yet_valid"
    if "unsupported protocol" in low or "protocol version" in low:
        return "old_protocol"
    return "untrusted"


async def _handshake(host: str, port: int, ctx: ssl.SSLContext, server_name: str, timeout: float):
    from .netguard import ensure_public
    await ensure_public(host)
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port, ssl=ctx, server_hostname=server_name), timeout)
    try:
        sslobj = writer.get_extra_info("ssl_object")
        return sslobj.getpeercert(binary_form=True), sslobj.version(), sslobj.cipher()
    finally:
        writer.close()


def _unverified_ctx(min_v=None, max_v=None) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    if min_v:
        try:
            ctx.set_ciphers("ALL:@SECLEVEL=0")
        except ssl.SSLError:
            pass
        ctx.minimum_version = min_v
        ctx.maximum_version = max_v
    return ctx


async def check_tls(host: str, port: int = 443, timeout: float = 8.0, versions: bool = False) -> dict:
    """
    {'status': valid|expired|hostname_mismatch|self_signed|incomplete_chain|untrusted|no_tls|unreachable,
     'cert': {...}, 'protocol', 'cipher', 'error', 'versions': {...}}
    """
    out: dict = {"host": host, "port": port, "status": None, "cert": None, "error": None}
    try:
        der, proto, cipher = await _handshake(
            host, port, _unverified_ctx(ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_3), host, timeout)
    except (ConnectionRefusedError, OSError, asyncio.TimeoutError) as e:
        if isinstance(e, ssl.SSLError):
            out.update(status="no_tls", error=short_error(e))
        else:
            out.update(status="unreachable", error=short_error(e) or "timeout")
        return out
    except Exception as e:
        out.update(status="no_tls", error=short_error(e))
        return out
    if not der:
        out.update(status="no_tls", error="השרת לא החזיר תעודה")
        return out
    out["cert"] = parse_cert(der)
    out["protocol"] = proto
    out["cipher"] = cipher[0] if cipher else None
    try:
        await _handshake(host, port, ssl.create_default_context(), host, timeout)
        out["status"] = "valid"
    except ssl.SSLError as e:
        out["status"] = _verify_reason(e)
        out["error"] = short_error(e)
    except Exception as e:
        out["status"] = "untrusted"
        out["error"] = short_error(e)
    if out["cert"]["days_left"] < 0:
        out["status"] = "expired"  # also when verification failed first for another reason
    if versions:
        out["versions"] = await tls_versions(host, port)
    return out


async def tls_versions(host: str, port: int = 443) -> dict:
    async def one(label, v):
        try:
            _, proto, _ = await _handshake(host, port, _unverified_ctx(v, v), host, 6)
            return label, True
        except ssl.SSLError as e:
            # our OpenSSL may refuse the old version itself: "unknown", not "disabled"
            if "no protocols available" in str(e).lower():
                return label, None
            return label, False
        except Exception:
            return label, False
    return dict(await asyncio.gather(*(one(l, v) for l, v in TLS_VERSIONS)))
