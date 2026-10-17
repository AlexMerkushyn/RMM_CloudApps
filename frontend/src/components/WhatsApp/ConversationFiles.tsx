/**
 * The files of one bot conversation (owner 2026-10-17): images as a preview (click — full size), every file can be
 * downloaded while its content is kept; a file whose content was removed by «ניקוי קבצים» shows its name / size only.
 * `load` fetches one file as an object URL (api.waFileUrl / api.wrFileUrl — through the authenticated API client).
 */
import React, { useEffect, useState } from 'react';
import { Box, Chip, IconButton, Tooltip, Typography } from '@mui/material';
import { Download as DownloadIcon, InsertDriveFile as FileIcon } from '@mui/icons-material';

export interface ConvFile { id: string; filename: string; mime: string | null; size: number | null; status: string; has_data: boolean; created_at: string | null;
    sender?: string | null; caption?: string | null; error?: string | null }

const Thumb: React.FC<{ f: ConvFile; load: (id: string) => Promise<string> }> = ({ f, load }) => {
    const [url, setUrl] = useState<string | null>(null);
    useEffect(() => {
        let u: string | null = null;
        load(f.id).then(x => { u = x; setUrl(x); }).catch(() => setUrl(null));
        return () => { if (u) URL.revokeObjectURL(u); };
    }, [f.id, load]);
    return url ? <a href={url} target="_blank" rel="noreferrer"><img src={url} alt={f.filename} style={{ width: 104, height: 104, objectFit: 'cover', borderRadius: 8, display: 'block' }} /></a>
        : <Box sx={{ width: 104, height: 104, borderRadius: 2, bgcolor: 'action.hover' }} />;
};

export const ConversationFiles: React.FC<{ files: ConvFile[]; load: (id: string) => Promise<string>; status: Record<string, string>;
    senders?: Record<string, string> }> = ({ files, load, status, senders }) => {
    const download = async (f: ConvFile) => {
        const url = await load(f.id);
        const a = document.createElement('a');
        a.href = url; a.download = f.filename; a.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 2000);
    };
    if (!files.length) return null;
    const kept = files.filter(f => f.has_data).length;
    return (
        <Box data-testid="conv-files">
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>קבצים בשיחה ({files.length}{kept < files.length ? ` · ${kept} עם תוכן` : ''})</Typography>
            <Box sx={{ display: 'flex', gap: 1.25, flexWrap: 'wrap' }}>
                {files.map(f => {
                    const image = f.has_data && (f.mime || '').startsWith('image/');
                    return (
                        <Box key={f.id} sx={{ width: 120, display: 'flex', flexDirection: 'column', gap: 0.4 }} data-testid="conv-file">
                            {image ? <Thumb f={f} load={load} />
                                : <Box sx={{ width: 104, height: 104, borderRadius: 2, bgcolor: 'action.hover', display: 'grid', placeItems: 'center', opacity: f.has_data ? 1 : 0.5 }}>
                                    <FileIcon color="action" /></Box>}
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, minWidth: 0 }}>
                                <Tooltip title={f.filename}><Typography variant="caption" noWrap sx={{ flex: 1, minWidth: 0 }}><bdi>{f.filename}</bdi></Typography></Tooltip>
                                {f.has_data && <Tooltip title="הורדה"><IconButton size="small" sx={{ p: 0.25 }} onClick={() => download(f)} aria-label={`הורדת ${f.filename}`}>
                                    <DownloadIcon sx={{ fontSize: 16 }} /></IconButton></Tooltip>}
                            </Box>
                            <Typography variant="caption" color="text.secondary" sx={{ lineHeight: 1.2 }}>
                                {senders && f.sender ? `${senders[f.sender] || f.sender} · ` : ''}{f.size ? `${Math.max(1, Math.round(f.size / 1024))} KB` : ''}
                                {f.created_at ? ` · ${new Date(f.created_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}` : ''}
                            </Typography>
                            <Box><Chip size="small" sx={{ height: 20 }} label={f.has_data ? (status[f.status] || f.status) : 'התוכן נוקה'}
                                color={!f.has_data ? 'default' : ['sent', 'uploaded'].includes(f.status) ? 'success' : ['stored', 'archived'].includes(f.status) ? 'info' : 'warning'} /></Box>
                        </Box>
                    );
                })}
            </Box>
        </Box>
    );
};
