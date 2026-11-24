/**
 * Files kept by the portal (CONCEPT.md §6.2 / §11 / §13, stage 5b-1) — internal ticket files, the quote's PDF / approval, signed agreements.
 * Never sent to Priority or the customer. FileList — download («הורדה») and «הסרה» (hidden; the server decides who may);
 * UploadButton — one file through a hidden <input type="file">.
 */
import React, { useRef, useState } from 'react';
import { Box, Button, IconButton, Tooltip, Typography } from '@mui/material';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import DownloadIcon from '@mui/icons-material/Download';
import AttachFileIcon from '@mui/icons-material/AttachFile';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcFile, SvcPrioFile } from '../../types/serviceCalls';

const size = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

export const FileList: React.FC<{ files: SvcFile[]; canRemove?: (f: SvcFile) => boolean; onChanged: () => void; showKind?: boolean }> = ({ files, canRemove, onChanged, showKind }) => {
    const { enqueueSnackbar } = useSnackbar();
    if (!files.length) return null;
    const remove = async (f: SvcFile) => {
        if (!window.confirm(`להסיר את «${f.name}»?`)) return;
        try { await api.svcFileRemove(f.id); onChanged(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההסרה נכשלה'), { variant: 'error' }); }
    };
    const download = async (f: SvcFile) => {
        try { await api.svcFileDownload(f.id, f.name); } catch (e) { enqueueSnackbar(apiErrorText(e, 'ההורדה נכשלה'), { variant: 'error' }); }
    };
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, my: 0.5 }} data-testid="svc-files">
            {files.map(f => (
                <Box key={f.id} sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                    <AttachFileIcon fontSize="small" color="action" />
                    <Tooltip describeChild title="הורדת הקובץ — הקובץ שמור בפורטל בלבד, לא נשלח ל-Priority ולא ללקוח"><Button size="small" sx={{ textTransform: 'none', p: 0, minWidth: 0 }} onClick={() => download(f)}><bdi>{f.name}</bdi></Button></Tooltip>
                    <Typography variant="caption" color="text.secondary" title="סוג, גודל, מי העלה ומתי">
                        {[showKind ? f.kind_label : '', size(f.size), f.by, when(f.at)].filter(Boolean).join(' · ')}
                    </Typography>
                    <Tooltip title="הורדה"><IconButton size="small" onClick={() => download(f)}><DownloadIcon fontSize="small" /></IconButton></Tooltip>
                    {(canRemove ? canRemove(f) : f.can_remove) && <Tooltip describeChild title="הסרה — הקובץ יוסתר מהרשימה (הוא לא נמחק מהשרת)"><IconButton size="small" aria-label="הסרה" onClick={() => remove(f)}><DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            ))}
        </Box>
    );
};

