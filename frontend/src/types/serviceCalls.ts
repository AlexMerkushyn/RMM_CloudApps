/** «קריאות שירות» (backend routers/service_calls.py, docs/service_calls/CONCEPT.md) */
export type SvcPeriod = [string, string];
export interface SvcCalendar {
    days: Record<'sun' | 'mon' | 'tue' | 'wed' | 'thu' | 'fri' | 'sat', SvcPeriod[]>;
    holidays: { date: string; name: string }[];
    saved: boolean;
}
export interface SvcLastSync {
    kind?: 'full' | 'delta'; at?: string; ok?: boolean; error?: string; calls?: number;
    counts?: { read: number; new: number; changed: number; closed: number; skipped_old: number };
}
export interface SvcSettings {
    auto_sync: boolean;
    writes_enabled: boolean;
    duty_self: boolean;
    unassigned_alert_min: number;
    transfer_accept_min: number;
    auto_rules: SvcAutoRules; auto_rule_labels: Record<string, string>;
    options: SvcOptions; ai_models: Record<string, string>;
    sla: SvcSlaSettings; sla_labels: SvcSlaLabels;
    onsite_alert_min: number;
    wait_reasons: Record<string, string>;
    close_codes: Record<string, string>;
    call_types: string[];
    monitor_from: string | null;
    interval_work_s: number;
    interval_off_s: number;
    full_minutes: number;
    body_minutes: number;
    daily_call_limit: number | null;
    calendar: SvcCalendar;
    status_map: Record<string, string>;
    rules: SvcRules;
    states: Record<string, string>;
    work_time_now: boolean;
    last_sync: SvcLastSync;
    last_list_at: string | null;
    last_full_at: string | null;
    updated_at: string | null;
    updated_by: string | null;
    running: boolean;
    calls_today: number;
    connection: { configured: boolean; mock: boolean };
}
/** owner 2026-11-23: a move writes «סוג קריאה» (CALLTYPECODE), never the status — per state, per waiting reason, per close code */
export interface SvcRules {
    vip_statuses: string[]; vip_call_types: string[]; unassigned_logins: string[]; unassign_call_types: string[];
    write_call_type: Record<string, string>; wait_call_type: Record<string, string>; close_call_type: Record<string, string>;
}
export type SvcSettingsIn = Partial<Pick<SvcSettings, 'auto_sync' | 'writes_enabled' | 'duty_self' | 'unassigned_alert_min' | 'onsite_alert_min' | 'transfer_accept_min' | 'auto_rules' | 'options' | 'sla' | 'monitor_from' | 'interval_work_s' | 'interval_off_s' | 'full_minutes' | 'body_minutes' | 'daily_call_limit' | 'calendar' | 'status_map' | 'rules'>>;
export interface SvcTechnicians {
    users: { id: string; username: string; full_name: string | null; priority_login: string | null }[];
    logins_seen: { login: string; tickets: number; linked: boolean; means_unassigned: boolean }[];
}
/** «דחיפות» (owner 2026-11-25, services/service_calls/urgency.py): 1 green, 2 yellow, 3 red */
export interface SvcUrgency { level: 1 | 2 | 3; label: string; auto: 1 | 2 | 3; manual: boolean; why: string[]; by?: string }
export interface SvcTicketRow {
    docno: string; company_id: string | null; company: string | null; custname: string | null; cust_des: string | null;
    contact_name: string | null; details: string | null; started_at: string | null; prio_status: string | null;
    prio_status_at: string | null; prio_active: boolean; prio_technician: string | null; technician_user: string | null; technician_assigned: boolean;
    prio_priority: number | null; state: string; state_label: string; state_since: string | null; owner: string | null;
    vip: boolean; synced_at: string | null; owner_id: string | null; version: number; replied: boolean;
    sla: SvcSlaBrief | null; tags: string[]; due_at: string | null;
    prio_open?: boolean;      // closed in the portal, still open in Priority
    urgency?: SvcUrgency | null;
    /** «טכנאים נוספים» (owner 2026-11-29) — besides the owner, up to two (Priority's TECHNICIANLOGIN2 / 3) */
    helpers?: { id: string; name: string }[];
    /** «הייתה בהמתנה» (owner 2026-12-01): the portal returned it from «ממתינה» to the pool — while it is still there since then */
    wait_returned?: SvcWaitReturned | null;
    /** «סגורות» (owner 2026-12-05): when it was closed and who closed it — `closed_by` null = closed in Priority */
    closed_at?: string | null; closed_by_id?: string | null; closed_by?: string | null;
}
export interface SvcWaitReturned { at: string; reason: string | null; reason_label: string | null; since: string | null; until: string | null; owner_id: string | null; owner: string | null; hours: number }
/** «שליחת מייל ללקוח» in «המתנה» (owner 2026-12-01): for which reasons, ticked from the start, the default template, the contact's e-mail, why not */
export interface SvcWaitMail { enabled: boolean; reasons: string[]; checked: boolean; template_id: number | null; to: string | null; why: string | null }
export interface SvcMessage { id: number; kind: 'customer' | 'reply' | 'internal' | 'unknown'; source: string; author: string | null; text: string; at: string; history: boolean; mine?: boolean; send_state: string | null; send_error: string | null; files?: { id: number; name: string; size: number; send_state: string | null; send_error: string | null }[];
    mail?: { to: string | null; state: string | null; error: string | null } | null }
