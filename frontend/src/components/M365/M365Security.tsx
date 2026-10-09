/**
 * Security: 2FA coverage (protected / registered but not enforced / missing), admins and their 2FA, security defaults
 * and Conditional Access that requires MFA, users without 2FA. One tenant → full view; all tenants → a table.
 * Status colors (good / warning / critical) always come with their label.
 */
import React, { useEffect, useState } from 'react';
import { Alert, Box, Chip, Paper, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography } from '@mui/material';
import { useNavigate } from 'react-router-dom';
import { api } from '../../api/client';
import type { M365SecurityRow, M365UserRow } from '../../types/m365';
import { apiErrorText } from '../../utils/passwords';
import { MfaChip } from './m365Common';
import { COLORS, ago } from './m365Util';


export const MfaBar: React.FC<{ protectedN: number; registered: number; missing: number; unknown?: number }> = ({ protectedN, registered, missing, unknown = 0 }) => {
    const total = protectedN + registered + missing + unknown;
    if (!total) return <Typography variant="caption" color="text.secondary">אין נתונים</Typography>;
    const parts: [number, string, string][] = [[protectedN, COLORS.good, '2FA פעיל'], [registered, COLORS.warn, 'רשום — לא נאכף'],
        [missing, COLORS.bad, 'ללא 2FA'], [unknown, COLORS.none, 'לא ידוע']];
    return (
        <Box>
            <Box sx={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden', gap: '2px', bgcolor: 'background.paper' }} role="img"
                aria-label={parts.filter(p => p[0]).map(p => `${p[2]}: ${p[0]}`).join(', ')}>
                {parts.filter(p => p[0]).map(([n, c, l]) => <Tooltip key={l} title={`${l}: ${n}`}><Box sx={{ flex: n, bgcolor: c }} /></Tooltip>)}
            </Box>
            <Box sx={{ display: 'flex', gap: 1.5, mt: 0.5, flexWrap: 'wrap' }}>
                {parts.filter(p => p[0]).map(([n, c, l]) => (
                    <Box key={l} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                        <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: c }} /><Typography variant="caption">{l} {n}</Typography>
                    </Box>
                ))}
            </Box>
        </Box>
    );
};

