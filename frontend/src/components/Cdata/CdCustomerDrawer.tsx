/**
 * One C-Data customer: its card (cleaned — no bank details), the portal company, credit, subscriptions, invoices, and —
 * read now on request — its store users and departments. Changes (card, credit limit, users, departments, closing the
 * account) go through CdOpDialog only.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    Alert, Box, Button, CircularProgress, Collapse, Drawer, IconButton, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { AddShoppingCart as BuyIcon, Close as CloseIcon, ExpandLess, ExpandMore } from '@mui/icons-material';
import { api } from '../../api/client';
import type { CdCustomerFull, CdCustomerLive } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { COMPANY_FIELDS, DEPARTMENT_FIELDS, HELP, KIND, USER_FIELDS, type CdPerms, type SimpleField, money, periodLabel, show } from './cdUtil';
import { AllFields, ChangeRows, EndChip, Help, KV, SimpleFormDialog, StateChip, TipButton } from './cdParts';
import { CdOpDialog, type CdOpRequest } from './CdOpDialog';
import { ProductTip } from './CdProductTip';

const Section: React.FC<{ title: string; help?: string; right?: React.ReactNode; children: React.ReactNode }> = ({ title, help, right, children }) => (
    <Paper variant="outlined" sx={{ borderRadius: 2, p: 1.5, mb: 1.5 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1, flexWrap: 'wrap' }}>
            <Typography variant="subtitle1" fontWeight={700}>{title}</Typography>{help && <Help text={help} />}<Box sx={{ flex: 1 }} />{right}
        </Box>
        {children}
    </Paper>
);

interface FormState { title: string; help: string; fields: SimpleField[]; initial?: Record<string, unknown>; onlyChanged?: boolean; submit: (v: Record<string, unknown>) => void }

export const CdCustomerDrawer: React.FC<{ id: number | null; perms: CdPerms; onClose: () => void; onOpenSub: (id: number) => void; onPurchase?: (id: number) => void; onChanged?: () => void }> = (
    { id, perms, onClose, onOpenSub, onPurchase, onChanged }) => {
    const [c, setC] = useState<CdCustomerFull | null>(null);
    const [err, setErr] = useState('');
    const [live, setLive] = useState<CdCustomerLive | null>(null);
    const [liveBusy, setLiveBusy] = useState(false);
    const [all, setAll] = useState(false);
    const [op, setOp] = useState<CdOpRequest | null>(null);
    const [form, setForm] = useState<FormState | null>(null);
    const [limit, setLimit] = useState({ value: '', comment: '' });
    const current = useRef<number | null>(null);          // a late answer for another customer is dropped
    const load = useCallback(async (cid: number) => {
        current.current = cid;
        try { const r = await api.cdCustomer(cid); if (current.current === cid) { setC(r); setErr(''); } }
        catch (e) { if (current.current === cid) setErr(apiErrorText(e, 'לא ניתן לטעון את הלקוח')); }
    }, []);
    useEffect(() => { setC(null); setLive(null); setAll(false); if (id) load(id); }, [id, load]);
    const readLive = async () => {
        if (!id) return;
        setLiveBusy(true);
        const cid = id;
        try { const r = await api.cdCustomerLive(cid); if (current.current === cid) setLive(r); }
        catch (e) { if (current.current === cid) setLive({ users_error: apiErrorText(e, 'הקריאה נכשלה') }); } finally { setLiveBusy(false); }
    };
    const done = () => { if (id) { load(id); if (live) readLive(); } onChanged?.(); };
    if (!id) return null;
    const card = (c?.card || {}) as Record<string, unknown>;
    const credit = live?.credit || c?.credit || {};
    const subs = c?.subscriptions || [];
    const active = subs.filter(s => !s.removed_at && s.state === 'Active');
    const nameOf = (u: Record<string, unknown>) => show(u.Username || u.Email || `${u.FirstName || ''} ${u.LastName || ''}`);
    return (
        <Drawer anchor="left" open={!!id} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 820 } } }}>
            <Box sx={{ p: 2 }} data-testid="cd-customer-drawer">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography variant="h6" fontWeight={700} dir="auto">{c?.name || '…'}</Typography>
                        {c && <Typography variant="body2" color="text.secondary">לקוח {c.account_id}{c.company ? ` · בפורטל: ${c.company}` : ' · לא משויך לחברה בפורטל'}</Typography>}
                    </Box>
                    {c && onPurchase && perms.orders && <TipButton help={HELP.purchase} variant="contained" startIcon={<BuyIcon />} onClick={() => onPurchase(c.account_id)}
                        data-testid="cd-buy-for">רכישה ללקוח</TipButton>}
                    <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
                </Box>
                {err && <Alert severity="error">{err}</Alert>}
                {c && <>
                    <Section title="פרטי הלקוח ב-C-Data" right={perms.customers && <TipButton help={HELP.customerUpdate} size="small" data-testid="cd-customer-edit"
                        onClick={() => setForm({ title: 'עדכון פרטי הלקוח', help: HELP.customerUpdate, fields: COMPANY_FIELDS, initial: card, onlyChanged: true,
                            submit: v => { setForm(null); setOp({ kind: 'customer_update', payload: { account_id: c.account_id, company: v } }); } })}>עריכה…</TipButton>}>
                        <KV rows={[
                            ['ח.פ', show(card.VATID)], ['אימייל', <bdi dir="ltr">{show(card.Email)}</bdi>], ['טלפון', <bdi dir="ltr">{show(card.ContactPhone)}</bdi>],
                            ['איש קשר', show(card.ContactPerson)], ['כתובת', [card.Address, card.City, card.Zip, card.Country].filter(Boolean).map(String).join(', ') || '—'],
                            ['דומיינים', <bdi dir="ltr">{(c.domains || []).join(', ') || '—'}</bdi>],
                            ['Tenant של Microsoft', <bdi dir="ltr">{c.tenant_id || '—'}</bdi>, 'הארגון של הלקוח ב-Microsoft — לפיו הפורטל מציע את החברה ומשווה מול Microsoft 365'],
                            ['מחירון', show(card.MarketplaceName || card.Marketplace), HELP.marketplace], ['מצב', show(card.AccountState)],
                            ['שויך לחברה ע״י', c.linked_by || '—'],
                        ]} />
                        <Button size="small" onClick={() => setAll(!all)} endIcon={all ? <ExpandLess /> : <ExpandMore />}>כל השדות</Button>
                        <Collapse in={all} unmountOnExit><AllFields data={card} /></Collapse>
                    </Section>

                    <Section title="מסגרת אשראי" help={HELP.creditLimit}>
                        {credit.HasCreditLimit
                            ? <Typography variant="body2">מסגרת {money(credit.Limit, credit.Currency, 0)} · נותרו {money(credit.RemainingCreditLimit, credit.Currency, 0)}{credit.IsBlocked ? ' · חסום' : ''}</Typography>
                            : <Typography variant="body2" color="text.secondary">אין מסגרת אשראי (הזמנות לא נעצרות לבדיקה).</Typography>}
                        {perms.admin && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mt: 1 }}>
                            <TextField size="small" type="number" label="מסגרת חדשה (ריק = בלי)" value={limit.value} onChange={e => setLimit({ ...limit, value: e.target.value })} sx={{ width: 200 }} />
                            <TextField size="small" label="הערה (חובה ב-C-Data)" value={limit.comment} onChange={e => setLimit({ ...limit, comment: e.target.value })} sx={{ flex: 1, minWidth: 180 }} />
                            <TipButton help={HELP.creditLimit} size="small" variant="outlined" disabled={!limit.comment.trim()}
                                onClick={() => setOp({ kind: 'credit_limit', payload: { account_id: c.account_id, limit: limit.value, comment: limit.comment } })}>עדכון…</TipButton>
                        </Box>}
                    </Section>

                    <Section title={`מנויים (${active.length} פעילים)`} help="המנויים של הלקוח מהעותק של הפורטל. לחיצה פותחת את המנוי עם כל הפעולות">
                        <Table size="small">
                            <TableHead><TableRow><TableCell>מוצר</TableCell><TableCell>סוג</TableCell><TableCell>כמות</TableCell><TableCell>מצב</TableCell><TableCell>סוף תקופה</TableCell><TableCell>מחיר</TableCell></TableRow></TableHead>
                            <TableBody>{subs.map(s => <TableRow key={s.account_id} hover sx={{ cursor: 'pointer', opacity: s.removed_at || s.state !== 'Active' ? 0.55 : 1 }} onClick={() => onOpenSub(s.account_id)}>
                                <TableCell dir="auto"><ProductTip name={s.display_name} /></TableCell><TableCell>{KIND[s.kind]}</TableCell><TableCell>{s.quantity ?? '—'}</TableCell>
                                <TableCell><StateChip state={s.state} provisioning={s.provisioning} error={s.error} /></TableCell><TableCell>{s.kind === 'licence' ? <EndChip s={s} /> : '—'}</TableCell>
                                <TableCell>{money(s.unit_price, s.currency)}</TableCell>
                            </TableRow>)}</TableBody>
                        </Table>
                    </Section>

                    <Section title="חשבוניות" help="סכומי החשבוניות של הלקוח לפי חודש (מהעותק)">
                        {!c.invoices.length && <Typography variant="body2" color="text.secondary">אין חשבוניות בעותק.</Typography>}
                        <Table size="small"><TableBody>{c.invoices.map(i => <TableRow key={`${i.period}-${i.kind}`}>
                            <TableCell>{periodLabel(i.period)}{i.kind === 'preview' ? ' (טיוטה)' : ''}</TableCell><TableCell dir="ltr">{i.invoice_number || ''}</TableCell>
                            <TableCell>מכירה {money(i.sales, i.currency)}</TableCell><TableCell>עלות {money(i.cost, i.currency)}</TableCell><TableCell>{String(i.lines)} שורות</TableCell>
                        </TableRow>)}</TableBody></Table>
                    </Section>

                    <Section title="היסטוריית שינויים" help={HELP.changes}>
                        <ChangeRows rows={c.changes || []} empty="לא נרשמו שינויים אצל הלקוח מאז שהפורטל התחיל לעקוב." />
                    </Section>

                    <Section title="משתמשים ומחלקות בחנות C-Data" help="משתמשי החנות של C-Data של הלקוח (לא משתמשי Microsoft 365) והמחלקות שלו — נקראים עכשיו מ-C-Data"
                        right={<TipButton help="קריאה עכשיו מ-C-Data (קריאה בלבד)" size="small" onClick={readLive} disabled={liveBusy} data-testid="cd-customer-live"
                            startIcon={liveBusy ? <CircularProgress size={12} /> : undefined}>{live ? 'רענון' : 'טעינה מ-C-Data'}</TipButton>}>
                        {!live && <Typography variant="body2" color="text.secondary">לא נטען — «טעינה מ-C-Data».</Typography>}
                        {live && <>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                                <Typography variant="subtitle2" sx={{ flex: 1 }}>משתמשים</Typography>
                                {perms.customers && <TipButton help={HELP.userCreate} size="small" onClick={() => setForm({ title: 'משתמש חדש בחנות C-Data', help: HELP.userCreate, fields: USER_FIELDS,
                                    submit: v => { setForm(null); setOp({ kind: 'user_create', payload: { ...v, parent_id: c.account_id } }); } })}>משתמש חדש…</TipButton>}
                            </Box>
                            {live.users_error && <Typography variant="caption" color="error">{live.users_error}</Typography>}
                            <Table size="small"><TableBody>{(live.users || []).map(u => <TableRow key={String(u.AccountId)}>
                                <TableCell dir="ltr">{nameOf(u)}</TableCell><TableCell>{show(`${u.FirstName || ''} ${u.LastName || ''}`.trim())}</TableCell><TableCell dir="ltr">{show(u.Email)}</TableCell>
                                <TableCell>{show(u.AccountState)}</TableCell>
                                <TableCell align="left">{perms.customers && <>
                                    <TipButton help="עדכון שם / אימייל" size="small" onClick={() => setForm({ title: `עדכון ${nameOf(u)}`, help: HELP.userCreate, fields: USER_FIELDS.slice(0, 3), initial: u, onlyChanged: true,
                                        submit: v => { setForm(null); setOp({ kind: 'user_update', payload: { ...v, account_id: u.AccountId } }); } })}>עריכה</TipButton>
                                    <TipButton help={HELP.accountTerminate} size="small" color="error" onClick={() => setOp({ kind: 'account_terminate', payload: { account_id: u.AccountId, account_kind: 'user', name: nameOf(u) } })}>מחיקה</TipButton>
                                </>}</TableCell>
                            </TableRow>)}</TableBody></Table>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1.5, mb: 0.5 }}>
                                <Typography variant="subtitle2" sx={{ flex: 1 }}>מחלקות</Typography>
                                {perms.customers && <TipButton help={HELP.departmentCreate} size="small" onClick={() => setForm({ title: 'מחלקה חדשה', help: HELP.departmentCreate, fields: DEPARTMENT_FIELDS,
                                    submit: v => { setForm(null); setOp({ kind: 'department_create', payload: { ...v, customer_id: c.account_id } }); } })}>מחלקה חדשה…</TipButton>}
                            </Box>
                            {live.departments_error && <Typography variant="caption" color="error">{live.departments_error}</Typography>}
                            {!(live.departments || []).length && !live.departments_error && <Typography variant="body2" color="text.secondary">אין מחלקות.</Typography>}
                            <Table size="small"><TableBody>{(live.departments || []).map(d => <TableRow key={String(d.AccountId)}>
                                <TableCell dir="auto">{show(d.DepartmentName || d.CompanyName)}</TableCell><TableCell>{show(d.Email)}</TableCell><TableCell>{show(d.AccountState)}</TableCell>
                                <TableCell align="left">{perms.customers && <>
                                    <TipButton help="עדכון פרטי המחלקה" size="small" onClick={() => setForm({ title: `עדכון ${show(d.DepartmentName)}`, help: HELP.departmentCreate, fields: DEPARTMENT_FIELDS, initial: d, onlyChanged: true,
                                        submit: v => { setForm(null); setOp({ kind: 'department_update', payload: { ...v, account_id: d.AccountId } }); } })}>עריכה</TipButton>
                                    <TipButton help={HELP.accountTerminate} size="small" color="error" onClick={() => setOp({ kind: 'account_terminate', payload: { account_id: d.AccountId, account_kind: 'department', name: show(d.DepartmentName) } })}>סגירה</TipButton>
                                </>}</TableCell>
                            </TableRow>)}</TableBody></Table>
                        </>}
                    </Section>

                    {perms.customers && <Section title="סגירת הלקוח ב-C-Data" help={HELP.accountTerminate}>
                        <Alert severity="warning" sx={{ mb: 1 }}>כל המנויים של הלקוח יבוטלו ב-C-Data וב-Microsoft. לא ניתן לבטל.</Alert>
                        <TipButton help={HELP.accountTerminate} color="error" variant="outlined" onClick={() => setOp({ kind: 'account_terminate', payload: { account_id: c.account_id, account_kind: 'customer' } })}>
                            סגירת הלקוח…</TipButton>
                    </Section>}
                </>}
            </Box>
            {form && <SimpleFormDialog open title={form.title} help={form.help} fields={form.fields} initial={form.initial} onlyChanged={form.onlyChanged}
                onClose={() => setForm(null)} onSubmit={form.submit} />}
            <CdOpDialog op={op} onClose={() => setOp(null)} onDone={r => { if (r.status === 'done') done(); }} />
        </Drawer>
    );
};