export interface SvcOutboxRow { id: number; payload: Record<string, string>; state: 'pending' | 'sent' | 'failed' | 'conflict' | 'cancelled'; state_label: string; error: string | null; attempts: number; created_at: string; sent_at: string | null }
export interface SvcTicketList {
    total: number; page: number; page_size: number; rows: SvcTicketRow[]; by_state: Record<string, number>;
    states: Record<string, string>; synced_at: string | null; sync_ok: boolean | null; monitor_from: string | null;
    close_codes: Record<string, string>; wait_reasons: Record<string, string>;
}
export interface SvcTicketCard extends SvcTicketRow {
    contact_phone: string | null; contact_mobile?: string | null;
    /** every phone of the contact (owner 2026-11-28): the employee's mobile, the ticket's, work, own «טלפון» fields — each once */
    contact_phones?: { which: string; label: string; number: string }[]; prio_technicians: string[]; prio_opened_by: string | null; call_type: string | null;
    service_type: string | null; contract_no: string | null; serial_no: string | null; vip_source: string | null;
    wait_reason: string | null; wait_reason_label: string | null; wait_note?: string | null; follow_up_at: string | null; reminder?: SvcReminderRef | null; helper?: boolean; can_helpers?: boolean; helpers_max?: number; close_code: string | null; close_label: string | null; closed_at: string | null;
    mine: boolean; can_work: boolean; can_assign: boolean; can_due: boolean; files: SvcFile[]; prio_files: SvcPrioFile[]; ai_on: boolean; notify: SvcNotify; wait_mail?: SvcWaitMail; transfer: SvcTransferRow | null;
    task_features?: SvcTaskFeatures; checklists: SvcChecklistRow[]; procedures: SvcProcedureRef[]; procedures_access?: 'ok' | 'no_right' | 'no_company'; actions: SvcPreparedAction[];
    tasks: SvcTaskRow[]; templates: { id: number; title: string; text: string }[]; moves: string[]; writes_enabled: boolean; outbox: SvcOutboxRow[];
    wait_reasons: Record<string, string>; close_codes: Record<string, string>;
    visit: SvcVisit | null; quote: SvcQuote | null; lab: SvcLab | null; default_address: string | null;
    /** owner 2026-11-23: may send it on a route (its owner, anybody while nobody has it, the manager); the way it went */
    can_route: boolean; route_path: string[];
    /** the earlier route records, newest first (owner 2026-11-25: «פרטים» shows the ticket's history) */
    close_resend?: { why: string | null; can: boolean } | null;
    can_urgency?: boolean;
    route_history?: { kind: 'onsite' | 'quote' | 'lab'; id: number; at: string | null; step: string; text: string }[];
    visit_outcomes: Record<string, string>; quote_steps: Record<string, string>; lab_steps: Record<string, string>;
    work_kinds: Record<string, string>; time: SvcTimeRow[]; time_total_min: number; employee: { id: string; name: string } | null;
    body_read_at: string | null; last_customer_at: string | null; last_tech_at: string | null; full_text: string | null; messages: SvcMessage[];
    events: { kind: string; text: string; source: string; data: Record<string, unknown>; at: string }[];
    sla_card: SvcSlaCard | null; can_explain: boolean; calls: SvcCalls | null; devices: SvcDevices; kms_on: boolean;
    incident: { id: number; title: string; tickets: number; updates: { text: string; at: string; by: string | null }[] } | null;
    team: { followers: { id: string; name: string }[]; following: boolean;
            mentions: { id: number; from: string | null; to: string | null; kind: 'info' | 'answer'; kind_label: string; due_at: string | null; state: 'open' | 'done';
                        answer: string | null; late: boolean; to_me: boolean; at: string }[] };
}
export interface SvcTimeRow { id: number; user: string; mine: boolean; started_at: string; ended_at: string | null; minutes: number; kind: string; kind_label: string; description: string | null; source: string; edit_reason: string | null; running: boolean }
export interface SvcTicketBrief { docno: string; company: string | null; details: string | null; contact_name: string | null; contact_phone: string | null; contact_mobile?: string | null; vip: boolean; state: string; started_at: string | null;
    /** owner 2026-11-23: the way the ticket went through the routes, in order («quote» / «lab» / «onsite») */
    path?: string[]; state_label?: string; active?: boolean; owner_id?: string | null; version?: number }
