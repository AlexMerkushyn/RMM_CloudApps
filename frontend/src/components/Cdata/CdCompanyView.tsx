/**
 * «תיק לקוח» → «רישיונות» (portfolio.licenses): the company's Microsoft licences bought through C-Data — read-only here
 * (changes only on the C-Data page): bought vs in the tenant vs assigned (Microsoft 365, matched by product and purchase
 * day — reconcile.py), what free licences cost a month and when they can go down, the subscriptions with their terms,
 * what needs attention and the invoices.
 */
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
    Alert, Box, Button, Chip, Collapse, IconButton, Paper, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography,
} from '@mui/material';
import { ExpandLess, ExpandMore } from '@mui/icons-material';
import { api } from '../../api/client';
import type { CdCompanyView as View, CdReconcileSku } from '../../types/cdata';
import { HELP, KIND, money, periodLabel, show, useCdPerms } from './cdUtil';
import { EndChip, Help, StateChip, Stat } from './cdParts';
import { CdSubscriptionDrawer } from './CdSubscriptionDrawer';
import { ProductTip } from './CdProductTip';

const STATE: Record<CdReconcileSku['state'], { label: string; color: 'warning' | 'error' | 'success'; help: string }> = {
    unused: { label: 'רישיונות פנויים', color: 'warning', help: 'יש ב-tenant רישיונות שלא מוקצים לאף משתמש — אפשר להקטין בחידוש (או בחלון הביטול) ולחסוך' },
    over: { label: 'חסר', color: 'error', help: 'מוקצים יותר רישיונות ממה שיש ב-tenant — Microsoft עלולה לחסום משתמשים' },
    ok: { label: 'תואם', color: 'success', help: 'כל הרישיונות מוקצים' },
};

