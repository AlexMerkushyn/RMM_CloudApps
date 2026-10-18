"""
ScreenConnect (on-premise, the owner's server) — the computers of the customers (docs/screenconnect/). READ-ONLY: the
portal only reads sessions through the RESTful API Manager extension (services/screenconnect/client.py, four read
methods); nothing is ever created, changed or sent in ScreenConnect.

sc_settings     one row (id=1): server address, the extension secret (Fernet), how to connect, sync intervals, last sync
sc_machines     one Access session = one computer: everything ScreenConnect knows about it (cleaned; never the screenshot,
                notes, WOL token, agent key or queued commands), its group (CustomProperty1) and state
sc_group_links  a ScreenConnect group (normalized CustomProperty1) → a portal company, chosen by a person
sc_requests     every call made to ScreenConnect (method, status, time, size) — never the secret or the answer
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class ScSettings(Base):
    __tablename__ = "sc_settings"

    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")       # «סנכרון פעיל»
    base_url = Column(String(255), nullable=True)            # https://9119.co.il — the name the certificate is for
    connect_ip = Column(String(64), nullable=True)           # optional LAN address to connect to (the name stays for TLS)
    secret_enc = Column(LargeBinary, nullable=True)          # RESTfulAuthenticationSecret, Fernet
    verify_tls = Column(Boolean, nullable=False, default=True, server_default="true")
    host_group = Column(String(120), nullable=True)          # the Host page group used in «open in ScreenConnect» links
    link_template = Column(String(500), nullable=True)       # the Host page address with {placeholders} (store.LINK_FIELDS); empty = default
    full_minutes = Column(Integer, nullable=False, default=60, server_default="60")
    delta_minutes = Column(Integer, nullable=False, default=5, server_default="5")
    last_check_at = Column(DateTime(timezone=True), nullable=True)
    last_check_ok = Column(Boolean, nullable=True)
    last_error = Column(Text, nullable=True)
    last_full_at = Column(DateTime(timezone=True), nullable=True)      # the last successful full list
    last_delta_at = Column(DateTime(timezone=True), nullable=True)     # the last successful «changed since» read
    last_sync = Column(JSONB, nullable=False, default=dict, server_default="{}")   # kind, at, ok, counts, error
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class ScMachine(Base):
    __tablename__ = "sc_machines"

    session_id = Column(String(36), primary_key=True)        # the ScreenConnect SessionID (lower-case GUID)
    name = Column(String(255), nullable=True)                # the session name on the Host page (often «user / description»)
    group_raw = Column(String(255), nullable=True)           # CustomProperty1 as written
    group_key = Column(String(255), nullable=False, default="", server_default="", index=True)   # normalized CP1
    props = Column(JSONB, nullable=False, default=list, server_default="[]")    # CustomProperty1..8
    status = Column(String(10), nullable=False, default="never", server_default="never", index=True)   # online | offline | never
    machine_name = Column(String(255), nullable=True, index=True)
    domain = Column(String(255), nullable=True)
    user_name = Column(String(255), nullable=True)           # logged-on user (DOMAIN\user)
    os_name = Column(String(255), nullable=True)
    os_version = Column(String(64), nullable=True)
    is_server = Column(Boolean, nullable=False, default=False, server_default="false")
    manufacturer = Column(String(255), nullable=True)
    model = Column(String(255), nullable=True)
    serial = Column(String(255), nullable=True, index=True)
    cpu = Column(String(255), nullable=True)
    cpu_cores = Column(Integer, nullable=True)
    ram_mb = Column(Integer, nullable=True)
    private_ip = Column(String(64), nullable=True)
    public_ip = Column(String(64), nullable=True)
    mac = Column(String(64), nullable=True)
    client_version = Column(String(32), nullable=True)
    last_connected_at = Column(DateTime(timezone=True), nullable=True)      # the agent's last connection
    last_disconnected_at = Column(DateTime(timezone=True), nullable=True)
    online_since = Column(DateTime(timezone=True), nullable=True)
    last_boot_at = Column(DateTime(timezone=True), nullable=True)
    last_activity_at = Column(DateTime(timezone=True), nullable=True)
    last_event_at = Column(DateTime(timezone=True), nullable=True)
    created_in_sc_at = Column(DateTime(timezone=True), nullable=True)       # FirstEventTime
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")  # every other field ScreenConnect returned (cleaned)
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    synced_at = Column(DateTime(timezone=True), nullable=True)
    missing_count = Column(Integer, nullable=False, default=0, server_default="0")   # full lists in a row without it
    removed_at = Column(DateTime(timezone=True), nullable=True, index=True)          # gone from ScreenConnect


class ScGroupLink(Base):
    """A ScreenConnect group (normalized CustomProperty1 — one customer may be written several ways) → a portal company.
    Only a person links (as with Acronis customers / M365 tenants); a company may have several groups."""
    __tablename__ = "sc_group_links"

    group_key = Column(String(255), primary_key=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    linked_by = Column(String(255), nullable=True)
    linked_at = Column(DateTime(timezone=True), server_default=func.now())


class ScRequest(Base):
    __tablename__ = "sc_requests"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    method = Column(String(64), nullable=False)               # the extension's web method
    status = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    items = Column(Integer, nullable=True)                    # sessions in the answer
    size = Column(Integer, nullable=True)                     # bytes of the answer
    error = Column(Text, nullable=True)
    source = Column(String(40), nullable=True)                # check | full | delta | machine
    user_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