export interface SvcVisit { id: number; notes?: string | null; status: string; can_edit?: boolean; address: string | null; what: string | null; bring: string | null; duration_min: number | null; window: string | null; due_date: string | null; trip_date: string | null; technician: string | null; technician_id: string | null; order_no: number | null; arrived_at: string | null; left_at: string | null; outcome: string | null; outcome_label: string | null; outcome_note: string | null;
    /** owner 2026-11-24: «החזרה ללקוח» — the visit takes the device of a lab job back */
    delivery?: boolean; ticket?: SvcTicketBrief;
    /** owner 2026-11-24: «תעודת משלוח חתומה» — the visit's files, and whether this user uploads one (its technician, the owner, «יציאות לשטח») */
    files?: SvcFile[]; can_upload?: boolean }
export interface SvcOptions {
    /** «משימות» (owner 2026-11-28): which reasons become a task by themselves */
    tasks?: SvcTaskOptions; ai: { enabled: boolean; model: string }; notify: { enabled: boolean }; survey: { enabled: boolean; days: number; public_url: string };
    urgency?: { yellow_hours: number; red_hours: number; sla: boolean; vip: boolean };
    /** «ממתינה» (owner 2026-12-01): the automatic return to the pool after `hours`, and the «אין מענה מהלקוח» e-mail */
    wait?: SvcWaitOptions;
    /** «מנהל תורן קבוע» and his «מחליף» while the standing one is not on shift (owner 2026-12-05) — a day set in «לוח המנהל» wins */
    duty?: { user_id: string | null; backup_id: string | null } }
export interface SvcWaitOptions { return: boolean; hours: number; mail: boolean; mail_reasons: string[]; mail_checked: boolean; template_id: number | null }
/** the reply endpoints' answer: the card, and the e-mail's result when «שליחה כמייל ללקוח» was ticked */
export type SvcReplyResult = SvcTicketCard & { mail?: { state: 'sent' | 'failed'; to?: string; error: string | null } };

export interface SvcNotify {
    enabled: boolean; can_send: boolean;
    /** «שליחה כמייל ללקוח» with a reply (owner 2026-11-28): the contact's e-mail, where the answer comes back (the Mail2Priority mailbox), why not */
    reply_mail?: { to: string | null; reply_to: string | null; why: string | null };
    notices: { id: number; to: string; subject: string; state: 'sent' | 'failed'; error: string | null; survey: boolean; at: string | null }[];
    survey: { rating: number | null; comment: string | null; answered_at: string | null; expires_at: string; expired: boolean } | null;
}
export interface SvcNoticePreview { enabled: boolean; to: string | null; subject: string; body: string; company: string | null; can_send: boolean; survey_possible: boolean; survey_days: number;
    /** the sender's «חתימה למיילים» (HTML, owner 2026-11-28) — added to the e-mail; '' = none */
    signature?: string }
/** a «נהלי עבודה» procedure of the ticket's company or its main company (`inherited` = that company's name) */
export interface SvcProcedureRef { id: string; title: string; items: string[]; level?: 'critical' | 'important' | 'other'; inherited?: string | null }
export interface SvcAssistResult {
    kind: 'summary' | 'draft' | 'similar'; model: string; usage: { in?: number; out?: number };
    summary?: { problem: string; checked: string; blocking: string; now: string }; reply?: string;
    items?: { docno: string; details: string | null; closed_at: string | null; solution: string }[];
}
/** an attachment of the ticket in Priority (owner 2026-11-22): the list comes with the body; the file is read when opened */
export interface SvcPrioFile { id: number; num: number; name: string; size: number | null; at: string | null; state: 'pending' | 'ready' | 'failed' | 'unavailable' | null; state_label: string; error: string | null }
export interface SvcFile { id: number; kind: 'internal' | 'quote' | 'quote_ok' | 'agreement' | 'delivery'; kind_label: string; name: string; size: number; by: string | null; by_id: string | null; at: string | null; can_remove?: boolean }
export interface SvcQuote { id: number; notes?: string | null; step: string; step_label: string; description: string | null; amount: number | null; preparer: string | null; due_date: string | null; prio_number: string | null; valid_until: string | null; sent_at: string | null; answered_at: string | null; answer_by: string | null; answer_how: string | null; decline_reason: string | null; next: string[]; ticket?: SvcTicketBrief; files?: SvcFile[];
    open?: boolean; pdf_state?: string | null; pdf_label?: string; pdf_error?: string | null; can_edit?: boolean; pdf_blocked?: boolean }
/** the quote a lab job prepares by (owner 2026-11-23) */
export interface SvcLabQuote { id: number; prio_number: string | null; description: string | null; step_label: string; pdf_state: string | null; pdf_label: string; pdf_error: string | null; pdf_blocked?: boolean; files: SvcFile[] }
export interface SvcLab { id: number; notes?: string | null; step: string; open?: boolean; can_edit?: boolean; quote?: SvcLabQuote | null; step_label: string; step_since: string | null; device: { kind: string | null; model: string | null; serial: string | null; name: string | null } | null; received_items: string | null; condition: string | null; complaint: string | null; how_arrived: string | null; received_by: string | null; received_at: string | null; part: string | null; part_eta: string | null; return_how: string | null; returned_to: string | null; returned_at: string | null; ticket?: SvcTicketBrief }
export interface SvcDuty { today: string; duty_self: boolean; can_set: boolean; is_manager: boolean; days: { day: string; user_id: string; name: string; set_by: string | null }[];
    /** today's manager and where from (owner 2026-12-05): `day` — set for today, `standing` — «מנהל תורן קבוע», `backup` — his «מחליף» */
    now: { user_id: string; name: string; source: 'day' | 'standing' | 'backup'; source_label: string } | null;
    standing: { main: { user_id: string; name: string } | null; backup: { user_id: string; name: string } | null } }
