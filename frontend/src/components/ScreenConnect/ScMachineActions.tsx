/**
 * One click on a computer's ScreenConnect icon (owner 2026-11-28 — the employees table «מחשבים», the ticket's contact line and
 * «קשור» → «ציוד»): a small window with the two things a technician wants — «התחברות» (the ScreenConnect Join link of the
 * session; the technician signs in to ScreenConnect with his own account, the portal never gives access) and «פתיחה בדף
 * «מחשבים»» (the company's «מחשבים» tab with this computer's details open, `?machine=<session id>`).
 * `children`: more actions of the caller (e.g. «שיוך מחשבים…» on the employees page).
 */
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material';
import { DesktopWindows as PcIcon, Launch as OpenIcon, ScreenShare as JoinIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { SC_COLOR } from './scUtil';

export interface ScMachineRef { session_id: string; name: string | null; status?: string | null; removed?: boolean }

const STATUS_LABEL: Record<string, string> = { online: 'מחובר', offline: 'לא מחובר', never: 'לא התחבר מעולם' };

export const ScMachineActions: React.FC<{ machine: ScMachineRef | null; companyId: string | null | undefined; onClose: () => void;
    children?: React.ReactNode }> = ({ machine, companyId, onClose, children }) => {
    const navigate = useNavigate();
    const [links, setLinks] = useState<{ open?: string; join?: string } | null>(null);
    const [err, setErr] = useState('');
    const sid = machine?.session_id;
    useEffect(() => {
        if (!sid) return undefined;
        let alive = true;
        api.scMachine(sid).then(m => { if (alive) { setLinks(m.links || {}); setErr(''); } })
            .catch(e => { if (alive) { setLinks({}); setErr(apiErrorText(e, 'לא ניתן לטעון את המחשב')); } });
        return () => { alive = false; setLinks(null); setErr(''); };
    }, [sid]);
    if (!machine) return null;
    const removed = !!machine.removed;
    return (
        <Dialog open onClose={onClose} maxWidth="xs" fullWidth data-testid="sc-actions">
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <PcIcon sx={{ color: removed ? '#cbd5e1' : SC_COLOR[machine.status || ''] || '#94a3b8' }} />
                <Box sx={{ minWidth: 0 }}>
                    <Typography fontWeight={700} noWrap><bdi>{machine.name || '—'}</bdi></Typography>
                    <Typography variant="caption" color="text.secondary">{removed ? 'הוסר מ-ScreenConnect' : STATUS_LABEL[machine.status || ''] || ''}</Typography>
                </Box>
            </DialogTitle>
            <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.25, pt: '4px !important' }}>
                {err && <Alert severity="error">{err}</Alert>}
                {!links && !err && <Box textAlign="center" py={1}><CircularProgress size={22} /></Box>}
                {links && (links.join
                    ? <Button variant="contained" startIcon={<JoinIcon />} href={links.join} target="_blank" rel="noopener noreferrer" onClick={onClose}
                        disabled={removed} data-testid="sc-actions-join">התחברות</Button>
                    : !err && <Alert severity="info">כתובת שרת ScreenConnect לא הוגדרה — אין קישור להתחברות.</Alert>)}
                <Button variant="outlined" startIcon={<OpenIcon />} disabled={!companyId} data-testid="sc-actions-open"
                    onClick={() => { onClose(); navigate(`/portfolio/${companyId}/computers?machine=${encodeURIComponent(machine.session_id)}`); }}>
                    פתיחה בדף «מחשבים»
                </Button>
                {children}
            </DialogContent>
            <DialogActions><Button onClick={onClose}>סגירה</Button></DialogActions>
        </Dialog>
    );
};
