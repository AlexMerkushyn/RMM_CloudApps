/**
 * One subscription: everything our copy has, then the live details read now (its actions, renew form, upgrade options,
 * special deal, add-ons, dependencies — only C-Data read methods), every action it allows and the history of the
 * operations on it. Every action opens CdOpDialog (preview → reason → confirmation); nothing here writes by itself.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Collapse, Divider, Drawer, FormControlLabel, IconButton, MenuItem, Paper, Switch, Table, TableBody, TableCell,
    TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Close as CloseIcon, ExpandLess, ExpandMore, Refresh as RefreshIcon } from '@mui/icons-material';
import { api } from '../../api/client';
import type { CdAction, CdDeal, CdField, CdSubFull } from '../../types/cdata';
import { apiErrorText } from '../../utils/passwords';
import { END_ACTION, HELP, OP_STATUS, type CdPerms, day, daysTo, dt, money, show } from './cdUtil';
import { AllFields, ChangeRows, EndChip, Help, KV, KindChip, StateChip, Tip, TipButton } from './cdParts';
import { CdFormDialog } from './CdFormFields';
import { CdOpDialog, type CdOpRequest } from './CdOpDialog';
import { ProductTip } from './CdProductTip';

const Section: React.FC<{ title: string; help?: string; children: React.ReactNode; right?: React.ReactNode }> = ({ title, help, children, right }) => (
    <Paper variant="outlined" sx={{ borderRadius: 2, p: 1.5, mb: 1.5 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1 }}>
            <Typography variant="subtitle1" fontWeight={700}>{title}</Typography>{help && <Help text={help} />}<Box sx={{ flex: 1 }} />{right}
        </Box>
        {children}
    </Paper>
);

const asList = <T,>(v: T[] | T | undefined | null): T[] => (Array.isArray(v) ? v : v ? [v] : []);

export const CdSubscriptionDrawer: React.FC<{ id: number | null; perms: CdPerms; onClose: () => void; onChanged?: () => void; onOpenCustomer?: (id: number) => void }> = (
    { id, perms, onClose, onChanged, onOpenCustomer }) => {
    const [s, setS] = useState<CdSubFull | null>(null);
    const [liveBusy, setLiveBusy] = useState(false);
    const [err, setErr] = useState('');
    const [op, setOp] = useState<CdOpRequest | null>(null);
    const [qty, setQty] = useState<number | ''>('');
    const [po, setPo] = useState({ purchase_order: '', contract_id: '' });
    const [form, setForm] = useState<{ title: string; help?: string; fields: CdField[]; submit: (v: Record<string, unknown>) => void; loadRemote?: (f: CdField) => Promise<{ DisplayName?: string; Value: unknown }[]> } | null>(null);
    const [upTarget, setUpTarget] = useState('');
    const [termReason, setTermReason] = useState('');
    const [all, setAll] = useState(false);
    const [deal, setDeal] = useState({ custom: false, value: '', until: '', link: false, comment: '' });
    const current = useRef<number | null>(null);          // a late answer for another subscription is dropped
    const load = useCallback(async (sid: number) => {
        current.current = sid;
        setErr('');
        try {
            const base = await api.cdSubscription(sid, false);
            if (current.current !== sid) return;
            setS(base);
            setQty(base.quantity ?? '');
            setPo({ purchase_order: String(base.extra?.purchase_order ?? ''), contract_id: String(base.extra?.contract_id ?? '') });
            setLiveBusy(true);
            const full = await api.cdSubscription(sid, true);
            if (current.current === sid) setS(full);
        } catch (e) { if (current.current === sid) setErr(apiErrorText(e, 'לא ניתן לקרוא את המנוי')); }
        finally { if (current.current === sid) setLiveBusy(false); }
    }, []);
    useEffect(() => { setS(null); setAll(false); setUpTarget(''); setTermReason(''); if (id) load(id); }, [id, load]);
    const close = () => { current.current = null; setS(null); onClose(); };
    const done = () => { if (id) load(id); onChanged?.(); };
    if (!id) return null;
    const lic = s?.kind === 'licence';
    const can = perms.orders;
    const actions: CdAction[] = asList(s?.actions);
    const renewFields = s?.renew?.Fields || [];
    const upgrades = s?.upgrades?.UpgradeProducts || [];
    const deals = asList<CdDeal>(s?.special_deal as CdDeal[] | CdDeal | undefined);
    const refund = daysTo(s?.full_refund_end);
    const remoteRenew = (f: CdField) => api.cdPurchaseEnum({ FieldName: f.Name, AccountViewName: `Product_${s?.service_name}`, AccountId: s?.account_id,
        ParentAccountId: s?.customer_id, DependencyAccountId: s?.dependency_id || undefined });
    const opRow = (k: string, payload: Record<string, unknown>, title?: string) => setOp({ kind: k, payload: { account_id: s?.account_id, ...payload }, title });
    return (
        <Drawer anchor="left" open={!!id} onClose={close} PaperProps={{ sx: { width: { xs: '100%', md: 760 } } }}>
            <Box sx={{ p: 2 }} data-testid="cd-sub-drawer">
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                        <Typography variant="h6" fontWeight={700} dir="auto"><ProductTip name={s?.display_name}>{s?.display_name || '…'}</ProductTip></Typography>
                        {s && <Typography variant="body2" color="text.secondary">
                            <Tip title="פתיחת הלקוח"><Box component="span" sx={{ cursor: 'pointer', textDecoration: 'underline' }} onClick={() => onOpenCustomer?.(s.customer_id)}>{s.customer || s.customer_id}</Box></Tip>
                            {' · '}מנוי {s.account_id}</Typography>}
                    </Box>
                    {s && <><KindChip kind={s.kind} /><StateChip state={s.state} provisioning={s.provisioning} error={s.error} /></>}
                    <Tip title="קריאה מחדש מ-C-Data"><IconButton onClick={() => load(id)} disabled={liveBusy}><RefreshIcon /></IconButton></Tip>
                    <IconButton onClick={close} aria-label="סגירה"><CloseIcon /></IconButton>
                </Box>
                {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
                {liveBusy && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}><CircularProgress size={14} /><Typography variant="caption">קורא פרטים עדכניים מ-C-Data…</Typography></Box>}
                {s && <>
                    {s.provisioning && !['Completed', 'Provisioned'].includes(s.provisioning) && <Alert severity="error" sx={{ mb: 1 }}
                        action={can && <TipButton help={HELP.retry} color="inherit" size="small" onClick={() => opRow('retry', {})} data-testid="cd-retry">ניסיון חוזר</TipButton>}>
                        האספקה לא הושלמה ({s.provisioning}){s.error ? `: ${s.error}` : ''}</Alert>}
                    {refund !== null && refund >= 0 && <Alert severity="info" sx={{ mb: 1 }}>בחלון הביטול עם החזר עוד {refund} ימים (עד {day(s.full_refund_end)}) — אפשר להקטין או לבטל עם החזר.</Alert>}
                    <Section title="פרטים">
                        <KV rows={[
                            ['כמות', s.quantity ?? '—', 'מספר הרישיונות במנוי'],
                            ['סוג חיוב', <bdi dir="ltr">{s.billing_type || '—'}</bdi>, 'חודשי / שנתי מראש, ותקופת ההתחייבות (P1M חודש, P1Y שנה, P3Y שלוש שנים)'],
                            ['התחייבות', s.commitment_months ? `${s.commitment_months} חודשים` : '—'],
                            ['תחילת חיוב', day(s.billing_start)],
                            ['סוף התקופה', <EndChip s={s} />, 'סוף תקופת ההתחייבות (NCE). עד אז אי אפשר להקטין כמות'],
                            ['בסוף התקופה', END_ACTION[s.end_action || ''] || s.end_action || '—', HELP.endAction],
                            ['חלון ביטול עם החזר עד', day(s.full_refund_end), 'עד התאריך הזה Microsoft מחזירה כסף על ביטול / הקטנה'],
                            ['הגנת מחיר עד', day(s.price_protection_end), 'המחיר קבוע עד התאריך הזה'],
                            ['ביטול מתוזמן', s.scheduled_termination ? day(s.scheduled_termination) : '—'],
                            ['מחיר ללקוח ליחידה', money(s.unit_price, s.currency), 'SalesPrice — לפי המחירון של הלקוח'],
                            ['העלות שלנו ליחידה', money(s.unit_cost, s.currency), 'PurchasePrice — מה ש-C-Data גובה מאיתנו'],
                            ['MSRP ליחידה', money(s.unit_msrp, s.currency), 'המחיר המומלץ של Microsoft'],
                            ['רווח בחודש', money(s.monthly_margin, s.currency)],
                            ['מוצר (SKU)', <bdi dir="ltr">{s.offer_id || s.service_name}</bdi>, 'OfferId של Microsoft / ServiceName ב-C-Data'],
                            ['Tenant של Microsoft', <bdi dir="ltr">{s.tenant_id || '—'}</bdi>],
                            ['מזהה המנוי ב-Microsoft', <bdi dir="ltr">{String(s.fields?.OcpSubscriptionId || '—')}</bdi>, 'OcpSubscriptionId — לפיו מתבצעת ההשוואה מול Microsoft 365'],
                            ['עודכן מ-C-Data', dt(s.synced_at)],
                        ]} />
                    </Section>

                    {lic && s.state === 'Active' && <Section title="כמות וחידוש" help={HELP.quantity}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1.5 }}>
                            <TextField size="small" type="number" label="כמות חדשה" value={qty} onChange={e => setQty(e.target.value === '' ? '' : Number(e.target.value))}
                                sx={{ width: 140 }} inputProps={{ min: 1, 'data-testid': 'cd-qty' }} disabled={!can} />
                            <TipButton help={can ? HELP.quantity : 'אין לך הרשאת «שינויים במנויים»'} variant="outlined" disabled={!can || qty === '' || qty === s.quantity}
                                onClick={() => opRow('quantity', { quantity: qty })} data-testid="cd-qty-save">שינוי כמות…</TipButton>
                            <Box sx={{ flex: 1 }} />
                            <TipButton help="המנוי יתחדש אוטומטית לתקופה נוספת בסוף התקופה" size="small" disabled={!can || s.end_action === 'Renew'}
                                onClick={() => opRow('end_action', { action: 'Renew' })}>לחדש בסוף התקופה</TipButton>
                            <TipButton help="המנוי יסתיים בסוף התקופה (בלי חיוב נוסף אחריה)" size="small" color="warning" disabled={!can || s.end_action === 'Terminate'}
                                onClick={() => opRow('end_action', { action: 'Terminate' })} data-testid="cd-no-renew">לא לחדש</TipButton>
                        </Box>
                        {renewFields.length > 0 && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>
                                בחידוש: {renewFields.filter(f => f.DisplayType !== 'ReadOnly').map(f => `${f.DisplayName}: ${f.DisplayValue || show(f.Value)}`).join(' · ')}
                            </Typography>
                            <TipButton help={HELP.renewConfig} size="small" disabled={!can} data-testid="cd-renew-config" onClick={() => setForm({
                                title: 'הגדרות החידוש', help: HELP.renewConfig, fields: renewFields, loadRemote: remoteRenew,
                                submit: v => { setForm(null); opRow('renew_config', { values: v }); },
                            })}>הגדרות חידוש…</TipButton>
                            {Boolean(s.extra?.renew_configured) && <TipButton help={HELP.renewReset} size="small" disabled={!can}
                                onClick={() => opRow('renew_reset', {})}>ביטול הגדרות החידוש</TipButton>}
                        </Box>}
                        {s.renew_error && <Typography variant="caption" color="text.secondary">הגדרות החידוש לא זמינות: {s.renew_error}</Typography>}
                    </Section>}

                    {(actions.length > 0 || s.actions_error) && <Section title="פעולות של המוצר" help={HELP.customAction}>
                        {s.actions_error && <Typography variant="caption" color="text.secondary">{s.actions_error}</Typography>}
                        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                            {actions.map(a => <TipButton key={a.ActionName} variant="outlined" size="small" disabled={!can} data-testid={`cd-action-${a.ActionName}`}
                                help={(a.Fields || []).find(f => f.DisplayType === 'ReadOnly' && f.DefaultValue)?.DefaultValue as string || `${a.ActionDisplayName} (${a.ActionName})`}
                                onClick={() => setForm({
                                    title: a.ActionDisplayName || a.ActionName, help: HELP.customAction, fields: a.Fields || [],
                                    loadRemote: f => api.cdActionEnum(s.account_id, a.ActionName, f.Name),
                                    submit: v => { setForm(null); opRow('custom_action', { action: a.ActionName, fields: v }, a.ActionDisplayName); },
                                })}>{a.ActionDisplayName || a.ActionName}</TipButton>)}
                        </Box>
                    </Section>}

                    {lic && (upgrades.length > 0 || s.upgrades_error) && <Section title="שדרוג" help={HELP.upgrade}>
                        {s.upgrades_error && <Typography variant="caption" color="text.secondary">{s.upgrades_error}</Typography>}
                        {upgrades.length > 0 && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <TextField select size="small" label="מוצר יעד" value={upTarget} onChange={e => setUpTarget(e.target.value)} sx={{ minWidth: 320, flex: 1 }} disabled={!can}>
                                {upgrades.map(u => <MenuItem key={u.ProductName} value={u.ProductName}>{u.DisplayName || u.ProductName}</MenuItem>)}
                            </TextField>
                            <TipButton help={HELP.upgrade} variant="outlined" disabled={!can || !upTarget} onClick={async () => {
                                let fields: CdField[] = [];
                                try { const r = await api.cdUpgradeFields(s.account_id, upTarget); fields = Array.isArray(r) ? r : r.Fields || []; } catch { fields = []; }
                                const name = upgrades.find(u => u.ProductName === upTarget)?.DisplayName || upTarget;
                                setForm({ title: `שדרוג ל-${name}`, help: HELP.upgrade, fields,
                                    submit: v => { setForm(null); opRow('upgrade', { target_product: upTarget, fields: v }, `שדרוג ל-${name}`); } });
                            }}>שדרוג…</TipButton>
                        </Box>}
                    </Section>}

                    {lic && can && <Section title="הזמנה וחוזה" help={HELP.updateFields}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <TextField size="small" label="מספר הזמנה (PO)" value={po.purchase_order} onChange={e => setPo({ ...po, purchase_order: e.target.value })} inputProps={{ maxLength: 100 }} />
                            <TextField size="small" label="מספר חוזה" value={po.contract_id} onChange={e => setPo({ ...po, contract_id: e.target.value })} inputProps={{ maxLength: 100 }} />
                            <TipButton help={HELP.updateFields} size="small" onClick={() => opRow('update_fields', po)}>עדכון…</TipButton>
                        </Box>
                    </Section>}

                    {lic && (deals.length > 0 || s.special_deal_error) && <Section title="הנחה מיוחדת" help={HELP.specialDeal}>
                        {s.special_deal_error && <Typography variant="caption" color="text.secondary">{s.special_deal_error}</Typography>}
                        {deals.map(d => {
                            const active = !!d.ValidUntil;
                            return <Box key={d.ChargeStreamId} sx={{ mb: 1 }}>
                                <Typography variant="body2">
                                    {active ? `פעילה עד ${d.ValidUntil}: ${d.IsCustomCharge ? 'מחיר קבוע' : 'אחוז הנחה'} — ` : 'אין הנחה. '}
                                    {(d.DiscountItems || []).map(i => `${money(i.BasePrice, i.Currency)}${i.Discount ? ` −${i.Discount}%` : ''}${i.CustomCharge ? ` → ${money(i.CustomCharge, i.Currency)}` : ''}`).join(' · ')}
                                    {d.MarketplaceName ? ` · מחירון ${d.MarketplaceName}` : ''}
                                </Typography>
                                {perms.admin && <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mt: 1 }}>
                                    <FormControlLabel control={<Switch checked={deal.custom} onChange={e => setDeal({ ...deal, custom: e.target.checked })} />} label={deal.custom ? 'מחיר קבוע' : 'אחוז הנחה'} />
                                    <TextField size="small" type="number" label={deal.custom ? 'מחיר ליחידה' : 'הנחה %'} value={deal.value} onChange={e => setDeal({ ...deal, value: e.target.value })} sx={{ width: 130 }} />
                                    <TextField size="small" label="בתוקף עד (MM-YYYY)" value={deal.until} onChange={e => setDeal({ ...deal, until: e.target.value })} sx={{ width: 160 }}
                                        error={!!deal.until && !/^\d{2}-\d{4}$/.test(deal.until)} placeholder="12-2027" />
                                    <Tip title="ההנחה תסתיים יחד עם הגנת המחיר"><FormControlLabel control={<Switch checked={deal.link} onChange={e => setDeal({ ...deal, link: e.target.checked })} />} label="עם הגנת המחיר" /></Tip>
                                    <TextField size="small" label="הערה" value={deal.comment} onChange={e => setDeal({ ...deal, comment: e.target.value })} sx={{ flex: 1, minWidth: 140 }} />
                                    <TipButton help={HELP.specialDeal} size="small" variant="outlined" disabled={!deal.value || !/^\d{2}-\d{4}$/.test(deal.until)}
                                        onClick={() => opRow('special_deal_set', { deal: {
                                            ChargeStreamId: d.ChargeStreamId, ValidUntil: deal.until, IsCustomCharge: deal.custom, LinkToPriceProtection: deal.link, Comments: deal.comment,
                                            DiscountItems: (d.DiscountItems || []).map(i => ({ PriceableItemId: i.PriceableItemId, ...(deal.custom ? { CustomCharge: Number(deal.value) } : { Discount: Number(deal.value) }) })),
                                        } })}>קביעת הנחה…</TipButton>
                                    {active && <TipButton help={HELP.specialDealDelete} size="small" color="error" onClick={() => opRow('special_deal_delete', { charge_stream_id: d.ChargeStreamId })}>ביטול ההנחה…</TipButton>}
                                </Box>}
                            </Box>;
                        })}
                    </Section>}

                    {(asList(s.addons).length > 0 || asList(s.dependencies).length > 0) && <Section title={s.kind === 'tenant' ? 'מנויים שתלויים ב-tenant' : 'תוספות'}
                        help={s.kind === 'tenant' ? 'כל מנויי הרישיונות של הלקוח שנשענים על ה-tenant הזה' : 'תוספות שנרכשו על המנוי'}>
                        <Table size="small"><TableHead><TableRow><TableCell>שם</TableCell><TableCell>מצב</TableCell><TableCell>מזהה</TableCell></TableRow></TableHead>
                            <TableBody>{[...asList(s.addons), ...asList(s.dependencies)].map((x, i) => <TableRow key={i}>
                                <TableCell dir="auto"><ProductTip name={String(x.ServiceDisplayName || x.DisplayName || x.ServiceName || '')} /></TableCell><TableCell>{show(x.AccountState)}</TableCell>
                                <TableCell>{show(x.AccountId)}</TableCell></TableRow>)}</TableBody></Table>
                    </Section>}

                    {s.priceable_items.length > 0 && <Section title="רכיבי מחיר" help="רכיבי החיוב של המנוי ב-C-Data: מחיר קנייה, מכירה ו-MSRP לכל רכיב">
                        <Table size="small"><TableHead><TableRow><TableCell>רכיב</TableCell><TableCell>קנייה</TableCell><TableCell>מכירה</TableCell><TableCell>MSRP</TableCell><TableCell>התחייבות</TableCell></TableRow></TableHead>
                            <TableBody>{s.priceable_items.map((p, i) => <TableRow key={i}>
                                <TableCell dir="auto">{show(p.Name || p.ChargeName || p.PriceableItemName || p.Id)}</TableCell>
                                <TableCell>{money(p.PurchasePrice as number, p.Currency as string)}</TableCell><TableCell>{money(p.SalesPrice as number, p.Currency as string)}</TableCell>
                                <TableCell>{money(p.SuggestedRetailPrice as number, p.Currency as string)}</TableCell><TableCell>{show(p.CommitementPeriodInMonths)}</TableCell></TableRow>)}</TableBody></Table>
                    </Section>}

                    <Section title="היסטוריית פעולות" help={HELP.operationsLog}>
                        {!s.operations.length && <Typography variant="body2" color="text.secondary">עוד לא בוצעו פעולות מהפורטל על המנוי.</Typography>}
                        {s.operations.map(o => <Box key={o.id} sx={{ display: 'flex', gap: 1, alignItems: 'baseline', mb: 0.5, flexWrap: 'wrap' }}>
                            <Chip size="small" label={OP_STATUS[o.status]?.label || o.status} color={OP_STATUS[o.status]?.color} />
                            <Typography variant="body2" dir="auto">{o.summary}</Typography>
                            <Typography variant="caption" color="text.secondary">{dt(o.created_at)} · {o.user_name} · {o.reason}{o.error ? ` · ${o.error}` : ''}</Typography>
                        </Box>)}
                    </Section>

                    <Section title="היסטוריית שינויים" help={HELP.changes}>
                        <ChangeRows rows={s.changes || []} empty="לא נרשמו שינויים במנוי מאז שהפורטל התחיל לעקוב." />
                    </Section>

                    {lic || s.kind !== 'tenant' ? null : <Alert severity="warning" sx={{ mb: 1.5 }}>זה ה-tenant של Microsoft של הלקוח — כל מנויי הרישיונות תלויים בו.</Alert>}
                    {can && s.state === 'Active' && <Section title="ביטול המנוי" help={HELP.terminate}>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                            <TextField size="small" label="סיבת הביטול (נשלחת ל-C-Data)" value={termReason} onChange={e => setTermReason(e.target.value)} sx={{ flex: 1, minWidth: 220 }} inputProps={{ maxLength: 500 }} />
                            <TipButton help={HELP.terminate} color="error" variant="outlined" onClick={() => opRow('terminate', { termination_reason: termReason })} data-testid="cd-terminate">ביטול המנוי…</TipButton>
                        </Box>
                    </Section>}

                    <Divider sx={{ my: 1 }} />
                    <Button size="small" onClick={() => setAll(!all)} endIcon={all ? <ExpandLess /> : <ExpandMore />}>כל השדות מ-C-Data</Button>
                    <Collapse in={all} unmountOnExit><AllFields data={{ ...(s.extra?.raw as Record<string, unknown> || {}), ...s.fields }} /></Collapse>
                </>}
            </Box>
            {form && <CdFormDialog key={form.title} open title={form.title} help={form.help} fields={form.fields} loadRemote={form.loadRemote} onClose={() => setForm(null)} onSubmit={form.submit} />}
            <CdOpDialog op={op} onClose={() => setOp(null)} onDone={r => { if (r.status === 'done') done(); }} />
        </Drawer>
    );
};
