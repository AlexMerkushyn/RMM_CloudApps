/** Telephony — the company PBX provisioning (routers/telephony.py, docs/asterisc/). */
export interface TpSettings {
    enabled: boolean;
    simulate: boolean;
    host: string | null;
    ssh_port: number;
    ssh_user: string;
    host_key: string;
    host_key_fingerprint: string;
    has_key: boolean;
    public_key: string;
    public_key_fingerprint: string;
    key_created_at: string | null;
    last_check_at: string | null;
    last_check_ok: boolean | null;
    last_error: string | null;
    updated_at: string | null;
    updated_by: string | null;
}
export interface TpSettingsIn {
    enabled: boolean;
    simulate: boolean;
    host: string;
    ssh_port: number;
    ssh_user: string;
    host_key: string;
}
export interface TpRegistration { ext: string; contacts: { ip: string; user_agent?: string; expires_in?: number }[] }
export interface TpStatus {
    demo: boolean;
    helper_version: number;
    cert?: { cn: string; not_after: string; issuer?: string } | null;   // null when the PBX cannot read its certificate
    files?: number;
    unknown_macs?: { mac: string; last_seen: string | null; requests: number }[];
    registrations?: TpRegistration[];
    phones?: { mac: string; ext: string; last_fetch: string | null }[];
    last_pbx_backup?: string | null;
}
export interface TpExtension { ext: string; name: string; user: { id: string; username: string; full_name: string | null } | null }
export interface TpUser { id: string; username: string; full_name: string | null; pbx_extension: string | null }
export interface TpSearchRow {
    employee_id: string;
    full_name: string;
    position: string | null;
    company_id: string;
    company_name: string | null;
    work_phone: string | null;
    mobile_phone: string | null;
    matched: string[];
    active: boolean;
    hidden: boolean;
}

/* stage 2: the phone list and the M7 template */
export interface TpPhone {
    mac: string;
    mac_text: string;
    ext: string;
    model: string | null;
    note: string | null;
    ale: boolean;
    updated_at: string | null;
    updated_by: string | null;
    last_fetch?: string | null;
    registered?: number;
    last_registered_at?: string | null;
    unregistered_since?: string | null;
}
export interface TpUnknown { mac: string; mac_text: string; ale: boolean; last_seen: string | null; requests: number | null }
export interface TpDrift { only_portal: string[]; only_pbx: string[]; different: { mac: string; portal: string; pbx: string }[] }
export interface TpPhonesData {
    phones: TpPhone[];
    pbx_error: string | null;
    drift: TpDrift | null;
    unknown: TpUnknown[];
    extensions: { ext: string; name: string }[];
}
export interface TpUnknownData { pbx_error: string | null; unknown: TpUnknown[]; extensions: { ext: string; name: string }[] }
export interface TpPhoneIn { mac: string; ext: string; model?: string; note?: string; confirm_non_ale?: boolean }
export interface TpPutResult { files: number | null; skipped: { mac: string; reason: string }[]; removed: string[] }
export interface TpTemplateVersion { id: number; settings: number; dropped: string[]; source: string; created_by: string | null; created_at: string | null }
export interface TpTemplate { xml: string; settings: number; versions: TpTemplateVersion[] }
export interface TpTemplatePreview {
    settings: number;
    dropped: string[];
    added: string[];
    removed: string[];
    changed: { id: string; old: string; new: string }[];
    unchanged: number;
}

/* stage 3: Linphone QR */
export interface TpDevice { ip: string | null; user_agent: string | null; expires_in: number | null }
export interface TpProvision {
    can_own: boolean;
    can_any: boolean;
    own: { extension: string; name: string | null; known: boolean; devices: TpDevice[] } | null;
    extensions: { ext: string; name: string; devices: number }[];
    pbx_error: string | null;
    per_hour: number;
    expires_s: number;
    max_devices: number;
}

/* stage 4: the PBX certificate */
export interface TpCertRun { at?: string; ok?: boolean; step?: string | null; error?: string | null; by?: string; manual?: boolean; not_after?: string | null }
export interface TpCert {
    cn: string | null;
    not_after: string | null;
    issuer?: string | null;
    days_left: number | null;
    error: string | null;
    auto: boolean;
    auto_unlocked: boolean;
    email: string;
    last: TpCertRun;
    running: boolean;
    token_ready: boolean;
    renew_before_days: number;
    demo: boolean;
}

