"""
«בוט טכנאים» — WhatsApp relay between customers and technicians (docs/WA_RELAY.md, services/wa_relay/).
The customer writes to the bot's own number, picks a service and a technician; after the technician agrees, the bot
passes photos and messages both ways, so the technician's personal number is never shown to the customer.

wr_settings      one row (id=1): connection (Meta / simulator, secrets *_enc), the whole flow (JSONB)
wr_technicians   portal users who receive photos: their personal WhatsApp number (never sent to customers)
wr_sessions      one row per customer request ("channel"): state, chosen technician, timers
wr_inbound       every incoming message of the bot's number (customers and technicians), processed in order
wr_files         photos / documents collected before «סיימתי»; the content is removed after forwarding
wr_events        the full log (in / out / system / error) shown on the portal
"""
import uuid

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class WrSettings(Base):
    __tablename__ = "wr_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    provider = Column(String(20), nullable=False, default="simulator", server_default="simulator")   # meta | simulator
    webhook_token = Column(String(64), nullable=True)

    meta_phone_number_id = Column(String(64), nullable=True)
    meta_waba_id = Column(String(64), nullable=True)
    meta_access_token_enc = Column(LargeBinary, nullable=True)
    meta_app_secret_enc = Column(LargeBinary, nullable=True)
    meta_verify_token = Column(String(128), nullable=True)
    meta_api_version = Column(String(10), nullable=True, default="v21.0")
    # the same Meta app / System User as the ticket bot («WhatsApp»): take its access token and app secret
    meta_reuse_ticket_bot = Column(Boolean, nullable=False, default=False, server_default="false")

    display_phone = Column(String(32), nullable=True)
    bot_name = Column(String(120), nullable=True)
    flow = Column(JSONB, nullable=False, default=dict, server_default="{}")
    alert_emails = Column(Text, nullable=True)
    limits = Column(JSONB, nullable=False, default=dict, server_default="{}")      # services/whatsapp/bot_stats.py
    meta_info = Column(JSONB, nullable=False, default=dict, server_default="{}")

    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class WrTechnician(Base):
    __tablename__ = "wr_technicians"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    display_name = Column(String(60), nullable=False)          # what customers see (button title ≤ 24)
    phone = Column(String(32), nullable=False, unique=True)    # personal WhatsApp, digits 972…; never sent to customers
    active = Column(Boolean, nullable=False, default=True, server_default="true")     # set in the portal
    available = Column(Boolean, nullable=False, default=True, server_default="true")  # the technician's own switch (commands)
    order = Column(Integer, nullable=False, default=0, server_default="0")
    last_inbound_at = Column(DateTime(timezone=True), nullable=True)   # Meta's 24-hour window: a template is needed after it
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WrSession(Base):
    __tablename__ = "wr_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ref = Column(String(12), nullable=False, unique=True, index=True)
    client_phone = Column(String(32), nullable=False, index=True)          # as the provider gives it (9725…; sim… in the simulator)
    client_name = Column(String(255), nullable=True)                       # WhatsApp profile name
    simulated = Column(Boolean, nullable=False, default=False, server_default="false")
    service = Column(String(40), nullable=True)
    # menu → choosing → waiting_tech → collecting → open → closed; or declined / no_answer / cancelled / expired / error
    status = Column(String(20), nullable=False, index=True)
    technician_id = Column(UUID(as_uuid=True), ForeignKey("wr_technicians.id", ondelete="SET NULL"), nullable=True, index=True)
    tech_name = Column(String(60), nullable=True)
    tech_address = Column(String(32), nullable=True, index=True)          # the technician's phone (simt… in the simulator)
    offered = Column(JSONB, nullable=True)                                  # [technician id, …] of the menu sent
    page = Column(Integer, nullable=False, default=0, server_default="0")
    photos = Column(Integer, nullable=False, default=0, server_default="0")
    texts = Column(JSONB, nullable=False, default=list, server_default="[]")   # texts collected before «סיימתי»
    forwarded = Column(Integer, nullable=False, default=0, server_default="0")  # messages passed between the two
    close_reason = Column(String(40), nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_client_at = Column(DateTime(timezone=True), nullable=True)
    last_tech_at = Column(DateTime(timezone=True), nullable=True)
    last_activity_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    consent_asked_at = Column(DateTime(timezone=True), nullable=True)
    consent_reminded_at = Column(DateTime(timezone=True), nullable=True)
    opened_at = Column(DateTime(timezone=True), nullable=True)
    close_asked_at = Column(DateTime(timezone=True), nullable=True)
    nudge_due_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)


class WrInbound(Base):
    __tablename__ = "wr_inbound"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provider = Column(String(20), nullable=False)
    message_id = Column(String(255), nullable=False, unique=True)
    phone = Column(String(32), nullable=False, index=True)
    profile_name = Column(String(255), nullable=True)
    kind = Column(String(20), nullable=False)
    text = Column(Text, nullable=True)
    media = Column(JSONB, nullable=True)
    raw = Column(JSONB, nullable=True)
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=True, index=True)
    session_id = Column(UUID(as_uuid=True), ForeignKey("wr_sessions.id", ondelete="SET NULL"), nullable=True)
    error = Column(Text, nullable=True)


class WrFile(Base):
    __tablename__ = "wr_files"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("wr_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    mime = Column(String(100), nullable=True)
    size = Column(Integer, nullable=True)
    caption = Column(Text, nullable=True)
    data = Column(LargeBinary, nullable=True)        # kept (2026-10-17) until «ניקוי קבצים» removes the content of old ones
    sender = Column(String(10), nullable=True)       # client | tech — files of an open channel come from both sides
    status = Column(String(20), nullable=False)      # stored | sent | failed | rejected_size | rejected_type | rejected_limit | download_failed
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WrEvent(Base):
    __tablename__ = "wr_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    session_id = Column(UUID(as_uuid=True), ForeignKey("wr_sessions.id", ondelete="CASCADE"), nullable=True, index=True)
    phone = Column(String(32), nullable=True, index=True)     # the other side of the message (sender of in, recipient of out)
    party = Column(String(10), nullable=True)                 # client | tech
    direction = Column(String(10), nullable=False)            # in | out | system | error
    kind = Column(String(40), nullable=False)
    text = Column(Text, nullable=True)
    details = Column(JSONB, nullable=True)
    ok = Column(Boolean, nullable=False, default=True, server_default="true")
    provider_message_id = Column(String(255), nullable=True, index=True)
    delivery = Column(String(20), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
