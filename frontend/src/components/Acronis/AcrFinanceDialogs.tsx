/**
 * The click windows of «רווחיות לקוחות» (AcrFinance.tsx): what stands behind every figure — the SKUs of the cost / revenue, the
 * report against Acronis's invoice, the licensed machines without a backup, the customers a model change would save on, the
 * commitment tiers.
 */
import React, { useMemo, useState } from 'react';
import { Alert, Box, Chip, InputAdornment, Paper, Table, TableBody, TableCell, TableHead, TableRow, TableSortLabel, TextField, Typography } from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import type { AcrCommitment, AcrFinOverview, AcrFinRow, AcrFinSku, AcrNoBackupDevice, AcrReconcile, AcrReconcileLine } from '../../types/acronis';
import { dt } from './acrUtil';
import { Hint, InfoDialog, Ltr } from './acrFinUi';
import { COST_RULE, MODEL, SALE_RULE, pct, price, qty, usd } from './acrFinText';

const RECON: Record<AcrReconcileLine['kind'], { label: string; text: string; color: 'warning' | 'info' | 'error' }> = {
    only_report: { label: 'לא חויב', color: 'info', text: 'בדוח השימוש יש שימוש, אבל Acronis לא חייב עליו בחשבונית' },
    only_invoice: { label: 'רק בחשבונית', color: 'warning', text: 'Acronis חייב עליו, אבל בדוח השימוש אין שורה כזו' },
    qty: { label: 'כמות שונה', color: 'warning', text: 'הכמות בחשבונית שונה מהכמות בדוח השימוש' },
    price: { label: 'מחיר שונה', color: 'error', text: 'הכמות זהה, אבל המחיר בחשבונית שונה מהמחירון שלנו' },
};

/** The fetched report against Acronis's invoice: equal to the cent, or every line that differs */
export const ReconcileView: React.FC<{ rec: AcrReconcile; showTop?: boolean }> = ({ rec, showTop }) => (
    <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: 'minmax(0, 1fr)' }} data-testid="acr-fin-reconcile">
        <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'baseline' }}>
            <Typography variant="body2"><Hint text={`החישוב שלנו מדוח השימוש והמחירון. ${COST_RULE}`}>לפי הדוח והמחירון</Hint>: <Ltr bold>{usd(rec.estimate)}</Ltr></Typography>
            <Typography variant="body2"><Hint text="סכום השורות בחשבונית של Acronis שהועלתה לחודש הזה">חשבונית Acronis</Hint>: <Ltr bold>{usd(rec.invoice)}</Ltr></Typography>
            <Typography variant="body2">הפרש: <Ltr bold color={rec.diff ? 'warning.main' : 'success.main'}>{usd(rec.diff)}</Ltr></Typography>
        </Box>
        {!rec.lines.length
            ? <Alert severity="success" sx={{ py: 0 }}>החישוב שלנו שווה לחשבונית של Acronis — כל שורה, עד הסנט.</Alert>
            : <>
                <Alert severity="info" sx={{ py: 0 }}>כל שאר השורות שוות לחשבונית עד הסנט. ההפרש כולו בשורות האלה ({rec.lines.length}):</Alert>
                <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 420 }}>
                    <Table size="small" stickyHeader data-testid="acr-fin-reconcile-lines">
                        <TableHead><TableRow>
                            {showTop && <TableCell>לקוח / שותף</TableCell>}<TableCell>לקוח קצה</TableCell><TableCell>SKU</TableCell><TableCell>מה שונה</TableCell>
                            <TableCell>כמות בדוח</TableCell><TableCell>כמות בחשבונית</TableCell><TableCell>לפי הדוח</TableCell><TableCell>בחשבונית</TableCell><TableCell>הפרש</TableCell>
                        </TableRow></TableHead>
                        <TableBody>{rec.lines.map((l, i) => (
                            <TableRow key={i}>
                                {showTop && <TableCell>{l.top}</TableCell>}<TableCell>{l.customer}</TableCell>
                                <TableCell><Hint text={l.name}><span dir="ltr" style={{ fontFamily: 'monospace' }}>{l.sku}</span></Hint></TableCell>
                                <TableCell><Hint text={RECON[l.kind].text}><Chip size="small" variant="outlined" color={RECON[l.kind].color} label={RECON[l.kind].label} /></Hint></TableCell>
                                <TableCell><Ltr>{qty(l.report_qty)}</Ltr></TableCell><TableCell><Ltr>{qty(l.invoice_qty)}</Ltr></TableCell>
                                <TableCell><Ltr>{usd(l.report_cost)}</Ltr></TableCell><TableCell><Ltr>{usd(l.invoice_cost)}</Ltr></TableCell>
                                <TableCell><Ltr bold>{usd(l.diff)}</Ltr></TableCell>
                            </TableRow>
                        ))}</TableBody>
                    </Table>
                </Paper>
                <Typography variant="caption" color="text.secondary">«לא חויב» — כדאי לברר מול Acronis למה הלקוח לא מופיע בחשבונית. העלות בדף היא לפי החשבונית.</Typography>
            </>}
    </Box>
);

