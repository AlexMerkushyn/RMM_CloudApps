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
import type { SvcFile } from '../../types/serviceCalls';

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
                    <Button size="small" sx={{ textTransform: 'none', p: 0, minWidth: 0 }} onClick={() => download(f)}><bdi>{f.name}</bdi></Button>
                    <Typography variant="caption" color="text.secondary">
                        {[showKind ? f.kind_label : '', size(f.size), f.by, when(f.at)].filter(Boolean).join(' · ')}
                    </Typography>
                    <Tooltip title="הורדה"><IconButton size="small" onClick={() => download(f)}><DownloadIcon fontSize="small" /></IconButton></Tooltip>
                    {(canRemove ? canRemove(f) : f.can_remove) && <Tooltip title="הסרה"><IconButton size="small" onClick={() => remove(f)}><DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            ))}
        </Box>
    );
};

export const UploadButton: React.FC<{ label: string; accept: string; upload: (file: File) => Promise<unknown>; testId?: string }> = ({ label, accept, upload, testId }) => {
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
            <Button size="small" variant="outlined" color="inherit" startIcon={<AttachFileIcon />} disabled={busy} onClick={() => ref.current?.click()} data-testid={testId}>{label}</Button>
        </>
    );
};
