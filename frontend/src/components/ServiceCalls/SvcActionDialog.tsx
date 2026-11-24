/**
 * The one dialog of a ticket action (owner 2026-11-24, «Service Calls v3» handoff §4): «המתנה», «סגירת הקריאה», «העברה לעמית»,
 * «שיבוץ ל…», «שחרור הקריאה», «דחיית ההעברה» — instead of the forms that opened under the buttons and the browser's prompt / confirm.
 * Only the look: every action still goes through the same API call and the same server checks.
 * `PeoplePicker` — the people of «העברה לעמית» / «שיבוץ ל…» as radio rows with the presence line (who is at work first).
 */
import React, { useEffect, useState } from 'react';
import { Box, Button, ButtonBase, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Radio, Typography } from '@mui/material';
import { api } from '../../api/client';
import { SVC } from './svcStyle';

export const SvcActionDialog: React.FC<{
    open: boolean; title: string; docno?: string; description?: React.ReactNode; confirm: string; tone?: 'primary' | 'success' | 'warning';
    disabled?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void; testid?: string; children?: React.ReactNode;
}> = ({ open, title, docno, description, confirm, tone = 'primary', disabled, busy, onConfirm, onClose, testid, children }) => (
    <Dialog open={open} onClose={busy ? undefined : onClose} fullWidth maxWidth={false} slotProps={{ paper: { sx: { maxWidth: 460, borderRadius: '12px' } } }} data-testid={testid}>
        <DialogTitle sx={{ display: 'flex', alignItems: 'baseline', gap: 1, pb: 0.5 }}>
            <Typography component="span" sx={{ fontSize: 17, fontWeight: 600, flex: 1 }}>{title}</Typography>
            {docno && <Typography component="span" sx={{ fontFamily: SVC.mono, fontSize: 12.5, color: 'text.secondary' }}><bdi dir="ltr">{docno}</bdi></Typography>}
        </DialogTitle>
        <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '4px !important' }}>
            {description && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>{description}</Typography>}
            {children}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
            <Button color="inherit" onClick={onClose} disabled={busy}>ביטול</Button>
            <Button variant="contained" color={tone} disabled={disabled || busy} onClick={onConfirm} data-testid={testid ? `${testid}-ok` : undefined}>
                {busy ? <CircularProgress size={18} color="inherit" /> : confirm}
            </Button>
        </DialogActions>
    </Dialog>
);

type Person = { id: string; name: string; username: string };

/** the people with what each one chose in «הנוכחות שלי» — on the shift first (the server's lists, read when the dialog opens) */
export const PeoplePicker: React.FC<{ value: string; onChange: (id: string) => void; exclude?: string | null }> = ({ value, onChange, exclude }) => {
    const [people, setPeople] = useState<Person[] | null>(null);
    const [here, setHere] = useState<Record<string, string>>({});
    useEffect(() => {
        let alive = true;
        api.svcPeople().then(x => { if (alive) setPeople(x); }).catch(() => { if (alive) setPeople([]); });
        api.svcPresence().then(r => {
            if (alive) setHere(Object.fromEntries(r.team.filter(p => p.on_shift).map(p => [p.user_id, [p.status_label, p.place_label].filter(Boolean).join(' · ')])));
        }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    if (!people) return <Box textAlign="center" py={2}><CircularProgress size={22} /></Box>;
    const list = people.filter(p => p.username !== exclude).sort((a, b) => Number(!here[a.id]) - Number(!here[b.id]) || a.name.localeCompare(b.name, 'he'));
    if (!list.length) return <Typography variant="body2" color="text.secondary">לא נמצאו אנשים לבחירה.</Typography>;
    return (
        <Box role="radiogroup" sx={{ border: 1, borderColor: SVC.border, borderRadius: '10px', maxHeight: 240, overflowY: 'auto' }} data-testid="svc-people">
            {list.map((p, i) => (
                <ButtonBase key={p.id} role="radio" aria-checked={value === p.id} onClick={() => onChange(p.id)}
                    sx={{ display: 'flex', width: '100%', justifyContent: 'flex-start', textAlign: 'start', gap: 1, px: 1, py: 0.75, borderTop: i ? 1 : 0, borderColor: SVC.rowLine,
                        bgcolor: value === p.id ? SVC.sky : 'transparent', '&:hover': { bgcolor: value === p.id ? SVC.sky : SVC.elevated } }}>
                    <Radio size="small" checked={value === p.id} tabIndex={-1} sx={{ p: 0.5 }} />
                    <Box sx={{ minWidth: 0 }}>
                        <Typography sx={{ fontSize: 14 }}>{p.name}</Typography>
                        <Typography sx={{ fontSize: 12, color: here[p.id] ? 'success.dark' : 'text.disabled' }}>{here[p.id] || 'לא בעבודה עכשיו'}</Typography>
                    </Box>
                </ButtonBase>
            ))}
        </Box>
    );
};