export interface SvcDashboard {
    tiles: Record<string, number>; day: string; is_manager: boolean; can_fix_presence: boolean; duty: { user_id: string; name: string } | null;
    technicians: { user_id: string; name: string; open: number; states: Record<string, number>; today_min: number; running: string | null }[];
    companies: { company_id: string | null; name: string | null; open: number }[];
    decide: { docno: string; company: string | null; details: string | null; vip: boolean; why: string; owner: string | null }[];
    presence: SvcPresence[];
    stale_hours: number; journal: SvcRuleHit[];
}
/** automatic rules (stage 2g) */
export type SvcAutoRules = Record<string, boolean | number> & { vip_untaken_min: number; stale_hours: number; pool_days: number; vip_factor_pct: number };
export interface SvcRuleHit { id: number; rule: string; label: string; at: string; docno: string; company: string | null; details: string; vip: boolean; data: Record<string, unknown> }
/** presence of a technician (stage 2d) */
export interface SvcPresence {
    user_id: string; name: string; on_shift: boolean; shift_started_at: string | null; status: string | null; status_label: string;
    place: string | null; place_label: string | null; since: string | null; note: string | null; connection: 'online' | 'idle' | 'offline';
    stale_shift: boolean; onsite_long: boolean;
}
export interface SvcPresenceTeam { me: SvcPresence; team: SvcPresence[]; statuses: Record<string, string>; places: Record<string, string>; is_manager: boolean; can_fix_presence?: boolean }
export interface SvcPresenceIn { shift?: 'start' | 'end'; status?: string; place?: string; note?: string; reason?: string }
export interface SvcPresenceEvent { at: string; kind: string; before: string | null; after: string | null; source: string; by: string | null; reason: string | null }
export interface SvcTv {
    tiles: Record<string, number>; day: string; at: string; duty: string | null;
    /** where today's manager comes from (owner 2026-12-05): set for the day / «מנהל תורן קבוע» / his «מחליף» */
    duty_source?: 'day' | 'standing' | 'backup' | null;
    queue: { docno: string; company: string | null; details: string; vip: boolean; age_min: number | null }[];
    team: SvcTvMember[];
    /** the redesign (owner 2026-12-05): every open ticket — what needs someone first — the screen pages through them */
    tickets: SvcTvTicket[];
    states: Record<string, number>; state_labels: Record<string, string>;
    today: { opened: number; closed: number }; week: { day: string; opened: number; closed: number }[];
    visits: { technician: string | null; company: string | null; docno: string; window: string | null; order: number | null; status: 'planned' | 'arrived' | 'done' }[];
}
export interface SvcTvMember { name: string; status: string | null; status_label: string; place_label: string | null; since: string | null; on_shift: boolean; onsite_long: boolean; open: number; running: string | null }
export interface SvcTvTicket { docno: string; company: string | null; details: string; vip: boolean; state: string; state_label: string; owner: string | null;
    age_min: number | null; sla: 'breached' | 'risk' | 'ok' | null; replied: boolean; new: boolean;
    /** nobody took it, of the last 30 days (like the «בלי מטפל» tile) */
    free?: boolean }
export interface SvcTaskRow { id: number; title: string; assignee: string | null; mine: boolean; due_at: string | null; required: boolean; done_at: string | null; done_by: string | null; late: boolean;
    kind?: string; kind_label?: string; description?: string | null; outcome?: string | null; outcome_label?: string; resolution?: string | null; assignee_how?: string;
    assignee_id?: string | null; assigned_id?: string | null; priority?: 'normal' | 'high'; status?: SvcTaskStatus; parent_id?: number | null;
    checklist_total?: number; checklist_done?: number; reminder?: SvcReminderRef | null; can?: boolean; due_mode?: SvcDueMode }
