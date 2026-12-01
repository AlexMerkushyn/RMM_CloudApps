/** A ticket's state as a chip — one colour per state (svcStyle.STATE_STYLE). Hovering explains the state in one short line (owner 2026-11-23;
 *  shortened 2026-11-24, «Service Calls v3»). */
import React from 'react';
import { Box, Tooltip } from '@mui/material';
import type { SvcWaitReturned } from '../../types/serviceCalls';
import { STATE_STYLE } from './svcStyle';

/** what each portal state means — the help article «קריאות שירות: מבט כללי», «מה כל מצב אומר» */
const STATE_HINT: Record<string, string> = {
    unassigned: 'אף אחד עוד לא לקח את הקריאה — «קח אליי» לוקח אותה',
    assigned: 'יש לקריאה מטפל בפורטל, הטיפול עוד לא התחיל',
    in_progress: 'עובדים על הקריאה עכשיו — אחרי «תחילת טיפול»',
    waiting: 'מחכים למשהו — ללקוח, לחלק, למועד מוסכם; הסיבה כתובה בכרטיס',
    onsite: 'נדרשת הגעה לאתר הלקוח — מצב של הפורטל בלבד',
    quote: 'ממתינה להצעת מחיר — מצב של הפורטל בלבד',
    lab: 'המכשיר במעבדה — מצב של הפורטל בלבד',
    closed: 'הטיפול הסתיים ונסגר בפורטל',
    final: 'Priority סגר את הקריאה סופית',
    cancelled: 'הקריאה בוטלה ב-Priority',
};

/** the hint of a state in one line: «<label> — <what it means>» */
const hintOf = (state: string, label?: string) => (STATE_HINT[state] ? `${label ? `${label} — ` : ''}${STATE_HINT[state]}` : (label || ''));

/** wraps anything that names a state (e.g. a tab of the queue) in the state's explanation */
export const StateTip: React.FC<{ state: string; label?: string; children: React.ReactElement }> = ({ state, label, children }) => (
    <Tooltip describeChild title={hintOf(state, label)}>{children}</Tooltip>
);

export const StateChip: React.FC<{ state: string; label: string; size?: 'small' | 'medium' }> = ({ state, label, size = 'small' }) => {
    const s = STATE_STYLE[state] || STATE_STYLE.waiting;
    return (
        <Tooltip describeChild title={STATE_HINT[state] || label}>
            <Box component="span" data-state={state} sx={{
                display: 'inline-flex', alignItems: 'center', height: size === 'small' ? 22 : 26, px: 1, borderRadius: '6px', whiteSpace: 'nowrap',
                bgcolor: s.bg, color: s.fg, fontSize: size === 'small' ? 12 : 13, fontWeight: 500, lineHeight: 1,
            }}>{label}</Box>
        </Tooltip>
    );
};

/** «הייתה בהמתנה» (owner 2026-12-01): the portal returned the ticket from «ממתינה» to the pool — the reason, since when, who had it */
export const WaitReturnedMark: React.FC<{ mark?: SvcWaitReturned | null; compact?: boolean }> = ({ mark, compact }) => {
    if (!mark) return null;
    const when = (v: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');
    const title = [`חזרה לתור מ«ממתינה» אחרי יותר מ-${mark.hours} שעות בהמתנה`, mark.reason_label && `סיבה: ${mark.reason_label}`,
        mark.since && `ממתינה מ-${when(mark.since)}`, mark.until && `עד ${when(mark.until)}`, mark.owner && `הייתה אצל ${mark.owner}`].filter(Boolean).join(' · ');
    return (
        <Tooltip describeChild title={title}>
            <Box component="span" data-testid="svc-wait-returned" sx={{
                display: 'inline-flex', alignItems: 'center', height: compact ? 18 : 22, px: 0.75, borderRadius: '6px', whiteSpace: 'nowrap', maxWidth: '100%',
                bgcolor: '#FFF3E0', color: '#A0522D', border: '1px solid #FFCC80', fontSize: compact ? 11 : 12, fontWeight: 600, lineHeight: 1,
            }}>הייתה בהמתנה</Box>
        </Tooltip>
    );
};