/** Licensed machines without a successful backup */
export const DevicesTable: React.FC<{ devices: AcrNoBackupDevice[]; showCustomer?: boolean }> = ({ devices, showCustomer }) => (
    <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 460 }}>
        <Table size="small" stickyHeader data-testid="acr-fin-nobackup-list">
            <TableHead><TableRow>
                {showCustomer && <TableCell>לקוח / שותף</TableCell>}<TableCell>מכשיר</TableCell><TableCell>רישיון</TableCell><TableCell>SKU</TableCell>
                <TableCell><Hint text="מחיר Acronis של הרישיון לחודש (לפי המחירון)">עלות בחודש</Hint></TableCell><TableCell>גיבוי מוצלח אחרון</TableCell>
            </TableRow></TableHead>
            <TableBody>
                {devices.map(x => (
                    <TableRow key={`${x.customer || ''}:${x.resource_id}`}>
                        {showCustomer && <TableCell>{x.customer}</TableCell>}<TableCell>{x.name}</TableCell><TableCell sx={{ fontSize: 13 }}>{x.kind}</TableCell>
                        <TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{x.sku || '—'}</TableCell><TableCell><Ltr>{usd(x.cost)}</Ltr></TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{x.last_success ? dt(x.last_success) : <Typography variant="body2" color="error.main" component="span">אין גיבוי מוצלח</Typography>}</TableCell>
                    </TableRow>
                ))}
                {!devices.length && <TableRow><TableCell colSpan={6}><Typography variant="body2" color="text.secondary">אין מכשירים כאלה</Typography></TableCell></TableRow>}
            </TableBody>
        </Table>
    </Paper>
);

