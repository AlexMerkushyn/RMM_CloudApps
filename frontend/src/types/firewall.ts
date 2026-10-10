/** Firewalls — FortiGate push (backend routers/firewall.py, docs/FIREWALL.md) */
export interface FwLicense { name: string; version: string | null; expires_text: string; expires: string | null }
export interface FwVpn { name: string; remote: string; selectors: number; up: number; status: 'up' | 'partial' | 'down'; rx: number; tx: number }
export interface FwInterface { name: string; mode?: string; ip?: string | null; status?: string; speed?: string }
export interface FwCheck { key: string; severity: 'high' | 'medium' | 'low' | 'info'; title: string; detail: string }
export interface FwDevice {
    id: number; company_id: string; company: string | null; serial: string; hostname: string | null; model: string | null; version: string | null;
    build: string | null; release: string | null; online: boolean; ha: { mode?: string; health?: string; members?: { role: string; name: string; serial: string }[] };
    perf: { cpu?: number; mem_pct?: number; mem_total_mb?: number; sessions?: number; uptime?: string; uptime_days?: number; net_in_kbps?: number; net_out_kbps?: number };
    vpn_total: number; vpn_down: number; checks_high: number; checks: number; license_next: string | null; first_seen: string | null;
    last_status_at: string | null; last_config_at: string | null; last_event_at: string | null; last_ip: string | null;
    licenses?: FwLicense[]; vpn?: FwVpn[]; interfaces?: FwInterface[]; checks_list?: FwCheck[]; info?: Record<string, string>; raw_status?: string | null;
}
export interface FwEvent { id: number; device_id: number | null; kind: string; title: string | null; details?: Record<string, unknown>; received_at: string | null; company?: string | null; company_id?: string }
export interface FwCompany {
    company_id: string; company: string; base_url: string;
    source: { token_set: boolean; token_hint: string | null; token_created_at: string | null; token_created_by: string | null; last_push_at: string | null; last_ip: string | null; options: Record<string, unknown> };
    devices: FwDevice[]; events: FwEvent[];
}
export interface FwCli { cli: string; test: string; removal: string; base_url: string; token?: string }
export interface FwConfigRow { id: number; sha256: string; size: number; header: string | null; received_at: string | null; last_seen_at: string | null; trigger: string | null }
export interface FwPush { id: number; company_id: string | null; device_id: number | null; kind: string; size: number; ip: string | null; ok: boolean; result: string | null; preview: string | null; received_at: string | null }
export interface FwOverview { devices: FwDevice[]; totals: Record<string, number>; events: FwEvent[] }
