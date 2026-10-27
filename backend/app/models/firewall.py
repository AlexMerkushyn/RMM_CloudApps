"""
Firewalls of the customers — FortiGate (docs/FIREWALL.md, services/firewall/). The FortiGate itself pushes: an
Automation Stitch (scheduled / on events) runs read-only CLI commands and sends their output by a webhook (outbound HTTPS)
to POST /api/integrations/fortigate/push. The portal never connects to a firewall and keeps no password of it.

fw_sources    one per company: the push token (only its SHA-256), the last push
fw_devices    one FortiGate (by serial number): model, firmware, HA, licences, VPN, interfaces, checks — from its last status
fw_configs    configuration backups: a row only when the configuration changed (SHA-256), gzip + Fernet encrypted
fw_events     events the FortiGate sent (reboot, HA failover, licence, configuration change…)
fw_pushes     every push (kind, size, result, a short preview) — what really arrived (the setup check)
fw_push_rejects  pushes the portal refused (a wrong / replaced token, another company's FortiGate) — why «לא מדווח»
"""
import uuid

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class FwSource(Base):
    __tablename__ = "fw_sources"

    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    token_hash = Column(String(64), nullable=True, unique=True, index=True)
    token_hint = Column(String(16), nullable=True)
    token_created_at = Column(DateTime(timezone=True), nullable=True)
    token_created_by = Column(String(255), nullable=True)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")
    last_push_at = Column(DateTime(timezone=True), nullable=True)
    last_ip = Column(String(64), nullable=True)
    # SFTP drop account of the company (configuration backups, services/firewall/sftp.py): upload only, never read
    sftp_user = Column(String(40), nullable=True, unique=True)
    sftp_pass_hash = Column(String(64), nullable=True)
    sftp_last_at = Column(DateTime(timezone=True), nullable=True)
    portal_host = Column(String(255), nullable=True)     # the portal address of the last push (Host)