/** «עד תאריך» (done by the due) / «מועד קבוע מראש» (done AT the due exactly — owner 2026-11-28) */
export type SvcDueMode = 'by' | 'at';
/** «תזכורת» still to come (owner 2026-11-28, 3rd round; backend task_reminders.py) */
export interface SvcReminderRef { id: number; at: string; note: string | null }
/** a pop-up due now (GET /service-calls/tasks/reminders/mine) */
export interface SvcReminderDue {
    id: number; at: string; note: string | null; by: string | null; kind: 'task' | 'ticket'; nobody: boolean; can_take: boolean; open: string; fixed?: boolean;
    task: { id: number; title: string; description: string | null; priority: 'normal' | 'high' } | null;
    ticket: { docno: string; company: string | null; details: string | null; state_label: string } | null;
}
export interface SvcRemindersMine { due: SvcReminderDue[]; next: { id: number; at: string }[]; enabled: boolean }
/** «משימות», 2nd round (owner 2026-11-28): the board's columns of an open task, its checklist, the parts that can be switched off */
export type SvcTaskStatus = 'new' | 'doing' | 'waiting';
export interface SvcTaskCheck { id: string; text: string; done: boolean; by: string | null; at: string | null }
export interface SvcTaskFeatures { kanban: boolean; bulk: boolean; comments: boolean; files: boolean; checklists: boolean; subtasks: boolean; templates: boolean;
    recurring: boolean; reports: boolean; company_tab: boolean; card_assign: boolean; reminders?: boolean }
/** «משימות» (owner 2026-11-28, backend services/service_calls/tasks.py) — a task of the tasks page / «היום שלי» */
export interface SvcTask {
    id: number; kind: string; kind_label: string; auto: boolean; title: string; description: string | null; priority: 'normal' | 'high';
    due_at: string | null; late: boolean; assignee_id: string | null; assignee: string | null; assignee_how: '' | 'owner' | 'manager';
    assigned_id: string | null; created_by: string | null; created_at: string | null; done_at: string | null; done_by: string | null;
    outcome: 'done' | 'cancelled' | 'auto' | null; outcome_label?: string; resolution: string | null; required: boolean;
    company: string | null; company_id: string | null; can: boolean;
    ticket: { docno: string; details: string | null; state: string; state_label: string; closed: boolean; company: string | null } | null;
    docno?: string | null;
    status: SvcTaskStatus; parent_id: number | null; checklist: SvcTaskCheck[]; checklist_done: number; subtasks: number; subtasks_open: number;
    escalated_at: string | null; recurrence_id: number | null; link: { to: string; label: string } | null;
    /** 3rd round: the reminder still to come, a sub-task's main task, a main task's sub-tasks (the list only) */
    reminder?: SvcReminderRef | null; parent?: { id: number; title: string } | null; children?: SvcTask[]; due_mode?: SvcDueMode;
    /** «עוד אחראים» (owner 2026-12-04) */
    co_assignees?: { id: string; name: string | null }[];
}
export type SvcTaskScope = 'mine' | 'open' | 'nobody' | 'created' | 'late' | 'archive';
export interface SvcTaskList {
    items: SvcTask[]; counts: Partial<Record<SvcTaskScope, number>>; kinds: Record<string, string>; outcomes: Record<string, string>;
    priorities: Record<string, string>; scope: SvcTaskScope; limit: number; close_codes: Record<string, string>; can_create: boolean; full: boolean;
    statuses: Record<SvcTaskStatus, string>; features: SvcTaskFeatures; can_report: boolean; can_templates: boolean;
}
/** the task's window (GET /service-calls/tasks/{id}) */
export interface SvcTaskNote { id: number; kind: 'comment' | 'change'; text: string | null; by: string | null; mine: boolean; at: string | null }
export interface SvcTaskDetail extends SvcTask {
    notes: SvcTaskNote[]; subtasks_list: SvcTask[]; parent: { id: number; title: string } | null;
    files: { id: number; name: string; size: number; by: string | null; by_id: string | null; at: string | null }[]; features: SvcTaskFeatures;
}
export interface SvcTaskTemplate { id: number; name: string; title: string; description: string | null; priority: 'normal' | 'high'; due_hours: number;
    assignee_id: string | null; checklist: SvcTaskCheck[]; active: boolean; updated_by: string | null }
export interface SvcTaskTemplateIn { name: string; title: string; description?: string | null; priority: 'normal' | 'high'; due_hours: number;
    assignee_id?: string | null; checklist: (string | Partial<SvcTaskCheck>)[]; active: boolean }
/** «משימות קבועות» */
export interface SvcTaskRecurrence { id: number; title: string; description: string | null; assignee_id: string | null; assignee: string | null;
    company_id: string | null; company: string | null; priority: 'normal' | 'high'; every: 'day' | 'week' | 'month'; weekdays: number[];
    month_day: number | null; at_time: string; due_hours: number; checklist: SvcTaskCheck[]; active: boolean; next_at: string | null;
    last_at: string | null; describe: string; created_by: string | null; can: boolean }
export interface SvcTaskRecurrenceIn { title: string; description?: string | null; assignee_id?: string | null; company_id?: string | null;
    priority: 'normal' | 'high'; every: 'day' | 'week' | 'month'; weekdays: number[]; month_day?: number | null; at_time: string; due_hours: number;
    checklist: (string | Partial<SvcTaskCheck>)[]; active: boolean }
