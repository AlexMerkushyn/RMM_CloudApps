// «מאגר מידע פנימי» — the internal knowledge base (backend routers/internal_kms.py, docs/INTERNAL_KMS.md)
export type KmsZone = 'personal' | 'general';
export type KmsKind = 'article' | 'howto' | 'script' | 'code';

export const KIND_LABEL: Record<KmsKind, string> = { article: 'מאמר', howto: 'הוראות', script: 'סקריפט', code: 'קוד' };

export interface KmsArticleShort {
    id: string; title: string; zone: KmsZone; folder_id?: string | null; tags?: string[]; is_pinned: boolean; order: number;
    kind: KmsKind; language?: string | null; requires_read_confirmation: boolean; confirm_due_at?: string | null; updated_at?: string | null; created_at: string;
    deleted_at?: string | null;
}
export interface KmsPromotionState {
    id: string; status: 'pending' | 'approved' | 'rejected' | 'cancelled'; requested_at: string; decided_at?: string | null;
    decision_note?: string | null; decided_by_name?: string | null; result_article_id?: string | null;
}
export interface KmsQuizQuestion { q: string; options: string[]; correct?: number }   // «correct» only for who asks
export interface KmsArticle extends KmsArticleShort {
    confirm_quiz?: KmsQuizQuestion[] | null;
    content?: string | null; owner_id?: string | null; created_by?: string | null; created_by_name?: string | null; updated_by_name?: string | null;
    origin_article_id?: string | null; attachments_count: number; is_favorite: boolean; promotion?: KmsPromotionState | null; can_edit: boolean;
}
export interface KmsFolder {
    id: string; name: string; zone: KmsZone; parent_id?: string | null; order: number; is_pinned: boolean; color?: string | null; created_at: string;
}
export interface KmsVersionItem { id: string; version_number: number; created_at: string; created_by_name: string; change_summary?: string | null }
export interface KmsVersion { id: string; version_number: number; title: string; content?: string | null; tags?: string[]; created_at: string; change_summary?: string | null }
export type KmsAnswer = 'pending' | 'confirmed' | 'question';
export interface KmsConfirmation {
    id: string; user_id: string; user_name?: string | null; assigned_at: string; confirmed_at?: string | null; status: KmsAnswer;
    comment?: string | null; responded_at?: string | null; reminded_at?: string | null; quiz_attempts?: number;
}
export interface KmsMyStatus { needs_confirmation: boolean; status?: KmsAnswer | null; comment?: string | null; due?: string | null }
export interface KmsConfirmRequestRow {
    id: string; title: string; kind: KmsKind; created_by_name?: string | null; requested_by_name?: string | null; confirm_due_at?: string | null;
    total: number; confirmed: number; questions: number; pending: number; overdue: boolean; updated_at?: string | null;
}
export interface KmsAssignable { id: string; name: string; username: string; group_id?: string | null; group?: string | null }
export interface KmsPromotion {
    id: string; article_id: string; article_title: string; article_kind: KmsKind; requested_by_name?: string | null; requested_at: string;
    note?: string | null; target_folder_id?: string | null; target_folder_name?: string | null; keep_copy: boolean;
    status: KmsPromotionState['status']; decided_by_name?: string | null; decided_at?: string | null; decision_note?: string | null;
    result_article_id?: string | null;
}
export interface KmsCounts { to_approve: number; mine_pending: number; to_confirm: number; can_approve: boolean }
export interface KmsArticleIn {
    title?: string; content?: string; tags?: string[]; folder_id?: string | null; requires_read_confirmation?: boolean; confirm_due_at?: string | null;
    confirm_quiz?: KmsQuizQuestion[] | null; kind?: KmsKind;
    language?: string | null; change_summary?: string; assignees?: string[]; reconfirm?: boolean; zone?: KmsZone; is_pinned?: boolean; order?: number;
}
