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
    wait_reasons: Record<string, string>;
    close_codes: Record<string, string>;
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
export interface SvcRules { vip_statuses: string[]; vip_call_types: string[]; unassigned_logins: string[]; write_status: Record<string, string> }
export type SvcSettingsIn = Partial<Pick<SvcSettings, 'auto_sync' | 'writes_enabled' | 'monitor_from' | 'interval_work_s' | 'interval_off_s' | 'full_minutes' | 'body_minutes' | 'daily_call_limit' | 'calendar' | 'status_map' | 'rules'>>;
export interface SvcTechnicians {
    users: { id: string; username: string; full_name: string | null; priority_login: string | null }[];
    logins_seen: { login: string; tickets: number; linked: boolean; means_unassigned: boolean }[];
}
export interface SvcTicketRow {
    docno: string; company_id: string | null; company: string | null; custname: string | null; cust_des: string | null;
    contact_name: string | null; details: string | null; started_at: string | null; prio_status: string | null;
    prio_status_at: string | null; prio_active: boolean; prio_technician: string | null; technician_user: string | null; technician_assigned: boolean;
    prio_priority: number | null; state: string; state_label: string; state_since: string | null; owner: string | null;
    vip: boolean; synced_at: string | null; owner_id: string | null; version: number; replied: boolean;
}
export interface SvcMessage { id: number; kind: 'customer' | 'reply' | 'internal' | 'unknown'; source: string; author: string | null; text: string; at: string; history: boolean; send_state: string | null; send_error: string | null }
export interface SvcOutboxRow { id: number; payload: Record<string, string>; state: 'pending' | 'sent' | 'failed' | 'conflict' | 'cancelled'; state_label: string; error: string | null; attempts: number; created_at: string; sent_at: string | null }
export interface SvcTicketList {
    total: number; page: number; page_size: number; rows: SvcTicketRow[]; by_state: Record<string, number>;
    states: Record<string, string>; synced_at: string | null; sync_ok: boolean | null; monitor_from: string | null;
}
export interface SvcTicketCard extends SvcTicketRow {
    contact_phone: string | null; prio_technicians: string[]; prio_opened_by: string | null; call_type: string | null;
    service_type: string | null; contract_no: string | null; serial_no: string | null; vip_source: string | null;
    wait_reason: string | null; wait_reason_label: string | null; follow_up_at: string | null; close_code: string | null; close_label: string | null; closed_at: string | null;
    mine: boolean; can_work: boolean; moves: string[]; writes_enabled: boolean; outbox: SvcOutboxRow[];
    wait_reasons: Record<string, string>; close_codes: Record<string, string>;
    work_kinds: Record<string, string>; time: SvcTimeRow[]; time_total_min: number; employee: { id: string; name: string } | null;
    body_read_at: string | null; last_customer_at: string | null; last_tech_at: string | null; full_text: string | null; messages: SvcMessage[];
    events: { kind: string; text: string; source: string; data: Record<string, unknown>; at: string }[];
}
export interface SvcTimeRow { id: number; user: string; mine: boolean; started_at: string; ended_at: string | null; minutes: number; kind: string; kind_label: string; description: string | null; source: string; edit_reason: string | null; running: boolean }
export interface SvcMyTimer { running: boolean; docno?: string | null; details?: string | null; started_at?: string; id?: number }
export interface SvcTicketQuery { q?: string; state?: string; active?: boolean; vip?: boolean; company_id?: string; technician?: string; no_technician?: boolean; mine?: boolean; replied?: boolean; page?: number; page_size?: number }
