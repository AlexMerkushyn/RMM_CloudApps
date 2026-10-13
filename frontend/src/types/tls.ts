/** SSL of the portal's own site (backend/app/routers/tls.py). */
export interface TlsCertificate {
    id: string;
    name: string;
    source: 'letsencrypt' | 'upload' | 'self_signed';
    status: 'pending' | 'valid' | 'error';
    domains: string[];
    issuer: string | null;
    subject: string | null;
    not_before: string | null;
    not_after: string | null;
    serial: string | null;
    fingerprint: string | null;
    key_type: string | null;
    acme_email: string | null;
    acme_challenge: 'http-01' | 'dns-cloudflare' | null;
    acme_integration_id: string | null;
    acme_staging: boolean;
    auto_renew: boolean;
    last_renew_at: string | null;
    last_error: string | null;
    last_log: string | null;
    created_at: string | null;
    is_active: boolean;
}

export interface TlsEvent {
    id: string; certificate_id: string | null; created_at: string; action: string; ok: boolean;
    message: string | null; user_name: string | null;
}

export interface TlsSettings {
    https: boolean; redirect: boolean; hsts: boolean; server_names: string[]; active_cert_id: string | null; applied_at: string | null;
    /** public HTTPS port (443, or e.g. 11443 behind a firewall NAT) */
    https_port: number;
}

export interface TlsStatus {
    helper: { installed: boolean; ok: boolean; managed: boolean; error: string | null; unmanaged_https?: boolean; version?: number | null; min_version?: number; outdated?: string | null; applied: Partial<TlsSettings> & { applied_at?: string; cert_id?: string | null } };
    settings: TlsSettings;
    pending: { deadline: string } | null;
    active: TlsCertificate | null;
    live: {
        ok: boolean; error?: string; protocol?: string; trusted?: boolean;
        cert?: { subject: string | null; issuer: string | null; not_after: string; days_left: number; sans: string[] };
    } | null;
}

export interface LetsEncryptRequest {
    name?: string; domains: string[]; email: string; challenge: 'http-01' | 'dns-cloudflare';
    integration_id?: string | null; staging: boolean; auto_renew: boolean;
}
