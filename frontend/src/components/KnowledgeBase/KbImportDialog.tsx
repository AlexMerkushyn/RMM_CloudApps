/**
 * Import of several files into the company KB at once: every file becomes its own article
 * (POST /companies/{id}/articles/import per file, one after another — PDF / OCR / LibreOffice are heavy).
 * Files come from the picker or are dropped on the dialog (or on the sidebar, which opens it).
 * Each file shows its own state; failed files can be retried; the import can be stopped after the current file.
 * Folders (owner 2026-10-21): a dropped / chosen folder brings every file inside it; the dialog asks whether to keep the
 * folder structure (the same folders, by name, are created under the target — an existing one with that name is reused)
 * or to put all the files in the target folder.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
    LinearProgress, MenuItem, Radio, RadioGroup, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    CheckCircle as DoneIcon, Close as RemoveIcon, CloudUpload as UploadIcon, ErrorOutline as ErrorIcon,
    InsertDriveFileOutlined as FileIcon, OpenInNew as OpenIcon, Replay as RetryIcon, WarningAmber as WarnIcon, FolderOpen as FolderPickIcon,
} from '@mui/icons-material';
import { api, type KnowledgeArticle, type KnowledgeFolder } from '../../api/client';
import { buildIndex } from './kbTree';
import { FolderTile } from './FolderTile';
import { IMPORT_ACCEPT, IMPORT_EXTENSIONS, MAX_FILES, MAX_IMPORT_BYTES as MAX_BYTES, filesFromDrop, filesFromPicker, importErrorText, type DroppedFile } from './kbImport';

type Status = 'waiting' | 'importing' | 'done' | 'error' | 'skipped';
interface Item {
    key: string;
    file: File;
    path: string[];          // the folders it was in (a dropped / chosen folder)
    status: Status;
    message?: string;
    warnings?: string[];
    article?: KnowledgeArticle;
}

const extOf = (name: string) => (name.includes('.') ? name.split('.').pop()!.toLowerCase() : '');
const sizeText = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

/** Same messages as the single-file import used to show. */
function makeItem({ file, path }: DroppedFile): Item {
    const ext = extOf(file.name);
    const key = `${path.join('/')}/${file.name}:${file.size}:${file.lastModified}`;
    if (!IMPORT_EXTENSIONS.includes(ext)) return { key, file, path, status: 'skipped', message: `סוג קובץ לא נתמך (${ext ? '.' + ext : 'ללא סיומת'})` };
    if (file.size > MAX_BYTES) return { key, file, path, status: 'skipped', message: 'הקובץ גדול מ-50MB' };
    if (!file.size) return { key, file, path, status: 'skipped', message: 'הקובץ ריק' };
    return { key, file, path, status: 'waiting' };
}

interface Props {
    open: boolean;
    companyId: string;
    folders: KnowledgeFolder[];
    initialFolderId: string | null;
    initialFiles?: DroppedFile[];
    onClose: () => void;
    /** called once after a run with the articles created in it (the page reloads the tree) */
    onImported: (articles: KnowledgeArticle[]) => void;
    onOpenArticle: (article: KnowledgeArticle) => void;
}