export interface SvcTaskRecurrences { items: SvcTaskRecurrence[]; every: Record<string, string>; days: string[]; enabled: boolean; can_create: boolean }
/** «דוחות» of the tasks */
export interface SvcTaskReportRow { made: number; done: number; cancelled: number; auto: number; on_time: number; open: number; late: number;
    on_time_pct: number | null; avg_hours: number | null }
export interface SvcTaskReport { days: number; options: number[]; total: SvcTaskReportRow;
    people: (SvcTaskReportRow & { id: string | null; name: string })[]; kinds: (SvcTaskReportRow & { kind: string; label: string })[] }
export interface SvcTaskPrefs { digest: boolean; digest_on: boolean; digest_hour: number; email: boolean }
export interface SvcCompanyTasks { open: SvcTask[]; archive: SvcTask[]; kinds: Record<string, string>; close_codes: Record<string, string>; can_create: boolean }
/** `options.tasks` of the module's settings (backend settings.normalize_tasks) */
export interface SvcTaskOptions {
    auto: Record<string, boolean>;
    sources: { acronis: { assignee: string; priority: string; stale_days: number }; firewall: { assignee: string; priority: string };
        domains: { assignee: string; priority: string; days: number }; m365: { assignee: string; priority: string; min_severity: string };
        calls: { assignee: string; priority: string } };
    features: SvcTaskFeatures; statuses: Record<SvcTaskStatus, string>;
    digest: { enabled: boolean; hour: number; days: number[]; late: boolean; today: boolean; new: boolean; skip_empty: boolean };
    escalation: { enabled: boolean; hours: number; to: string; reassign: boolean; email: boolean };
    reminders?: { nobody: 'all' | 'manager'; days: number };
    /** «מייל למי שקיבל משימה» (owner 2026-12-04) */
    mail?: { enabled: boolean; recurring: boolean };
}
export interface SvcTemplateRow { id: number; title: string; body: string; active: boolean; updated_by: string | null }
export interface SvcMyDay {
    day: string; total_min: number; gaps: { from: string; to: string; minutes: number }[];
    time: { id: number; docno: string; details: string | null; started_at: string; ended_at: string | null; minutes: number; kind_label: string; description: string | null; running: boolean }[];
    tickets: { docno: string; details: string | null; company: string | null; state: string; state_label: string; vip: boolean; replied: boolean; follow_up_at: string | null }[];
    tasks: SvcTask[]; close_codes?: Record<string, string>;
    visits: { id: number; docno: string; address: string | null; order_no: number | null; status: string; outcome_label: string | null }[];
    transfers: { id: number; docno: string; details: string | null; company: string | null; from: string | null; reason: string }[];
}
export interface SvcMyTimer { running: boolean; docno?: string | null; details?: string | null; started_at?: string; id?: number }
export interface SvcTicketQuery { q?: string; state?: string; sla?: string; active?: boolean; vip?: boolean; company_id?: string; technician?: string; no_technician?: boolean; mine?: boolean; replied?: boolean; tag?: string; owners?: string; sort?: string; dir?: 'asc' | 'desc'; page?: number; page_size?: number }
/** a hand-over with acceptance (stage 2e) */
export interface SvcTransferRow {
    id: number; from: string | null; to: string | null; reason: string; checked: string | null; next_step: string | null; customer_due: string | null;
    state: string; created_at: string | null; answer: string | null; can_accept: boolean; can_cancel: boolean;
}
export interface SvcTransferIn { user_id: string; reason: string; checked?: string; next_step?: string; customer_due?: string }
export interface SvcViewQuery { q?: string; state?: string; sla?: string; active?: boolean; vip?: boolean; mine?: boolean; replied?: boolean; no_technician?: boolean; tag?: string; owners?: string[] }
export interface SvcViews { can_share: boolean; views: { id: number; name: string; query: SvcViewQuery; shared: boolean; mine: boolean; by: string | null; can_delete: boolean }[] }
export interface SvcBulkResult { action: string; dry_run: boolean; ok: number; skipped: number; rows: { docno: string; ok: boolean; text: string }[] }
/** checklists and «פעולות מוכנות» (stage 2f) */
export interface SvcChecklistItem { text: string; required: boolean }
export interface SvcChecklistRow { id: number; title: string; items: SvcChecklistItem[]; active?: boolean; updated_by?: string | null }
export interface SvcPreparedAction {
    id: number; title: string; reply: string; wait_reason: string | null; follow_up_at: string | null; task_title: string; task_due_at: string | null;
    checklist: { id: number; title: string; items: SvcChecklistItem[] } | null;
}
export interface SvcActionTpl {
    id?: number; title: string; reply: string | null; wait_reason: string | null; wait_hours: number | null; task_title: string | null;
    task_hours: number | null; checklist_id: number | null; active: boolean; updated_by?: string | null;
}
export interface SvcActionTpls { wait_reasons: Record<string, string>; vars: Record<string, string>; actions: SvcActionTpl[] }
export interface SvcRunAction {
    version: number; template_id?: number; reply?: string; wait_reason?: string; follow_up_at?: string; task_title?: string; task_due_at?: string;
    checklist_id?: number; checklist_items?: SvcChecklistItem[];
}

