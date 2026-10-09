/** WhatsApp → Priority bot (backend routers/whatsapp.py, docs/WHATSAPP_MODULE.md) */
export type WaProvider = 'meta' | 'green' | 'simulator';
export type WaStatus = 'choosing' | 'collecting' | 'submitting' | 'done' | 'cancelled' | 'review' | 'rejected_unknown'
    | 'rejected_limit' | 'expired' | 'error' | 'resolved';

export interface WaMessageCfg { enabled: boolean; text: string }

export interface WaFlow {
    start: { mode: 'keywords' | 'any'; keywords: string[]; include_first_message: boolean };
    commands: { finish: string[]; cancel: string[] };
    match: { ignore_punctuation: boolean };
    identify: { multi_customer: 'ask' | 'first' | 'reject' };
    files: { max_files: number; max_mb: number; kinds: string[]; allowed_ext: string };
    limit: { enabled: boolean; max_open: number; statuses: string[]; scope: 'contact' | 'customer' };
    session: { timeout_minutes: number; idle_help_cooldown_minutes: number; send_logo_with_welcome: boolean };
    // buttons and waiting (backend flow_config «interaction», 2026-10-09)
    interaction: { buttons: boolean; collect_prompt: boolean; collect_prompt_seconds: number; presence_check: boolean; presence_seconds: number;
        presence_yes: string[]; presence_no: string[] };
    ticket: {
        subject: string; technician: string; header: string; message_times: boolean; portal_url: string;
        send_credentials: boolean; credentials_entity: string; user_field: string; password_field: string; purge_files: boolean; log_password: boolean;
    };
    messages: Record<string, WaMessageCfg>;
}

export interface WaSettings {
    enabled: boolean;
    provider: WaProvider;
    receive_mode: 'webhook' | 'polling';
    webhook_path: string;
    webhook_url_hint: string;
    meta_phone_number_id: string | null;
    meta_waba_id: string | null;
    meta_access_token_is_set: boolean;
    meta_app_secret_is_set: boolean;
    meta_verify_token: string | null;
    meta_api_version: string;
    green_api_url: string | null;
    green_id_instance: string | null;
    green_api_token_is_set: boolean;
    display_phone: string | null;
    bot_name: string | null;
    signature: string | null;
    signature_enabled: boolean;
    logo_name: string | null;
    logo_set: boolean;
    priority_source: 'm2p' | 'own';
    priority_base_url: string | null;
    priority_api_user: string | null;
    priority_api_pass_is_set: boolean;
    is_mock_mode: boolean;
    alert_emails: string | null;
    flow: WaFlow;
    catalog: {
        messages: { key: string; label: string; description: string; default_enabled: boolean; default_text: string }[];
        placeholders: Record<string, string>;
        statuses: Record<string, string>;
    };
    updated_at: string | null;
    updated_by: string | null;
}

/** what is sent on save: the stored fields + new secrets (empty = keep) */
export interface WaSettingsIn {
    enabled: boolean; provider: WaProvider; receive_mode: 'webhook' | 'polling';
    meta_phone_number_id?: string | null; meta_waba_id?: string | null; meta_access_token?: string; meta_app_secret?: string;
    meta_verify_token?: string | null; meta_api_version?: string | null;
    green_api_url?: string | null; green_id_instance?: string | null; green_api_token?: string;
    display_phone?: string | null; bot_name?: string | null; signature?: string | null; signature_enabled: boolean;
    priority_source: 'm2p' | 'own'; priority_base_url?: string | null; priority_api_user?: string | null; priority_api_pass?: string;
    is_mock_mode: boolean; alert_emails?: string | null; flow: WaFlow;
}

export interface WaCheck { ok: boolean; message: string; details: string[] }

export interface WaStatusOut {
    enabled: boolean; provider: WaProvider; receive_mode: string; is_mock: boolean; display_phone: string | null;
    bot_name: string | null; logo_set: boolean; module_enabled: boolean;
    state: Record<string, string>; week: Record<string, number>; today: Record<string, number>;
    pending_inbound: number; errors_24h: number; active: number; statuses: Record<string, string>;
}

export interface WaConversation {
    id: string; ref: string; phone: string; profile_name: string | null; status: WaStatus; status_label: string;
    contact_name: string | null; company: string | null; custname: string | null; email: string | null;
    ticket_no: string | null; subject: string | null; texts_count: number; files_accepted: number; files_rejected: number;
    files_over_limit: number; open_count: number | null; attempts: number; error: string | null; note: string | null;
    simulated: boolean; started_at: string | null; last_activity_at: string | null; closed_at: string | null;
}

export interface WaEvent {
    id: number; conversation_id: string | null; phone: string | null; direction: 'in' | 'out' | 'system' | 'priority' | 'error';
    kind: string; text: string | null; details: Record<string, unknown> | null; ok: boolean; delivery: string | null; created_at: string | null;
}

export interface WaFile {
    id: string; filename: string; mime: string | null; size: number | null; status: string; error: string | null;
    has_data: boolean; created_at: string | null;
}

export interface WaConversationDetail extends WaConversation {
    contact: Record<string, unknown> | null; candidates: Record<string, unknown>[] | null;
    texts: { at: string; text: string }[]; events: WaEvent[]; files: WaFile[];
}