export const KbImportDialog: React.FC<Props> = ({ open, companyId, folders, initialFolderId, initialFiles, onClose, onImported, onOpenArticle }) => {
    const [items, setItems] = useState<Item[]>([]);
    const [folderId, setFolderId] = useState<string | null>(initialFolderId);
    const [running, setRunning] = useState(false);
    const [dragOver, setDragOver] = useState(false);
    const stopRef = useRef(false);
    const inputRef = useRef<HTMLInputElement>(null);
    const dirRef = useRef<HTMLInputElement>(null);
    const [keepTree, setKeepTree] = useState(true);            // folders: keep their structure, or only the files
    const madeRef = useRef<Map<string, string>>(new Map());    // «parent/name» → folder id made / found in this dialog

    const addFiles = (files: DroppedFile[]) => setItems(prev => {
        const known = new Set(prev.map(i => i.key));
        const next = [...prev];
        for (const f of files) {
            const it = makeItem(f);
            if (!known.has(it.key) && next.length < MAX_FILES) { next.push(it); known.add(it.key); }
        }
        return next;
    });

    useEffect(() => {
        if (!open) return;
        setItems([]);
        setFolderId(initialFolderId);
        setRunning(false);
        setKeepTree(true);
        madeRef.current = new Map();
        stopRef.current = false;
        if (initialFiles?.length) addFiles(initialFiles);
        // only when the dialog opens
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [open]);

    // folders depth-first for the target select
    const folderRows = useMemo(() => {
        const idx = buildIndex(folders, []);
        const out: { f: KnowledgeFolder; depth: number }[] = [];
        const walk = (p: string | null, d: number) => (idx.childFolders.get(p) ?? []).forEach(f => { out.push({ f, depth: d }); walk(f.id, d + 1); });
        walk(null, 0);
        return out;
    }, [folders]);

    const update = (key: string, patch: Partial<Item>) => setItems(prev => prev.map(i => (i.key === key ? { ...i, ...patch } : i)));

    // the folder of a file's path under the target: an existing folder with that name is reused, else it is created
    const folderFor = async (path: string[]): Promise<string | null> => {
        let parent = folderId;
        for (const name of path) {
            const k = `${parent ?? ''}/${name}`;
            let id = madeRef.current.get(k);
            if (!id) {
                const same = folders.find(f => (f.parent_id ?? null) === parent && f.name.trim() === name.trim());
                id = same ? same.id : (await api.createFolder(companyId, { name: name.slice(0, 200), parent_id: parent ?? undefined })).id;
                madeRef.current.set(k, id);
            }
            parent = id;
        }
        return parent;
    };
    const hasFolders = items.some(i => i.path.length > 0);
    const topFolders = Array.from(new Set(items.filter(i => i.path.length).map(i => i.path[0])));

    const run = async (only?: Status[]) => {
        const queue = items.filter(i => (only ?? ['waiting']).includes(i.status));
        if (!queue.length) return;
        setRunning(true);
        stopRef.current = false;
        const created: KnowledgeArticle[] = [];
        for (const it of queue) {
            if (stopRef.current) break;
            update(it.key, { status: 'importing', message: undefined, warnings: undefined });
            try {
                const target = keepTree && it.path.length ? await folderFor(it.path) : folderId;
                const article = await api.importArticle(companyId, it.file, target);
                created.push(article);
                const images = article.images_count ? `${article.images_count} תמונות` : undefined;
                update(it.key, { status: 'done', article, message: images, warnings: article.warnings || [] });
            } catch (err) {
                update(it.key, { status: 'error', message: importErrorText(err) });
            }
        }
        setRunning(false);
        if (created.length) onImported(created);
    };

    const counts = items.reduce((c, i) => ({ ...c, [i.status]: (c[i.status] || 0) + 1 }), {} as Record<Status, number>);
    const toImport = (counts.waiting || 0);
    const finished = (counts.done || 0) + (counts.error || 0);
    const total = finished + toImport + (counts.importing || 0);
    const close = () => {
        if (running && !window.confirm('הייבוא עדיין מתבצע. לעצור אחרי הקובץ הנוכחי ולסגור?')) return;
        stopRef.current = true;
        onClose();
    };
    const folderName = folderId ? folders.find(f => f.id === folderId)?.name : null;

    return (
        <Dialog open={open} onClose={close} fullWidth maxWidth="md" PaperProps={{ sx: { borderRadius: 3 } }}>
            <DialogTitle sx={{ fontWeight: 700, pb: 1 }}>ייבוא מאמרים מקבצים</DialogTitle>
            <DialogContent>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                    כל קובץ הופך למאמר נפרד. Word, PDF, Excel, טקסט ו-HTML, עד 50MB לקובץ ועד {MAX_FILES} קבצים בפעם אחת.
                </Typography>

                <Box
                    onDragOver={e => { if (!running) { e.preventDefault(); setDragOver(true); } }}
                    onDragLeave={() => setDragOver(false)}
                    onDrop={e => { e.preventDefault(); setDragOver(false); if (!running) filesFromDrop(e.dataTransfer).then(addFiles); }}
                    onClick={() => !running && inputRef.current?.click()}
                    role="button" tabIndex={0} aria-label="בחירת קבצים לייבוא"
                    onKeyDown={e => { if ((e.key === 'Enter' || e.key === ' ') && !running) { e.preventDefault(); inputRef.current?.click(); } }}
                    sx={{
                        border: '2px dashed', borderColor: dragOver ? 'primary.main' : 'divider', borderRadius: 3,
                        bgcolor: dragOver ? 'rgba(37, 99, 235, 0.06)' : 'rgba(15, 23, 42, 0.02)',
                        py: items.length ? 2 : 4, px: 2, textAlign: 'center', cursor: running ? 'default' : 'pointer',
                        transition: 'all .15s', outline: 'none',
                        '&:hover, &:focus-visible': running ? {} : { borderColor: 'primary.light', bgcolor: 'rgba(37, 99, 235, 0.04)' },
                    }}
                >
                    <UploadIcon sx={{ fontSize: items.length ? 28 : 44, color: dragOver ? 'primary.main' : 'text.disabled' }} />
                    <Typography fontWeight={600} sx={{ mt: 0.5 }}>גררו קבצים לכאן או לחצו לבחירה</Typography>
                    <Typography variant="caption" color="text.secondary">אפשר לבחור כמה קבצים יחד (Ctrl / Shift), או לגרור תיקייה שלמה</Typography>
                    <input ref={inputRef} type="file" multiple hidden accept={IMPORT_ACCEPT}
                        onChange={e => { addFiles(Array.from(e.target.files || []).map(file => ({ file, path: [] }))); e.target.value = ''; }} />
                    <input ref={dirRef} type="file" multiple hidden {...{ webkitdirectory: '', directory: '' }}
                        onChange={e => { addFiles(filesFromPicker(Array.from(e.target.files || []))); e.target.value = ''; }} />
                </Box>
                <Button size="small" startIcon={<FolderPickIcon />} disabled={running} onClick={() => dirRef.current?.click()} sx={{ mt: 1 }} data-testid="kb-import-folder">
                    בחירת תיקייה</Button>
                {hasFolders && (
                    <Alert severity="info" sx={{ mt: 1.5 }} data-testid="kb-import-tree">
                        <Typography variant="body2" fontWeight={600}>הקבצים הגיעו מתיקיות ({topFolders.join(', ')}). איך לייבא?</Typography>
                        <RadioGroup value={keepTree ? 'tree' : 'flat'} onChange={e => setKeepTree(e.target.value === 'tree')}>
                            <FormControlLabel value="tree" disabled={running} control={<Radio size="small" />}
                                label="לשמור את מבנה התיקיות — אותן תיקיות, באותם שמות, בתוך תיקיית היעד" />
                            <FormControlLabel value="flat" disabled={running} control={<Radio size="small" />} label="רק הקבצים — כולם בתיקיית היעד" />
                        </RadioGroup>
                    </Alert>
                )}

                <TextField select fullWidth size="small" label="תיקיית יעד" value={folderId ?? ''} disabled={running} sx={{ mt: 2 }}
                    onChange={e => setFolderId(e.target.value || null)}>
                    <MenuItem value="">רמה עליונה</MenuItem>
                    {folderRows.map(({ f, depth }) => (
                        <MenuItem key={f.id} value={f.id} sx={{ pl: 2 + depth * 2, gap: 1 }}>
                            <FolderTile color={f.color} size={20} /> {f.name}
                        </MenuItem>
                    ))}
                </TextField>

                {items.length > 0 && (
                    <>
                        {(running || finished > 0) && (
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mt: 2 }}>
                                <LinearProgress variant="determinate" value={total ? (finished / total) * 100 : 0} sx={{ flex: 1, height: 8, borderRadius: 4 }} />
                                <Typography variant="body2" color="text.secondary">{finished} / {total}</Typography>
                            </Box>
                        )}
                        <Box sx={{ mt: 1.5, border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: 340, overflow: 'auto' }}>
                            {items.map(it => (
                                <Box key={it.key} sx={{ display: 'flex', alignItems: 'center', gap: 1.25, px: 1.5, py: 1, borderBottom: 1, borderColor: 'divider', '&:last-of-type': { borderBottom: 0 } }}>
                                    <Box sx={{ width: 22, display: 'flex', justifyContent: 'center', flexShrink: 0 }}>
                                        {it.status === 'importing' ? <CircularProgress size={18} />
                                            : it.status === 'done' ? <DoneIcon fontSize="small" color={it.warnings?.length ? 'warning' : 'success'} />
                                            : it.status === 'error' ? <ErrorIcon fontSize="small" color="error" />
                                            : <FileIcon fontSize="small" sx={{ color: it.status === 'skipped' ? 'text.disabled' : 'text.secondary' }} />}
                                    </Box>
                                    <Box sx={{ flex: 1, minWidth: 0 }}>
                                        <Typography variant="body2" noWrap title={it.file.name} sx={{ color: it.status === 'skipped' ? 'text.disabled' : 'text.primary' }}>
                                            <bdi>{it.file.name}</bdi>
                                        </Typography>
                                        <Typography variant="caption" color={it.status === 'error' ? 'error' : 'text.secondary'} component="div" noWrap title={it.message}>
                                            {keepTree && it.path.length > 0 && <bdi>{it.path.join(' / ')} · </bdi>}{sizeText(it.file.size)}
                                            {it.status === 'waiting' && ' · ממתין'}
                                            {it.status === 'importing' && ' · מייבא…'}
                                            {it.status === 'done' && ` · יובא כ«${it.article?.title}»${it.message ? ` · ${it.message}` : ''}`}
                                            {(it.status === 'error' || it.status === 'skipped') && ` · ${it.message}`}
                                        </Typography>
                                    </Box>
                                    {!!it.warnings?.length && (
                                        <Tooltip title={<Box component="ul" sx={{ m: 0, pl: 2 }}>{it.warnings.map((w, i) => <li key={i}>{w}</li>)}</Box>}>
                                            <Chip size="small" color="warning" variant="outlined" icon={<WarnIcon />} label={it.warnings.length} />
                                        </Tooltip>
                                    )}
                                    {it.status === 'done' && it.article && (
                                        <Tooltip title="פתיחת המאמר">
                                            <IconButton size="small" onClick={() => { onOpenArticle(it.article!); }} aria-label={`פתיחת ${it.article.title}`}><OpenIcon fontSize="small" /></IconButton>
                                        </Tooltip>
                                    )}
                                    {it.status === 'error' && !running && (
                                        <Tooltip title="נסה שוב">
                                            <IconButton size="small" onClick={() => update(it.key, { status: 'waiting', message: undefined })} aria-label="נסה שוב"><RetryIcon fontSize="small" /></IconButton>
                                        </Tooltip>
                                    )}
                                    {(it.status === 'waiting' || it.status === 'skipped') && !running && (
                                        <Tooltip title="הסרה מהרשימה">
                                            <IconButton size="small" onClick={() => setItems(prev => prev.filter(x => x.key !== it.key))} aria-label={`הסרת ${it.file.name}`}><RemoveIcon fontSize="small" /></IconButton>
                                        </Tooltip>
                                    )}
                                </Box>
                            ))}
                        </Box>
                        {!running && finished > 0 && !toImport && (
                            <Alert severity={counts.error ? 'warning' : 'success'} sx={{ mt: 1.5 }}>
                                יובאו {counts.done || 0} מאמרים{folderName ? ` לתיקייה «${folderName}»` : ''}
                                {counts.error ? ` · ${counts.error} נכשלו — אפשר לנסות שוב` : ''}
                            </Alert>
                        )}
                    </>
                )}
            </DialogContent>
            <DialogActions sx={{ p: 2, pt: 0 }}>
                {counts.skipped ? <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>{counts.skipped} קבצים לא ייובאו</Typography> : <Box sx={{ flex: 1 }} />}
                {running ? (
                    <Button color="inherit" onClick={() => { stopRef.current = true; }}>עצור אחרי הקובץ הנוכחי</Button>
                ) : (
                    <Button onClick={close}>{finished ? 'סגור' : 'ביטול'}</Button>
                )}
                {!running && !!counts.error && !toImport && (
                    <Button variant="outlined" startIcon={<RetryIcon />} onClick={() => run(['error'])}>נסה שוב את הכושלים</Button>
                )}
                <Button variant="contained" disabled={running || !toImport} onClick={() => run()}
                    startIcon={running ? <CircularProgress size={16} color="inherit" /> : <UploadIcon />}>
                    {running ? 'מייבא…' : `ייבא ${toImport || ''} ${toImport === 1 ? 'מאמר' : 'מאמרים'}`.replace('  ', ' ')}
                </Button>
            </DialogActions>
        </Dialog>
    );
};