/** SLA and service agreements (stage 3a) */
export type SvcSlaLevel = 'critical' | 'high' | 'normal' | 'low';
export interface SvcTerms {
    hours: 'calendar' | '24x7';
    targets: Record<SvcSlaLevel, { response_min: number | null; resolve_min: number | null }>;
    visit_days: number | null; lab_days: number | null; stops: string[];
    bank_hours: number | null; bank_period: 'month' | 'quarter'; services: string; lab_stop_parts: boolean;
}
export interface SvcSlaSettings {
    priority_map: Record<string, SvcSlaLevel>; default_level: SvcSlaLevel; response_formula: 'message' | 'take';
    warn_pct: number[]; vip_warn_pct: number[]; policies: { default: SvcTerms; vip: SvcTerms };
}
export interface SvcSlaLabels {
    levels: Record<string, string>; targets: Record<string, string>; stops: Record<string, string>; hours: Record<string, string>;
    formulas: Record<string, string>; bank_periods: Record<string, string>;
}
export interface SvcSlaTarget { target: number; unit: 'min' | 'days'; elapsed?: number; pct: number; due_at: string | null; met_at: string | null; breached: boolean; paused: boolean; final: boolean }
export interface SvcSlaBrief { pct: number | null; breached: boolean; open_breach: boolean; due_at: string | null; paused: boolean; done: boolean }
export interface SvcSlaCard {
    snapshot: { source: 'agreement' | 'policy'; name: string; version?: number; policy?: string; level: string; level_label: string; hours: string; hours_label: string | null;
                stops: string[]; stop_labels: string[]; at: string; targets: Record<string, number | null> };
    status: Record<string, SvcSlaTarget | boolean>; labels: Record<string, string>;
    breaches: { id: number; target: string; label: string; at: string; data: Record<string, unknown>; explanation: string | null; explained_by: string | null; explained_at: string | null }[];
}
export interface SvcPlanRow { id: number; name: string; terms: SvcTerms; active: boolean; updated_by: string | null }
export interface SvcAgreementRow {
    id: number; company_id: string; company: string | null; plan_id: number | null; plan: string | null; title: string | null;
    valid_from: string; valid_to: string | null; vip: boolean; terms: SvcTerms; escalation: string[]; notes: string | null; version: number;
    status: 'active' | 'future' | 'ended'; status_label: string; updated_by: string | null; updated_at: string | null; files?: SvcFile[];
}
export interface SvcAgreements {
    agreements: SvcAgreementRow[]; plans: SvcPlanRow[]; companies: { id: string; name: string }[]; can_write: boolean;
    labels: { levels: Record<string, string>; stops: Record<string, string>; hours: Record<string, string>; bank_periods: Record<string, string>; status: Record<string, string> };
}
export interface SvcAgreementIn {
    company_id?: string; plan_id: number | null; title: string; valid_from: string; valid_to: string | null; vip: boolean; terms: SvcTerms;
    escalation: string[]; notes: string; version?: number; reason?: string;
}
export interface SvcAgreementVersion { version: number; reason: string | null; by: string | null; at: string; data: Record<string, unknown> }

/** «תיק לקוח» → «קריאות שירות» / «הסכם שירות» (stage 3b) */
export interface SvcCompanyView {
    company: { id: string; name: string };
    tiles: { open: number; vip_open: number; breached_open: number; closed_30d: number };
    sla_90d: Record<string, { label: string; met: number; late: number }>;
    time: { period: string; period_label: string; since: string; worked_min: number; bank_hours: number | null };
    agreement: SvcAgreementRow | null; agreements: SvcAgreementRow[]; can_open: boolean; can_agreements: boolean;
    total: number; page: number; page_size: number;
    rows: { docno: string; details: string | null; state: string; state_label: string; vip: boolean; started_at: string | null; state_since: string | null;
            owner: string | null; prio_status: string | null; contact_name: string | null; sla: SvcSlaBrief | null }[];
}

