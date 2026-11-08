"""
Telephony — the company PBX (Asterisk / FreePBX), docs/asterisc/. The portal manages ONLY provisioning through the narrow
helper `pbx-portal-helper` on the PBX over SSH (services/pbx/); routes, trunks and the dialplan are never touched.

pbx_settings   one row (id=1): where the helper is (host, port, user), the pinned host key, the portal's own SSH key pair
               (the private key is Fernet-encrypted and never returned), the last check and the last status answer
users.pbx_extension   (users model) the internal number of a portal user — filled by an administrator
"""
from sqlalchemy import Boolean, Column, DateTime, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import Base


class PbxSettings(Base):
    __tablename__ = "pbx_settings"

    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    simulate = Column(Boolean, nullable=False, default=False, server_default="false")      # demo data, no connection (dev / training)
    host = Column(String(255), nullable=True)
    ssh_port = Column(Integer, nullable=False, default=22, server_default="22")
    ssh_user = Column(String(64), nullable=False, default="portalprov", server_default="portalprov")
    host_key = Column(Text, nullable=True)                   # the PBX's SSH host PUBLIC key line («ssh-ed25519 AAAA…») — pinned, never trust-on-first-use
    private_key_enc = Column(LargeBinary, nullable=True)     # the portal's key (OpenSSH PEM), Fernet
    public_key = Column(Text, nullable=True)                 # what goes into authorized_keys on the PBX
    key_created_at = Column(DateTime(timezone=True), nullable=True)
    last_check_at = Column(DateTime(timezone=True), nullable=True)
    last_check_ok = Column(Boolean, nullable=True)
    last_error = Column(Text, nullable=True)
    last_status = Column(JSONB, nullable=False, default=dict, server_default="{}")          # the last `status` answer (no secrets by contract)
    # the PBX web certificate (stage 4): renewal by CSR — the key stays on the PBX
    cert_auto = Column(Boolean, nullable=False, default=False, server_default="false")            # the daily renewal; only after a manual success
    cert_email = Column(String(255), nullable=True)                                                # the Let's Encrypt account e-mail (empty: the portal certificate's)
    cert_last = Column(JSONB, nullable=False, default=dict, server_default="{}")                   # the last run: at, ok, step, error, by, manual, not_after
    cert_manual_ok_at = Column(DateTime(timezone=True), nullable=True)                             # a person's renewal that succeeded (unlocks cert_auto)
    # stage 5: the monitor «a desk phone is not on the PBX» (services/pbx/monitor.py)
    monitor = Column(JSONB, nullable=False, default=dict, server_default="{}")                     # enabled, minutes, start, end, days, ignore (monitor.normalize)
    check_fails = Column(Integer, nullable=False, default=0, server_default="0")                   # consecutive failed status calls of the monitor
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class PbxPhone(Base):
    """A desk phone: MAC → internal number. The portal is the source of truth; /etc/ale-prov/phones.csv on the PBX is derived
    (every change is `phones.put` with the FULL list)."""
    __tablename__ = "pbx_phones"

    mac = Column(String(12), primary_key=True)               # 12 lower-case hex
    ext = Column(String(10), nullable=False)
    model = Column(String(80), nullable=True)
    note = Column(String(255), nullable=True)                # where it stands / who has it
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class PbxTemplateVersion(Base):
    """A version of the shared M7 settings template (the sanitized common.xml the PBX reports after `template.put`): history and rollback."""
    __tablename__ = "pbx_template_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    xml = Column(Text, nullable=False)
    settings = Column(Integer, nullable=False, default=0)
    dropped = Column(JSONB, nullable=False, default=list, server_default="[]")     # the personal / secret keys the helper threw away
    source = Column(String(16), nullable=False, default="portal")                   # portal | restore | pbx (what the PBX had when first seen)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PbxExtState(Base):
    """What the monitor saw of an extension: registered now or not, since when, and the last time it was registered. The PBX only says who is
    registered now, so the portal keeps the history itself (one row per extension)."""
    __tablename__ = "pbx_ext_state"

    ext = Column(String(10), primary_key=True)
    registered = Column(Boolean, nullable=False, default=False, server_default="false")
    devices = Column(Integer, nullable=False, default=0, server_default="0")
    last_registered_at = Column(DateTime(timezone=True), nullable=True)
    unregistered_since = Column(DateTime(timezone=True), nullable=True)          # when the monitor first saw it without a device (not earlier)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
