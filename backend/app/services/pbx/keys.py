"""The portal's SSH key pair for the PBX helper (ed25519). The private key is created here, encrypted (Fernet) by the caller and never
leaves the portal; only the public line goes to the PBX administrator for authorized_keys."""
import base64
import hashlib
from datetime import datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

COMMENT = "servicedesk-portal"
COMMENT_AMI = "servicedesk-portal-ami"


def generate(comment: str = COMMENT) -> tuple[str, str]:
    """(private OpenSSH PEM, public authorized_keys line)."""
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()).decode()
    public = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    return private, f"{public} {comment}"


def fingerprint(public_line: str) -> str:
    """`SHA256:…` of a public key line, as `ssh-keygen -lf` prints it ('' when the line is not a key)."""
    parts = (public_line or "").split()
    if len(parts) < 2:
        return ""
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except Exception:
        return ""
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def clean_host_key(line: str) -> str:
    """The PBX's host PUBLIC key: «ssh-ed25519 AAAA…» (what `cat /etc/ssh/ssh_host_ed25519_key.pub` prints, or an `ssh-keyscan` line
    without the host). Returns the normalized «type blob» pair or raises ValueError."""
    import asyncssh
    text = (line or "").strip().splitlines()[0].strip() if (line or "").strip() else ""
    parts = text.split()
    if len(parts) >= 3 and not parts[0].startswith("ssh-") and not parts[0].startswith("ecdsa-"):
        parts = parts[1:]                                      # an ssh-keyscan / known_hosts line: «host type blob»
    if len(parts) < 2:
        raise ValueError("bad host key")
    pair = f"{parts[0]} {parts[1]}"
    try:
        asyncssh.import_public_key(pair)
    except Exception:
        raise ValueError("bad host key")
    return pair


def now() -> datetime:
    return datetime.now(timezone.utc)
