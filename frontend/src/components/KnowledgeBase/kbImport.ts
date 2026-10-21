/** Shared limits and messages of the KB file import (KbImportDialog.tsx). */

export const IMPORT_EXTENSIONS = ['docx', 'doc', 'odt', 'rtf', 'pdf', 'txt', 'md', 'html', 'htm', 'xlsx', 'xls', 'ods', 'csv'];
export const IMPORT_ACCEPT = IMPORT_EXTENSIONS.map(e => `.${e}`).join(',');
export const MAX_IMPORT_BYTES = 50 * 1024 * 1024;     // backend kb_import.MAX_IMPORT_BYTES
export const MAX_FILES = 500;     // a dropped folder brings many files (2026-10-21; was 100)

export function importErrorText(err: unknown): string {
    const e = err as { response?: { status?: number; data?: { detail?: unknown } }; code?: string };
    const detail = e?.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (e?.response?.status === 413) return 'הקובץ גדול מדי להעלאה לשרת';
    if (e?.response?.status === 504 || e?.code === 'ECONNABORTED') return 'הייבוא נמשך זמן רב מדי – נסו קובץ קטן יותר';
    return 'שגיאה בייבוא מאמר';
}


/** A file to import with the folders it was in, relative to what was dropped / chosen (owner 2026-10-21): ["A", "B"] = A/B/file */
export interface DroppedFile { file: File; path: string[] }

// the browsers' FileSystem entries of a drop (Chrome / Edge / Firefox / Safari)
interface FsEntry { isFile: boolean; isDirectory: boolean; name: string }
interface FsFileEntry extends FsEntry { file: (ok: (f: File) => void, err: (e: unknown) => void) => void }
interface FsDirEntry extends FsEntry { createReader: () => { readEntries: (ok: (es: FsEntry[]) => void, err: (e: unknown) => void) => void } }

async function walk(entry: FsEntry, path: string[], out: DroppedFile[], limit: number): Promise<void> {
    if (out.length >= limit) return;
    if (entry.isFile) {
        const file = await new Promise<File>((ok, err) => (entry as FsFileEntry).file(ok, err)).catch(() => null);
        if (file) out.push({ file, path });
        return;
    }
    if (!entry.isDirectory) return;
    const reader = (entry as FsDirEntry).createReader();
    for (;;) {                                  // readEntries answers in batches (about 100) until an empty one
        const batch = await new Promise<FsEntry[]>((ok, err) => reader.readEntries(ok, err)).catch(() => [] as FsEntry[]);
        if (!batch.length) break;
        for (const e of batch) await walk(e, [...path, entry.name], out, limit);
    }
}

/** Every file of a drop, also inside dropped folders (with their folder path); plain files have an empty path. */
export async function filesFromDrop(dt: DataTransfer, limit = 2000): Promise<DroppedFile[]> {
    const items = Array.from(dt.items || []).filter(i => i.kind === 'file');
    const entries = items.map(i => (i as DataTransferItem & { webkitGetAsEntry?: () => FsEntry | null }).webkitGetAsEntry?.() || null);
    if (!entries.length || entries.some(e => e === null)) return Array.from(dt.files).map(file => ({ file, path: [] }));
    const out: DroppedFile[] = [];
    for (const e of entries as FsEntry[]) await walk(e, [], out, limit);
    return out;
}

/** Files of a folder picker (<input webkitdirectory>): the path from webkitRelativePath («A/B/file.docx» → ["A", "B"]). */
export const filesFromPicker = (files: File[]): DroppedFile[] =>
    files.map(file => ({ file, path: ((file as File & { webkitRelativePath?: string }).webkitRelativePath || '').split('/').slice(0, -1) }));
