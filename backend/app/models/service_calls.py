"""
«קריאות שירות» — the technicians' workplace for the tickets that live in Priority (docs/service_calls/CONCEPT.md,
docs/service_calls/PRIORITY_FIELDS.md). Priority is the source of tickets, customers, contacts, status and the text the
customer sees; the portal keeps everything else. Tables are `svc_*` (`sc_*` is ScreenConnect's).

svc_settings     one row (id=1): from which date tickets are monitored, sync intervals inside / outside working hours,
                 the working calendar, an optional daily call limit, the status map, the last sync
svc_tickets      one Priority ticket (DOCUMENTS_Q, key DOCNO): the copy of its Priority fields + the portal's own state
svc_events       everything that happened to a ticket (new, status / technician changed in Priority, closed…) —
                 the timeline and, later, the statistics; never deleted (owner 2026-11-20: keep everything forever)
svc_technicians  a portal user ↔ their Priority login (TECHNICIANLOGIN); every active portal user is a technician
svc_outbox       the writes to Priority (status + technician), one row per action, idempotent, visible as ממתין / נכשל
"""
from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from app.models.base import Base


class SvcSettings(Base):
    __tablename__ = "svc_settings"

    id = Column(Integer, primary_key=True)
    auto_sync = Column(Boolean, nullable=False, default=True, server_default="true")
    writes_enabled = Column(Boolean, nullable=False, default=False, server_default="false")   # «כתיבה ל-Priority» — off: actions stay in the portal
    duty_self = Column(Boolean, nullable=False, default=True, server_default="true")   # anyone who works on tickets may say «I am today's manager»
    unassigned_alert_min = Column(Integer, nullable=False, default=60, server_default="60")   # a ticket without an owner this long → the manager of the day
    onsite_alert_min = Column(Integer, nullable=False, default=180, server_default="180")     # «אצל לקוח» this long → a reminder (stage 2d)
    transfer_accept_min = Column(Integer, nullable=False, default=30, server_default="30")    # a hand-over nobody accepted this long → the manager (stage 2e)
    auto_rules = Column(JSONB, nullable=False, default=dict, server_default="{}")             # settings.normalize_auto_rules (stage 2g)
    sla = Column(JSONB, nullable=False, default=dict, server_default="{}")                    # settings.normalize_sla (stage 3a)
    options = Column(JSONB, nullable=False, default=dict, server_default="{}")                # settings.normalize_options: the stage-5 options (Claude, notices, survey)
    history = Column(JSONB, nullable=False, default=dict, server_default="{}")                # the one-time import of closed tickets (stage 3d, history.py)
    monitor_from = Column(Date, nullable=True)               # tickets opened / changed from this day on (owner 2026-11-20)
    interval_work_s = Column(Integer, nullable=False, default=60, server_default="60")      # inside working hours
    interval_off_s = Column(Integer, nullable=False, default=900, server_default="900")     # outside them
    full_minutes = Column(Integer, nullable=False, default=60, server_default="60")         # the whole monitored list
    body_minutes = Column(Integer, nullable=False, default=60, server_default="60")         # the text of a ticket nobody works on
    daily_call_limit = Column(Integer, nullable=True)        # None = no limit (owner 2026-11-20)
    calendar = Column(JSONB, nullable=False, default=dict, server_default="{}")             # settings.normalize_calendar
    status_map = Column(JSONB, nullable=False, default=dict, server_default="{}")           # settings.normalize_status_map
    rules = Column(JSONB, nullable=False, default=dict, server_default="{}")                # settings.normalize_rules: VIP markers, «nobody yet» logins
    last_list_at = Column(DateTime(timezone=True), nullable=True)   # the newest STATUSDATE / STARTDATE already read
    last_full_at = Column(DateTime(timezone=True), nullable=True)
    last_sync = Column(JSONB, nullable=False, default=dict, server_default="{}")            # kind, at, ok, counts, error, calls
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class SvcTicket(Base):
    __tablename__ = "svc_tickets"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    docno = Column(String(16), nullable=False, unique=True, index=True)
    doc = Column(BigInteger, nullable=True)                  # Priority's internal id (order of the pages)
    # --- the copy of Priority ---
    custname = Column(String(16), nullable=True, index=True)
    cust_des = Column(String(64), nullable=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_name = Column(String(64), nullable=True)
    contact_phone = Column(String(32), nullable=True)
    employee_id = Column(UUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)   # the contact on «עובדים» (sync.match_contacts)
    details = Column(String(64), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True, index=True)
    prio_status = Column(String(32), nullable=True)
    prio_status_at = Column(DateTime(timezone=True), nullable=True)
    prio_active = Column(Boolean, nullable=False, default=True, server_default="true", index=True)
    prio_technician = Column(String(32), nullable=True, index=True)
    prio_technicians = Column(JSONB, nullable=False, default=list, server_default="[]")   # TECHNICIANLOGIN2 / 3
    # «טכנאים נוספים» (owner 2026-11-29, migration z1d3f5h7j9l2): up to 2 more technicians (user ids as text) = TECHNICIANLOGIN2 / 3
    helpers = Column(JSONB, nullable=False, default=list, server_default="[]")
    # returned from «ממתינה» to the pool by the portal itself (owner 2026-12-01, actions.return_from_wait): at / reason / since / owner
    wait_returned = Column(JSONB, nullable=True)
    prio_opened_by = Column(String(32), nullable=True)       # SUSERLOGIN (ODATA = the portal's own bots)
    prio_priority = Column(Integer, nullable=True)
    call_type = Column(String(32), nullable=True)
    service_type = Column(String(64), nullable=True)
    contract_no = Column(String(32), nullable=True)          # CONTNUM — a hint next to the portal's agreement (owner 2026-11-20)
    serial_no = Column(String(64), nullable=True)
    prio_hash = Column(String(64), nullable=True)
    synced_at = Column(DateTime(timezone=True), nullable=True)
    # --- the portal's own ---
    state = Column(String(24), nullable=False, default="unassigned", server_default="unassigned", index=True)
    state_since = Column(DateTime(timezone=True), nullable=True)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    vip = Column(Boolean, nullable=False, default=False, server_default="false")
    vip_source = Column(String(16), nullable=True)           # priority / company / contact / ticket
    wait_reason = Column(String(32), nullable=True)          # settings.WAIT_REASONS (state «waiting»)
    follow_up_at = Column(DateTime(timezone=True), nullable=True)
    wait_note = Column(Text, nullable=True)                   # the description / reason typed with «המתנה» (owner 2026-11-28)
    close_code = Column(String(32), nullable=True)           # settings.CLOSE_CODES
    closed_at = Column(DateTime(timezone=True), nullable=True)
    # who closed it in the portal (owner 2026-12-05, the «סגורות» column); NULL — closed in Priority (migration d5f7h9j1l3n6)
    closed_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body_read_at = Column(DateTime(timezone=True), nullable=True)       # the last read of DOCTEXT_Q_2_SUBFORM
    last_customer_at = Column(DateTime(timezone=True), nullable=True)   # a new message not from a technician
    last_tech_at = Column(DateTime(timezone=True), nullable=True)       # the last thing a technician did in the portal
    # --- SLA (stage 3a, services/service_calls/sla.py) ---
    sla = Column(JSONB, nullable=True)                       # the terms taken when the ticket arrived (agreement / policy, version) — never rewritten
    sla_status = Column(JSONB, nullable=True)                # per target: elapsed, pct, due, met, breached — refreshed by the tick
    sla_due_at = Column(DateTime(timezone=True), nullable=True, index=True)   # the nearest unmet due moment (queue order)
    first_response_at = Column(DateTime(timezone=True), nullable=True)
    imported = Column(Boolean, nullable=False, default=False, server_default="false")   # came from the history import: dates and status only (stage 3d)
    tags = Column(JSONB, nullable=False, default=list, server_default="[]")   # «תוויות» — free labels of the portal (stage 5a-5, labels.py)
    due_at = Column(DateTime(timezone=True), nullable=True, index=True)       # «מועד יעד» — an internal target date (stage 5a-5)
    # «דחיפות» set by hand (owner 2026-11-25, `service_calls.urgency`): 1 / 2 / 3, None = automatic (services/service_calls/urgency.py)
    urgency = Column(SmallInteger, nullable=True)
    urgency_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    urgency_at = Column(DateTime(timezone=True), nullable=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcEvent(Base):
    __tablename__ = "svc_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(32), nullable=False)                # sync.EVENT_TEXT
    source = Column(String(16), nullable=False)              # priority / portal / system
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")   # before / after
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)


class SvcMessage(Base):
    """The correspondence of a ticket: entries of the Priority body (the customer sees it) and internal notes (never sent)."""
    __tablename__ = "svc_messages"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(12), nullable=False)        # customer / reply / internal / unknown
    source = Column(String(16), nullable=False)      # bots / priority / portal / internal / unknown
    author = Column(String(120), nullable=True)
    text = Column(Text, nullable=False, default="")  # plain text (never HTML from outside)
    header_key = Column(String(255), nullable=True, index=True)   # the entry's header line — how our own reply is recognized
    history = Column(Boolean, nullable=False, default=False, server_default="false")   # found on the first read of the body
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    outbox_id = Column(BigInteger, nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcBodySnapshot(Base):
    """The last text of DOCTEXT_Q_2_SUBFORM that was read (plain) — what is new is the part before it."""
    __tablename__ = "svc_body_snapshots"

    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), primary_key=True)
    text = Column(Text, nullable=False, default="")
    hash = Column(String(64), nullable=False)
    read_at = Column(DateTime(timezone=True), nullable=False)