/** reports (stage 3c) */
export interface SvcReportQuery { date_from?: string; date_to?: string; company_id?: string; owner_id?: string; vip?: boolean }
export interface SvcStat { count: number; median: number | null; p90: number | null }
export interface SvcReport {
    filters: SvcReportQuery;
    totals: { received: number; closed: number; cancelled: number; open_now: number; reopened: number; vip_received: number; repeats: number };
    channels: { key: string; label: string; count: number }[];
    by_day: { day: string; received: number; closed: number }[];
    backlog: { ages: { key: string; label: string; count: number }[]; states: { key: string; label: string; count: number }[] };
    response: SvcStat; resolve: SvcStat;
    sla: Record<string, { label: string; met: number; late: number; open_breach: number }>;
    waits: { key: string; label: string; minutes: number }[];
    time: { total_min: number; by_kind: { key: string; label: string; minutes: number }[] };
    technicians: { user_id: string; name: string; open: number; closed: number; worked_min: number }[];
    companies: { company_id: string | null; name: string; received: number; worked_min: number }[];
    visits: { created: number; done: number; not_done: number; waiting: number; avg_days_to_arrive: number | null };
    quotes: { created: number; by_step: Record<string, number>; approved_amount: number; declined_amount: number; step_labels: Record<string, string> };
    lab: { received: number; returned: number; in_lab: number; avg_days_to_ready: number | null };
    transfers: { created: number; accepted: number; declined: number; avg_min_to_accept: number | null };
    freshness: { synced_at: string | null; sync_ok: boolean | null; monitor_from: string | null; partial: boolean };
    metrics: Record<string, string>;
    choices: { companies: { id: string; name: string }[]; technicians: { id: string; name: string }[] };
}
export interface SvcReportRow {
    docno: string; company: string | null; details: string | null; state: string; state_label: string; vip: boolean; owner: string | null;
    started_at: string | null; closed_at: string | null; first_response_at: string | null; level: string | null; contact_name: string | null; sla: SvcSlaBrief | null;
}

/** «בריאות הסנכרון» and the history import (stage 3d) */
export interface SvcHistory { state: 'idle' | 'queued' | 'running' | 'done' | 'failed' | 'cancelled'; state_label: string; from?: string; to?: string; months?: number;
    imported?: number; skipped?: number; pages?: number; calls?: number; by?: string; started_at?: string | null; finished_at?: string | null; error?: string | null }
export interface SvcHealth {
    level: 'ok' | 'info' | 'warn' | 'error'; checks: { key: string; label: string; level: 'ok' | 'info' | 'warn' | 'error'; text: string }[];
    calls: { day: string; calls: number; ops: Record<string, number> }[]; running: boolean; history: SvcHistory; outbox: Record<string, number>; at: string;
}

/** calls of the PBX in a ticket (stage 4a) */
export interface SvcCallRow { id: string; direction: string; started_at: string | null; answered_at: string | null; duration_s: number | null; number: string | null;
    ext: string | null; disposition: string | null; disposition_label: string | null; callback_at: string | null; linked: boolean; timed?: boolean; mine?: boolean }
export interface SvcCalls { linked: SvcCallRow[]; suggested: SvcCallRow[]; hidden: number }
export interface SvcCallTicket { docno: string; details: string | null; state_label: string; vip: boolean; started_at: string | null; contact_name: string | null; linked: boolean }

/** «ציוד לקוח» in a ticket (stage 4b) */
export interface SvcDevice { source: string; source_label: string; key: string; name: string; model: string | null; serial: string | null; user: string | null;
    os: string | null; status: string | null; last_seen: string | null; linked?: boolean }
export interface SvcDevices {
    linked: { id: number; source: string; source_label: string; key: string; serial: string | null; name?: string; model?: string | null; user?: string | null;
              os?: string | null; history: { total: number; recent: number }; repeat: boolean }[];
    suggested: SvcDevice[]; sources: string[]; repeat_days: number;
    /** the contact's own ScreenConnect computers («עובדים» → «מחשבים», owner 2026-11-28) — shown at once, untied (`linked`: tied too) */
    employee?: SvcScComputer[];
    /** why the ticket page's «המחשב של …» shows what it shows (owner 2026-11-28, 2nd round) — the block is always on the page */
    computers?: { why: null | 'no_right' | 'not_synced' | 'no_company' | 'no_group' | 'no_employee' | 'no_link'; guesses: SvcScComputer[]; ticket: SvcScComputer[]; can_link: boolean };
}
export type SvcScComputer = SvcDevice & { removed?: boolean; details?: Record<string, string> };

/** «תקלה כללית» (stage 4d) */
export interface SvcIncidentRow { id: number; title: string; state: 'open' | 'closed'; tickets: number; created_at: string; closed_at: string | null }
export interface SvcIncident {
    id: number; title: string; notes: string | null; state: 'open' | 'closed'; created_at: string; closed_at: string | null; closed_by: string | null;
    tickets: { docno: string; company: string | null; details: string | null; state: string; state_label: string; open: boolean }[];
    updates: { id: number; text: string; sent: number; skipped: { docno: string; why: string }[]; by: string | null; at: string }[];
    can_manage?: boolean; result?: { added: string[]; skipped: { docno: string; why: string }[] };
}
export interface SvcIncidentPlan { dry_run: boolean; send: number; skipped: { docno: string; why: string }[]; preview?: { docno: string; text: string }[] }
/** the pop-up «שובצה אליך קריאה» (owner 2026-11-22) — the manager's assignments to me of the last hours */
export interface SvcAssigned { id: number; docno: string; details: string | null; company: string | null; vip: boolean; by: string | null; note: string | null; at: string; helper?: boolean;
    /** to the manager of the day (owner 2026-12-01): the portal returned this ticket from «ממתינה» to the pool */
    returned?: { reason_label: string | null; owner: string | null; since: string | null; until: string | null; hours: number } }
