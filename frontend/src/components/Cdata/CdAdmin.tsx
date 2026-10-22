/**
 * «ניהול המשווק»: orders stopped by a credit check (approve / decline), our reseller card (and a new sub-reseller), our
 * users in C-Data and the security roles. Reads come from our copy (catalog / invoices syncs) or a «רענון» read now;
 * every change through CdOpDialog (cdata.admin).
 */
import React, { useEffect, useState } from 'react';
import {
    Autocomplete, Box, Button, Chip, CircularProgress, Collapse, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { ExpandLess, ExpandMore, Refresh as RefreshIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import { COMPANY_FIELDS, HELP, type CdPerms, type SimpleField, dt, show } from './cdUtil';
import { AllFields, Help, KV, SimpleFormDialog, TipButton } from './cdParts';
import { CdOpDialog, type CdOpRequest } from './CdOpDialog';

const Box3: React.FC<{ title: string; help: string; right?: React.ReactNode; children: React.ReactNode }> = ({ title, help, right, children }) => (
    <Paper variant="outlined" sx={{ borderRadius: 3, p: 2, mb: 2 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1, flexWrap: 'wrap' }}>
            <Typography variant="h6" fontWeight={700}>{title}</Typography><Help text={help} /><Box sx={{ flex: 1 }} />{right}
        </Box>
        {children}
    </Paper>
);

type Row = Record<string, unknown>;
const RESELLER_FIELDS: SimpleField[] = [...COMPANY_FIELDS, { key: 'MPNId', label: 'MPN ID של Microsoft', ltr: true, help: 'מזהה השותף שלנו ב-Microsoft' }];

export const CdAdmin: React.FC<{ reload: number; perms: CdPerms }> = ({ reload, perms }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [orders, setOrders] = useState<Row[] | null>(null);
    const [reseller, setReseller] = useState<Row>({});
    const [users, setUsers] = useState<Row[]>([]);
    const [roles, setRoles] = useState<Row[]>([]);
    const [busy, setBusy] = useState(false);
    const [comment, setComment] = useState<Record<string, string>>({});
    const [op, setOp] = useState<CdOpRequest | null>(null);
    const [form, setForm] = useState<'' | 'update' | 'create'>('');
    const [roleEdit, setRoleEdit] = useState<Record<string, Row[]>>({});
    const [tick, setTick] = useState(0);
    const [all, setAll] = useState(false);
    useEffect(() => {
        api.cdCreditOrders().then(setOrders).catch(() => setOrders([]));
        api.cdReseller().then(setReseller).catch(() => undefined);
        api.cdOwnUsers().then(setUsers).catch(() => undefined);
        api.cdRoles().then(setRoles).catch(() => undefined);
    }, [reload, tick]);
    const refreshOrders = async () => {
        setBusy(true);
        try { setOrders(await api.cdCreditOrders(true)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'הקריאה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const rid = String(reseller.AccountId ?? '');
    return (
        <Box data-testid="cd-admin">
            <Box3 title="הזמנות שממתינות לאישור אשראי" help="הזמנה של לקוח שעוברת את מסגרת האשראי שלו נעצרת עד שאנחנו מאשרים או דוחים אותה"
                right={<TipButton help="קריאה עכשיו מ-C-Data" size="small" startIcon={busy ? <CircularProgress size={12} /> : <RefreshIcon />} onClick={refreshOrders} disabled={busy}>רענון</TipButton>}>
                {orders && !orders.length && <Typography color="text.secondary">אין הזמנות שממתינות.</Typography>}
                {orders && orders.length > 0 && <Table size="small"><TableHead><TableRow><TableCell>לקוח</TableCell><TableCell>מוצר</TableCell><TableCell>כמות / סכום</TableCell>
                    <TableCell>מתי</TableCell><TableCell>הערה</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{orders.map(o => { const id = String(o.RequestId); return <TableRow key={id}>
                        <TableCell dir="auto">{show(o.EndCustomerName)}</TableCell><TableCell dir="auto">{show(o.ProductDisplayName)}</TableCell>
                        <TableCell>{show(o.Quantity ?? o.Amount ?? o.OrderAmount)}</TableCell><TableCell>{show(o.RequestDate ?? o.CreatedDate)}</TableCell>
                        <TableCell><TextField size="small" value={comment[id] || ''} onChange={e => setComment({ ...comment, [id]: e.target.value })} placeholder="הערה / סיבה" /></TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{perms.admin && <>
                            <TipButton help={HELP.creditApprove} size="small" color="success" onClick={() => setOp({ kind: 'credit_approve', payload: { request_id: o.RequestId, comment: comment[id] || '' } })}>אישור…</TipButton>
                            <TipButton help={HELP.creditDecline + ' (צריך סיבה)'} size="small" color="error" disabled={!comment[id]?.trim()}
                                onClick={() => setOp({ kind: 'credit_decline', payload: { request_id: o.RequestId, comment: comment[id] } })}>דחייה…</TipButton>
                        </>}</TableCell>
                    </TableRow>; })}</TableBody></Table>}
            </Box3>

            <Box3 title="החברה שלנו ב-C-Data (המשווק)" help="הכרטיס של T.A Compucenter ב-C-Data. פרטי הבנק לא נשמרים בפורטל ולא מוצגים"
                right={perms.admin && <>
                    <TipButton help={HELP.resellerUpdate} size="small" onClick={() => setForm('update')} disabled={!rid}>עריכה…</TipButton>
                    <TipButton help={HELP.resellerCreate} size="small" onClick={() => setForm('create')} disabled={!rid}>משווק משנה חדש…</TipButton></>}>
                {!rid && <Typography color="text.secondary">הכרטיס נקרא בסנכרון «לקוחות».</Typography>}
                {rid && <KV rows={[['שם', show(reseller.CompanyName)], ['מזהה', rid], ['ח.פ', show(reseller.VATID)], ['MPN ID', show(reseller.MPNId)],
                    ['מטבע', show(reseller.Currency)], ['אימייל', show(reseller.Email)], ['כתובת', [reseller.Address, reseller.City, reseller.Country].filter(Boolean).map(String).join(', ')],
                    ['חוזה עד', show(reseller.CompanyContractEndDate)], ['מחירון ברירת מחדל', show(reseller.Marketplace), HELP.marketplace]]} />}
                {rid && <Button size="small" onClick={() => setAll(!all)} endIcon={all ? <ExpandLess /> : <ExpandMore />}>כל השדות</Button>}
                <Collapse in={all} unmountOnExit><AllFields data={reseller} /></Collapse>
            </Box3>

            <Box3 title="המשתמשים שלנו ב-C-Data" help="מי נכנס לחשבון C-Data של המשווק (לא משתמשי הפורטל). נקרא בסנכרון «מחירון»">
                <Table size="small"><TableHead><TableRow><TableCell>שם משתמש</TableCell><TableCell>שם</TableCell><TableCell>מצב</TableCell><TableCell>כניסה אחרונה</TableCell></TableRow></TableHead>
                    <TableBody>{users.map(u => <TableRow key={String(u.AccountId)}><TableCell dir="ltr">{show(u.Username)}</TableCell>
                        <TableCell>{show(`${u.FirstName || ''} ${u.LastName || ''}`.trim())}</TableCell><TableCell>{show(u.AccountState)}</TableCell>
                        <TableCell>{u.LastLogon ? dt(String(u.LastLogon)) : '—'}</TableCell></TableRow>)}</TableBody></Table>
            </Box3>

            <Box3 title="תפקידים והרשאות בחנות" help={HELP.roles}>
                <Table size="small"><TableHead><TableRow><TableCell>תפקיד</TableCell><TableCell>משתמשים</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>{roles.map(r => { const id = String(r.Id); const cur = (r.Users as Row[] | undefined) || []; const editing = roleEdit[id];
                        return <TableRow key={id}>
                            <TableCell>{show(r.Name)}{r.IsTemplate ? <Chip size="small" sx={{ ml: 1, height: 18 }} label="תבנית" /> : null}</TableCell>
                            <TableCell>{editing
                                ? <Autocomplete multiple size="small" options={users} value={editing} getOptionLabel={u => String(u.Username)}
                                    isOptionEqualToValue={(a, b) => a.AccountId === b.AccountId} onChange={(_e, v) => setRoleEdit({ ...roleEdit, [id]: v })}
                                    renderInput={p => <TextField {...p} />} sx={{ minWidth: 300 }} />
                                : cur.map(u => <Chip key={String(u.AccountId)} size="small" sx={{ m: 0.25 }} label={show(u.Username)} />)}</TableCell>
                            <TableCell sx={{ whiteSpace: 'nowrap' }}>{perms.admin && (editing
                                ? <><TipButton help="שולח ל-C-Data את רשימת המשתמשים החדשה של התפקיד" size="small" onClick={() => setOp({ kind: 'roles_users', payload: {
                                    role_id: r.Id, role_name: r.Name, company_account_id: reseller.AccountId, users: editing.map(u => ({ AccountId: u.AccountId, Username: u.Username })) } })}>שמירה…</TipButton>
                                    <TipButton help="בלי שינוי" size="small" onClick={() => { const x = { ...roleEdit }; delete x[id]; setRoleEdit(x); }}>ביטול</TipButton></>
                                : <TipButton help={HELP.roles} size="small" disabled={!rid} onClick={() => setRoleEdit({ ...roleEdit,
                                    [id]: users.filter(u => cur.some(c => c.AccountId === u.AccountId)) })}>עריכה</TipButton>)}</TableCell>
                        </TableRow>; })}</TableBody></Table>
            </Box3>
            <SimpleFormDialog open={form === 'update'} title="עדכון פרטי המשווק" help={HELP.resellerUpdate} fields={RESELLER_FIELDS} initial={reseller} onlyChanged
                onClose={() => setForm('')} onSubmit={v => { setForm(''); setOp({ kind: 'reseller_update', payload: { reseller: v } }); }} />
            <SimpleFormDialog open={form === 'create'} title="משווק משנה חדש" help={HELP.resellerCreate} fields={[...COMPANY_FIELDS,
                { key: 'create_marketplace', label: 'ליצור לו מחירון', type: 'bool' }, { key: 'create_admin_user', label: 'ליצור לו משתמש מנהל', type: 'bool' }]}
                onClose={() => setForm('')} onSubmit={v => {
                    const { create_marketplace, create_admin_user, ...rest } = v;
                    setForm('');
                    setOp({ kind: 'reseller_create', payload: { reseller: Object.fromEntries(Object.entries(rest).filter(([, x]) => x !== '')), create_marketplace, create_admin_user } });
                }} />
            <CdOpDialog op={op} onClose={() => setOp(null)} onDone={r => { if (r.status === 'done') { setRoleEdit({}); setTick(t => t + 1); } }} />
        </Box>
    );
};