export const CdCompanyView: React.FC<{ companyId: string }> = ({ companyId }) => {
    const perms = useCdPerms();
    const [v, setV] = useState<View | null>(null);
    const [err, setErr] = useState('');
    const [open, setOpen] = useState<string | null>(null);
    const [sub, setSub] = useState<number | null>(null);
    const [reload, setReload] = useState(0);
    useEffect(() => { api.cdCompany(companyId).then(setV).catch(() => setErr('לא ניתן לטעון את הרישיונות')); }, [companyId, reload]);
    if (err) return <Alert severity="error">{err}</Alert>;
    if (!v) return null;
    if (!v.linked) return (
        <Alert severity="info" data-testid="cd-company-unlinked">
            החברה לא משויכת ללקוח ב-C-Data. {perms.settingsWrite || perms.view ? <>שייכו אותה בדף <Link to="/cdata/customers">C-Data ← לקוחות</Link>.</> : 'מי שמנהל את C-Data יכול לשייך אותה.'}
        </Alert>
    );
    const subs = v.subscriptions || [];
    const lic = subs.filter(s => s.kind === 'licence' && s.state === 'Active');
    const rec = v.reconcile;
    const cur = lic.find(s => s.currency)?.currency || 'USD';
    const monthly = lic.reduce((n, s) => n + (s.unit_price || 0) * (s.quantity || 0), 0);
    const credit = v.credit || {};
    const free = (rec?.skus || []).reduce((n, g) => n + Math.max(0, g.free || 0), 0);
    return (
        <Box data-testid="cd-company">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                <Typography variant="h6" fontWeight={700} dir="auto">{v.name}</Typography>
                <Typography variant="body2" color="text.secondary">לקוח {v.account_id} ב-C-Data{v.tenant_id ? ` · tenant ${v.tenant_id}` : ''}</Typography>
                <Box sx={{ flex: 1 }} />
                {perms.view && <Button component={Link} to="/cdata/subscriptions" size="small">לדף C-Data</Button>}
            </Box>
            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                <Stat label="רישיונות" value={lic.reduce((n, s) => n + (s.quantity || 0), 0)} sub={`${lic.length} מנויים`} help="סכום הכמויות במנויי הרישיונות הפעילים" />
                <Stat label="בחודש" value={money(monthly, cur, 0)} help="מחיר ללקוח × כמות (הערכה לפי העותק)" />
                <Stat label="פנויים ב-tenant" value={rec?.m365 ? free : '—'} tone={free ? 'warning.dark' : undefined}
                    help={rec?.m365 ? 'רישיונות שנקנו ולא מוקצים לאף משתמש ב-Microsoft 365' : 'צריך חיבור Microsoft 365 של החברה (תיק לקוח ← Microsoft 365) כדי להשוות'} />
                <Stat label="אשראי" value={credit.HasCreditLimit ? money(credit.RemainingCreditLimit, credit.Currency, 0) : 'בלי מסגרת'}
                    sub={credit.HasCreditLimit ? `מתוך ${money(credit.Limit, credit.Currency, 0)}` : undefined} help={HELP.creditLimit} />
            </Box>
            {(v.alerts || []).map(a => <Alert key={a.key} severity={a.severity === 'error' ? 'error' : 'warning'} sx={{ mb: 1 }}><b>{a.title}</b> — {a.text}</Alert>)}

            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1 }}><Typography variant="h6" fontWeight={700}>נקנה מול בשימוש</Typography><Help text={HELP.reconcile} /></Box>
                {!rec?.m365 && <Alert severity="info">לחברה אין חיבור Microsoft 365 — אין עם מה להשוות. אפשר לחבר בלשונית «Microsoft 365».</Alert>}
                {rec?.m365 && !rec.skus.length && !rec.unmatched.length && <Typography color="text.secondary">אין מנויי רישיונות פעילים.</Typography>}
                {rec?.m365 && rec.skus.length > 0 && <Table size="small">
                    <TableHead><TableRow><TableCell>רישיון</TableCell>
                        <TableCell align="right"><Tooltip title="הכמות במנויי C-Data של החברה"><span>נקנו ב-C-Data</span></Tooltip></TableCell>
                        <TableCell align="right"><Tooltip title="כל הרישיונות מהסוג הזה ב-tenant (מכל המקורות)"><span>ב-tenant</span></Tooltip></TableCell>
                        <TableCell align="right"><Tooltip title="מוקצים למשתמשים ב-Microsoft 365"><span>מוקצים</span></Tooltip></TableCell>
                        <TableCell align="right"><Tooltip title="ב-tenant ולא מוקצים"><span>פנויים</span></Tooltip></TableCell>
                        <TableCell align="right"><Tooltip title="רישיונות ב-tenant שלא נקנו דרך C-Data (ספק אחר, ניסיון, חינם)"><span>ממקור אחר</span></Tooltip></TableCell>
                        <TableCell>מצב</TableCell>
                        <TableCell><Tooltip title={HELP.reduce}><span>חיסכון אפשרי</span></Tooltip></TableCell></TableRow></TableHead>
                    <TableBody>{rec.skus.map(g => <React.Fragment key={g.sku_id}>
                        <TableRow hover>
                            <TableCell><IconButton size="small" onClick={() => setOpen(open === g.sku_id ? null : g.sku_id)}>{open === g.sku_id ? <ExpandLess /> : <ExpandMore />}</IconButton>
                                <ProductTip name={g.name || g.part_number} part={g.part_number} /></TableCell>
                            <TableCell align="right">{g.cdata}</TableCell><TableCell align="right">{show(g.in_tenant)}</TableCell><TableCell align="right">{show(g.assigned)}</TableCell>
                            <TableCell align="right">{show(g.free)}</TableCell><TableCell align="right">{show(g.other_sources)}</TableCell>
                            <TableCell><Tooltip title={STATE[g.state].help}><Chip size="small" color={STATE[g.state].color} label={STATE[g.state].label} /></Tooltip></TableCell>
                            <TableCell data-testid="cd-company-saving">{g.saving ? <Tooltip title={g.saving.reduce?.text || ''}>
                                <Box component="span" sx={{ cursor: perms.view && g.saving.reduce ? 'pointer' : 'default' }} onClick={() => perms.view && g.saving?.reduce && setSub(g.saving.reduce.account_id)}>
                                    {g.saving.licences} × {money(g.saving.unit_price, g.saving.currency)} = <b>{money(g.saving.monthly, g.saving.currency)}</b> בחודש
                                    <Typography variant="caption" display="block" color={g.saving.reduce?.when === 'refund' ? 'success.main' : 'text.secondary'}>{g.saving.reduce?.text}</Typography>
                                </Box></Tooltip> : '—'}</TableCell>
                        </TableRow>
                        <TableRow><TableCell colSpan={8} sx={{ p: 0, border: open === g.sku_id ? undefined : 0 }}><Collapse in={open === g.sku_id} unmountOnExit>
                            <Box sx={{ p: 1 }}>{g.subscriptions.map(s => <Typography key={s.account_id} variant="body2" dir="auto">
                                <ProductTip name={s.name} /> · {s.quantity} · <bdi dir="ltr">{s.billing_type}</bdi> · עד {s.contract_end ? new Date(s.contract_end).toLocaleDateString('he-IL') : '—'} · {money(s.unit_price, s.currency)}
                                {' '}<Tooltip title="איך המנוי ב-C-Data זוהה במנויי ה-tenant: מזהה המנוי, או המוצר + יום הרכישה, או המוצר + הכמות"><Chip size="small" variant="outlined" sx={{ height: 18 }} label={s.match_label} /></Tooltip>
                            </Typography>)}</Box></Collapse></TableCell></TableRow>
                    </React.Fragment>)}</TableBody>
                </Table>}
                {rec && rec.unmatched.length > 0 && <Alert severity="info" sx={{ mt: 1 }}>
                    {rec.m365 ? 'מנויים ב-C-Data שלא נמצאו ב-tenant (עוד לא סונכרן מ-Microsoft 365, או מנוי של tenant אחר): ' : 'המנויים: '}
                    {rec.unmatched.map(s => `${s.name} (${s.quantity})`).join(' · ')}</Alert>}
            </Paper>

            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mb: 2 }}>
                <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>מנויים</Typography>
                <Table size="small">
                    <TableHead><TableRow><TableCell>מוצר</TableCell><TableCell>סוג</TableCell><TableCell>כמות</TableCell><TableCell>מצב</TableCell><TableCell>סוף תקופה</TableCell><TableCell>חיוב</TableCell><TableCell>מחיר</TableCell></TableRow></TableHead>
                    <TableBody>{subs.map(s => <TableRow key={s.account_id} hover sx={{ cursor: perms.view ? 'pointer' : 'default', opacity: s.state !== 'Active' ? 0.55 : 1 }}
                        onClick={() => perms.view && setSub(s.account_id)}>
                        <TableCell dir="auto"><ProductTip name={s.display_name} /></TableCell><TableCell>{KIND[s.kind]}</TableCell><TableCell>{s.quantity ?? '—'}</TableCell>
                        <TableCell><StateChip state={s.state} provisioning={s.provisioning} error={s.error} /></TableCell>
                        <TableCell>{s.kind === 'licence' ? <EndChip s={s} /> : '—'}</TableCell><TableCell><bdi dir="ltr">{s.billing_type || '—'}</bdi></TableCell>
                        <TableCell>{money(s.unit_price, s.currency)}</TableCell>
                    </TableRow>)}</TableBody>
                </Table>
            </Paper>

            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2 }}>
                <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>חשבוניות</Typography>
                {!(v.invoices || []).length && <Typography color="text.secondary">אין חשבוניות בעותק.</Typography>}
                <Table size="small"><TableBody>{(v.invoices || []).map(i => <TableRow key={`${i.period}-${i.kind}`}>
                    <TableCell>{periodLabel(i.period)}{i.kind === 'preview' ? ' (טיוטה)' : ''}</TableCell><TableCell dir="ltr">{i.invoice_number || ''}</TableCell>
                    <TableCell>{money(i.sales, i.currency)}</TableCell><TableCell>{i.lines.length} שורות</TableCell>
                </TableRow>)}</TableBody></Table>
            </Paper>
            {perms.view && <CdSubscriptionDrawer id={sub} perms={perms} onClose={() => setSub(null)} onChanged={() => setReload(n => n + 1)} />}
        </Box>
    );
};
