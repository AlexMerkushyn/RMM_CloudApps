"""
Telephony — the company PBX (Asterisk / FreePBX), docs/asterisc/. The portal manages ONLY provisioning through the narrow
helper `pbx-portal-helper` on the PBX over SSH (services/pbx/); routes, trunks and the dialplan are never touched.

pbx_settings   one row (id=1): where the helper is (host, port, user), the pinned host key, the portal's own SSH key pair
               (the private key is Fernet-encrypted and never returned), the last check and the last status answer
users.pbx_extension   (users model) the internal number of a portal user — filled by an administrator
"""
import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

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
    # stage 6: the AMI listener (services/pbx/ami.py) — a separate tunnel account and key, the read-only AMI user
    ami_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    ami_ssh_user = Column(String(64), nullable=False, default="portalami", server_default="portalami")
    ami_user = Column(String(64), nullable=False, default="portal_ro", server_default="portal_ro")
    ami_secret_enc = Column(LargeBinary, nullable=True)         # the AMI user's secret, Fernet; never returned
    ami_private_key_enc = Column(LargeBinary, nullable=True)    # the tunnel key (OpenSSH PEM), Fernet
    ami_public_key = Column(Text, nullable=True)
    ami_key_created_at = Column(DateTime(timezone=True), nullable=True)
    security = Column(JSONB, nullable=False, default=dict, server_default="{}")            # stage B: thresholds and recipients (services/pbx/security.normalize)
    security_state = Column(JSONB, nullable=False, default=dict, server_default="{}")      # the last security.status baseline: ports, config hashes, admins, ssh (security.scan_status)
    blf_rows = Column(JSONB, nullable=False, default=list, server_default="[]")           # the BLF buttons the page lays over the template: [{ext, label}]
    admin_pwd_enc = Column(LargeBinary, nullable=True)          # the one admin password of the M7 phones (Fernet), sent to the PBX by admin.password.set
    admin_pwd_set_at = Column(DateTime(timezone=True), nullable=True)
    admin_pwd_set_by = Column(String(100), nullable=True)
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


class PbxCall(Base):
    """One call of the PBX (stage 6, docs/asterisc/INTEGRATION_ANALYSIS.md §5): built from the AMI events of one Linkedid (or by the demo simulator).
    Kept 12 months (`calls.purge`). Emergency numbers (100 / 101 / 102 / 112) are never written."""
    __tablename__ = "pbx_calls"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    linkedid = Column(String(64), unique=True, nullable=False)
    direction = Column(String(10), nullable=False, default="in")                 # in | out | internal
    state = Column(String(10), nullable=False, default="ringing", server_default="ringing", index=True)   # ringing | answered | ended
    started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_s = Column(Integer, nullable=True)                                  # talk time (answer → end)
    external_number = Column(String(40), nullable=True)                          # as the PBX saw it («anonymous» for a hidden one)
    number_key = Column(String(12), nullable=True, index=True)                   # the last 9 digits (calls.number_key)
    ext = Column(String(10), nullable=True, index=True)                          # who answered (in) / who dialled (out)
    rang_exts = Column(JSONB, nullable=False, default=list, server_default="[]")
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id = Column(UUID(as_uuid=True), nullable=True)
    match = Column(String(10), nullable=False, default="none", server_default="none")   # one | many | none | anonymous
    candidates = Column(JSONB, nullable=False, default=list, server_default="[]")        # the people of a «many» match (never more than 10)
    disposition = Column(String(10), nullable=True)                              # answered | missed | busy | failed | shidurit | ai («עוזר קולי»)
    trunk = Column(String(40), nullable=True)
    path = Column(String(16), nullable=True)                                     # secretary | group601 | smart_return | direct
    callback_at = Column(DateTime(timezone=True), nullable=True)                 # a missed call somebody called back
    callback_by = Column(String(255), nullable=True)
    source = Column(String(8), nullable=False, default="ami", server_default="ami")     # ami | sim
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PbxNumber(Base):
    """A phone number a person tied to a company (and maybe an employee) — wins over the employees' numbers. Never written to «עובדים»
    (that would put it in the Priority queue)."""
    __tablename__ = "pbx_numbers"

    number_key = Column(String(12), primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(UUID(as_uuid=True), nullable=True)
    note = Column(String(255), nullable=True)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PbxSecurityEvent(Base):
    """A security signal of the PBX (docs/asterisc/SECURITY_PLAN.md §4, stage B): a suspicious call or a registration from a new place, found by the
    portal itself (`services/pbx/security.py`). `key` makes it once-only; a person's «ack» removes it from the bell, never from the history. Numbers are
    kept as a prefix + length only."""
    __tablename__ = "pbx_security_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(160), unique=True, nullable=False)
    kind = Column(String(24), nullable=False, index=True)
    severity = Column(String(10), nullable=False)                                  # critical | high | medium
    ext = Column(String(10), nullable=True, index=True)
    title = Column(String(200), nullable=False)
    detail = Column(JSONB, nullable=False, default=dict, server_default="{}")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    mailed_at = Column(DateTime(timezone=True), nullable=True)
    ack_at = Column(DateTime(timezone=True), nullable=True)
    ack_by = Column(String(255), nullable=True)


class PbxRegSeen(Base):
    """Where an extension has been registered from: (number, IP, device family) — the baseline for «a registration from a new place»."""
    __tablename__ = "pbx_reg_seen"

    ext = Column(String(10), primary_key=True)
    ip = Column(String(64), primary_key=True)
    agent = Column(String(64), primary_key=True)                                   # the User-Agent without version digits (an update is not a new device)
    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), server_default=func.now())
