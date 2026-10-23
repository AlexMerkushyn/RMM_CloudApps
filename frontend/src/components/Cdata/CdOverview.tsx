/**
 * «סקירה»: the totals of our copy, what needs attention (alerts.compute — the same items as the bell and the e-mail),
 * the invoices of the last closed month and the preview, the products sold most, and the licences bought and not assigned
 * at linked companies with Microsoft 365 (reconcile.unused_all — what the customer pays for nothing, and when it can go down).
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Chip, Paper, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from '@mui/material';
import { api } from '../../api/client';
import type { CdAlertKind, CdOverview as Ov } from '../../types/cdata';
import { ALERT_HELP, ALERT_KIND, HELP, money, periodLabel, syncLine } from './cdUtil';
import { Help, Stat, Tip } from './cdParts';
import { ProductTip } from './CdProductTip';

export const CdOverview: React.FC<{ reload: number; onOpenSub: (id: number) => void; onOpenCustomer: (id: number) => void; onTab: (t: string) => void }> = (
    { reload, onOpenSub, onOpenCustomer, onTab }) => {
    const [o, setO] = useState<Ov | null>(null);
    const [kind, setKind] = useState<CdAlertKind | ''>('');
    useEffect(() => { api.cdOverview().then(setO).catch(() => undefined); }, [reload]);
    if (!o) return null;
    const t = o.totals;
    const cur = t.currency;
    const failed = (['customers', 'invoices', 'catalog'] as const).filter(k => o.last_sync?.[k]?.ok === false);
    const alerts = o.alerts.filter(a => !kind || a.kind === kind);
    const u = o.unused;
    return (
        <Box data-testid="cd-overview">
            {!o.configured && <Alert severity="info" sx={{ mb: 2 }}>החיבור ל-C-Data עוד לא הוגדר — «הגדרות» למעלה (ניהול ← מודולים ← C-Data).</Alert>}
            {failed.map(k => <Alert key={k} severity="error" sx={{ mb: 1 }}>הסנכרון האחרון ({k}) נכשל: {o.last_sync[k]?.error}</Alert>)}
            <Box sx={{ display: 'grid', gap: 1.5, mb: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)', lg: 'repeat(8, 1fr)' } }}>
                <Stat label="לקוחות ב-C-Data" value={t.customers} sub={`${t.linked} משויכים לחברות`} onClick={() => onTab('customers')} testid="cd-stat-customers"
                    help="הלקוחות שלנו ב-C-Data (תחת החשבון של המשווק). «משויכים» — מחוברים לחברה בפורטל" />
                <Stat label="רישיונות פעילים" value={t.licences.toLocaleString()} sub={`${t.subscriptions} מנויים`} onClick={() => onTab('subscriptions')}
                    help="סכום הכמויות בכל מנויי הרישיונות הפעילים (בלי tenants ותוספות)" />
                <Stat label="Tenants" value={t.tenants} help="ארגוני Microsoft של הלקוחות (onmicrosoft.com) שנפתחו דרך C-Data" />
                <Stat label="מכירות בחודש" value={money(t.monthly_sales, cur, 0)} help="מחיר ללקוח × כמות של כל מנויי הרישיונות הפעילים — הערכה חודשית לפי העותק" />
                <Stat label="עלות בחודש" value={money(t.monthly_cost, cur, 0)} help="מחיר הקנייה שלנו מ-C-Data × כמות — הערכה חודשית" />
                <Stat label="רווח בחודש" value={money(t.monthly_margin, cur, 0)} tone={(t.monthly_margin || 0) < 0 ? 'error.main' : 'success.main'}
                    help="מכירות פחות עלות (הערכה). הנחות מיוחדות ושינויי מחיר באמצע חודש לא נכללים" />
                <Stat label={`חשבונית ${periodLabel(o.invoices.closed.period)}`} value={money(o.invoices.closed.sales, cur, 0)} onClick={() => onTab('invoices')}
                    sub={`עלות ${money(o.invoices.closed.cost, cur, 0)}`} help="החשבונית של החודש האחרון שנסגר ב-C-Data: סכום המכירות ללקוחות והעלות שלנו" />
                <Stat label="טיוטת החודש" value={money(o.invoices.preview.sales, cur, 0)} onClick={() => onTab('invoices')}
                    sub={`עלות ${money(o.invoices.preview.cost, cur, 0)}`} help={HELP.preview} />
            </Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                סנכרון: {syncLine(o.last_sync)}{o.reseller ? ` · המשווק: ${o.reseller}` : ''}
                {' · '}<Chip size="small" color={o.writes_enabled ? 'warning' : 'default'} label={o.writes_enabled ? 'שינויים מותרים' : 'שינויים חסומים'} sx={{ height: 20 }} />
                <Help text={o.writes_enabled ? HELP.writesOn : HELP.writesOff} />
            </Typography>
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: '3fr 2fr' } }}>
                <Paper variant="outlined" sx={{ borderRadius: 3, p: 2 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                        <Typography variant="h6" fontWeight={700} sx={{ flex: 1 }}>דורש תשומת לב</Typography>
                        {(Object.keys(ALERT_KIND) as CdAlertKind[]).filter(k => o.alert_counts[k]).map(k => (
                            <Chip key={k} size="small" label={`${ALERT_KIND[k]} · ${o.alert_counts[k]}`} color={kind === k ? 'primary' : 'default'}
                                variant={kind === k ? 'filled' : 'outlined'} onClick={() => setKind(kind === k ? '' : k)} title={ALERT_HELP[k]} data-testid={`cd-alert-kind-${k}`} />
                        ))}
                    </Box>
                    {!o.alerts.length && <Typography color="text.secondary">אין כרגע מה לטפל בו.</Typography>}
                    <Box sx={{ maxHeight: 460, overflow: 'auto' }}>
                        {alerts.map(a => (
                            <Alert key={a.key} severity={a.severity === 'error' ? 'error' : 'warning'} sx={{ mb: 1, cursor: a.account_id || a.customer_id ? 'pointer' : 'default' }}
                                onClick={() => a.account_id ? onOpenSub(a.account_id) : a.customer_id && onOpenCustomer(a.customer_id)} data-testid="cd-alert">
                                <Typography variant="body2" fontWeight={700} dir="auto">{a.title}</Typography>
                                <Typography variant="body2" dir="auto">{a.text}</Typography>
                            </Alert>
                        ))}
                    </Box>
                    <Typography variant="caption" color="text.secondary">אותם פריטים בפעמון ובמייל היומי. הגדרות ההתראות: ניהול ← מודולים ← C-Data ← «התראות».</Typography>
                </Paper>
                <Paper variant="outlined" sx={{ borderRadius: 3, p: 2 }}>
                    <Typography variant="h6" fontWeight={700} sx={{ mb: 1 }}>המוצרים הנמכרים ביותר</Typography>
                    <Table size="small">
                        <TableHead><TableRow><TableCell>מוצר</TableCell><TableCell align="right">רישיונות</TableCell><TableCell align="right">מנויים</TableCell></TableRow></TableHead>
                        <TableBody>
                            {o.top_products.map(p => <TableRow key={p.name}><TableCell dir="auto"><ProductTip name={p.name} /></TableCell>
                                <TableCell align="right">{p.quantity.toLocaleString()}</TableCell><TableCell align="right">{p.subscriptions}</TableCell></TableRow>)}
                        </TableBody>
                    </Table>
                </Paper>
            </Box>
            <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mt: 2 }} data-testid="cd-unused">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1, flexWrap: 'wrap' }}>
                    <Typography variant="h6" fontWeight={700}>רישיונות פנויים — נקנו ולא מוקצים</Typography><Help text={HELP.unused} />
                    <Box sx={{ flex: 1 }} />
                    {u.rows.length > 0 && <Chip color="warning" label={`${u.licences} רישיונות · ${money(u.monthly, u.currency, 0)} בחודש`} />}
                </Box>
                {!u.linked && <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                    <Typography color="text.secondary">כדי לראות כאן רישיונות שהלקוח משלם עליהם ולא משתמש בהם — שייכו את לקוחות C-Data לחברות בפורטל; לחברות צריך חיבור Microsoft 365.</Typography>
                    <Button size="small" variant="outlined" onClick={() => onTab('customers')}>ללשונית «לקוחות»</Button>
                </Box>}
                {u.linked > 0 && !u.companies && <Typography color="text.secondary">לחברות המשויכות ({u.linked}) אין חיבור Microsoft 365 — אין עם מה להשוות («תיק לקוח» ← «Microsoft 365»).</Typography>}
                {u.companies > 0 && !u.rows.length && <Typography color="text.secondary">בכל {u.companies} החברות עם Microsoft 365 כל הרישיונות שנקנו ב-C-Data מוקצים.</Typography>}
                {u.rows.length > 0 && <Table size="small">
                    <TableHead><TableRow><TableCell>חברה</TableCell><TableCell>רישיון</TableCell>
                        <TableCell align="right"><Tip title="ב-tenant ולא מוקצים / כל הרישיונות מהסוג ב-tenant"><span>פנויים</span></Tip></TableCell>
                        <TableCell align="right"><Tip title="כמה אפשר להוריד ב-C-Data: הפנויים, ולא יותר ממה שנקנה ב-C-Data (חלק יכול להיות ממקור אחר)"><span>להורדה</span></Tip></TableCell>
                        <TableCell align="right"><Tip title="המחיר ללקוח × להורדה"><span>בחודש</span></Tip></TableCell>
                        <TableCell><Tip title={HELP.reduce}><span>מתי אפשר להקטין</span></Tip></TableCell></TableRow></TableHead>
                    <TableBody>{u.rows.map(r => <TableRow key={`${r.customer_id}-${r.sku_id}`} hover sx={{ cursor: r.reduce ? 'pointer' : 'default' }}
                        onClick={() => r.reduce && onOpenSub(r.reduce.account_id)} data-testid="cd-unused-row">
                        <TableCell dir="auto">{r.company}</TableCell><TableCell dir="auto"><ProductTip name={r.name} /></TableCell>
                        <TableCell align="right">{r.free} / {r.in_tenant ?? '—'}</TableCell><TableCell align="right">{r.licences}</TableCell>
                        <TableCell align="right">{money(r.monthly, r.currency)}</TableCell>
                        <TableCell><Typography variant="body2" color={r.reduce?.when === 'refund' ? 'success.main' : 'text.primary'}>{r.reduce?.text || '—'}</Typography></TableCell>
                    </TableRow>)}</TableBody>
                </Table>}
            </Paper>
        </Box>
    );
};