/* stage 5: the monitor of desk phones */
export interface TpMonitorSettings { enabled: boolean; minutes: number; start: string; end: string; days: number[]; ignore: string[] }
export interface TpMonitorItem {
    ext: string;
    name: string | null;
    desk_phones: number;
    watched: boolean;
    registered: boolean;
    devices: number;
    seen: boolean;
    last_registered_at: string | null;
    unregistered_since: string | null;
    alert: number | null;
}
export interface TpMonitor { settings: TpMonitorSettings; items: TpMonitorItem[]; in_working_hours: boolean; check_fails: number; last_check_at: string | null; last_check_ok: boolean | null; demo: boolean }

/* stage 6: calls */
export interface TpCandidate { employee_id: string; full_name: string; position: string | null; company_id: string; company_name: string | null; field: string }
/** «התקשרות חזרה»: my number and the devices registered on it now (helper ≥ 9 = `ready`) */
export interface TpMyDevice { id: string; kind: 'desk' | 'mobile' | 'desktop' | 'softphone' | 'other'; kind_label: string; label: string; ip: string }
export interface TpMyDevices { ext: string | null; devices: TpMyDevice[]; ready: boolean; reason: string | null }
/** The dialog «קישור המספר»: the binding, who has the number on «עובדים» (what shows without a binding), the company's people. */
export interface TpNumberPerson { employee_id: string; full_name: string; position?: string | null; company_id: string; company_name: string }
export interface TpNumberInfo {
    number_key: string;
    bound: { company_id: string; company_name: string | null; employee_id: string | null; employee_name: string | null; created_by: string | null; created_at: string | null } | null;
    people: TpNumberPerson[];
    people_total: number;
    without_binding: string;
    employees?: { employee_id: string; full_name: string; position?: string | null; has_number: boolean }[];
}
export interface TpCall {
    id: string;
    direction: 'in' | 'out' | 'internal';
    state: 'ringing' | 'answered' | 'ended';
    started_at: string | null;
    answered_at: string | null;
    ended_at: string | null;
    duration_s: number | null;
    external_number: string | null;
    number_key: string | null;
    ext: string | null;
    rang_exts: string[];
    company_id: string | null;
    company_name: string | null;
    company_link: boolean;
    employee_id: string | null;
    employee_name: string | null;
    match: 'one' | 'many' | 'none' | 'anonymous';
    candidates: TpCandidate[];
    disposition: string | null;
    trunk: string | null;
    path: string | null;
    callback_at: string | null;
    callback_by: string | null;
    source: string;
}
export interface TpCallsData { total: number; demo: boolean; items: TpCall[] }
export interface TpCallsQuery { scope: 'mine' | 'all'; direction?: string; missed?: boolean; company_id?: string; q?: string; limit?: number; offset?: number }
export interface TpLive { mode: 'auto' | 'button' | 'off'; extension: string | null; now: string; items: TpCall[] }
export interface TpStatsTotals { calls: number; in: number; out: number; answered: number; missed: number; shidurit: number; ai?: number; talk_s: number; callbacks: number; missed_pct: number; avg_answer_s: number | null }
export interface TpStats {
    days: number; since: string; truncated: boolean; demo: boolean; totals: TpStatsTotals;
    hours: { hour: number; in: number; missed: number; out: number }[];
    weekdays: { weekday: number; in: number; missed: number; out: number }[];
    by_ext: { ext: string; answered: number; out: number; talk_s: number }[];
    by_company: TpCompanyMinutes[];
}
export interface TpCompanyMinutes { company_id: string; name: string | null; calls: number; in: number; out: number; talk_s: number; missed: number }
export interface TpCompanyReport { month: string; companies: TpCompanyMinutes[]; totals: TpStatsTotals; unmatched: { calls: number; talk_s: number }; truncated: boolean; demo: boolean }
export interface TpAmiStatus { state: 'disabled' | 'connecting' | 'connected' | 'error' | 'stopped'; error?: string; message?: string; events?: number; last_event_at?: string | null; open_calls?: number; since?: string; at?: string }
export interface TpAmi {
    enabled: boolean; ssh_user: string; ami_user: string; has_secret: boolean; has_key: boolean; public_key: string; authorized_line: string; fingerprint: string;
    key_created_at: string | null; pbx_ready: boolean; demo: boolean; status: TpAmiStatus | null;
}
export interface TpAmiIn { enabled: boolean; ssh_user: string; ami_user: string; secret: string }

export interface TpAdminPwd { configured: boolean; set_at: string | null; set_by: string | null; pbx: { set: boolean; updated_at: string | null } | null; demo: boolean; phones?: number | null }

export interface TpBlfRow { ext: string; label: string }
export interface TpBlf { rows: TpBlfRow[]; source: 'saved' | 'template' | 'none'; slots: number; label_max: number; demo: boolean }

