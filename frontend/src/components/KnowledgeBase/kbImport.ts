/** Shared limits and messages of the KB file import (KbImportDialog.tsx). */

export const IMPORT_EXTENSIONS = ['docx', 'doc', 'odt', 'rtf', 'pdf', 'txt', 'md', 'html', 'htm', 'xlsx', 'xls', 'ods', 'csv'];
export const IMPORT_ACCEPT = IMPORT_EXTENSIONS.map(e => `.${e}`).join(',');
export const MAX_IMPORT_BYTES = 50 * 1024 * 1024;     // backend kb_import.MAX_IMPORT_BYTES
export const MAX_FILES = 100;

export function importErrorText(err: unknown): string {
    const e = err as { response?: { status?: number; data?: { detail?: unknown } }; code?: string };
    const detail = e?.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (e?.response?.status === 413) return 'הקובץ גדול מדי להעלאה לשרת';
    if (e?.response?.status === 504 || e?.code === 'ECONNABORTED') return 'הייבוא נמשך זמן רב מדי – נסו קובץ קטן יותר';
    return 'שגיאה בייבוא מאמר';
}

