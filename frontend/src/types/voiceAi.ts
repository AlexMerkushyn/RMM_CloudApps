/** «עוזר קולי» — the AI that answers instead of Shidurit (backend routers/voice_ai.py, services/voice_ai/config.py). */
export type VaMode = 'D' | 'C';
export type VaTicketStatus = 'pending' | 'created' | 'merged' | 'emailed' | 'dry_run' | 'review' | 'skipped' | 'failed';

export interface VaConfig {
    contexts: { day: boolean; night: boolean; holiday: boolean };
    on_error: 'record' | 'shidurit';
    max_calls: number;
    llm: { model_live: string; effort_live: string; model_extract: string };
    stt: { provider: string; model: string; language: string; provider_long: string };
    tts: { provider: string; voice: string; model: string; speed: number };
    azure_region: string;
    dialog: { max_turns: number; max_call_s: number; end_silence_ms: number; no_input_s: number; barge_in: boolean; vad_level: number; max_utterance_s: number;
        ask_email: 'never' | 'unknown' | 'always'; multi_language: boolean };
    record: { max_s: number; end_silence_s: number; beep: boolean };
    ticket: { create: boolean; dry_run: boolean; technician: string; subject: string; unknown: 'review' | 'customer' | 'email'; default_custname: string; merge_minutes: number;
        target: 'priority' | 'email'; email_to: string[] };
    alerts: { emails: string[]; urgent_only: boolean };
    confirm: { whatsapp: boolean; template: string; language: string };
    store_audio: boolean;
    retention_days: number;
    texts: Record<string, string>;
    prompt_extra: string;
    /** the live dialog's steps in order: built-in keys (identity / problem / callback / email / summary) or own c_<id> questions */
    steps: VaStep[];
    /** «מילון הגייה»: a word / name as written → how the assistant says it (our pipeline, every voice) */
    pronounce: { from: string; to: string }[];
    engine: 'portal' | 'vapi';
    vapi: {
        model: string; transcriber: string; voice: string; voice_id: string; byok_anthropic: boolean; denoise: boolean; greeting_interrupt: boolean;
        speed: number; temperature: number; wait_s: number; end_pause_s: number; interrupt_words: number; stability: number; similarity: number;
    };
}

export interface VaStep { key: string; on: boolean; note?: string; label?: string; ask?: string }

export interface VaReady { key: string; label: string; ok: boolean }
export interface VaService {
    at: string; active: number; calls: number; since: string; errors: number; last_error: string; audio_port: number; http_port: number;
    local_port?: number; local?: VaEngine | null;
}
export interface VaEngine { loaded: string[]; errors: Record<string, string>; counts: Record<string, number>; threads: number }

export interface VaProvider { label: string; secret: string | null; models?: string[]; voices?: string[]; local?: boolean; long_only?: boolean }
export interface VaSettings {
    enabled: boolean; mode: VaMode; config: VaConfig; allowed_ips: string[];
    secrets: Record<string, boolean>; token: { set: boolean; hint: string | null; at: string | null };
    readiness: VaReady[]; service: VaService | null; dialplan: string;
    listen: { address: string; http_port: number; audio_port: number };
    catalog: {
        models: Record<string, string>; efforts: string[]; stt: Record<string, VaProvider>; tts: Record<string, VaProvider>; texts: Record<string, string>;
        defaults: Record<string, string>; recordable: string[]; available: { stt: Record<string, boolean>; tts: Record<string, boolean> };
        text_modes: Record<string, 'C' | 'D' | 'both'>; steps: Record<string, { label: string; locked: boolean }>; max_own_steps: number;
        vapi: {
            models: Record<string, string>; model_providers: Record<string, string>; transcribers: Record<string, string>;
            voices: Record<string, { label: string; voices: string[]; labels?: Record<string, string>; custom?: boolean }>;
            tuning: Record<string, [number, number, number]>;   // key → [default, min, max]
        };
    };
    /** where «e-mail instead of a ticket» goes when ticket.email_to is empty (the system SMTP of «דואר יוצא») */
    mail: { server: boolean; recipients: string[] };
    credit: VaCredit;
    updated_at: string | null; updated_by: string | null;
}

