/** Microsoft 365 of the customers (backend routers/m365.py, docs/m365/README.md). */
export interface M365Summary {
    users?: number; people?: number; enabled?: number; disabled_licensed?: number; unlicensed?: number; shared?: number; rooms?: number;
    guests?: number; mfa_missing?: number; mfa_protected?: number; mfa_known?: boolean; mfa_unknown?: number; admins?: number; admins_no_mfa?: number;
    inactive_30?: number | null; licenses_total?: number; licenses_used?: number; licenses_free?: number; licenses_warning?: number;
    expiring_30?: number; next_renewal?: string | null; expired?: number; in_grace?: number; mailbox_near_quota?: number; deleted?: number;
    health?: { score: number; grade: string; counts: Record<string, number> }; secure_pct?: number | null; events_7d?: number; events_high_7d?: number;
    risky_users?: number; defender_open?: number | null; signins_failed?: number | null; signins_foreign?: number | null; legacy_signins?: number | null;
    forward_rules?: number; risky_apps?: number; devices?: number; devices_noncompliant?: number; service_issues?: number;
}
export interface M365Security {
    security_defaults?: boolean | null; ca_mfa_all?: boolean;
    ca_policies?: { name: string; state: string; mfa: boolean; all_users: boolean }[];
}
export interface M365Tenant {
    id: number; admin_url: string | null; company_id: string; company: string; tenant_id: string; mode: 'multi' | 'own' | 'demo'; display_name: string | null;
    default_domain: string | null; domains: string[]; status: 'pending' | 'ok' | 'error' | 'revoked'; last_error: string | null;
    auto_sync: boolean; options: { import_unlicensed?: boolean; allowed_countries?: string[] }; summary: M365Summary; security: M365Security;
    capabilities: Record<string, boolean>; granted_roles: string[]; missing_permissions: string[];
    connected_at: string | null; connected_by: string | null; last_sync_at: string | null; last_sync_status: string | null;
}
export interface M365CompanyRow { company_id: string; company: string; custname: string | null; tenant: M365Tenant | null }
export interface M365License { sku_id: string; name: string; free: boolean; next_date: string | null }
export interface M365Mfa { registered?: boolean | null; capable?: boolean; methods?: string[]; default?: string | null; per_user?: string | null; enforced?: boolean; status?: string; source?: string }
export interface M365UserRow {
    id: number; object_id: string; tenant_ref: number; company_id: string; company: string; name: string; upn: string; mail: string | null;
    job: string | null; department: string | null; office: string | null; manager: string | null; mobile: string | null; phones: string[];
    enabled: boolean; kind: string; kind_he: string; licenses: M365License[]; license_names: string; license_date: string | null;
    mfa: M365Mfa; mfa_status: 'protected' | 'registered' | 'missing' | 'unknown'; mfa_he: string; methods: string; admin_roles: string[];
    last_sign_in: string | null; last_seen: string | null; activity: Record<string, string | null>;
    mailbox: { used?: number; quota?: number; items?: number; type?: string }; mailbox_used: number | null; mailbox_quota: number | null;
    mailbox_pct: number | null; onedrive_used: number | null; created: string | null; password_changed: string | null; deleted_at: string | null;
    usage_location: string | null; city: string | null;
}
export interface M365Subscription { id: string; status: string; status_he: string; total: number; trial: boolean; created: string | null; date: string | null; days: number | null }
export interface M365Sku {
    tenant_ref: number; company: string; company_id: string; sku_id: string; part_number: string; name: string; free: boolean;
    status: string; status_he: string; enabled: number; warning: number; suspended: number; used: number; available: number;
    next_date: string | null; days: number | null; subscriptions: M365Subscription[]; holders: string[];
}
export interface M365Overview {
    totals: Record<string, number>; tenants: M365Tenant[];
    expiring: { company: string; company_id: string; product: string; total: number; status: string; status_he: string; trial: boolean; date: string; days: number }[];
    admins_no_mfa: M365UserRow[]; products: { product: string; total: number; used: number; companies: number }[];
    mfa: Record<string, number>; app: { configured: boolean; secret_expires: string | null; secret_days_left: number | null };
}
export interface M365SecurityRow {
    tenant_ref: number; company: string; company_id: string; security: M365Security; summary: M365Summary; capabilities: Record<string, boolean>;
    admins: M365UserRow[]; no_mfa: M365UserRow[];
}
export interface M365ReportColumn { key: string; label: string; kind: 'text' | 'int' | 'date' | 'bytes' | 'pct' | 'bool' }
export interface M365ReportMeta { key: string; title: string; group: string; description: string; columns: M365ReportColumn[] }
export interface M365Report { key: string; title: string; columns: M365ReportColumn[]; rows: Record<string, unknown>[]; count: number; generated_at: string }
export interface M365PriorityRule { field: string; source: string; mode: 'always' | 'empty' | 'never' }
export interface M365Settings {
    enabled: boolean; client_id: string | null; secret_set: boolean; secret_expires: string | null; secret_days_left: number | null;
    home_tenant_id: string | null; redirect_uri: string;
    /** every Redirect URI to register: the direct address and the Cloudflare tunnel's (an admin returns to the one he works through) */
    redirect_uris?: string[];
    options: { sync_hour: number; import_unlicensed: boolean; auto_deactivate: boolean; fill_home?: boolean; redirect_base: string; priority_fields: M365PriorityRule[]; admin_link?: 'partner' | 'direct' };
    permissions: { name: string; why: string }[];
    priority_catalog: { fields: { field: string; label: string; max: number }[]; sources: { key: string; label: string }[]; modes: { key: string; label: string }[] };
    updated_at: string | null; updated_by: string | null;
}
export interface M365SyncRun { id: number; trigger: string; started_at: string | null; finished_at: string | null; status: string; counts: Record<string, unknown>; notes: { part: string; message: string }[]; error: string | null }
export interface M365Request { id: number; tenant_id: string | null; method: string; path: string; status: number | null; duration_ms: number | null; error: string | null; at: string }
export interface M365PlanChange { field: string; label: string; old: string; new: string }
export interface M365PlanRow {
    employee_id: string; name: string; email: string; source: string; match: string; action: 'create' | 'update' | 'deactivate' | 'unchanged' | 'none' | 'add_local' | 'in_employees';
    /** approved («אישור לעובדים»): on «עובדים»; in_employees = already sent to Priority (owner 2026-10-17) */
    approved?: boolean;
    pending?: { new?: boolean; fields?: string[]; status?: boolean; at?: string; approved?: { by?: string; at?: string } } | null;
    changes: M365PlanChange[]; warnings: string[]; terminated: boolean; key: { NAME: string; FIRM: string } | null;
}
export interface M365Plan {
    custname: string | null; customer: { custname: string; custdes: string; status: string } | null; rows: M365PlanRow[];
    /** a company without Priority: the approval only adds them to «עובדים» */
    local?: boolean;
    only_in_priority: { NAME: string; EMAIL: string | null; CELLPHONE: string | null; inactive: boolean }[];
    counts: Record<string, number>; rules: M365PriorityRule[]; mock: boolean; demo: boolean;
}
export interface M365PushRun { id: number; custname: string; trigger: string; user_name: string | null; at: string; counts: Record<string, number>; rows: { name: string; action: string; status: string; message: string }[] }