class FwLink(Base):
    """One more FortiGate of a company (2026-10-14): its own token, SFTP drop account and block options. The company's
    first connection stays in fw_sources (unchanged); a new token here never stops the other FortiGates of the company."""
    __tablename__ = "fw_links"

    id = Column(Integer, primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String(120), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    token_hash = Column(String(64), nullable=True, unique=True, index=True)
    token_hint = Column(String(16), nullable=True)
    token_created_at = Column(DateTime(timezone=True), nullable=True)
    token_created_by = Column(String(255), nullable=True)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")     # hour, minute, syntax, events, vdoms
    sftp_user = Column(String(40), nullable=True, unique=True)
    sftp_pass_hash = Column(String(64), nullable=True)
    sftp_last_at = Column(DateTime(timezone=True), nullable=True)
    device_id = Column(Integer, ForeignKey("fw_devices.id", ondelete="SET NULL"), nullable=True)   # the FortiGate that pushes with it
    last_push_at = Column(DateTime(timezone=True), nullable=True)
    last_ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class FwSettings(Base):
    """One row (id=1): the SFTP receiver of configuration backups — off until an approved port is set (owner 2026-10-10)."""
    __tablename__ = "fw_settings"

    id = Column(Integer, primary_key=True, default=1)
    sftp_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    sftp_port = Column(Integer, nullable=True)            # the port the receiver listens on (on this server)
    sftp_public_host = Column(String(255), nullable=True)  # what the FortiGate connects to (empty = the portal's host)
    sftp_public_port = Column(Integer, nullable=True)      # if NAT maps another outside port (empty = sftp_port)
    host_key_enc = Column(LargeBinary, nullable=True)      # the server's SSH key (Fernet) — the fingerprint stays the same
    max_mb = Column(Integer, nullable=False, default=20, server_default="20")
    alerts = Column(JSONB, nullable=False, default=dict, server_default="{}")      # services/firewall/alerts.normalize
    psirt_at = Column(DateTime(timezone=True), nullable=True)                      # last refresh of the advisories
    psirt_error = Column(Text, nullable=True)
    catalog_at = Column(DateTime(timezone=True), nullable=True)                    # last read of the Upgrade Path Tool
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class FwDevice(Base):
    __tablename__ = "fw_devices"

    id = Column(Integer, primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    serial = Column(String(64), nullable=False, unique=True)
    hostname = Column(String(255), nullable=True)
    alias = Column(String(120), nullable=True)           # the team's own name (owner 2026-10-27); shown instead of the reported hostname
    model = Column(String(120), nullable=True)
    version = Column(String(40), nullable=True)          # 7.2.8
    build = Column(String(20), nullable=True)
    release = Column(String(40), nullable=True)          # GA.M / GA.F / Feature …
    ha = Column(JSONB, nullable=False, default=dict, server_default="{}")
    perf = Column(JSONB, nullable=False, default=dict, server_default="{}")
    licenses = Column(JSONB, nullable=False, default=list, server_default="[]")
    vpn = Column(JSONB, nullable=False, default=list, server_default="[]")
    interfaces = Column(JSONB, nullable=False, default=list, server_default="[]")
    checks = Column(JSONB, nullable=False, default=list, server_default="[]")     # security checks of the configuration
    info = Column(JSONB, nullable=False, default=dict, server_default="{}")       # the rest of «get system status»
    raw_status = Column(Text, nullable=True)
    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_status_at = Column(DateTime(timezone=True), nullable=True)
    last_config_at = Column(DateTime(timezone=True), nullable=True)
    last_event_at = Column(DateTime(timezone=True), nullable=True)
    last_ip = Column(String(64), nullable=True)
    offered = Column(JSONB, nullable=False, default=dict, server_default="{}")   # what FortiGuard offers this device (parse.offered)
    # multi-VDOM (2026-10-14): {"mode": "multi", "names": [...], "interfaces": {interface: vdom}, "at"} — from the status
    # («diagnose sys vd list») and the backup («set vdom» of every interface); {} = one VDOM
    vdoms = Column(JSONB, nullable=False, default=dict, server_default="{}")

    @property
    def name(self) -> str:
        """What the portal calls this FortiGate: the team's alias, else the reported hostname, else the serial."""
        return self.alias or self.hostname or self.serial


class FwConfig(Base):
    __tablename__ = "fw_configs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_id = Column(Integer, ForeignKey("fw_devices.id", ondelete="CASCADE"), nullable=False, index=True)
    sha256 = Column(String(64), nullable=False)
    size = Column(Integer, nullable=False)
    header = Column(String(255), nullable=True)         # #config-version=…
    data_enc = Column(LargeBinary, nullable=False)      # Fernet(gzip(configuration))
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)   # the same configuration sent again
    trigger = Column(String(20), nullable=True)         # schedule | change | manual


class FwEvent(Base):
    __tablename__ = "fw_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    device_id = Column(Integer, ForeignKey("fw_devices.id", ondelete="SET NULL"), nullable=True, index=True)
    kind = Column(String(40), nullable=False)
    title = Column(Text, nullable=True)
    details = Column(JSONB, nullable=False, default=dict, server_default="{}")
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class FwPush(Base):
    __tablename__ = "fw_pushes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    device_id = Column(Integer, ForeignKey("fw_devices.id", ondelete="SET NULL"), nullable=True)
    kind = Column(String(20), nullable=False)
    size = Column(Integer, nullable=False, default=0)
    ip = Column(String(64), nullable=True)
    ok = Column(Boolean, nullable=False, default=True)
    result = Column(Text, nullable=True)
    preview = Column(Text, nullable=True)               # status / event: the beginning of the text; config: never (secrets)
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class FwPushReject(Base):
    """A push the portal refused (owner 2026-10-22: two FortiGates were silent for a day after their token changed) — one row
    per reason and FortiGate (its serial, else the sender's IP), counted. Never the body or the token: only its first
    8 characters, like token_hint, to compare with the current one. At most push.MAX_REJECTS rows, kept 30 days."""
    __tablename__ = "fw_push_rejects"

    id = Column(Integer, primary_key=True)
    key = Column(String(160), nullable=False, unique=True)
    reason = Column(String(20), nullable=False)                 # bad_token / other_company
    serial = Column(String(64), nullable=True, index=True)
    hostname = Column(String(255), nullable=True)
    ip = Column(String(64), nullable=True)
    token_hint = Column(String(16), nullable=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)   # the token's company
    kind = Column(String(20), nullable=True)
    count = Column(Integer, nullable=False, default=1)
    first_at = Column(DateTime(timezone=True), nullable=False)
    last_at = Column(DateTime(timezone=True), nullable=False, index=True)


class FwAdvisory(Base):
    """A Fortinet PSIRT advisory that concerns FortiOS (services/firewall/psirt.py): from the RSS feed and its CSAF file."""
    __tablename__ = "fw_advisories"

    id = Column(String(32), primary_key=True)            # FG-IR-26-175
    title = Column(Text, nullable=False)
    url = Column(String(255), nullable=True)
    csaf_url = Column(String(500), nullable=True)
    published = Column(DateTime(timezone=True), nullable=True, index=True)
    cvss = Column(String(8), nullable=True)               # the highest CVSSv3 score
    severity = Column(String(10), nullable=True)          # critical | high | medium | low
    cves = Column(JSONB, nullable=False, default=list, server_default="[]")
    affected = Column(JSONB, nullable=False, default=list, server_default="[]")   # FortiOS specs: «7.4 all versions», «>=7.4.0|<=7.4.8», «7.2.5»
    fixed = Column(JSONB, nullable=False, default=dict, server_default="{}")      # {"7.4": "7.4.9" | "migrate"}
    exploited = Column(Boolean, nullable=False, default=False, server_default="false")   # in CISA KEV
    fetched_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class FwAlertLog(Base):
    """E-mail alerts already sent (dedupe): one row per device / kind / item."""
    __tablename__ = "fw_alert_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_id = Column(Integer, ForeignKey("fw_devices.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)
    item_key = Column(String(255), nullable=False)
    sent_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class FwFirmware(Base):
    """The FortiOS releases of one FortiGate model (services/firewall/catalog.py): Fortinet's Upgrade Path Tool, read daily."""
    __tablename__ = "fw_firmware"

    model = Column(String(16), primary_key=True)         # FGT60F = the first 6 characters of the serial number
    name = Column(String(120), nullable=True)             # FortiGate-60F
    versions = Column(JSONB, nullable=False, default=list, server_default="[]")   # [{version, type M|F, build}]
    paths = Column(JSONB, nullable=False, default=dict, server_default="{}")      # {"7.4.12>7.6.7": [{version, type, build, links}]}
    fetched_at = Column(DateTime(timezone=True), nullable=True)
    error = Column(Text, nullable=True)
