"""
WhatsApp → Priority tickets (docs/WHATSAPP_MODULE.md, services/whatsapp/).

wa_settings        one row (id=1): connection (provider, secrets *_enc), branding, Priority, the whole flow (JSONB)
wa_conversations   one row per request ("פנייה") of a phone: state, collected texts, ticket number, errors
wa_inbound         every incoming message (dedup by the provider's message id), processed in order per phone
wa_files           files of a conversation; the content is kept only until the ticket is done (or for a retry)
wa_events          the full life log: in / out / system / priority / error, shown on the portal
"""
import uuid

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class WhatsAppSettings(Base):
    __tablename__ = "wa_settings"

    id = Column(Integer, primary_key=True, default=1)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    provider = Column(String(20), nullable=False, default="simulator", server_default="simulator")  # meta | green | simulator
    receive_mode = Column(String(20), nullable=False, default="webhook", server_default="webhook")  # webhook | polling (green)
    webhook_token = Column(String(64), nullable=True)

    meta_phone_number_id = Column(String(64), nullable=True)
    meta_waba_id = Column(String(64), nullable=True)
    meta_access_token_enc = Column(LargeBinary, nullable=True)
    meta_app_secret_enc = Column(LargeBinary, nullable=True)
    meta_verify_token = Column(String(128), nullable=True)
    meta_api_version = Column(String(10), nullable=True, default="v21.0")

    green_api_url = Column(String(255), nullable=True)
    green_id_instance = Column(String(64), nullable=True)
    green_api_token_enc = Column(LargeBinary, nullable=True)

    display_phone = Column(String(32), nullable=True)
    bot_name = Column(String(120), nullable=True)
    signature = Column(Text, nullable=True)
    signature_enabled = Column(Boolean, nullable=False, default=False, server_default="false")
    logo_name = Column(String(255), nullable=True)
    logo_mime = Column(String(100), nullable=True)
    logo_data = Column(LargeBinary, nullable=True)

    priority_source = Column(String(10), nullable=False, default="m2p", server_default="m2p")  # m2p | own
    priority_base_url = Column(String(500), nullable=True)
    priority_api_user = Column(String(255), nullable=True)
    priority_api_pass_enc = Column(LargeBinary, nullable=True)
    is_mock_mode = Column(Boolean, nullable=False, default=True, server_default="true")

    flow = Column(JSONB, nullable=False, default=dict, server_default="{}")
    alert_emails = Column(Text, nullable=True)
    # messaging limits (2026-10-17, services/whatsapp/bot_stats.py): typed by a person / read from Meta (phone number tier)
    limits = Column(JSONB, nullable=False, default=dict, server_default="{}")
    meta_info = Column(JSONB, nullable=False, default=dict, server_default="{}")

    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class WhatsAppConversation(Base):
    __tablename__ = "wa_conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ref = Column(String(12), nullable=False, unique=True, index=True)       # short id, also in the ticket subject
    phone = Column(String(32), nullable=False, index=True)                  # as the provider gives it (9725…)
    profile_name = Column(String(255), nullable=True)                       # WhatsApp display name
    # choosing | collecting | submitting | done | cancelled | review | rejected_unknown | rejected_limit | expired | error | resolved
    status = Column(String(20), nullable=False, index=True)
    contact = Column(JSONB, nullable=True)        # {phone_id, name, email, custname, custdes, phone}
    candidates = Column(JSONB, nullable=True)     # several customers → the menu
    texts = Column(JSONB, nullable=False, default=list, server_default="[]")   # [{"at": iso, "text": ...}]
    files_accepted = Column(Integer, nullable=False, default=0, server_default="0")
    files_rejected = Column(Integer, nullable=False, default=0, server_default="0")
    files_over_limit = Column(Integer, nullable=False, default=0, server_default="0")
    open_count = Column(Integer, nullable=True)   # open tickets counted for the limit
    ticket_no = Column(String(32), nullable=True, index=True)
    subject = Column(String(64), nullable=True)
    create_attempted_at = Column(DateTime(timezone=True), nullable=True)
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    error = Column(Text, nullable=True)
    note = Column(Text, nullable=True)            # a portal user's note (resolve)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_activity_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    # timers of the flow (engine.run_timers; flow «interaction»): the «finish / cancel» buttons after the customer's pause,
    # the «are you still there?» question, and when it was asked (the next «yes» / «no» answers it)
    nudge_due_at = Column(DateTime(timezone=True), nullable=True)
    presence_due_at = Column(DateTime(timezone=True), nullable=True)
    presence_asked_at = Column(DateTime(timezone=True), nullable=True)


class WhatsAppInbound(Base):
    __tablename__ = "wa_inbound"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provider = Column(String(20), nullable=False)
    message_id = Column(String(255), nullable=False, unique=True)
    phone = Column(String(32), nullable=False, index=True)
    profile_name = Column(String(255), nullable=True)
    kind = Column(String(20), nullable=False)       # text | image | document | audio | video | sticker | location | other
    text = Column(Text, nullable=True)              # text or caption
    media = Column(JSONB, nullable=True)            # provider reference: {id | url, mime, filename, size}
    raw = Column(JSONB, nullable=True)
    received_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=True, index=True)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("wa_conversations.id", ondelete="SET NULL"), nullable=True)
    error = Column(Text, nullable=True)


class WhatsAppFile(Base):
    __tablename__ = "wa_files"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("wa_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    mime = Column(String(100), nullable=True)
    size = Column(Integer, nullable=True)
    data = Column(LargeBinary, nullable=True)       # kept (2026-10-17) until «ניקוי קבצים» removes the content of old ones
    # stored | uploaded | upload_failed | rejected_size | rejected_type | rejected_limit | download_failed
    status = Column(String(20), nullable=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WhatsAppEvent(Base):
    __tablename__ = "wa_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("wa_conversations.id", ondelete="CASCADE"), nullable=True, index=True)
    phone = Column(String(32), nullable=True, index=True)
    direction = Column(String(10), nullable=False)    # in | out | system | priority | error
    kind = Column(String(40), nullable=False)         # e.g. text, image, command:finish, message:welcome, delivery, ticket_create
    text = Column(Text, nullable=True)
    details = Column(JSONB, nullable=True)
    ok = Column(Boolean, nullable=False, default=True, server_default="true")
    provider_message_id = Column(String(255), nullable=True, index=True)   # outbound id → delivery statuses
    delivery = Column(String(20), nullable=True)      # sent | delivered | read | failed
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