const People: React.FC<{ rows: M365UserRow[]; empty: string; roles?: boolean }> = ({ rows, empty, roles }) => (
    rows.length ? (
        <Table size="small">
            <TableHead><TableRow><TableCell>שם</TableCell>{roles && <TableCell>תפקידים</TableCell>}<TableCell>2FA</TableCell><TableCell>פעילות אחרונה</TableCell></TableRow></TableHead>
            <TableBody>
                {rows.map(u => (
                    <TableRow key={u.id}>
                        <TableCell><Typography variant="body2" fontWeight={600}>{u.name}</Typography><Typography variant="caption" color="text.secondary" dir="ltr">{u.upn}</Typography></TableCell>
                        {roles && <TableCell>{u.admin_roles.join(', ')}</TableCell>}
                        <TableCell><MfaChip mfa={u.mfa} /></TableCell>
                        <TableCell>{u.last_seen ? ago(u.last_seen) : '—'}</TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    ) : <Typography variant="body2" color="text.secondary">{empty}</Typography>
);

const Flag: React.FC<{ ok: boolean | null | undefined; yes: string; no: string; unknown?: string }> = ({ ok, yes, no, unknown = 'לא ידוע' }) => (
    <Chip size="small" label={ok == null ? unknown : ok ? yes : no} color={ok == null ? 'default' : ok ? 'success' : 'warning'} variant={ok ? 'filled' : 'outlined'} />
);

export const M365Security: React.FC<{ tenant?: number }> = ({ tenant }) => {
    const navigate = useNavigate();
    const [rows, setRows] = useState<M365SecurityRow[] | null>(null);
    const [error, setError] = useState('');
    useEffect(() => { api.m365Security(tenant).then(setRows).catch(e => setError(apiErrorText(e, 'שגיאה'))); }, [tenant]);
    if (error) return <Alert severity="error">{error}</Alert>;
    if (!rows) return null;
    if (!tenant) {
        return (
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'auto' }}>
                <Table size="small" data-testid="m365-security">
                    <TableHead><TableRow>
                        <TableCell>חברה</TableCell><TableCell sx={{ minWidth: 260 }}>2FA של המשתמשים</TableCell><TableCell>מנהלים ללא 2FA</TableCell>
                        <TableCell>Security defaults</TableCell><TableCell>גישה מותנית עם MFA</TableCell><TableCell>לא פעילים 30 יום</TableCell>
                    </TableRow></TableHead>
                    <TableBody>
                        {rows.map(r => {
                            const s = r.summary;
                            const missing = s.mfa_missing || 0, prot = s.mfa_protected || 0;
                            return (
                                <TableRow key={r.tenant_ref} hover sx={{ cursor: 'pointer' }} onClick={() => navigate(`/m365/companies/${r.company_id}?tab=security`)}>
                                    <TableCell>{r.company}</TableCell>
                                    <TableCell>{s.mfa_known ? <MfaBar protectedN={prot} registered={Math.max(0, (s.enabled || 0) - prot - missing - (s.mfa_unknown || 0))} missing={missing} unknown={s.mfa_unknown || 0} /> : 'לא ידוע'}</TableCell>
                                    <TableCell>{s.admins_no_mfa ? <Chip size="small" color="error" label={s.admins_no_mfa} /> : 0}</TableCell>
                                    <TableCell><Flag ok={r.security.security_defaults} yes="פעיל" no="כבוי" /></TableCell>
                                    <TableCell><Flag ok={r.capabilities.ca ? !!r.security.ca_mfa_all : null} yes="כן" no="לא" unknown="אין P1 / הרשאה" /></TableCell>
                                    <TableCell>{s.inactive_30 ?? '—'}</TableCell>
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </Paper>
        );
    }
    const r = rows[0];
    if (!r) return <Alert severity="info">אין נתונים — הם מגיעים בסנכרון.</Alert>;
    const s = r.summary;
    const missing = s.mfa_missing || 0, prot = s.mfa_protected || 0;
    const enforced = r.security.security_defaults || r.security.ca_mfa_all;
    return (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>אימות דו-שלבי</Typography>
                {s.mfa_known ? <MfaBar protectedN={prot} registered={Math.max(0, (s.enabled || 0) - prot - missing - (s.mfa_unknown || 0))} missing={missing} unknown={s.mfa_unknown || 0} />
                    : <Alert severity="info">אין נתוני 2FA — חסרות הרשאות AuditLog.Read.All / UserAuthenticationMethod.Read.All</Alert>}
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 2 }}>
                    <Typography variant="body2">Security defaults:</Typography><Flag ok={r.security.security_defaults} yes="פעיל" no="כבוי" />
                    <Typography variant="body2">גישה מותנית עם MFA לכולם:</Typography><Flag ok={r.capabilities.ca ? !!r.security.ca_mfa_all : null} yes="כן" no="לא" unknown="אין Entra ID P1" />
                </Box>
                {!enforced && s.mfa_known && <Alert severity="warning" sx={{ mt: 1.5 }}>אין מדיניות שמחייבת 2FA בכל הכניסות: משתמשים שרשמו שיטה לא בהכרח נדרשים להשתמש בה. מומלץ להפעיל Security defaults או מדיניות גישה מותנית.</Alert>}
                {(r.security.ca_policies || []).length > 0 && (
                    <Table size="small" sx={{ mt: 1.5 }}>
                        <TableHead><TableRow><TableCell>מדיניות גישה מותנית</TableCell><TableCell>מצב</TableCell><TableCell>MFA</TableCell><TableCell>כל המשתמשים</TableCell></TableRow></TableHead>
                        <TableBody>{(r.security.ca_policies || []).map(p => (
                            <TableRow key={p.name}><TableCell>{p.name}</TableCell><TableCell>{p.state === 'enabled' ? 'פעיל' : p.state === 'disabled' ? 'כבוי' : 'דיווח בלבד'}</TableCell>
                                <TableCell>{p.mfa ? 'כן' : '—'}</TableCell><TableCell>{p.all_users ? 'כן' : '—'}</TableCell></TableRow>
                        ))}</TableBody>
                    </Table>
                )}
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>בעלי הרשאות ניהול ({r.admins.length})</Typography>
                {s.admins_no_mfa ? <Alert severity="error" sx={{ mb: 1 }}>{s.admins_no_mfa} מנהלים בלי 2FA — הסיכון הגבוה ביותר בטננט</Alert> : null}
                <People rows={r.admins} empty="לא נמצאו מנהלים (חסרה הרשאת Directory.Read.All?)" roles />
            </Paper>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, gridColumn: { lg: '1 / -1' } }}>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>משתמשים ללא 2FA ({r.no_mfa.length})</Typography>
                <People rows={r.no_mfa} empty="לכל המשתמשים הפעילים יש 2FA 👍" />
            </Paper>
        </Box>
    );
};
