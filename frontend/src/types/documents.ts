/** «ספריית מסמכים» (backend routers/documents.py, docs/DOCUMENTS.md) */
export interface DocShort {
    id: string; title: string; folder_id: string | null; order: number; is_pinned: boolean; tags: string[]; company_id: string;
    /** doc = editable text (maybe with the uploaded original); file = the original only */
    kind: 'doc' | 'file';
    orig_name: string | null; orig_size: number | null; has_original: boolean;
    /** the text was edited after the upload — the original is not what is sent any more */
    orig_stale: boolean;
    /** what leaves the library as an attachment / download */
    sent_as: 'original' | 'pdf';
    created_at: string | null; created_by: string | null; updated_at: string | null; updated_by: string | null;
}
export interface DocFull extends DocShort { content: string; warnings?: string[] }
export interface DocFolderRow { id: string; name: string; parent_id: string | null; order: number; is_pinned: boolean; color: string | null; company_id: string; created_at: string | null }
