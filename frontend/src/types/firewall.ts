/** Firewalls — FortiGate push (backend routers/firewall.py, docs/FIREWALL.md) */
export interface FwLicense { name: string; version: string | null; expires_text: string; expires: string | null }
export interface FwVpn { name: string; remote: string; selectors: number; up: number; status: 'up' | 'partial' | 'down'; rx: number; tx: number; vdom?: string }
export interface FwInterface { name: string; mode?: string; ip?: string | null; status?: string; speed?: string; vdom?: string }
export interface FwCheck { key: string; severity: 'high' | 'medium' | 'low' | 'info'; title: string; detail: string; vdom?: string }
export interface FwDevice {
    id: number; company_id: string; company: string | null; serial: string; hostname: string | null; alias: string | null; name: string; model: string | null; version: string | null;
    build: string | null; release: string | null; online: boolean; ha: { mode?: string; health?: string; members?: { role: string; name: string; serial: string }[] };
    perf: { cpu?: number; mem_pct?: number; mem_total_mb?: number; sessions?: number; uptime?: string; uptime_days?: number; net_in_kbps?: number; net_out_kbps?: number };
    vpn_total: number; vpn_down: number; checks_high: number; checks: number; license_next: string | null; first_seen: string | null;
    last_status_at: string | null; last_config_at: string | null; last_event_at: string | null; last_ip: string | null;
    /** multi-VDOM (backend parse.vdom_names / split_vdoms) — {} on a one-VDOM FortiGate */
    vdoms?: { mode?: 'multi' | 'single'; names?: string[]; at?: string };
    licenses?: FwLicense[]; vpn?: FwVpn[]; interfaces?: FwInterface[]; checks_list?: FwCheck[]; info?: Record<string, string>; raw_status?: string | null;
    firmware?: FwFirmware;
    updates?: FwUpdates | FwUpdatesShort;
}
export interface FwRelease { version: string; type: 'M' | 'F' | null; build: string | null }
export interface FwPathStep extends FwRelease { links: Record<string, string> }
export interface FwOffered { version: string; build: string | null; type: 'M' | 'F' | null; upgrade: boolean | null }
/** catalog.for_device: the FortiOS releases of the model (Fortinet Upgrade Path Tool) + what FortiGuard offers the device. */
export interface FwUpdates {
    model: string | null; model_name: string | null; fetched_at: string | null; error: string | null; versions: number; known: boolean;
    latest_in_branch: FwRelease | null; newest: FwRelease | null; latest_mature: FwRelease | null; recommended: FwRelease | null; reason: string | null;
    update: boolean; branch_update: boolean; path: FwPathStep[] | null; newest_path: FwPathStep[] | null;
    offered: { at?: string; versions?: FwOffered[]; raw?: string };
}
/** The list (/firewall/overview). */
export interface FwUpdatesShort {
    recommended: string | null; update: boolean; branch_update: boolean; latest_in_branch: string | null; newest: string | null; fetched_at: string | null; offered: number;
}
export interface FwVuln { id: string; title: string; url: string | null; cvss: number | null; severity: string | null; exploited: boolean; cves: string[]; fix: string | null; published: string | null }
export interface FwFirmware {
    version?: string | null; branch?: string; vulns?: FwVuln[]; count: number; exploited: number; critical: number; upgrade_to: string | null;
    migrate: boolean; migrate_to: string | null; latest_known: string | null; newer_known: boolean;
}
export interface FwAdvisory {
    id: string; title: string; url: string | null; published: string | null; cvss: string | null; severity: string | null; exploited: boolean;
    cves: string[]; affected: string[]; fixed: Record<string, string>; devices: { id: number; name: string; company: string | null; company_id: string; version: string | null }[];
}
export interface FwAlertsCfg {
    recipients: string; offline: { enabled: boolean; hours: number }; license: { enabled: boolean; days: number }; vpn_down: { enabled: boolean };
    vulns: { enabled: boolean; min_cvss: number }; backup: { enabled: boolean; days: number }; config_change: { enabled: boolean };
    reboot: { enabled: boolean }; checks_high: { enabled: boolean }; firmware_update: { enabled: boolean };
}
export interface FwEvent { id: number; device_id: number | null; kind: string; title: string | null; details?: Record<string, unknown>; received_at: string | null; company?: string | null; company_id?: string }
export interface FwCompany {
    company_id: string; company: string; base_url: string; sftp_on: boolean;
    source: { token_set: boolean; sftp_user: string | null; sftp_last_at: string | null; token_hint: string | null; token_created_at: string | null; token_created_by: string | null; last_push_at: string | null; last_ip: string | null; options: Record<string, unknown> };
    devices: FwDevice[]; events: FwEvent[];
    /** more FortiGates of the company, each with its own token (fw_links) */
    links: FwLink[];
}
export interface FwLink {
    id: number; label: string | null; enabled: boolean; token_set: boolean; token_hint: string | null; token_created_at: string | null; token_created_by: string | null;
    options: { hour?: number; syntax?: string; events?: boolean; vdoms?: string[] | null }; sftp_last_at: string | null; device_id: number | null; last_push_at: string | null; last_ip: string | null;
}
/** Why a FortiGate «לא מדווח» (GET /firewall/devices/{id}/diagnosis, services/firewall/diagnose.py) */
export interface FwDiagnosis {
    online: boolean; online_hours: number; last_status_at: string | null; last_config_at: string | null; last_event_at: string | null; last_ip: string | null;
    portal: string | null; sent_to: string | null;
    connection: { kind: 'main' | 'link'; id: number | null; label: string | null; token_set: boolean; token_hint: string | null; token_created_at: string | null;
        token_created_by: string | null; last_push_at: string | null; last_ip: string | null };
    rejects: { reason: 'bad_token' | 'other_company'; count: number; first_at: string; last_at: string; ip: string | null; token_hint: string | null; kind: string | null }[];
    reasons: { level: 'error' | 'warning' | 'info' | 'success'; title: string; text: string }[];
}
export interface FwCli { cli: string; test: string; removal: string; base_url: string; token?: string; sftp?: boolean; link_id?: number }
export interface FwConfigRow { id: number; sha256: string; size: number; header: string | null; received_at: string | null; last_seen_at: string | null; trigger: string | null }
export interface FwPush { id: number; company_id: string | null; device_id: number | null; kind: string; size: number; ip: string | null; ok: boolean; result: string | null; preview: string | null; received_at: string | null }
export interface FwOverview { devices: FwDevice[]; totals: Record<string, number>; events: FwEvent[] }
export interface FwSettings {
    sftp_enabled: boolean; sftp_port: number | null; sftp_public_host: string | null; sftp_public_port: number | null; max_mb: number;
    effective_host: string; effective_port: number | null; fingerprint: string | null; accounts: number;
    state: { listening?: string; port?: string; error?: string; since?: string; last_upload?: string; last_auth_fail?: string; heartbeat?: string };
    alerts: FwAlertsCfg; psirt_at: string | null; psirt_error: string | null; catalog_at?: string | null;
    updated_at: string | null; updated_by: string | null;
}
