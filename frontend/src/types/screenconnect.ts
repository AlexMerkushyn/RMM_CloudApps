/** ScreenConnect — the computers of the customers, read-only (backend routers/screenconnect.py, docs/screenconnect/README.md) */
export type ScStatus = 'online' | 'offline' | 'never';

export interface ScMachine {
    session_id: string; name: string | null; group_key: string; group: string | null; company_id: string | null; company: string | null;
    status: ScStatus; machine_name: string | null; domain: string | null; user_name: string | null; os_name: string | null; os_version: string | null;
    is_server: boolean; manufacturer: string | null; model: string | null; serial: string | null; cpu: string | null; cpu_cores: number | null;
    ram_mb: number | null; private_ip: string | null; public_ip: string | null; mac: string | null; client_version: string | null; props: string[];
    last_connected_at: string | null; last_disconnected_at: string | null; online_since: string | null; last_boot_at: string | null;
    last_activity_at: string | null; created_in_sc_at: string | null; first_seen_at: string | null; synced_at: string | null; removed_at: string | null;
}
/** one computer with everything ScreenConnect returned (cleaned — never the screenshot, notes, WOL token or agent key) */
export interface ScMachineFull extends ScMachine {
    data: { session?: Record<string, unknown>; guest?: Record<string, unknown>; connections?: Record<string, unknown>[]; logons?: string[] };
    links: { open?: string; join?: string };
    missing_count: number;
}
export interface ScLastSync { kind?: 'full' | 'delta'; at?: string; ok?: boolean; error?: string | null; trigger?: string;
    counts?: { total?: number; added?: number; updated?: number; removed?: number; restored?: number; missing?: number; guard?: boolean; duration_ms?: number } }
export interface ScSettings {
    enabled: boolean; base_url: string | null; connect_ip: string | null; secret_is_set: boolean; verify_tls: boolean; host_group: string;
    /** «פתיחה ב-ScreenConnect»: the Host page address with {placeholders}; '' = link_default */
    link_template: string; link_default: string; link_fields: string[];
    full_minutes: number; delta_minutes: number; last_check_at: string | null; last_check_ok: boolean | null; last_error: string | null;
    last_full_at: string | null; last_delta_at: string | null; last_sync: ScLastSync; updated_at: string | null; updated_by: string | null;
}
export interface ScSettingsIn {
    enabled: boolean; base_url: string; connect_ip: string; secret?: string; verify_tls: boolean; host_group: string; link_template: string; full_minutes: number; delta_minutes: number;
}
export interface ScRequest { id: number; method: string; status: number | null; duration_ms: number | null; items: number | null; size: number | null;
    error: string | null; source: string | null; user_name: string | null; created_at: string }
export interface ScSyncStatus { running: boolean; last_sync: ScLastSync; last_full_at: string | null; last_delta_at: string | null; requests: ScRequest[] }
export interface ScOverview {
    configured: boolean; enabled: boolean; last_sync: ScLastSync; last_full_at: string | null; newest_version: string | null;
    totals: { machines: number; online: number; offline: number; never: number; servers: number; groups: number; linked_groups: number; unlinked: number;
        old_agent: number; removed_week: number };
    versions: [string, number][]; systems: [string, number][];
}
export interface ScGroup {
    group_key: string; label: string; spellings: string[]; machines: number; online: number; company_id: string | null; company: string | null;
    linked_by: string | null; suggestion: { company_id: string; company: string; score: number } | null;
    /** subgroups: Site (CustomProperty2) and Tag (CustomProperty8) with the number of computers; no_site — computers with neither */
    sites: [string, number][]; tags: [string, number][]; no_site: number;
}
export interface ScCompany {
    configured: boolean; last_full_at: string | null;
    groups: { group_key: string; label: string; machines: number }[];
    machines: ScMachine[];
}
