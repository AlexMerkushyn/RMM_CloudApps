/**
 * Domain monitoring types. The scan report mirrors backend/app/services/domain_intel/scanner.py
 * (full_scan); nested parts are typed loosely where the UI only displays them.
 */

export type Severity = 'ok' | 'info' | 'warn' | 'fail';
export type Health = 'ok' | 'warn' | 'fail';

export interface Domain {
    id: string;
    url: string;
    ssl_expiry_date: string | null;
    domain_expiry_date: string | null;
    registrar_name: string | null;
    last_check_at: string | null;
    last_check_status: 'success' | 'error' | 'pending';
    error_message: string | null;
    created_at: string;
    updated_at: string;
    ssl_host: string | null;
    ssl_status: string | null;
    ssl_issuer: string | null;
    ssl_checked_at: string | null;
    registration_checked_at: string | null;
    registrant_name: string | null;
    dns_provider: string | null;
    mail_provider: string | null;
    health: Health | null;
    health_counts: Record<Severity, number> | null;
    last_scan_at: string | null;
    scan_status: 'idle' | 'queued' | 'running';
    scan_error: string | null;
    score?: number | null;
    top_issue?: string | null;
    summary?: DomainSummary | null;
    company_id?: string | null;
    company?: string | null;
    company_suggestion?: { company_id?: string; company?: string; reason?: string; confidence?: 'high' | 'medium' | 'low'; dismissed?: boolean } | null;
    /** a person's word on findings (backend services/domain_overrides.py), by fingerprint */
    finding_overrides?: Record<string, FindingOverride & { id?: string; title?: string }> | null;
    /** e-mails not to send: ssl_expiry / domain_expiry {date} until a renewal; chg:<category>:<hash> {subject} */
    mail_mutes?: Record<string, { date?: string; category?: string; subject?: string; note?: string | null; by?: string; at?: string }> | null;
}
/** scanner.summary: the short facts of the list */
export interface DomainSummary {
    mail: boolean; dmarc: string; spf: 'strict' | 'soft' | 'weak' | 'missing'; dnssec: 'on' | 'partial' | 'off';
    https_redirect: boolean | null; old_tls: boolean; issues: string[];
}
export interface DomainsOverview {
    total: number; action: number; improve: number; ok: number; unscanned: number; ssl_30: number; reg_30: number; avg_score: number;
    no_company: number; suggestions: number; common: { id: string; label: string; count: number }[];
}
export interface FindingFix { type: 'dns' | 'header'; name: string; rtype: string; value: string; note: string }

export interface SkippedDomain { url: string; reason: string }
export interface DomainCreateResult { created: Domain[]; skipped: SkippedDomain[] }

export type OverrideMode = 'accepted' | 'level' | 'mute';
export interface FindingOverride { mode: OverrideMode; level?: 'action' | 'improve' | 'info' | null; note?: string | null; until?: string | null; by?: string | null; at?: string | null }

export interface Finding {
    id: string;
    severity: Severity;
    section: 'overview' | 'registration' | 'dns' | 'mail' | 'web' | 'nameservers' | 'security';
    title: string;
    detail: string;
    advice: string;
    tier?: 'action' | 'improve' | 'info' | 'ok' | 'accepted';
    /** the finding's fingerprint (id + title + detail) — an override is bound to it */
    fp?: string;
    override?: FindingOverride;
    /** «לא לשלוח במייל» */
    muted?: boolean;
    fix?: FindingFix;
    hosts?: string[];
}

export interface Registrant {
    name?: string; organization?: string; email?: string; phone?: string; address?: string; country?: string;
}

export interface Registration {
    domain: string;
    source: 'rdap' | 'whois' | null;
    error: string | null;
    server?: string | null;
    rdap_url?: string;
    registrar?: string | null;
    registrar_url?: string | null;
    registrar_iana_id?: string | null;
    registrar_abuse_email?: string | null;
    registrar_abuse_phone?: string | null;
    registrant: Registrant;
    registrant_redacted?: boolean;
    contacts?: (Registrant & { role: string })[];
    created?: string | null;
    updated?: string | null;
    expires?: string | null;
    expires_raw?: string | null;
    transferred?: string | null;
    statuses?: string[];
    nameservers?: string[];
    dnssec?: string | null;
    history?: { date: string; action: string }[];
    raw?: string | null;
    warnings?: string[];
}

