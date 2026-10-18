// Employees ↔ Priority contacts (backend routers/priority_sync.py, docs/PRIORITY_SYNC.md)
export type PsDirection = 'both' | 'from_priority' | 'to_priority' | 'off';
export interface PsOptions {
    customers: PsCustOptions;
    enabled: boolean; interval_hours: number; companies: 'selected' | 'all'; direction: 'both' | 'to_priority' | 'from_priority';
    conflict: 'portal' | 'priority'; create_in_priority: boolean; create_on_portal: boolean; import_inactive: boolean; status_sync: boolean;
    priority_missing: 'terminate' | 'unlink' | 'ignore';
    delete: {
        enabled: boolean; delay_days: number; mode: 'delete' | 'inactive'; fallback_inactive: boolean; scope: 'linked' | 'all';
        notify_creators: boolean; extra_recipients: string; notify_done: boolean; require_permission: boolean;
    };
    fields: Record<string, { label: string; direction: PsDirection }>;
    /** the customer site (backend settings.py «site», site_password.py) */
    site: { contact_flag: boolean; password_auto: boolean; password: PsPasswordPolicy };
}
export interface PsPasswordPolicy { length: number; upper: number; lower: number; digits: number; symbols: number; symbol_set: string; no_ambiguous: boolean }
export interface PsColumn { column: string; label: string; type: string; max_length: number | null; writable: boolean; builtin: string | null }
export interface PsSettings { options: PsOptions; columns: PsColumn[]; customer_columns: PsCustomerColumn[]; updated_by: string | null; updated_at: string | null }
export interface PsCompany {
    company_id: string; company: string; custname: string | null; enabled: boolean; explicit: boolean; last_run_at: string | null;
    last_status: string | null; last_error: string | null; employees: number; linked: number; waiting: number;
}
export interface PsRunRow {
    employee_id: string | null; name: string; match: string; action: string; push: Record<string, [unknown, unknown]>;
    pull: Record<string, [unknown, unknown]>; status?: 'left' | 'back'; warnings: string[]; error?: string;
    /** «סנכרן עכשיו מ-Priority»: what the portal has, did not send, and Priority's data replace (owner 2026-10-18) */
    lost?: string[];
}
export interface PsRun {
    id: number; company_id: string; company?: string; custname: string | null; trigger: string; dry_run: boolean; user_name: string | null;
    started_at: string; finished_at: string | null; status: string; counts: Record<string, number>; error: string | null; rows?: PsRunRow[];
}
export interface PsDeletion {
    id: string; company_id: string; company?: string | null; employee_id: string | null; name: string; email: string | null; custname: string | null;
    mode: string; status: 'pending' | 'done' | 'cancelled' | 'failed'; requested_by: string | null; requested_at: string | null; due_at: string;
    cancelled_by: string | null; cancelled_at: string | null; done_at: string | null; result: string | null; linked: boolean;
}
export interface PsCompanyState {
    sync_on: boolean; enabled: boolean; custname: string | null; interval_hours: number; last_run: PsRun | null; next_run_at: string | null;
    pending: PsDeletion[]; delete: { enabled: boolean; delay_days: number; mode: string; require_permission: boolean };
    can_run: boolean; can_check: boolean; can_cancel: boolean; can_delete_linked: boolean;
}
export interface EmployeeDeleteResult { deleted: number; pending: number; due_at: string | null; delay_days: number; mail_error: string | null }

// companies ↔ Priority customers (services/priority_sync/customers.py)
export interface PsCustomer { custname: string; custdes: string; status: string; inactive: boolean }
export interface PsCustomerColumn { column: string; label: string; type: string; max_length: number | null; writable: boolean }
export interface PsCustMapping { column: string; target: string; direction: PsDirection }
export interface PsCustOptions { enabled: boolean; interval_hours: number; conflict: 'portal' | 'priority'; include_inactive: boolean; cache_hours: number; mapping: PsCustMapping[] }
export interface PsMatchRow extends PsCustomer {
    company_id: string | null; company: string | null; match: 'linked' | 'name' | 'similar' | 'none'; score: number; name_differs: boolean;
    mcustname?: string | null; parent_custname: string | null; parent_custdes: string | null; parent_company_id: string | null; parent_company: string | null;
}
export interface PsUsageDay { day: string; calls: Record<string, number>; total: number }
export interface PsMatch { customers: PsMatchRow[]; loaded_at: string; companies: { company_id: string; name: string; custname: string | null; matched: boolean }[] }
export interface PsApplyResult {
    custname: string | null; action: 'link' | 'create' | 'error' | 'update' | 'unchanged'; company_id?: string | null; name?: string;
    push: Record<string, [unknown, unknown]>; pull: Record<string, [unknown, unknown]>; warnings: string[]; error?: string | null;
}
