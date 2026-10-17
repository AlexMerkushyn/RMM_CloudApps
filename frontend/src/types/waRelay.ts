/** «בוט טכנאים» — WhatsApp relay between customers and technicians (backend routers/wa_relay.py, docs/WA_RELAY.md) */
export type WrStatus = 'menu' | 'choosing' | 'waiting_tech' | 'collecting' | 'open' | 'closed' | 'cancelled' | 'declined' | 'no_answer' | 'expired' | 'error';

export interface WrMessageCfg { enabled: boolean; text: string }

export interface WrFlow {
    services: { skip_single: boolean; photos_to_tech: { enabled: boolean; label: string } };
    commands: { finish: string[]; cancel: string[]; close: string[]; more: string[]; yes: string[]; no: string[]; available: string[]; unavailable: string[] };
    match: { ignore_punctuation: boolean };
    photos: { collect_first: boolean; max_photos: number; max_mb: number; kinds: string[]; kinds_open: string[]; collect_texts: boolean; send_on_idle: boolean; purge: boolean };
    timers: { consent_seconds: number; consent_retry_seconds: number; inactivity_minutes: number; close_answer_minutes: number; menu_timeout_minutes: number;
        collect_prompt: boolean; collect_prompt_seconds: number; open_prompt: boolean; open_prompt_seconds: number };
    relay: { client_prefix: string; tech_prefix: string; client_can_close: boolean; notify_client_on_close: boolean; show_client_phone: boolean };
    interaction: { buttons: boolean };
    templates: { enabled: boolean; name: string; language: string; params: string[]; window_hours: number };
    messages: Record<string, WrMessageCfg>;
}

export interface WrCatalogMessage { key: string; label: string; description: string; audience: 'client' | 'tech'; default_enabled: boolean; default_text: string }

export interface WrSettings {
    enabled: boolean;
    provider: 'meta' | 'simulator';
    webhook_path: string;
    webhook_url_hint: string;
    meta_phone_number_id: string | null;
    meta_waba_id: string | null;
    meta_access_token_is_set: boolean;
    meta_app_secret_is_set: boolean;
    meta_verify_token: string | null;
    meta_api_version: string;
    meta_reuse_ticket_bot: boolean;
    ticket_bot: { provider: string | null; phone_number_id: string | null; token_set: boolean };
    display_phone: string | null;
    bot_name: string | null;
    alert_emails: string | null;
    flow: WrFlow;
    catalog: { messages: WrCatalogMessage[]; placeholders: Record<string, string>; statuses: Record<string, string> };
    updated_at: string | null;
    updated_by: string | null;
}

export interface WrSettingsIn {
    enabled: boolean;
    provider: 'meta' | 'simulator';
    meta_phone_number_id: string | null;
    meta_waba_id: string | null;
    meta_access_token?: string;
    meta_app_secret?: string;
    meta_verify_token: string | null;
    meta_api_version: string | null;
    meta_reuse_ticket_bot: boolean;
    display_phone: string | null;
    bot_name: string | null;
    alert_emails: string | null;
    flow: WrFlow;
}

export interface WrTechnician {
    id?: string; user_id: string; username?: string | null; full_name?: string | null; display_name: string; phone: string;
    active: boolean; available: boolean; order: number; last_inbound_at?: string | null; in_window?: boolean;
}

export interface WrUser { id: string; username: string; full_name: string | null; email: string | null }

export interface WrSession {
    id: string; ref: string; client_phone: string; client_name: string | null; simulated: boolean; service: string | null;
    status: WrStatus; status_label: string; technician_id: string | null; tech_name: string | null; photos: number; forwarded: number;
    close_reason: string | null; started_at: string | null; opened_at: string | null; last_activity_at: string | null; closed_at: string | null;
}

export interface WrEvent {
    id: number; session_id: string | null; phone: string | null; party: 'client' | 'tech' | null;
    direction: 'in' | 'out' | 'system' | 'error'; kind: string; text: string | null; details: Record<string, unknown> | null;
    ok: boolean; delivery: string | null; created_at: string | null;
}

export interface WrFile { id: string; filename: string; mime: string | null; size: number | null; status: string; caption: string | null; has_data: boolean; created_at: string | null; sender?: 'client' | 'tech' | null }

export interface WrSessionDetail extends WrSession { texts: { at: string; text: string }[]; events: WrEvent[]; files: WrFile[] }

export interface WrStatusOut {
    enabled: boolean; provider: string; display_phone: string | null; bot_name: string | null; module_enabled: boolean;
    state: Record<string, string>; week: Record<string, number>; pending_inbound: number; errors_24h: number; technicians: number;
    statuses: Record<string, string>;
}