export interface DnsRecord {
    name: string; type: string; value: string; ttl: number | null; sources: string[]; proxied?: boolean; comment?: string;
}

export interface DnsHost {
    name: string; a: string[]; aaaa: string[]; cname: string[]; ttl: number | null; status: string;
    sources: string[]; proxied?: boolean;
}

export interface TlsCert {
    subject: string | null; issuer: string | null; issuer_cn: string | null; self_signed: boolean;
    not_before: string; not_after: string; days_left: number; sans: string[]; serial: string;
    signature_hash: string | null; key: string; key_bits: number | null; sha256: string;
}

export interface TlsResult {
    host: string; port: number; status: string; cert: TlsCert | null; error: string | null;
    protocol?: string; cipher?: string; versions?: Record<string, boolean | null>;
}

export interface WebResult {
    host: string;
    http: { status?: number; location?: string | null; redirects_to_https?: boolean; error?: string } | null;
    https: {
        status?: number; final_url?: string; redirects?: string[]; server?: string | null; powered_by?: string | null;
        headers?: Record<string, string | null>; title?: string | null; error?: string;
    } | null;
}

export interface MxHost {
    preference: number | null; host: string; addresses?: string[]; is_cname?: boolean; provider?: string | null;
    ptr?: Record<string, { name: string | null; fcrdns: boolean }>;
}

export interface SmtpProbe {
    host: string; banner: string | null; starttls: boolean; error: string | null; extensions: string[];
    tls: { protocol: string; cert: TlsCert | null; status?: string; error?: string } | null;
}

export interface BlacklistRow { list: string; listed: boolean | null; codes?: string[] }

export interface MailReport {
    mx: MxHost[]; null_mx: boolean; providers: string[];
    spf: { records: string[]; record: string | null; lookups: number; all: string | null; mechanisms: string[];
        includes: string[]; errors: string[]; void_lookups: number };
    dmarc: { record: string | null; count: number; from: string; tags: Record<string, string> };
    dkim: { selector: string; cname: string[]; record: string; revoked: boolean; key_bits: number | null }[];
    mta_sts: { record: string | null; policy: Record<string, string | string[]> | null; error?: string };
    tls_rpt: string | null; bimi: string | null;
    smtp: SmtpProbe[];
    blacklists: { ips: Record<string, BlacklistRow[]>; domain: BlacklistRow[] };
}

export interface NsServer {
    name: string; ip: string; responds: boolean; authoritative: boolean; serial: number | null;
    ns_set: string[]; recursion: boolean;
}

export interface NameserversReport {
    zone: string; ns: string[]; ns_ips: Record<string, string[]>; servers: NsServer[]; serials: number[];
    consistent_serial: boolean; parent: { zone: string; ns: string[]; error: string | null }; subnets: number;
    dnssec: { ds: string[]; dnskey: number; signed: boolean; valid: boolean | null; error: string | null };
    error: string | null;
}

export interface IpInfo {
    ptr?: string | null; asn?: string; prefix?: string; country?: string; as_name?: string;
    internetdb?: { ports: number[]; vulns: string[]; tags: string[]; cpes: string[]; hostnames: string[] };
    risky_ports?: string[];
    abuseipdb?: { score: number; reports: number; isp: string; usage: string; last_reported: string | null };
}

export interface SourceStatus { status: 'ok' | 'error' | 'disabled' | 'skipped' | 'not_configured' | 'not_found'; count?: number; error?: string; account?: string; open?: boolean }