export interface VaStatus {
    enabled: boolean; mode: VaMode; module: boolean; service: VaService | null; readiness: VaReady[]; dry_run: boolean;
    contexts: { day: boolean; night: boolean; holiday: boolean };
    day: { calls: number; tickets: number; review: number };
}

export interface VaCallRow {
    id: string; source: string; caller: string | null; context: string; mode: VaMode; status: string; started_at: string; duration_s: number | null;
    company_id: string | null; company_name: string | null; known: { name?: string; company?: string }; name: string | null; subject: string | null;
    urgent: boolean; ticket_status: VaTicketStatus; ticket_no: string | null; ack_at: string | null; end_reason: string | null;
}
export interface VaTurn { role: 'caller' | 'assistant' | 'system'; text: string; t: number | null }
export interface VaEvent { t: number | null; kind: string; text: string; ok: boolean; at: string }
export interface VaCallFull extends VaCallRow {
    linkedid: string | null; transcript: VaTurn[]; events: VaEvent[]; metrics: Record<string, number | string | boolean | null>;
    fields: Record<string, string | boolean>; contact: Record<string, string>; summary: string | null; ticket_error: string | null; ticket_attempts: number;
    confirm_status: string | null; fallback_reason: string | null; answered_at: string | null; ended_at: string | null; ack_by: string | null;
    audio_seconds: number | null; match: string; can_company: boolean;
}

export interface VaSimReply {
    replies: string[]; tools: { name: string; input: Record<string, unknown> }[]; end: boolean; history: unknown[]; ms: number;
    usage: { input: number; output: number; requests: number; ms: number };
}
export interface VaExtract {
    fields: { has_request: boolean; caller_name: string; company: string; subject: string; details: string; callback_number: string; email: string; urgent: boolean };
    ms: number;
}
export interface VaSttResult { provider: string; label: string; ok: boolean; text?: string; ms?: number; error?: string }

/** Speech on our own server (backend services/voice_ai/local_speech.py). */
export interface VaPack { key: string; label: string; mb: number; license: string; author: string; source: string; installed: boolean; libs: boolean }
export interface VaLocal {
    packs: VaPack[]; disk_free_mb: number | null; cpus: number; dir: string; service: boolean; engine: VaEngine | null;
    job: { state: 'running' | 'done' | 'error'; keys?: string[]; done?: string[]; current?: string | null; file?: number; files?: number; error?: string | null; at: string } | null;
    needs: Record<string, string[]>;
}
export interface VaPrompt {
    key: string; label: string; text: string; recorded: boolean; matches: boolean; recorded_text: string | null; seconds: number | null;
    updated_at: string | null; updated_by: string | null;
}

/** Is there credit on the Anthropic account (backend services/voice_ai/credit.py) — Anthropic gives no balance through the API. */
export interface VaCredit {
    state: 'ok' | 'empty' | 'unknown'; at?: string | null; checked_at?: string | null; since?: string | null; alerted_at?: string | null; message?: string | null;
}
export interface VaSpendPart { usd: number; tokens_in: number; tokens_out: number; requests: number; by_source: Record<string, number>; by_model: Record<string, number> }
export interface VaSpend {
    credit: VaCredit; today: VaSpendPart; month: VaSpendPart; last30: VaSpendPart; calls_month: number; per_call_usd: number | null;
    prices: Record<string, [number, number]>;
}

/** What each option costs (backend services/voice_ai/costs.py, GET /voice-ai/costs) — list prices, USD. */
export interface VaCallCost { stt: number; tts: number; llm: number; vapi: number; total: number; unknown: string[] }
export interface VaCostRow { key: string; label: string; call: VaCallCost; month: number; parts: { stt: string; tts: string; llm: string }; vapi: boolean }
export interface VaCosts {
    checked: string; profile: { calls_month: number; minutes: number; mode: 'C' | 'D'; turns: number; tokens: [number, number] };
    current: VaCostRow; presets: VaCostRow[];
    singles: {
        stt: { key: string; label: string; usd_min: number | null; free: string; source: string; call: number }[];
        tts: { key: string; label: string; usd_m: number | null; free: string; source: string; call: number | null }[];
        llm: { key: string; usd_in: number; usd_out: number; call: number }[];
    };
    measured_call_usd: number | null; measured_vapi_usd: number | null; seen_30_days: number; vapi_calls_30_days: number;
    sources: Record<string, string>; notes: string[];
}