// stage B: security monitoring of the PBX (services/pbx/security.py)
export interface TpSecuritySettings {
    enabled: boolean; emails: string[]; start: string; end: string; days: number[];
    international: boolean; premium: boolean; new_caller: boolean; off_hours: boolean; burst: boolean; long_call: boolean; channels: boolean; new_device: boolean; many_devices: boolean; bans: boolean; our_bans: boolean; config_drift: boolean; new_port: boolean; new_admin: boolean;
    new_days: number; burst_calls: number; burst_minutes: number; long_minutes: number; channels_open: number; max_devices: number;
    /** «הכתובות שלנו»: an address or a CIDR with a label — a ban of one of them is critical */
    known_ips: { ip: string; label: string }[];
}
export interface TpOurBan { ip: string; label: string; jail: string; since: string | null }
export interface TpSecurityEvent { id: string; kind: string; severity: 'critical' | 'high' | 'medium'; ext: string | null; title: string; detail: Record<string, unknown>; at: string | null; mailed: boolean; ack_at: string | null; ack_by: string | null }
export interface TpSecurityCheck { at: string; ok: boolean; reason: string; last_ok: string | null }
export interface TpPbxFirewall { input_policy: string; input_policy6: string; freepbx: { installed: boolean | null; enabled: boolean | null; running: boolean | null }; blocked: number }
export interface TpSecurity { settings: TpSecuritySettings; our_bans: TpOurBan[]; ours_auto: { ip: string; label: string }[]; check: TpSecurityCheck | null; firewall: TpPbxFirewall | null; firewall_off: boolean; ports: string[]; ports_mail: string | null; events: TpSecurityEvent[]; open: number; journal_days: number; baseline_ready: boolean; demo: boolean; listening: boolean }

// stage C1: the limits of the PBX (helper v5, read-only)
export interface TpRestRoute { id: number; name: string; order: number | null; emergency: boolean; patterns: (string | { pattern: string; prefix?: string; prepend?: string; cid?: string })[]; trunks: string[]; pinset: number | null; kind: 'emergency' | 'pin' | 'open' }
export interface TpRestrictions {
    available: boolean; reason: string | null; message?: string; helper_version: number | null; demo: boolean;
    routes?: TpRestRoute[]; trunks?: { id: number; name: string; tech: string; maxchans: number | null; disabled: boolean }[]; pinsets?: { id: number; description: string; pins: number }[];
    extensions?: { ext: string; name: string; max_contacts: number | null; desk_phone: boolean }[]; lockdown?: { on: boolean; since?: string; by?: string }; changes?: Record<string, unknown>[];
    fail2ban?: { jails: { name: string; bantime_s: number | null; findtime_s: number | null; maxretry: number | null; currently_banned: number | null }[]; bans: { jail: string; ip: string; since: string | null }[]; running?: boolean | null } | null;
}

// stage C2: changing the limits (preview → confirm → apply)
export type TpChangeOp = 'route.patterns.set' | 'trunk.maxchans.set' | 'ext.max_contacts.set' | 'change.rollback' | 'pin.add' | 'pin.clear' | 'fail2ban.set' | 'fail2ban.unban' | 'lockdown';
export interface TpChangeItem { op: TpChangeOp; args: Record<string, unknown>; title: string }
export interface TpDiffRow { object: string; field: string; before: unknown; after: unknown }
export interface TpChangePreview { op: TpChangeOp; diff: TpDiffRow[]; digest: string; note?: string | null; changed: boolean }
export interface TpChangeApplied { change_id: string | null; applied: boolean; diff: TpDiffRow[]; reloaded: boolean; note?: string | null; secret?: { pin: string } }

// «שלוחות» (owner 2026-11-18): every internal number and what is connected to it (routers/telephony_lines.py)
export interface TpWhere { kind: 'ours' | 'internal' | 'internet' | 'unknown'; label: string }
export interface TpLinePhone { mac: string; mac_text: string; model: string | null; note: string | null; last_fetch: string | null }
export interface TpLineDevice {
    kind: 'desk' | 'mobile' | 'desktop' | 'softphone' | 'other'; kind_label: string; brand: string; model: string; app: string; version: string;
    mac: string; mac_text: string; device_name: string; os: string; agent: string; ip: string; where: TpWhere; expires_in: number | null; phone: TpLinePhone | null;
    port?: number | null; registered_at?: string | null; rtt_ms?: number | null; qualify?: string | null;   // helper v8, when given
}
export interface TpLine {
    ext: string; name: string; user: { username: string; full_name: string | null } | null; registered: number; devices: TpLineDevice[]; phones: TpLinePhone[];
    last_registered_at: string | null; unregistered_since: string | null;
    history: { ip: string; where: TpWhere; agent: string; first_seen: string | null; last_seen: string | null }[];
}
export interface TpLines { lines: TpLine[]; stale: boolean; error: string | null; checked_at: string | null; demo: boolean }