/* ---- security, findings, history, devices, e-mail alerts (2026-10-09, docs/m365/SECURITY.md) ---- */
export type M365Severity = 'critical' | 'high' | 'medium' | 'low' | 'info';
export interface M365Finding {
    key: string; severity: M365Severity; category: 'security' | 'licenses' | 'usage' | 'devices' | 'sync'; title: string; detail: string; advice: string;
    items: { name: string; upn: string | null; extra?: string }[]; count: number; link: string | null;
}
export interface M365Health { score: number; grade: string; counts: Record<string, number> }
export interface M365SecureScore {
    score: number; max: number; pct: number; avg_all: number | null; date: string; history: { date: string; score: number; max: number }[];
    actions: { id: string; title: string; gain: number; category: string; url: string | null; cost: string | null; impact: string | null; threats?: string[] }[];
}
export interface M365SignIns {
    days: number; total: number; success: number; failed: number; truncated: boolean; allowed: string[];
    countries: { country: string; success: number; failed: number; allowed: boolean }[]; foreign_success: number;
    foreign: { upn: string; country: string; city: string | null; ip: string | null; app: string | null; client: string | null; time: string | null }[];
    legacy: number; legacy_users: string[]; top_failed: { upn: string; count: number }[]; spray_ips: { ip: string; users: number }[];
    apps: { app: string; count: number }[];
}
export interface M365SecurityFull extends M365Security {
    secure_score?: M365SecureScore; signins?: M365SignIns;
    risky_users?: { upn: string; name: string; level: string; state: string; detail: string; updated: string }[];
    audit?: { date: string; activity: string; actor: string; target: string; role: string | null; result: string; severity: string; category: string }[];
    defender?: { open: number; by_severity: Record<string, number>; alerts: { id: string; title: string; severity: string; status: string; category: string; source: string; created: string; users: string[]; url: string | null; description: string }[] };
    mail_rules?: { upn: string; rule: string; to: string[]; kind: 'forward' | 'hide' }[];
    apps?: { id: string; name: string; publisher: string | null; verified: boolean; scopes: string[]; all_users: boolean; users: number }[];
    service_issues?: { id: string; title: string; service: string; classification: string; status: string; start: string; impact: string }[];
}
export interface M365Insight {
    tenant_ref: number; company: string; company_id: string; status: string; mode: string; health: M365Health | null;
    findings: M365Finding[] | null; findings_count: number; summary: M365Summary & Record<string, unknown>;
    history?: ({ day: string } & Record<string, number | null>)[]; security?: M365SecurityFull; capabilities?: Record<string, boolean>;
    organization?: Record<string, unknown>; domains?: string[]; allowed_countries?: string[] | null; tenant_id?: string; missing_permissions?: string[];
}
export interface M365Event {
    id: number; tenant_ref: number; company: string; kind: string; kind_he: string; severity: string; title: string; user: string | null;
    details: Record<string, unknown>; occurred_at: string | null; first_seen: string | null; last_seen: string | null;
}
export interface M365Device {
    id: number; tenant_ref: number; company: string; name: string; os: string | null; os_version: string | null; compliance: string | null; owner: string | null;
    owner_type: string | null; model: string | null; manufacturer: string | null; serial: string | null; encrypted: boolean | null; jailbroken: string | null;
    last_sync: string | null; enrolled: string | null;
}
export interface M365AlertParam { key: string; label: string; type: 'int' | 'bool' | 'select'; default: unknown; min?: number; max?: number; options?: [string, string][] }
export interface M365AlertKind { kind: string; label: string; description: string; category: string; category_he: string; repeat: number; global: boolean; params: M365AlertParam[] }
export interface M365AlertRule {
    id?: number; name: string; kind: string; label?: string; enabled: boolean; params: Record<string, unknown>; tenants: number[] | null;
    recipients: string | null; repeat_days: number | null; created_by?: string | null; updated_at?: string | null;
}
export interface M365AlertSend { id: number; rule_id: number | null; rule: string | null; company: string | null; subject: string | null; recipients: string | null;
    items: { title: string; detail: string; severity: string }[]; status: 'sent' | 'error' | 'test'; error: string | null; sent_at: string | null }
export interface M365AlertsPage {
    catalog: M365AlertKind[]; rules: M365AlertRule[]; tenants: { id: number; company: string; demo: boolean }[]; smtp_ready: boolean; sends: M365AlertSend[];
    settings: { alert_recipients: string; allowed_countries: string[]; signin_days: number; failed_per_user: number; spray_users: number; travel_hours: number };
}
export interface M365AlertPreview { tenants: { tenant_ref: number | null; company: string; demo?: boolean; items: { key: string; title: string; detail: string; severity: string }[]; new: { key: string }[] }[]; recipients: string[] }
