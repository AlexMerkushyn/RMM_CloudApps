/** Mail2Priority (backend app/routers/mail2priority.py, schemas/mail2priority.py) */

export interface M2pSettings {
    priority_base_url: string;
    priority_api_user: string;
    priority_api_pass_is_set: boolean;
    imap_server: string;
    imap_port: number;
    imap_email: string;
    imap_password_is_set: boolean;
    imap_folder: string;
    scan_since: string | null;
    poll_interval_seconds: number;
    is_mock_mode: boolean;
    attachments_restrict_enabled: boolean;
    attachments_allowed_ext: string;
    attachments_max_mb: number;
    autoreply_enabled: boolean;
    autoreply_from_name: string;
    autoreply_subject: string;
    autoreply_body: string;
    autoreply_daily_limit: number;
    autoreply_attachment_name: string | null;
    autoreply_attachment_size: number;
    smtp_server: string;
    smtp_port: number;
    smtp_security: 'starttls' | 'ssl' | 'none';
    smtp_user: string;
    smtp_password_is_set: boolean;
    /** «שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28): one address or «@domain» per line */
    ignored_senders: string;
}

/** Body of POST /mail2priority/settings: an empty password keeps the stored one */
export interface M2pSettingsIn extends Omit<M2pSettings,
    'priority_api_pass_is_set' | 'imap_password_is_set' | 'smtp_password_is_set' | 'autoreply_attachment_name' | 'autoreply_attachment_size'> {
    priority_api_pass: string;
    imap_password: string;
    smtp_password: string;
}

export interface M2pWorkerStatus {
    is_running: boolean;
    last_run_at: string | null;
    last_run_status: 'success' | 'partial' | 'error' | null;
    last_run_log: string | null;
    processed_count: number;
    error_count: number;
    is_mock_mode: boolean;
    /** false = scanning paused from the panel: no passes until resumed */
    scanning_enabled: boolean;
    scanning_paused_at: string | null;
    scanning_paused_by: string | null;
}

export interface M2pSchedule {
    interval_seconds: number | null;
    next_run_at: string | null;
    /** scanning paused: no next run */
    paused?: boolean;
}

export interface M2pCandidate {
    custname: string;
    custdes: string;
    contact: string;
}

export interface M2pEmail {
    id: number;
    message_id: string;
    sender: string;
    subject: string;
    status: 'pending' | 'priority_done' | 'ticket_created' | 'done';
    action: 'ticket_created' | 'reply_added' | 'no_client' | 'many_companies' | 'error' | 'skipped' | 'not_found' | null;
    ticket_no: string | null;
    custname: string | null;
    attempts: number;
    error: string | null;
    is_form: boolean;
    form_source: 'wix' | 'shidurit' | null;
    candidates: M2pCandidate[] | null;
    chosen_custname: string | null;
    autoreply_status: 'sent' | 'skipped' | 'error' | 'mock' | null;
    autoreply_to: string | null;
    autoreply_note: string | null;
    created_at: string;
    updated_at: string;
}

export interface M2pCustomer {
    custname: string;
    custdes: string;
    status: string;
}

export interface M2pImportRow {
    row_no: number;
    name: string;
    email: string;
    phone: string;
    position: string;
    action: 'create' | 'update' | 'skip';
    warnings: string[];
    other_companies: string[];
    has_password: boolean;
    fields_count: number;
    status: '' | 'ok' | 'partial' | 'error' | 'skipped';
    message: string;
}

export interface M2pPreview {
    token: string;
    customer: M2pCustomer;
    filename: string;
    ignored_columns: string[];
    counts: Record<string, number>;
    rows: M2pImportRow[];
}

export interface M2pImportStatus {
    running: boolean;
    custname: string | null;
    custdes: string | null;
    filename: string | null;
    total: number;
    done: number;
    started_at: string | null;
    finished_at: string | null;
    mock: boolean;
    counts: Record<string, number>;
    rows: M2pImportRow[];
}

/** Result of a connection test on the settings page */
export interface M2pCheck {
    ok: boolean;
    message: string;
    details: string[];
}

export interface M2pHealth {
    status: string;
    worker_running: boolean;
    scheduler_running: boolean;
}