type SkuSort = 'cost' | 'revenue' | 'profit' | 'qty' | 'customers';
const SkuTable: React.FC<{ rows: AcrFinSku[]; first: SkuSort; totals?: { cost: number; revenue: number; profit: number } }> = ({ rows, first, totals }) => {
    const [sort, setSort] = useState<{ key: SkuSort; dir: 'asc' | 'desc' }>({ key: first, dir: 'desc' });
    const [q, setQ] = useState('');
    const list = useMemo(() => rows.filter(r => !q || `${r.sku} ${r.name}`.toLowerCase().includes(q.toLowerCase()))
        .sort((a, b) => (sort.dir === 'asc' ? 1 : -1) * (a[sort.key] - b[sort.key])), [rows, sort, q]);
    const head = (key: SkuSort, label: string, hint: string) => (
        <TableCell sortDirection={sort.key === key ? sort.dir : false}><Hint text={hint}><TableSortLabel active={sort.key === key} direction={sort.key === key ? sort.dir : 'desc'}
            onClick={() => setSort(s => ({ key, dir: s.key === key && s.dir === 'desc' ? 'asc' : 'desc' }))}>{label}</TableSortLabel></Hint></TableCell>
    );
    return <>
        <TextField size="small" placeholder="חיפוש SKU / שם…" value={q} onChange={e => setQ(e.target.value)} sx={{ maxWidth: 320 }}
            InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />
        <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 480 }}>
            <Table size="small" stickyHeader data-testid="acr-fin-by-sku">
                <TableHead><TableRow>
                    <TableCell>SKU</TableCell><TableCell>שם</TableCell>
                    {head('customers', 'לקוחות', 'כמה לקוחות ושותפים ישירים משתמשים ב-SKU')}{head('qty', 'כמות', 'הכמות לחיוב של החודש (GB או יחידות)')}
                    <TableCell>מחיר Acronis</TableCell>{head('cost', 'עלות', COST_RULE)}<TableCell>מחיר ללקוח</TableCell>{head('revenue', 'הכנסה', SALE_RULE)}
                    {head('profit', 'רווח', 'הכנסה פחות עלות')}<TableCell>מרווח</TableCell>
                </TableRow></TableHead>
                <TableBody>
                    {list.map(r => (
                        <TableRow key={r.sku} sx={{ opacity: r.billed ? 1 : 0.6 }}>
                            <TableCell dir="ltr" sx={{ fontFamily: 'monospace' }}>{r.sku}</TableCell>
                            <TableCell sx={{ fontSize: 13, maxWidth: 340 }}>{r.name}
                                {!r.billed && <Typography variant="caption" color="text.secondary" display="block">Acronis לא גובה עליו</Typography>}
                                {(r.missing_cost || r.missing_sale) && <Typography variant="caption" color="warning.main" display="block">חסר {r.missing_cost ? 'מחיר Acronis' : 'מחיר ללקוח'}</Typography>}</TableCell>
                            <TableCell>{r.customers}</TableCell><TableCell><Ltr>{qty(r.qty)}</Ltr></TableCell>
                            <TableCell><Ltr>{price(r.cost_price)}</Ltr></TableCell><TableCell><Ltr>{usd(r.cost)}</Ltr></TableCell>
                            <TableCell><Ltr>{price(r.sale_price)}</Ltr></TableCell><TableCell><Ltr>{usd(r.revenue)}</Ltr></TableCell>
                            <TableCell><Ltr bold color={r.profit < 0 ? 'error.main' : undefined}>{usd(r.profit)}</Ltr></TableCell>
                            <TableCell><Ltr>{pct(r.revenue ? r.profit / r.revenue * 100 : null)}</Ltr></TableCell>
                        </TableRow>
                    ))}
                    {totals && !q && <TableRow sx={{ '& td': { fontWeight: 700, borderTop: 2, position: 'sticky', bottom: 0, bgcolor: 'background.paper' } }}>
                        <TableCell colSpan={5}>סה"כ</TableCell><TableCell><Ltr>{usd(totals.cost)}</Ltr></TableCell><TableCell /><TableCell><Ltr>{usd(totals.revenue)}</Ltr></TableCell>
                        <TableCell><Ltr>{usd(totals.profit)}</Ltr></TableCell><TableCell><Ltr>{pct(totals.revenue ? totals.profit / totals.revenue * 100 : null)}</Ltr></TableCell></TableRow>}
                </TableBody>
            </Table>
        </Paper>
    </>;
};

const CommitmentView: React.FC<{ c: AcrCommitment }> = ({ c }) => (
    <>
        <Typography variant="body2">
            Acronis קובע את המחיר ליחידה לפי דרגת ה-Commitment — ההתחייבות החודשית. אנחנו ב-{c.label}{c.threshold ? <> (התחייבות של <Ltr>{usd(c.threshold)}</Ltr> לחודש)</> : ''}.
            {c.below_threshold && ' ההוצאה החודש מתחת להתחייבות — לפי ההסכם Acronis לא גובה את ההפרש.'}
        </Typography>
        <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto' }}>
            <Table size="small" data-testid="acr-fin-tiers">
                <TableHead><TableRow><TableCell>דרגה</TableCell><TableCell>התחייבות לחודש</TableCell><TableCell><Hint text="אותן כמויות של החודש, במחירי הדרגה">עלות החודש במחירי הדרגה</Hint></TableCell><TableCell>מול הדרגה שלנו</TableCell></TableRow></TableHead>
                <TableBody>{(c.at || []).map(t => {
                    const mine = (c.at || []).find(x => x.tier === c.tier)?.cost;
                    return (
                        <TableRow key={t.tier} selected={t.tier === c.tier}>
                            <TableCell sx={{ fontWeight: t.tier === c.tier ? 700 : undefined }}>{t.label}{t.tier === c.tier ? ' — הדרגה שלנו' : ''}</TableCell>
                            <TableCell><Ltr>{usd(t.threshold)}</Ltr></TableCell><TableCell><Ltr>{usd(t.cost)}</Ltr></TableCell>
                            <TableCell>{mine != null && t.tier !== c.tier ? <Ltr color={t.cost < mine ? 'success.main' : 'error.main'}>{usd(t.cost - mine)}</Ltr> : '—'}</TableCell>
                        </TableRow>
                    );
                })}</TableBody>
            </Table>
        </Paper>
        {c.next && <Typography variant="body2" color="text.secondary">
            עד {c.next.label} חסרים <Ltr bold>{usd(c.next.gap)}</Ltr> בהוצאה חודשית ({pct(c.next.progress)} מהסף). במחירי {c.next.tier} אותה כמות הייתה עולה <Ltr bold>{usd(c.next.saving)}</Ltr> פחות בחודש.
        </Typography>}
    </>
);