export interface ScanReport {
    version: number;
    domain: string;
    zone: string;
    is_subdomain: boolean;
    started_at: string;
    finished_at: string;
    duration_ms: number;
    registration: Registration | null;
    nameservers: NameserversReport | null;
    dns: {
        records: DnsRecord[]; hosts: DnsHost[]; stale: { name: string; sources: string[]; status: string }[];
        apex: Record<string, { values: string[]; ttl: number | null; error: string | null }>;
        srv: { name: string; value: string }[]; wildcard: string[]; wildcard_certificate?: boolean;
        axfr: { attempted: { ip: string; error: string }[]; open: string[]; records: { name: string; type: string; value: string; ttl: number }[] } | null;
        cloudflare: { zone: CloudflareZoneInfo; account_name: string } | null;
        names_checked?: number;
    };
    primary_host: string | null;
    tls: TlsResult[];
    web: WebResult[];
    mail: MailReport | null;
    ips: Record<string, IpInfo>;
    reputation: {
        virustotal: { found: boolean; stats?: Record<string, number>; reputation?: number; categories?: string[];
            flagged_by?: string[]; link?: string; subdomains?: string[] } | null;
        safebrowsing: { matches: { url: string; type: string }[] } | null;
    };
    history: {
        securitytrails: { a_history: { ips: string[]; organizations: string[]; first_seen: string; last_seen: string }[] } | null;
        otx: { records: { hostname: string; address: string; type: string; first: string; last: string }[] } | null;
    };
    sources: Record<string, SourceStatus>;
    errors: Record<string, string>;
    dns_provider: string | null;
    findings: Finding[];
    counts: Record<Severity, number> & { action?: number; improve?: number };
    score?: number;
    top_issue?: string | null;
    health: Health;
}

export interface ScanSummary {
    id: string; started_at: string; finished_at: string | null; duration_ms: number | null;
    trigger: 'manual' | 'scheduled'; health: Health | null; counts: Record<Severity, number> | null; error: string | null;
}

export interface ScanDetail extends ScanSummary { result: ScanReport | null }

export interface DomainChange {
    id: string; domain_id: string; scan_id: string | null; detected_at: string; category: string;
    kind: 'added' | 'removed' | 'changed'; subject: string | null; old_value: string | null; new_value: string | null;
    severity: Severity; notified: boolean; domain_url?: string | null;
    /** «ביטול התראה» key of this record */
    mute_key?: string;
}

export interface NotificationLog {
    id: string; recipient_email: string; notification_type: string | null; sent_at: string | null; status: string | null;
}

export interface DomainSettings {
    id: string | null;
    smtp_source: 'module' | 'system';
    smtp_host: string | null;
    smtp_port: number | null;
    smtp_username: string | null;
    has_password: boolean;
    sender_email: string | null;
    email_template: string | null;
    default_template: string;
    notify_days_before: number[];
    notify_types: Record<string, boolean>;
    sources: Record<string, boolean>;
    system_smtp_configured: boolean;
    updated_at: string | null;
    digest_enabled?: boolean;
    digest_hour?: number;
    digest_last_at?: string | null;
    /** the domains of the companies' «בית» pages join by themselves (owner 2026-10-22, services/home_domains.py) */
    auto_add?: boolean;
    /** never added automatically: «x.y» = it and its subdomains, «.x» = every name ending so */
    auto_exclude?: string[];
}

export interface DomainSettingsUpdate extends Partial<Omit<DomainSettings, 'id' | 'has_password' | 'default_template' | 'system_smtp_configured' | 'updated_at'>> {
    /** undefined = keep, '' = remove */
    smtp_password?: string;
}

export interface DomainRecipient { id: string; email: string; is_active: boolean; created_at: string }

export interface IntegrationProvider {
    key: string; label: string; secret_label: string; multiple: boolean; help: string; url: string;
    default_config: Record<string, boolean>;
}

export interface KeylessSource { key: string; label: string; description: string }

export interface DomainIntegration {
    id: string; provider: string; name: string; enabled: boolean; has_secret: boolean; config: Record<string, boolean>;
    last_test_at: string | null; last_test_ok: boolean | null; last_test_message: string | null;
}

export interface IntegrationsListing {
    providers: IntegrationProvider[];
    keyless: KeylessSource[];
    items: DomainIntegration[];
}

export interface CloudflareZone { name: string; status: string; plan: string | null; tracked: boolean }

export interface CloudflareZoneInfo {
    name: string; status: string; paused: boolean; plan: string | null; account: string | null; name_servers: string[] | null;
    original_registrar: string | null; original_dnshost: string | null; created_on: string | null; modified_on: string | null;
    dnssec: string | null;
}
