/**
 * Next to «רענון מ-Priority» (owner 2026-12-04): «העתקת קישור לקריאה» and «תזכורת ביומן Outlook».
 * The portal never writes to anybody's calendar (Microsoft 365 is read-only for the portal): the reminder is either Outlook on the web's
 * own «new event» form, filled in (the person presses «שמירה» there), or an .ics file that Outlook on the computer opens as a new event
 * with an alarm. The description carries the link to the ticket and its content (customer, contact, phone, subject, the text).
 */
import React, { useState } from 'react';
import {
    Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, TextField, Tooltip, Typography,
} from '@mui/material';
import { EventAvailable as CalendarIcon, Link as LinkIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import type { SvcTicketCard } from '../../types/serviceCalls';
import { buildIcs, outlookWebLink, reminderStart, ticketLink, ticketSummary } from './svcTicketShareUtil';

const ICON = { width: 32, height: 32 } as const;

export const CopyTicketLink: React.FC<{ docno: string; icon?: boolean }> = ({ docno, icon }) => {
    const { enqueueSnackbar } = useSnackbar();
    const copy = async () => {
        const url = ticketLink(docno);
        try {
            await navigator.clipboard.writeText(url);
            enqueueSnackbar('הקישור לקריאה הועתק', { variant: 'success' });
        } catch {
            window.prompt('העתיקו את הקישור:', url);     // a page without clipboard access (http / an old browser)
        }
    };
    return icon
        ? <Tooltip title="העתקת קישור לקריאה"><IconButton aria-label="העתקת קישור לקריאה" onClick={copy} data-testid="svc-copy-link" sx={ICON}><LinkIcon sx={{ fontSize: 19 }} /></IconButton></Tooltip>
        : <Button size="small" variant="outlined" color="inherit" startIcon={<LinkIcon sx={{ fontSize: 16 }} />} onClick={copy} data-testid="svc-copy-link"
            sx={{ height: 30, color: 'text.secondary' }}>העתקת קישור</Button>;
};

const DURATIONS: [number, string][] = [[15, '15 דקות'], [30, 'חצי שעה'], [60, 'שעה'], [120, 'שעתיים']];
const ALARMS: [number, string][] = [[0, 'בזמן האירוע'], [5, '5 דקות לפני'], [15, '15 דקות לפני'], [30, 'חצי שעה לפני'], [60, 'שעה לפני']];

/** «2026-12-05T09:00» for <input type="datetime-local"> — the browser's local time */
const localValue = (d: Date) => {
    const p = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};

export const CalendarReminder: React.FC<{ t: SvcTicketCard; icon?: boolean }> = ({ t, icon }) => {
    const [open, setOpen] = useState(false);
    const [when, setWhen] = useState('');
    const [minutes, setMinutes] = useState(30);
    const [alarm, setAlarm] = useState(15);
    const [title, setTitle] = useState('');
    const start = () => { setWhen(localValue(reminderStart(new Date()))); setTitle(`${t.docno} — ${t.details || 'קריאת שירות'}`); setMinutes(30); setAlarm(15); setOpen(true); };
    const at = when ? new Date(when) : null;
    const valid = !!at && !Number.isNaN(at.getTime()) && !!title.trim();
    const ev = () => ({ start: at as Date, minutes, alarm, title: title.trim(), docno: t.docno, text: ticketSummary(t), url: ticketLink(t.docno) });
    const web = () => { window.open(outlookWebLink(ev()), '_blank', 'noopener'); setOpen(false); };
    const file = () => {
        const blob = new Blob([buildIcs(ev())], { type: 'text/calendar;charset=utf-8' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `${t.docno}.ics`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        setOpen(false);
    };
    return (
        <>
            {icon
                ? <Tooltip title="תזכורת ביומן Outlook"><IconButton aria-label="תזכורת ביומן Outlook" onClick={start} data-testid="svc-calendar" sx={ICON}><CalendarIcon sx={{ fontSize: 19 }} /></IconButton></Tooltip>
                : <Button size="small" variant="outlined" color="inherit" startIcon={<CalendarIcon sx={{ fontSize: 16 }} />} onClick={start} data-testid="svc-calendar"
                    sx={{ height: 30, color: 'text.secondary' }}>תזכורת ביומן</Button>}
            {open && <Dialog open onClose={() => setOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>תזכורת ביומן Outlook — <bdi dir="ltr">{t.docno}</bdi></DialogTitle>
                <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, pt: '8px !important' }} data-testid="svc-calendar-dialog">
                    <TextField size="small" label="כותרת" value={title} onChange={e => setTitle(e.target.value)} inputProps={{ maxLength: 200, 'data-testid': 'svc-calendar-title' }} />
                    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                        <TextField size="small" type="datetime-local" label="מתי" value={when} onChange={e => setWhen(e.target.value)} InputLabelProps={{ shrink: true }}
                            sx={{ flex: '1 1 200px' }} inputProps={{ 'data-testid': 'svc-calendar-when' }} />
                        <TextField select size="small" label="משך" value={minutes} onChange={e => setMinutes(Number(e.target.value))} sx={{ flex: '1 1 120px' }}>
                            {DURATIONS.map(([v, l]) => <MenuItem key={v} value={v}>{l}</MenuItem>)}
                        </TextField>
                        <TextField select size="small" label="התראה" value={alarm} onChange={e => setAlarm(Number(e.target.value))} sx={{ flex: '1 1 140px' }}
                            helperText="ב-Outlook במחשב; ב-Outlook באינטרנט — ההתראה הרגילה שלך">
                            {ALARMS.map(([v, l]) => <MenuItem key={v} value={v}>{l}</MenuItem>)}
                        </TextField>
                    </Box>
                    <Box>
                        <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mb: 0.5 }}>בתיאור האירוע:</Typography>
                        <Box sx={{ whiteSpace: 'pre-wrap', fontSize: 13, bgcolor: 'action.hover', borderRadius: 1.5, p: 1.25, maxHeight: 220, overflowY: 'auto' }} data-testid="svc-calendar-text">
                            {`${ticketLink(t.docno)}\n\n${ticketSummary(t)}`}
                        </Box>
                    </Box>
                    <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                        «Outlook באינטרנט» פותח טופס אירוע חדש ממולא — לוחצים שם «שמירה». «Outlook במחשב» מוריד קובץ ‎.ics — Outlook במחשב פותח אותו כאירוע עם ההתראה, לוחצים «שמירה וסגירה».
                        הפורטל לא כותב ליומן בעצמו.</Typography>
                    <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }} data-testid="svc-calendar-tip">
                        כדי שהקובץ ייפתח ישר ב-Outlook בלי לחפש אותו בהורדות: פעם אחת, אחרי ההורדה ב-Chrome / Edge — לחיצה ימנית על הקובץ ברשימת ההורדות (ב-Edge: «…») ← «תמיד לפתוח קבצים מסוג זה».</Typography>
                </DialogContent>
                <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
                    <Button onClick={() => setOpen(false)} color="inherit">ביטול</Button>
                    <Button variant="outlined" disabled={!valid} onClick={file} data-testid="svc-calendar-ics">Outlook במחשב (‎.ics)</Button>
                    <Button variant="contained" disabled={!valid} onClick={web} data-testid="svc-calendar-web">Outlook באינטרנט</Button>
                </DialogActions>
            </Dialog>}
        </>
    );
};