export type FinDialogKind = 'cost' | 'revenue' | 'profit' | 'reconcile' | 'nobackup' | 'model' | 'commitment' | 'missing' | null;

export const FinanceDialog: React.FC<{ kind: FinDialogKind; o: AcrFinOverview; customer?: string | null; onClose: () => void; onOpenCustomer: (name: string) => void }> =
    ({ kind, o, customer, onClose, onOpenCustomer }) => {
        const t = o.totals;
        const models = useMemo(() => o.rows.filter(r => r.model_gain > 0).sort((a, b) => b.model_gain - a.model_gain), [o]);
        const byProfit = useMemo(() => [...o.rows].sort((a, b) => b.profit - a.profit), [o]);
        const devices = customer ? o.no_backup_devices.filter(d => d.customer === customer) : o.no_backup_devices;
        const month = o.month;
        const custRow = (r: AcrFinRow, cells: React.ReactNode) => (
            <TableRow key={r.name} hover sx={{ cursor: 'pointer' }} onClick={() => { onClose(); onOpenCustomer(r.name); }}><TableCell>{r.name}</TableCell>{cells}</TableRow>
        );
        return <>
            <InfoDialog open={kind === 'cost' || kind === 'revenue' || kind === 'missing'} onClose={onClose} wide testid="acr-fin-dialog-sku"
                title={kind === 'cost' ? 'עלות Acronis לפי SKU' : kind === 'revenue' ? 'הכנסה לפי SKU' : 'SKU בלי מחיר'}
                subtitle={<>{month} · {kind === 'cost' ? (o.invoiced ? 'העלות לפי החשבונית של Acronis' : `לפי המחירון, מחירי ${o.pricing.tier || '—'}`) : kind === 'revenue' ? 'כמות × המחיר ללקוח' : 'השורות שלהם לא נספרות בעלות / בהכנסה עד שיהיה מחיר'}</>}>
                <SkuTable key={kind || 'x'} first={kind === 'revenue' ? 'revenue' : 'cost'} totals={kind === 'missing' ? undefined : t}
                    rows={kind === 'missing' ? o.by_sku.filter(s => s.missing_cost || (s.missing_sale && !!o.pricing.sale_list)) : o.by_sku} />
                <Typography variant="caption" color="text.secondary">{kind === 'revenue' ? SALE_RULE : COST_RULE} שורה אפורה — SKU ש-Acronis לא גובה עליו.</Typography>
                {kind === 'missing' && <Typography variant="caption" color="text.secondary">מחיר מוסיפים בלשונית «SKU ועלויות»: מחיר Acronis — בטעינת המחירון; מחיר ללקוח — בטעינת דוח ה-Billing או בהקלדה בשורה של ה-SKU.</Typography>}
            </InfoDialog>
            <InfoDialog open={kind === 'profit'} onClose={onClose} testid="acr-fin-dialog-profit" title="רווח לפי לקוח / שותף" subtitle={<>{month} · הכנסה <Ltr>{usd(t.revenue)}</Ltr> פחות עלות <Ltr>{usd(t.cost)}</Ltr> = <Ltr>{usd(t.profit)}</Ltr> · לחיצה על שורה פותחת את הלקוח</>}>
                <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 520 }}>
                    <Table size="small" stickyHeader>
                        <TableHead><TableRow><TableCell>לקוח / שותף</TableCell><TableCell>עלות</TableCell><TableCell>הכנסה</TableCell><TableCell>רווח</TableCell><TableCell>מרווח</TableCell><TableCell>חלק מהרווח</TableCell></TableRow></TableHead>
                        <TableBody>{byProfit.map(r => custRow(r, <>
                            <TableCell><Ltr>{usd(r.cost)}</Ltr></TableCell><TableCell><Ltr>{usd(r.revenue)}</Ltr></TableCell>
                            <TableCell><Ltr bold color={r.profit < 0 ? 'error.main' : undefined}>{usd(r.profit)}</Ltr></TableCell><TableCell><Ltr>{pct(r.margin)}</Ltr></TableCell>
                            <TableCell><Ltr>{pct(t.profit ? r.profit / t.profit * 100 : null)}</Ltr></TableCell></>))}</TableBody>
                    </Table>
                </Paper>
            </InfoDialog>
            <InfoDialog open={kind === 'reconcile'} onClose={onClose} wide testid="acr-fin-dialog-reconcile" title="התאמה לחשבונית של Acronis" subtitle={`${month} · דוח השימוש שנטען מ-Acronis מול החשבונית שהועלתה`}>
                {o.reconcile ? <ReconcileView rec={o.reconcile} showTop /> : <Alert severity="info">
                    לחודש הזה לא הועלתה חשבונית של Acronis, ולכן העלות מחושבת מדוח השימוש והמחירון. כדי לבדוק את החישוב מול החשבונית: «SKU ועלויות» ← «טעינת מחירון Acronis»
                    (הקובץ של Acronis כולל גם את החשבונית של החודש), או העלאת קובץ החשבונית בלשונית «קבצים מ-Acronis».</Alert>}
            </InfoDialog>
            <InfoDialog open={kind === 'nobackup'} onClose={onClose} wide testid="acr-fin-dialog-nobackup" title={customer ? `רישיונות ללא גיבוי — ${customer}` : 'רישיונות ללא גיבוי'}
                subtitle={<>{devices.length} מכונות עם רישיון גיבוי ובלי גיבוי מוצלח {o.settings.no_backup_days} ימים ומעלה · עולות <Ltr>{usd(devices.reduce((s, d) => s + (d.cost || 0), 0))}</Ltr> בחודש · נכון להיום</>}>
                <DevicesTable devices={devices} showCustomer={!customer} />
                <Typography variant="caption" color="text.secondary">המצב נכון לסנכרון האחרון עם Acronis (לא לחודש שנבחר). מכונה שכבר לא בשימוש — כדאי להסיר ממנה את תוכנית ההגנה ב-Acronis כדי שלא תחויב.</Typography>
            </InfoDialog>
            <InfoDialog open={kind === 'model'} onClose={onClose} testid="acr-fin-dialog-model" title="חיסכון אפשרי בהחלפת מודל" subtitle={<>{month} · לקוחות שהמודל השני (Per workload ↔ Per gigabyte) זול יותר לנו · סה"כ <Ltr>{usd(t.model_gain)}</Ltr> בחודש</>}>
                <Paper variant="outlined" sx={{ borderRadius: 2, overflow: 'auto', maxHeight: 480 }}>
                    <Table size="small" stickyHeader>
                        <TableHead><TableRow><TableCell>לקוח / שותף</TableCell><TableCell>המודל היום</TableCell><TableCell>זול יותר לנו</TableCell><TableCell>חיסכון בחודש</TableCell></TableRow></TableHead>
                        <TableBody>
                            {models.map(r => custRow(r, <><TableCell>{r.model ? MODEL[r.model] : '—'}</TableCell><TableCell>{r.best_model ? MODEL[r.best_model] : '—'}</TableCell><TableCell><Ltr bold>{usd(r.model_gain)}</Ltr></TableCell></>))}
                            {!models.length && <TableRow><TableCell colSpan={4}><Typography variant="body2" color="text.secondary">כל הלקוחות כבר במודל הזול יותר לנו</Typography></TableCell></TableRow>}
                        </TableBody>
                    </Table>
                </Paper>
                <Typography variant="caption" color="text.secondary">ההשוואה על שירות הגיבוי בלבד (עומסים, אחסון בענן Class 2, אחסון מקומי). לחיצה על לקוח פותחת את ההשוואה המלאה, כולל המחיר ללקוח. החלפת מודל נעשית ב-Acronis בלבד.</Typography>
            </InfoDialog>
            <InfoDialog open={kind === 'commitment'} onClose={onClose} testid="acr-fin-dialog-commitment" title="Commitment — דרגות המחיר" subtitle={month}>
                {o.commitment && <CommitmentView c={o.commitment} />}
            </InfoDialog>
        </>;
    };
