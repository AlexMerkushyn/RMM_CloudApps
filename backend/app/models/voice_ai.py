"""
«עוזר קולי» — the AI that answers the calls nobody picked up instead of Shidurit (docs/asterisc/VOICE_AI.md).

voice_ai_settings  one row (id=1): on / off, the mode (D — a voice message becomes a ticket; C — a live dialog), every text, the
                   scenario and the providers (services/voice_ai/config.normalize), the API keys (Fernet JSON, never returned),
                   the token the PBX sends (only its SHA-256 here; the value is shown once, when it is made) and the PBX addresses
voice_ai_calls     one call the assistant took: who called, the dialog, the fields it understood, the ticket in Priority
voice_ai_audio     the caller's recording of a call (8 kHz WAV) — kept `retention_days`, then removed by voice_ai_tick
voice_ai_prompts   the owner's recordings of the fixed texts, played instead of the synthesizer
"""
import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base


class VoiceAiSettings(Base):
    __tablename__ = "voice_ai_settings"

    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False, server_default="false")   # off: every call goes to Shidurit as before
    mode = Column(String(1), nullable=False, default="D", server_default="D")             # D | C
    config = Column(JSONB, nullable=False, default=dict, server_default="{}")             # config.normalize
    secrets_enc = Column(LargeBinary, nullable=True)                                      # Fernet JSON {anthropic, openai, google, azure, elevenlabs}
    token_hash = Column(String(64), nullable=True)                                        # SHA-256 of the token in the dialplan
    token_hint = Column(String(8), nullable=True)                                         # its last 4 characters, to tell which one is set
    token_set_at = Column(DateTime(timezone=True), nullable=True)
    allowed_ips = Column(JSONB, nullable=False, default=list, server_default="[]")        # who may call the control and audio ports (the PBX)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class VoiceAiCall(Base):
    __tablename__ = "voice_ai_calls"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_uuid = Column(String(36), unique=True, nullable=False)                           # the AudioSocket id the PBX got from /route
    linkedid = Column(String(64), nullable=True, index=True)                              # the PBX call (pbx_calls.linkedid)
    source = Column(String(4), nullable=False, default="pbx", server_default="pbx")      # pbx | sim (a test from the portal)
    caller = Column(String(40), nullable=True)
    number_key = Column(String(12), nullable=True, index=True)
    context = Column(String(10), nullable=False, default="day", server_default="day")    # day | night | holiday
    mode = Column(String(1), nullable=False, default="D")
    status = Column(String(10), nullable=False, default="routed", server_default="routed", index=True)   # routed | active | done | fallback | error | abandoned
    started_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_s = Column(Integer, nullable=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id = Column(UUID(as_uuid=True), nullable=True)
    match = Column(String(10), nullable=False, default="none", server_default="none")    # calls.match: one | many | none | anonymous
    known = Column(JSONB, nullable=False, default=dict, server_default="{}")             # what the portal knew: name, company (for the greeting)
    contact = Column(JSONB, nullable=False, default=dict, server_default="{}")           # the Priority contact the ticket went to
    fields = Column(JSONB, nullable=False, default=dict, server_default="{}")            # name, company, problem, callback, email, urgent, has_request
    summary = Column(Text, nullable=True)
    transcript = Column(JSONB, nullable=False, default=list, server_default="[]")        # [{role: caller|assistant|system, text, at}]
    events = Column(JSONB, nullable=False, default=list, server_default="[]")            # [{at, kind, text, ok}] — the timeline, errors
    metrics = Column(JSONB, nullable=False, default=dict, server_default="{}")           # stt_ms, llm_ms, tts_ms (averages), turns, tokens
    urgent = Column(Boolean, nullable=False, default=False, server_default="false")
    ack_at = Column(DateTime(timezone=True), nullable=True)                               # a person looked at an urgent / unresolved call
    ack_by = Column(String(255), nullable=True)
    ticket_status = Column(String(10), nullable=False, default="pending", server_default="pending", index=True)
    # pending | created | merged | dry_run | review (no customer / Priority off) | skipped (nothing asked) | failed
    ticket_no = Column(String(30), nullable=True)
    ticket_error = Column(Text, nullable=True)
    ticket_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    confirm_status = Column(String(10), nullable=True)                                    # sent | skipped | failed (the WhatsApp to the caller)
    alerted_at = Column(DateTime(timezone=True), nullable=True)
    fallback_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class VoiceAiAudio(Base):
    __tablename__ = "voice_ai_audio"

    call_id = Column(UUID(as_uuid=True), ForeignKey("voice_ai_calls.id", ondelete="CASCADE"), primary_key=True)
    wav = Column(LargeBinary, nullable=False)
    seconds = Column(Float, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class VoiceAiPrompt(Base):
    """The owner's own recording of a fixed text (config.RECORDABLE): played instead of the synthesizer while the text is still the
    one recorded (`text`); after the text is edited the recording waits (shown «לא תואם») until it is recorded again or removed."""
    __tablename__ = "voice_ai_prompts"

    key = Column(String(30), primary_key=True)                                            # config.TEXTS key
    text = Column(Text, nullable=False)                                                   # the text at the time of the recording
    pcm = Column(LargeBinary, nullable=False)                                             # 8 kHz 16-bit mono, level-normalized
    seconds = Column(Float, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)