export const UploadButton: React.FC<{ label: string; accept: string; upload: (file: File) => Promise<unknown>; testId?: string; icon?: boolean }> = ({ label, accept, upload, testId, icon }) => {
    const { enqueueSnackbar } = useSnackbar();
    const ref = useRef<HTMLInputElement>(null);
    const [busy, setBusy] = useState(false);
    const pick = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (!file) return;
        if (file.size > 25 * 1024 * 1024) { enqueueSnackbar('הקובץ גדול מדי (עד 25MB)', { variant: 'error' }); return; }
        setBusy(true);
        try { await upload(file); enqueueSnackbar('הקובץ נשמר', { variant: 'success' }); } catch (err) { enqueueSnackbar(apiErrorText(err, 'ההעלאה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <>
            <input ref={ref} type="file" hidden accept={accept} onChange={pick} data-testid={testId ? `${testId}-input` : undefined} />
            {icon   // an icon only (the composer's bar, «Service Calls v3») — an icon keeps its hover text
                ? <Tooltip title={label}><span><IconButton size="small" aria-label={label} disabled={busy} onClick={() => ref.current?.click()} data-testid={testId}><AttachFileIcon fontSize="small" /></IconButton></span></Tooltip>
                : <Button size="small" variant="outlined" color="inherit" startIcon={<AttachFileIcon />} disabled={busy} onClick={() => ref.current?.click()} data-testid={testId}>{label}</Button>}
        </>
    );
};

/**
 * «קבצים מ-Priority» (owner 2026-11-22): the ticket's attachments in Priority — a customer's e-mail attachments, files the office attached.
 * The same file sent several times (an e-mail signature «image001.png») is one row with «N פעמים». A click asks the server: the first time
 * the worker reads the file from Priority (one paid call), the row shows «מוריד…» and is asked again until it is kept; then it downloads.
 */
export const PrioFileList: React.FC<{ docno: string; files: SvcPrioFile[] }> = ({ docno, files }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState<Record<number, boolean>>({});
    const [state, setState] = useState<Record<number, SvcPrioFile>>({});
    if (!files.length) return null;
    const groups = new Map<string, { f: SvcPrioFile; n: number }>();
    for (const f of files) {
        const k = `${f.name}|${f.size ?? ''}`;
        const g = groups.get(k);
        if (!g) groups.set(k, { f, n: 1 }); else { g.n += 1; if (f.num > g.f.num) g.f = f; }
    }
    const open = async (f: SvcPrioFile) => {
        setBusy(b => ({ ...b, [f.id]: true }));
        try {
            for (let i = 0; i < 40; i += 1) {              // ~60 seconds at most
                const r = await api.svcPrioFileFetch(docno, f.id);
                setState(s => ({ ...s, [f.id]: r }));
                if (r.ready) { await api.svcPrioFileDownload(f.id, f.name); return; }
                if (r.state !== 'pending') { enqueueSnackbar(r.error || r.state_label || 'לא ניתן להוריד את הקובץ', { variant: 'warning', autoHideDuration: 8000 }); return; }
                await new Promise(res => setTimeout(res, 1500));
            }
            enqueueSnackbar('הקובץ עוד לא הגיע מ-Priority — נסו שוב בעוד רגע', { variant: 'info' });
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'ההורדה נכשלה'), { variant: 'error' });
        } finally {
            setBusy(b => ({ ...b, [f.id]: false }));
        }
    };
    return (
        <Box sx={{ mt: 1.5 }} data-testid="svc-prio-files">
            <Typography sx={{ fontSize: 13.5, fontWeight: 600, mb: 0.5 }} title="הקבצים שמצורפים לקריאה ב-Priority — קבצים ממיילים של הלקוח וקבצים שצורפו שם">קבצים מ-Priority</Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
                {[...groups.values()].map(({ f, n }) => {
                    const cur = state[f.id] || f;
                    const note = busy[f.id] ? 'מוריד…' : cur.state === 'unavailable' || cur.state === 'failed' ? cur.state_label : '';
                    return (
                        <Tooltip describeChild key={f.id} title={cur.error || `הורדת הקובץ המצורף מ-Priority (בפעם הראשונה הוא נקרא מ-Priority — כמה שניות)${n > 1 ? ` · נשלח ${n} פעמים` : ''}`}>
                            <Button size="small" variant="outlined" color="inherit" onClick={() => open(f)} disabled={!!busy[f.id]} data-testid="svc-prio-file"
                                startIcon={<AttachFileIcon sx={{ fontSize: 16 }} />}
                                sx={{ textTransform: 'none', borderColor: '#CFD8DC', borderRadius: '8px', maxWidth: '100%', justifyContent: 'flex-start', fontWeight: 400 }}>
                                <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', minWidth: 0 }}><bdi>{f.name}</bdi></Box>
                                <Box component="span" sx={{ color: 'text.secondary', fontSize: 12, ml: 0.75, flexShrink: 0 }}>
                                    {[n > 1 ? `${n} פעמים` : '', f.size ? size(f.size) : '', note].filter(Boolean).join(' · ')}
                                </Box>
                            </Button>
                        </Tooltip>
                    );
                })}
            </Box>
        </Box>
    );
};
