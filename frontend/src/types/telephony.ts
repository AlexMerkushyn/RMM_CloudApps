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
    cert?: { cn: string; not_after: string; issuer?: string };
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
