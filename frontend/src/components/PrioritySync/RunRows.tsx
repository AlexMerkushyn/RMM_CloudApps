/** What one sync run did (or a «בדיקה» would do) per employee — used in «ניהול» and on the employees page. */
import React from 'react';
import { Alert, Box, Chip, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import type { PsRun, PsRunRow } from '../../types/prioritySync';
import { ACTION } from './psLabels';

const show = (v: unknown) => (v === true ? 'כן' : v === false ? 'לא' : v == null || v === '' ? '∅' : String(v));

const Changes: React.FC<{ r: PsRunRow; labels: Record<string, string> }> = ({ r, labels }) => {
    const items: React.ReactNode[] = [];
    Object.entries(r.push || {}).forEach(([col, [o, n]]) => items.push(
        <div key={`p${col}`}><b>→ Priority</b> {labels[col] || col}: <bdi>{show(o)}</bdi> ← <bdi>{show(n)}</bdi></div>));
    Object.entries(r.pull || {}).forEach(([col, [o, n]]) => items.push(
        <div key={`l${col}`}><b>← פורטל</b> {labels[col] || col}: <bdi>{show(o)}</bdi> ← <bdi>{show(n)}</bdi></div>));
    if (r.status) items.push(<div key="st"><b>סטטוס</b>: {r.status === 'left' ? 'לא פעיל (כמו ב-Priority)' : 'חזר לפעיל (כמו ב-Priority)'}</div>);
    Object.entries(r.conflicts || {}).forEach(([col, c]) => items.push(
        <div key={`c${col}`} style={{ color: '#b45309' }}><b>⚠ סתירה</b> {labels[col] || col}: {c.why}</div>));
    return <Box sx={{ fontSize: 12, lineHeight: 1.6 }}>{items.length ? items : '—'}</Box>;
};

export const RunRows: React.FC<{ run: PsRun; labels?: Record<string, string>; onlyChanges?: boolean }> = ({ run, labels = {}, onlyChanges = true }) => {
    const rows = (run.rows || []).filter(r => !onlyChanges || !['unchanged', 'none'].includes(r.action));
    const c = run.counts || {};
    return (
        <Box data-testid="ps-run-rows">
            {run.error && <Alert severity="error" sx={{ mb: 1 }}>{run.error}</Alert>}
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                {run.dry_run && <Chip size="small" color="info" label="בדיקה — לא בוצע שינוי" />}
                <Chip size="small" label={`נשלחו ל-Priority: ${c.pushed || 0}`} />
                <Chip size="small" label={`עודכנו בפורטל: ${c.pulled || 0}`} />
                <Chip size="small" label={`אנשי קשר חדשים: ${c.created_priority || 0}`} />
                <Chip size="small" label={`עובדים חדשים: ${c.created_portal || 0}`} />
                <Chip size="small" label={`סטטוס: ${c.status || 0}`} />
                {!!c.missing && <Chip size="small" color="warning" label={`נמחקו ב-Priority: ${c.missing}`} />}
                {!!c.awaiting && <Chip size="small" color="warning" variant="outlined" label={`ממתינים לשליחה ל-Priority: ${c.awaiting}`} />}
                {!!c.errors && <Chip size="small" color="error" label={`שגיאות: ${c.errors}`} />}
                {!!c.lost && <Chip size="small" color="warning" label={`מידע שלא נשלח ל-Priority יוחלף: ${c.lost} עובדים`} />}
                {!!c.kept && <Chip size="small" variant="outlined" label={`שינויים שלא נשלחו נשארו בפורטל: ${c.kept}`} />}
            </Box>
            {!!c.lost && <Alert severity="warning" sx={{ mb: 1 }} data-testid="ps-run-lost">
                ב-{c.lost} עובדים יש בפורטל מידע שעוד לא נשלח ל-Priority (מסומן «יוחלף»). {run.dry_run ? '«סנכרן עכשיו מ-Priority» יחליף אותו בנתוני Priority. כדי לשמור אותו — קודם «סנכרון ... ל-Priority» בדף «עובדים».' : 'הוא הוחלף בנתוני Priority.'}
            </Alert>}
            {rows.length === 0 ? <Typography variant="body2" color="text.secondary">אין שינויים</Typography> : (
                <Box sx={{ maxHeight: 460, overflow: 'auto' }}>
                    <Table size="small" stickyHeader>
                        <TableHead><TableRow><TableCell>עובד</TableCell><TableCell>פעולה</TableCell><TableCell>שינויים</TableCell><TableCell>הערות</TableCell></TableRow></TableHead>
                        <TableBody>{rows.map((r, i) => (
                            <TableRow key={i}>
                                <TableCell sx={{ fontWeight: 600 }}>{r.name}</TableCell>
                                <TableCell><Chip size="small" label={ACTION[r.action]?.label || r.action} color={ACTION[r.action]?.color} variant="outlined" /></TableCell>
                                <TableCell>{r.action === 'fields' ? r.warnings.join(', ') : <Changes r={r} labels={labels} />}</TableCell>
                                <TableCell sx={{ fontSize: 12, color: r.error ? 'error.main' : 'text.secondary' }}>{r.error || (r.action !== 'fields' && r.warnings.join(' · '))}</TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                </Box>
            )}
        </Box>
    );
};
