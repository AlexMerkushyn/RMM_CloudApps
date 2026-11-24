/** A ticket's state as a chip — one colour per state (svcStyle.STATE_STYLE). Hovering explains the state in one short line (owner 2026-11-23;
 *  shortened 2026-11-24, «Service Calls v3»). */
import React from 'react';
import { Box, Tooltip } from '@mui/material';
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
