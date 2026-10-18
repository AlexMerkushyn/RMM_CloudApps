// The local Active Directory push of a company (backend routers/ad_sync.py, docs/AD_SYNC.md)
export interface AdOptions {
    search_base: string; interval_hours: number; stale_hours: number; require_name: boolean; require_mail: boolean; exclude: string;
    primary: 'auto' | 'ad' | 'm365'; create_when_secondary: boolean; auto_deactivate: boolean; pin_domain: boolean; fill_home: boolean;
}
export interface AdState {
    /** where the script sends: the portal's direct address (never the Cloudflare tunnel); null = unknown */
    push_url?: string | null;
    company_id: string; company: string; configured: boolean; enabled: boolean; token_hint: string | null; token_created_at: string | null;
    token_created_by: string | null; pinned_domain: string | null; last_push_at: string | null; last_ip: string | null; last_host: string | null;
    last_domain: string | null; script_version: string | null; latest_version: string;
    last_counts: { received?: number; users?: number; invalid?: number; removed?: number; employees?: Record<string, number | string> } | null;
    last_error: string | null; last_error_at: string | null; stale: boolean; options: AdOptions; users_enabled: number; users_disabled: number;
    employees_from_ad: number; pending_priority: number; m365_connected: boolean; primary: 'ad' | 'm365';
    environment: AdEnvironment | null; environment_at: string | null;
}
/** The environment the script sends on the first push and then only when it changes (backend home_autofill.clean_env) */
export interface AdEnvironment {
    domain: { name: string; netbios: string; forest: string; domain_level: string; forest_level: string; upn_suffixes: string[] };
    dcs: { name: string; ip: string; os: string; site: string; gc: boolean; pdc: boolean }[];
    subnets: { name: string; site: string; location: string }[];
    servers: { name: string; os: string; enabled: boolean }[];
    workstations: Record<string, number>;
    dhcp_servers: string[];
    exchange: { organization: string; servers: { name: string; version: string }[] } | null;
    password_policy: { min_length?: number | null; max_age_days?: number | null; lockout?: number | null; history?: number | null; complexity?: boolean };
    network: { name: string; ip: string[]; mask: string[]; gateway: string[]; dns: string[]; dhcp: boolean; dhcp_server: string; mac: string }[];
    host: { name: string; os: string; manufacturer: string; model: string; memory_gb: number | null };
}
export interface AdUserRow {
    guid: string; sam: string | null; upn: string | null; name: string | null; mail: string | null; mobile: string | null; phone: string | null;
    title: string | null; department: string | null; office: string | null; manager: string | null; enabled: boolean; deleted: boolean;
    last_logon: string | null; when_changed: string | null; person: boolean; dn: string | null;
}
