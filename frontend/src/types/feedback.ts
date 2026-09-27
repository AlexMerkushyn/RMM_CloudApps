/** Feedback reports (backend/app/routers/feedback.py). */
export type FeedbackKind = 'bug' | 'suggestion' | 'question';
export type FeedbackSeverity = 'low' | 'normal' | 'high' | 'critical';
export type FeedbackStatus = 'new' | 'in_progress' | 'done' | 'rejected';

export interface FeedbackCreate {
    kind: FeedbackKind;
    severity: string;
    title: string;
    description: string;
    steps: string | null;
    expected: string | null;
    actual: string | null;
    page_url: string;
    page_title: string;
    app_version: string;
    diagnostics: Record<string, unknown> | null;
}

export interface FeedbackAttachment {
    id: string; filename: string; mime_type: string; size: number; width: number | null; height: number | null;
}

export interface FeedbackDiagnostics {
    screen?: string; viewport?: string; language?: string; timezone?: string; platform?: string;
    pages?: { time: string; path: string }[];
    errors?: { time: string; message: string; source?: string }[];
    api_errors?: { time: string; method: string; url: string; status: number | string; detail?: string }[];
    [key: string]: unknown;
}

export interface FeedbackReport {
    id: string;
    number: number;
    created_at: string;
    updated_at: string | null;
    user_name: string | null;
    user_email: string | null;
    kind: FeedbackKind;
    severity: FeedbackSeverity;
    title: string;
    description: string;
    steps: string | null;
    expected: string | null;
    actual: string | null;
    page_url: string | null;
    page_title: string | null;
    user_agent: string | null;
    app_version: string | null;
    diagnostics: FeedbackDiagnostics | null;
    status: FeedbackStatus;
    admin_note: string | null;
    email_status: 'sent' | 'failed' | 'skipped' | null;
    email_error: string | null;
    reporter_notified_at: string | null;
    reporter_notified_by: string | null;
    reporter_message: string | null;
    attachments: FeedbackAttachment[];
    attachment_count: number;
}

export interface FeedbackSettings { recipients: string; effective: string[] }