class SvcPrioFile(Base):
    """An attachment of a ticket IN PRIORITY (EXTFILES_SUBFORM: a customer's e-mail attachment brought by Mail2Priority, a file the office
    attached). Owner 2026-11-22: shown in «התכתבות». The list comes with the body read (the same call, `sync.FILE_SELECT` — never the
    content); the bytes are read only when a person opens the file — one counted GET in Celery (op `svc_file`), then kept here like the
    portal's own files (`files.STORE`, 0600, served only through the API with «service_calls.work» read). Nothing is ever written to Priority."""
    __tablename__ = "svc_prio_files"
    __table_args__ = (UniqueConstraint("ticket_id", "num", name="uq_svc_prio_file"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    num = Column(Integer, nullable=False)                    # EXTFILENUM
    name = Column(String(255), nullable=False)               # EXTFILEDES
    suffix = Column(String(20), nullable=True)
    size = Column(BigInteger, nullable=True)                 # FILESIZE (Priority's number)
    prio_at = Column(DateTime(timezone=True), nullable=True)  # UDATE
    gone_at = Column(DateTime(timezone=True), nullable=True)  # no longer in Priority's list (kept, hidden)
    state = Column(String(12), nullable=True)                # None (not read) / pending / ready / failed / unavailable
    error = Column(String(300), nullable=True)
    requested_at = Column(DateTime(timezone=True), nullable=True)
    stored = Column(String(64), nullable=True, unique=True)
    mime = Column(String(100), nullable=True)
    sha256 = Column(String(64), nullable=True)
    fetched_at = Column(DateTime(timezone=True), nullable=True)


class SvcTimeEntry(Base):
    """Time a technician worked on a ticket (CONCEPT.md §10): a timer segment or a manual entry. ended_at NULL = the
    running timer — at most one per technician (a partial unique index). Stays in the portal (owner 2026-11-20)."""
    __tablename__ = "svc_time_entries"
    __table_args__ = (Index("uq_svc_time_running", "user_id", unique=True, postgresql_where=text("ended_at IS NULL")),)   # migration n4q6s8u0w2y4

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    kind = Column(String(16), nullable=False, default="remote", server_default="remote")   # settings.WORK_KINDS
    description = Column(Text, nullable=True)
    source = Column(String(12), nullable=False, default="timer", server_default="timer")   # timer / manual / call
    call_id = Column(UUID(as_uuid=True), ForeignKey("pbx_calls.id", ondelete="SET NULL"), nullable=True, index=True)   # a linked call made into time (stage 4a)
    edited_by = Column(String(255), nullable=True)
    edit_reason = Column(Text, nullable=True)
    before = Column(JSONB, nullable=True)                     # the values before the last edit
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcAsset(Base):
    """«ציוד לקוח» — a light register of customer devices, filled when a device enters the lab (CONCEPT.md §1, §6.3)."""
    __tablename__ = "svc_assets"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=True, index=True)
    kind = Column(String(40), nullable=True)                  # מחשב נייד, מחשב שולחני, מדפסת…
    model = Column(String(120), nullable=True)
    serial = Column(String(80), nullable=True, index=True)
    name = Column(String(120), nullable=True)                 # the computer's name
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcVisit(Base):
    """«הגעה ללקוח» (CONCEPT.md §6.1): a visit waits in the pool, is planned into a trip (date, technician, order), then done."""
    __tablename__ = "svc_visits"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(12), nullable=False, default="pool", server_default="pool", index=True)   # pool / planned / done / cancelled
    address = Column(String(300), nullable=True)
    what = Column(Text, nullable=True)                        # what to do on site
    bring = Column(Text, nullable=True)                       # what to take along
    duration_min = Column(Integer, nullable=True)
    window = Column(String(200), nullable=True)               # when the customer is there
    due_date = Column(Date, nullable=True)
    trip_date = Column(Date, nullable=True, index=True)
    technician_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    order_no = Column(Integer, nullable=True)
    arrived_at = Column(DateTime(timezone=True), nullable=True)
    left_at = Column(DateTime(timezone=True), nullable=True)
    outcome = Column(String(16), nullable=True)               # settings.VISIT_OUTCOMES
    outcome_note = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)                       # «הערות» — before or after the technician is chosen (owner 2026-11-25)
    # «החזרה ללקוח» from the lab (owner 2026-11-24): the visit takes the device of this lab job back to the customer
    lab_job_id = Column(BigInteger, ForeignKey("svc_lab_jobs.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcQuote(Base):
    """«הצעת מחיר» (CONCEPT.md §6.2): prepared in Priority and e-mailed as a PDF (owner); the portal tracks the steps."""
    __tablename__ = "svc_quotes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    step = Column(String(12), nullable=False, default="prepare", server_default="prepare", index=True)   # settings.QUOTE_STEPS
    description = Column(Text, nullable=True)
    amount = Column(Numeric(12, 2), nullable=True)            # before VAT, for the reports only
    preparer_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    due_date = Column(Date, nullable=True)                    # to be sent by
    prio_number = Column(String(32), nullable=True)
    valid_until = Column(Date, nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    answered_at = Column(DateTime(timezone=True), nullable=True)
    answer_by = Column(String(120), nullable=True)
    answer_how = Column(String(60), nullable=True)
    decline_reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)                       # «הערות» (owner 2026-11-25)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # the PDF read from Priority (CPROF attachments, owner 2026-11-23): pending / ready / none / unavailable / failed
    pdf_state = Column(String(12), nullable=True)
    pdf_error = Column(String(300), nullable=True)
    pdf_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)    # who asked (the file's uploader)
    pdf_at = Column(DateTime(timezone=True), nullable=True)


class SvcLabJob(Base):
    """«מעבדה» (CONCEPT.md §6.3): a device in the workshop, step by step until it is back with the customer. Nothing changes
    in Priority when it is received (owner 2026-11-20); no device password is kept (owner)."""
    __tablename__ = "svc_lab_jobs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(BigInteger, ForeignKey("svc_assets.id", ondelete="SET NULL"), nullable=True)
    step = Column(String(16), nullable=False, default="received", server_default="received", index=True)   # settings.LAB_STEPS
    received_items = Column(Text, nullable=True)              # charger, bag, disk…
    condition = Column(Text, nullable=True)
    complaint = Column(Text, nullable=True)
    how_arrived = Column(String(40), nullable=True)
    received_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    part = Column(Text, nullable=True)
    part_eta = Column(Date, nullable=True)
    return_how = Column(String(40), nullable=True)
    returned_to = Column(String(120), nullable=True)
    returned_at = Column(DateTime(timezone=True), nullable=True)
    step_since = Column(DateTime(timezone=True), nullable=True)
    quote_id = Column(BigInteger, ForeignKey("svc_quotes.id", ondelete="SET NULL"), nullable=True)   # «לפי הצעת מחיר» (owner 2026-11-23)
    notes = Column(Text, nullable=True)                       # «הערות» (owner 2026-11-25)


class SvcDuty(Base):
    """«מנהל תורן» (CONCEPT.md §12): the manager of a day — one per day, any portal user (owner 2026-11-20)."""
    __tablename__ = "svc_duty"

    day = Column(Date, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    set_by = Column(String(255), nullable=True)
    set_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcTemplate(Base):
    """A reply template (CONCEPT.md §8 Т30): text with {placeholders} (settings.TEMPLATE_VARS), filled in the card, edited before sending."""
    __tablename__ = "svc_templates"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    title = Column(String(120), nullable=False)
    body = Column(Text, nullable=False)
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcTask(Base):
    """A task (CONCEPT.md §8 Т15; «משימות» — owner 2026-11-28, services/service_calls/tasks.py): who, until when; a required open
    task blocks «נסגרה». A task may have no ticket (made on the tasks page); an automatic one has `kind` + `source_key`. Never deleted
    (the database refuses it) — done / cancelled / closed automatically is the archive (`done_at` + `outcome`)."""
    __tablename__ = "svc_tasks"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    kind = Column(String(16), nullable=False, default="ticket", server_default="ticket")     # tasks.KINDS
    source_key = Column(String(120), nullable=True, unique=True)     # an automatic task: made once per key
    description = Column(Text, nullable=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    priority = Column(String(8), nullable=False, default="normal", server_default="normal")   # normal | high
    follow = Column(String(8), nullable=False, default="", server_default="")   # '' | owner (the ticket's owner) | manager (of the day)
    outcome = Column(String(12), nullable=True)                      # done | cancelled | auto
    resolution = Column(Text, nullable=True)                         # what was done / why cancelled / why closed automatically
    done_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    title = Column(String(300), nullable=False)
    assignee_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    due_at = Column(DateTime(timezone=True), nullable=True)
    required = Column(Boolean, nullable=False, default=False, server_default="false")
    done_at = Column(DateTime(timezone=True), nullable=True)
    done_by = Column(String(255), nullable=True)
    call_id = Column(UUID(as_uuid=True), ForeignKey("pbx_calls.id", ondelete="SET NULL"), nullable=True, unique=True)   # «לחזור» for a missed call (stage 4a)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # 2nd round (owner 2026-11-28, migration w1a3c5e7g9i2)
    status = Column(String(8), nullable=False, default="new", server_default="new")       # an open task on the board: new | doing | waiting
    parent_id = Column(BigInteger, ForeignKey("svc_tasks.id", ondelete="SET NULL"), nullable=True, index=True)   # a sub-task
    checklist = Column(JSONB, nullable=False, default=list, server_default="[]")             # [{id, text, done, by, at}]
    escalated_at = Column(DateTime(timezone=True), nullable=True)                           # an overdue task escalated (once)
    recurrence_id = Column(Integer, ForeignKey("svc_task_recurrences.id", ondelete="SET NULL"), nullable=True)
    last_activity_at = Column(DateTime(timezone=True), nullable=True)
    # «מועד קבוע מראש» (owner 2026-11-28, migration y3c5e7g9i1k4): 'by' — done by `due_at`; 'at' — done AT `due_at` exactly
    due_mode = Column(String(4), nullable=False, default="by", server_default="by")
    # «עוד אחראים» (owner 2026-12-04, migration c4e6g8i0k2m5): more people the task is also theirs — `assignee_id` stays the main one
    co_assignees = Column(ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default="{}")


class SvcTaskNote(Base):
    """A task's comment or a line of its history (who changed what, owner 2026-11-28) — never deleted, like the task."""
    __tablename__ = "svc_task_notes"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(BigInteger, ForeignKey("svc_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(12), nullable=False, default="comment", server_default="comment")     # comment | change
    text = Column(Text, nullable=True)
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcTaskRecurrence(Base):
    """«משימות קבועות» (owner 2026-11-28): every day / week / month at `at_time` (Israel) a new task — made by the tick
    (`task_recurring.run`), once per occurrence (`source_key` rec:<id>:<date>)."""
    __tablename__ = "svc_task_recurrences"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    assignee_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)
    priority = Column(String(8), nullable=False, default="normal", server_default="normal")
    every = Column(String(8), nullable=False, default="week", server_default="week")          # day | week | month
    weekdays = Column(JSONB, nullable=False, default=list, server_default="[]")               # 0 = Sunday … 6
    month_day = Column(Integer, nullable=True)                                               # 1…28 / 0 = the last day
    at_time = Column(String(5), nullable=False, default="08:00", server_default="08:00")
    due_hours = Column(Integer, nullable=False, default=8, server_default="8")
    checklist = Column(JSONB, nullable=False, default=list, server_default="[]")
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    next_at = Column(DateTime(timezone=True), nullable=True)
    last_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcTaskTemplate(Base):
    """«תבניות משימה» (owner 2026-11-28): a ready task — chosen in «משימה חדשה» (the module's settings, tab «משימות»)."""
    __tablename__ = "svc_task_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    title = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    priority = Column(String(8), nullable=False, default="normal", server_default="normal")
    due_hours = Column(Integer, nullable=False, default=0, server_default="0")
    assignee_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    checklist = Column(JSONB, nullable=False, default=list, server_default="[]")
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcTaskPref(Base):
    """A user's own choice in «משימות»: the morning digest e-mail (owner 2026-11-28)."""
    __tablename__ = "svc_task_prefs"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    digest = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcReminder(Base):
    """«תזכורת» of a task or of a ticket in «ממתינה» (owner 2026-11-28, 3rd round; services/service_calls/task_reminders.py, migration
    x2b4d6f8h0j3): at `remind_at` exactly a pop-up in every open tab of whose it is (nobody — everyone who works on tickets, or the
    manager of the day) until «אישור». One active per task / ticket — a new one cancels the old. Never deleted."""
    __tablename__ = "svc_reminders"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(BigInteger, ForeignKey("svc_tasks.id", ondelete="CASCADE"), nullable=True, index=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    remind_at = Column(DateTime(timezone=True), nullable=False)
    note = Column(Text, nullable=True)
    return_status = Column(String(8), nullable=True)        # the task's column before «ממתינה» — back to it when the time comes
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    fired_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    auto = Column(Boolean, nullable=False, default=False, server_default="false")   # the pop-up of an «מועד קבוע מראש» task


class SvcReminderAck(Base):
    """Who pressed «אישור» on a reminder — it closes for him in every tab."""
    __tablename__ = "svc_reminder_acks"

    reminder_id = Column(BigInteger, ForeignKey("svc_reminders.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    acked_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcOutbox(Base):
    """One write to Priority («סוג קריאה» + technician in one PATCH, or a reply APPEND), sent by Celery `service_calls_push`."""
    __tablename__ = "svc_outbox"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(16), nullable=False)              # status (CALLTYPECODE and / or TECHNICIANLOGIN) / append
    payload = Column(JSONB, nullable=False, default=dict, server_default="{}")
    expect_status = Column(String(32), nullable=True)        # writes before 2026-11-23 only (they wrote the status; push cancels them)
    expect_call_type = Column(String(32), nullable=True)     # the «סוג קריאה» the person saw ("" = none) — otherwise «conflict»
    idem_key = Column(String(64), nullable=False, unique=True)
    state = Column(String(12), nullable=False, default="pending", server_default="pending", index=True)   # pending / sent / failed / conflict / cancelled
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    next_at = Column(DateTime(timezone=True), nullable=True)
    error = Column(Text, nullable=True)                      # Priority's own text (Hebrew) when it refused
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    sent_at = Column(DateTime(timezone=True), nullable=True)


class SvcTechnician(Base):
    __tablename__ = "svc_technicians"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    priority_login = Column(String(32), nullable=True, unique=True)
    note = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255), nullable=True)


class SvcPresence(Base):
    """One row per technician (CONCEPT.md §12): the shift, where today, the availability and the last sign of the portal open.
    A reload, a second browser or a phone never make a second shift — there is one row."""
    __tablename__ = "svc_presence"

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    shift_started_at = Column(DateTime(timezone=True), nullable=True)   # «התחלת יום»
    shift_ended_at = Column(DateTime(timezone=True), nullable=True)     # «סיום יום»
    place = Column(String(12), nullable=True)                            # presence.PLACES
    status = Column(String(16), nullable=True)                           # presence.STATUSES
    status_since = Column(DateTime(timezone=True), nullable=True)
    note = Column(String(200), nullable=True)
    seen_at = Column(DateTime(timezone=True), nullable=True)            # the portal's heartbeat (a technical mark only)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcPresenceEvent(Base):
    """Every change of a technician's presence — who changed it and why (the manager's fix needs a reason). Never deleted."""
    __tablename__ = "svc_presence_events"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    kind = Column(String(16), nullable=False)          # shift_start / shift_end / place / status
    before = Column(String(16), nullable=True)
    after = Column(String(16), nullable=True)
    source = Column(String(16), nullable=False, default="person", server_default="person")   # person / manager / visit / auto
    by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reason = Column(Text, nullable=True)


class SvcTransfer(Base):
    """A hand-over to another technician (CONCEPT.md §9 Т13, stage 2e): until the receiver accepts, the ticket stays with the
    one who hands it over; one waiting hand-over per ticket. The manager's «שיבוץ ל…» is the forced one (at once)."""
    __tablename__ = "svc_transfers"
    __table_args__ = (Index("uq_svc_transfer_pending", "ticket_id", unique=True, postgresql_where=text("state = 'pending'")),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    from_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    to_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reason = Column(Text, nullable=False)                    # why
    checked = Column(Text, nullable=True)                    # what was already checked
    next_step = Column(Text, nullable=True)
    customer_due = Column(DateTime(timezone=True), nullable=True)   # what the customer was promised
    state = Column(String(12), nullable=False, default="pending", server_default="pending", index=True)   # pending / accepted / declined / cancelled
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decided_by = Column(String(255), nullable=True)
    answer = Column(Text, nullable=True)                     # why it was declined / cancelled


class SvcView(Base):
    """A saved view of the queue (CONCEPT.md §9, stage 2e): the filters, personal or shared with everybody."""
    __tablename__ = "svc_views"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    query = Column(JSONB, nullable=False, default=dict, server_default="{}")   # views.normalize
    shared = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcChecklist(Base):
    """A checklist template (CONCEPT.md §9 Т15, stage 2f): its items become tasks of a ticket; a required item blocks «נסגרה»."""
    __tablename__ = "svc_checklists"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    title = Column(String(120), nullable=False)
    items = Column(JSONB, nullable=False, default=list, server_default="[]")    # kits.normalize_items: [{text, required}]
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcActionTemplate(Base):
    """«פעולה מוכנה» (CONCEPT.md §9 Т20, stage 2f): one button prepares a reply, a wait, a task and a checklist — the technician sees
    everything filled in and edits it before «ביצוע»; nothing runs by itself."""
    __tablename__ = "svc_action_templates"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    title = Column(String(120), nullable=False)
    reply = Column(Text, nullable=True)                       # {placeholders} as the reply templates
    wait_reason = Column(String(32), nullable=True)           # settings.WAIT_REASONS
    wait_hours = Column(Integer, nullable=True)
    task_title = Column(String(300), nullable=True)
    task_hours = Column(Integer, nullable=True)
    checklist_id = Column(BigInteger, ForeignKey("svc_checklists.id", ondelete="SET NULL"), nullable=True)
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcRuleHit(Base):
    """«יומן כללים» (CONCEPT.md §9, stage 2g): every time an automatic rule found a ticket — once per occurrence (`fp`, e.g. the
    moment the ticket stopped moving). The rules only record and notify; they never change a ticket or write to Priority. Never deleted."""
    __tablename__ = "svc_rule_hits"
    __table_args__ = (UniqueConstraint("rule", "ticket_id", "fp", name="uq_svc_rule_hit"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    rule = Column(String(24), nullable=False, index=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    fp = Column(String(64), nullable=False)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")


class SvcPlan(Base):
    """A service plan («Basic», «Premium»…): named default terms an agreement starts from (stage 3a)."""
    __tablename__ = "svc_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(80), nullable=False, unique=True)
    terms = Column(JSONB, nullable=False, default=dict, server_default="{}")     # settings.normalize_terms
    active = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcAgreement(Base):
    """A company's service agreement (CONCEPT.md §11). Never deleted — it ends by `valid_to`; every save is a new version
    (`svc_agreement_versions`), and a ticket keeps the version it arrived under (`svc_tickets.sla`)."""
    __tablename__ = "svc_agreements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    company_id = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_id = Column(Integer, ForeignKey("svc_plans.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(120), nullable=True)
    valid_from = Column(Date, nullable=False)
    valid_to = Column(Date, nullable=True)
    vip = Column(Boolean, nullable=False, default=False, server_default="false")   # the whole company is VIP (§5.3)
    terms = Column(JSONB, nullable=False, default=dict, server_default="{}")       # settings.normalize_terms
    escalation = Column(JSONB, nullable=False, default=list, server_default="[]")  # employee ids of the customer's escalation contacts
    notes = Column(Text, nullable=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    created_by = Column(String(255), nullable=True)
    updated_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SvcAgreementVersion(Base):
    __tablename__ = "svc_agreement_versions"
    __table_args__ = (UniqueConstraint("agreement_id", "version", name="uq_svc_agreement_version"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    agreement_id = Column(Integer, ForeignKey("svc_agreements.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    data = Column(JSONB, nullable=False)                      # the whole agreement as it was saved
    reason = Column(Text, nullable=True)
    by = Column(String(255), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcSlaPause(Base):
    """A stretch when the ticket waited (a wait reason or «הצעת מחיר») — whether it stops the clock is the ticket's own terms."""
    __tablename__ = "svc_sla_pauses"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    reason = Column(String(32), nullable=False)               # settings.SLA_STOPS
    started_at = Column(DateTime(timezone=True), nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)


class SvcSlaMark(Base):
    """A warning (pct < 100) or a breach (100) of one target of a ticket — once each, never deleted; a breach may be explained."""
    __tablename__ = "svc_sla_marks"
    __table_args__ = (UniqueConstraint("ticket_id", "target", "pct", name="uq_svc_sla_mark"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    target = Column(String(16), nullable=False)               # settings.SLA_TARGETS
    pct = Column(Integer, nullable=False)
    at = Column(DateTime(timezone=True), nullable=False)
    data = Column(JSONB, nullable=False, default=dict, server_default="{}")   # what it was at that moment: state, owner, wait reason
    explanation = Column(Text, nullable=True)
    explained_by = Column(String(255), nullable=True)
    explained_at = Column(DateTime(timezone=True), nullable=True)


class SvcCallLink(Base):
    """A PBX call a person tied to a ticket (stage 4a) — shown in the card only to who may see that call in «טלפוניה»."""
    __tablename__ = "svc_call_links"
    __table_args__ = (UniqueConstraint("ticket_id", "call_id", name="uq_svc_call_link"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    call_id = Column(UUID(as_uuid=True), ForeignKey("pbx_calls.id", ondelete="CASCADE"), nullable=False, index=True)   # gone with the call (12 months)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcTicketAsset(Base):
    """A customer device a person tied to a ticket (stage 4b): from «ציוד לקוח» (svc_assets) or the local copy of ScreenConnect /
    Acronis / FortiGate / Microsoft 365 — `source` + `key`; `label` is what it was then (name, model, serial), kept if the source drops it."""
    __tablename__ = "svc_ticket_assets"
    __table_args__ = (UniqueConstraint("ticket_id", "source", "key", name="uq_svc_ticket_asset"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    source = Column(String(12), nullable=False)               # portal / sc / acronis / fortigate / m365
    key = Column(String(80), nullable=False)
    serial = Column(String(120), nullable=True, index=True)
    label = Column(JSONB, nullable=False, default=dict, server_default="{}")
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


Index("ix_svc_ticket_assets_source_key", SvcTicketAsset.source, SvcTicketAsset.key)


class SvcIncident(Base):
    """«תקלה כללית» (CONCEPT.md Т37, stage 4d): one problem behind several tickets (several customers). An update is sent to
    each ticket separately, rendered with that ticket's own fields — no customer ever sees another one."""
    __tablename__ = "svc_incidents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    notes = Column(Text, nullable=True)                        # internal — never sent
    state = Column(String(8), nullable=False, default="open", server_default="open", index=True)   # open / closed
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    closed_by = Column(String(255), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)


class SvcIncidentTicket(Base):
    __tablename__ = "svc_incident_tickets"

    incident_id = Column(Integer, ForeignKey("svc_incidents.id", ondelete="CASCADE"), primary_key=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), primary_key=True, index=True)
    added_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    added_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcIncidentUpdate(Base):
    __tablename__ = "svc_incident_updates"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    incident_id = Column(Integer, ForeignKey("svc_incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    text = Column(Text, nullable=False)                        # the base text (with {customer} / {contact}…)
    sent = Column(Integer, nullable=False, default=0, server_default="0")
    skipped = Column(JSONB, nullable=False, default=list, server_default="[]")   # [{docno, why}]
    by = Column(String(255), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcFollower(Base):
    """«מעקב» (CONCEPT.md Т16, stage 5a-3): a person who follows a ticket gets its changes in the bell (since `seen_at`)."""
    __tablename__ = "svc_followers"

    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    added_by = Column(String(255), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    seen_at = Column(DateTime(timezone=True), nullable=True)     # the follower opened the card


class SvcMention(Base):
    """A mention in an internal note (Т16): «לידיעה» (info — done when seen) or «נדרשת תשובה עד» (answer — done when answered)."""
    __tablename__ = "svc_mentions"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id = Column(BigInteger, ForeignKey("svc_messages.id", ondelete="SET NULL"), nullable=True)
    from_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    to_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(8), nullable=False)                    # info / answer
    due_at = Column(DateTime(timezone=True), nullable=True)
    state = Column(String(8), nullable=False, default="open", server_default="open", index=True)   # open / done
    answer = Column(Text, nullable=True)
    done_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcFile(Base):
    """A file kept by the portal (stage 5b-1, CONCEPT.md §6.2 / §11 / §13): an internal file of a ticket («עבודה פנימית»), the quote's PDF
    («נשלחה») or the customer's approval («אושרה»), a signed service agreement, or (owner 2026-11-25) a file attached to a reply to the
    customer — kind «reply», the only kind that goes to Priority (the ticket's attachments, through the outbox). Stored under
    `files.STORE` with a random name; served only through the API with the owner object's permission. Never deleted — «הסרה» only hides it."""
    __tablename__ = "svc_files"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    kind = Column(String(12), nullable=False, index=True)       # files.KINDS: internal / quote / quote_ok / agreement / delivery
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    quote_id = Column(BigInteger, ForeignKey("svc_quotes.id", ondelete="CASCADE"), nullable=True, index=True)
    agreement_id = Column(Integer, ForeignKey("svc_agreements.id", ondelete="CASCADE"), nullable=True, index=True)
    # owner 2026-11-24: «תעודת משלוח חתומה» (kind «delivery») belongs to the visit it was signed on
    visit_id = Column(BigInteger, ForeignKey("svc_visits.id", ondelete="CASCADE"), nullable=True, index=True)
    # owner 2026-11-25: a file attached to a reply to the customer (kind «reply») — the reply it went with; it goes to Priority
    message_id = Column(BigInteger, ForeignKey("svc_messages.id", ondelete="SET NULL"), nullable=True, index=True)
    task_id = Column(BigInteger, ForeignKey("svc_tasks.id", ondelete="CASCADE"), nullable=True, index=True)   # kind «task» (2026-11-28)
    filename = Column(String(255), nullable=False)
    stored = Column(String(64), nullable=False, unique=True)
    size = Column(BigInteger, nullable=False)
    mime = Column(String(100), nullable=False)
    sha256 = Column(String(64), nullable=False)
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    removed_at = Column(DateTime(timezone=True), nullable=True)
    removed_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class SvcNotice(Base):
    """«עדכון ללקוח» (stage 5c-3; owner 2026-11-21: by hand only, e-mail, the technician edits and sends) — one e-mail to the ticket's
    contact (the e-mail in «עובדים» only — never a typed address), through the system outgoing mail. Never deleted."""
    __tablename__ = "svc_notices"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    to_email = Column(String(255), nullable=False)
    subject = Column(String(200), nullable=False)
    body = Column(Text, nullable=False)
    survey_id = Column(BigInteger, ForeignKey("svc_surveys.id", ondelete="SET NULL"), nullable=True)
    state = Column(String(10), nullable=False)                   # sent / failed
    error = Column(Text, nullable=True)
    sent_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SvcSurvey(Base):
    """The satisfaction survey of a closed ticket (stage 5c-3; owner: a link after closing, 1–5 and a comment). One per ticket; only the
    SHA-256 of the link's token is kept; answered once, before `expires_at`. The public page is /survey/<token>."""
    __tablename__ = "svc_surveys"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    ticket_id = Column(BigInteger, ForeignKey("svc_tickets.id", ondelete="CASCADE"), nullable=False, unique=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    rating = Column(Integer, nullable=True)
    comment = Column(Text, nullable=True)
    answered_at = Column(DateTime(timezone=True), nullable=True, index=True)
