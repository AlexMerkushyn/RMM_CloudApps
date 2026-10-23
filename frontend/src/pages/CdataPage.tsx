import React, { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Alert, Box, Button, Chip, CircularProgress, Tab, Tabs, Tooltip, Typography } from '@mui/material';
import { CardMembership as LicenceIcon, Lock as LockIcon, LockOpen as UnlockIcon, Sync as SyncIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { CdSyncEntry } from '../types/cdata';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { HELP, useCdPerms } from '../components/Cdata/cdUtil';
import { CdOverview } from '../components/Cdata/CdOverview';
import { CdCustomers } from '../components/Cdata/CdCustomers';
import { CdSubscriptions } from '../components/Cdata/CdSubscriptions';
import { CdPurchase } from '../components/Cdata/CdPurchase';
import { CdInvoices } from '../components/Cdata/CdInvoices';
import { CdCatalog } from '../components/Cdata/CdCatalog';
import { CdReports } from '../components/Cdata/CdReports';
import { CdAdmin } from '../components/Cdata/CdAdmin';
import { CdOperations } from '../components/Cdata/CdOperations';
import { CdChanges } from '../components/Cdata/CdChanges';
import { CdSubscriptionDrawer } from '../components/Cdata/CdSubscriptionDrawer';
import { CdCustomerDrawer } from '../components/Cdata/CdCustomerDrawer';
import { apiErrorText } from '../utils/passwords';
import { useAuth } from '../contexts/AuthContext';

/**
 * C-Data — the Microsoft licences of our customers through our C-Data reseller account (docs/cdata/README.md). The
 * screens read the portal's copy; a subscription / customer opens a drawer with its live details; every change goes
 * through the operation dialog (safety switch, permission, reason, confirmation, log, e-mail).
 */
const TABS = [
    { key: '', label: 'סקירה', help: 'סיכום, מה דורש תשומת לב ומה נמכר' },
    { key: 'customers', label: 'לקוחות', help: 'הלקוחות ב-C-Data והשיוך שלהם לחברות בפורטל' },
    { key: 'subscriptions', label: 'מנויים', help: 'כל המנויים של כל הלקוחות: כמויות, תקופות, מחירים, פעולות' },
    { key: 'purchase', label: 'רכישה', help: HELP.purchase, perm: 'orders' as const },
    { key: 'invoices', label: 'חשבוניות', help: 'חשבוניות חודשיות, טיוטת החודש וייצוא' },
    { key: 'catalog', label: 'מחירון', help: 'מחירי הקנייה, MSRP והמחירים שלנו; ניהול המחירונים' },
    { key: 'reports', label: 'דוחות', help: 'הדוחות של C-Data' },
    { key: 'admin', label: 'ניהול המשווק', help: 'הזמנות באשראי, פרטי המשווק, משתמשים ותפקידים' },
    { key: 'changes', label: 'שינויים', help: HELP.changes },
    { key: 'log', label: 'יומן פעולות', help: HELP.activity },
];

const SyncNow: React.FC<{ onDone: () => void }> = ({ onDone }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [busy, setBusy] = useState(false);
    const timer = useRef<number | undefined>(undefined);
    useEffect(() => () => window.clearTimeout(timer.current), []);
    const run = async () => {
        setBusy(true);
        try { await api.cdSync(); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להתחיל סנכרון'), { variant: 'error' }); setBusy(false); return; }
        enqueueSnackbar('הסנכרון התחיל — הנתונים יתעדכנו כשיסתיים', { variant: 'info' });
        const started = Date.now();
        const poll = async () => {
            const st = await api.cdSyncStatus().catch(() => null);
            if (st && !st.running) {
                setBusy(false); onDone();
                const failed = (Object.values(st.last_sync || {}) as (CdSyncEntry | undefined)[]).filter((e): e is CdSyncEntry => !!e && e.ok === false);
                enqueueSnackbar(failed.length ? `הסנכרון הסתיים עם שגיאה: ${failed[0]?.error || ''}` : 'הסנכרון הסתיים', { variant: failed.length ? 'error' : 'success' });
            } else if (Date.now() - started > 15 * 60_000) { setBusy(false); onDone(); }
            else timer.current = window.setTimeout(poll, 4000);
        };
        timer.current = window.setTimeout(poll, 4000);
    };
    return <Tooltip title={HELP.sync} arrow><span><Button variant="outlined" onClick={run} disabled={busy} data-testid="cd-sync-now"
        startIcon={busy ? <CircularProgress size={14} /> : <SyncIcon />}>{busy ? 'מסנכרן…' : 'סנכרון עכשיו'}</Button></span></Tooltip>;
};

const CdataPage: React.FC = () => {
    const perms = useCdPerms();
    const creator = !!useAuth().user?.is_superuser;            // only a Creator turns the safety switch on / off
    const { pathname } = useLocation();
    const navigate = useNavigate();
    const [reload, setReload] = useState(0);
    const [sub, setSub] = useState<number | null>(null);
    const [cust, setCust] = useState<number | null>(null);
    const [buyFor, setBuyFor] = useState<number | null>(null);
    const [writes, setWrites] = useState<boolean | null>(null);
    const [outside, setOutside] = useState(0);
    useEffect(() => {
        if (perms.view) api.cdOverview().then(o => { setWrites(o.writes_enabled); setOutside(o.alert_counts.outside || 0); }).catch(() => undefined);
    }, [perms.view, reload, pathname]);
    if (!perms.view && !perms.settings) return <Navigate to="/" replace />;
    const tab = pathname.replace(/^\/cdata\/?/, '').split('/')[0] || '';
    const tabs = TABS.filter(t => !t.perm || perms[t.perm]);
    const current = tabs.some(t => t.key === tab) ? tab : '';
    const go = (t: string) => navigate(t ? `/cdata/${t}` : '/cdata');
    const changed = () => setReload(n => n + 1);
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1, flexWrap: 'wrap' }}>
                <LicenceIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>רישיונות Microsoft — C-Data</Typography>
                    <Typography variant="body2" color="text.secondary">הלקוחות, המנויים, החשבוניות והמחירים בחשבון הרכש שלנו ב-C-Data. שינוי — רק בלחיצה של אדם, עם אישור, ונרשם ביומן</Typography>
                </Box>
                {writes !== null && <Tooltip arrow title={writes ? HELP.writesOn : HELP.writesOff}>
                    <Chip icon={writes ? <UnlockIcon /> : <LockIcon />} color={writes ? 'warning' : 'default'} label={writes ? 'שינויים מותרים' : 'קריאה בלבד'} data-testid="cd-page-writes"
                        onClick={creator ? () => navigate('/admin/modules/cdata?tab=writes') : undefined} /></Tooltip>}
                {perms.settingsWrite && <SyncNow onDone={changed} />}
                {perms.settings && <ModuleSettingsLink module="cdata" />}
            </Box>
            {!perms.view && <Alert severity="info">אין לך הרשאת צפייה ברישיונות — רק להגדרות (למעלה).</Alert>}
            {perms.view && <>
                <Tabs value={current} onChange={(_e, v) => go(v)} variant="scrollable" scrollButtons="auto" sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                    {tabs.map(t => <Tab key={t.key} value={t.key} label={<Tooltip title={t.help} arrow enterDelay={400}><span>{t.label}
                        {t.key === 'changes' && outside > 0 && <Chip size="small" color="error" label={outside} sx={{ height: 18, ml: 0.5 }} data-testid="cd-tab-changes-count" />}</span></Tooltip>}
                        component={Link} to={t.key ? `/cdata/${t.key}` : '/cdata'} data-testid={`cd-tab-${t.key || 'overview'}`} />)}
                </Tabs>
                {current === '' && <CdOverview reload={reload} onOpenSub={setSub} onOpenCustomer={setCust} onTab={go} />}
                {current === 'customers' && <CdCustomers reload={reload} perms={perms} onOpen={setCust} onChanged={changed} />}
                {current === 'subscriptions' && <CdSubscriptions reload={reload} onOpen={setSub} />}
                {current === 'purchase' && <CdPurchase perms={perms} customerId={buyFor} onDone={changed} />}
                {current === 'invoices' && <CdInvoices reload={reload} onOpenCustomer={setCust} />}
                {current === 'catalog' && <CdCatalog reload={reload} perms={perms} />}
                {current === 'reports' && <CdReports reload={reload} />}
                {current === 'admin' && <CdAdmin reload={reload} perms={perms} />}
                {current === 'changes' && <CdChanges reload={reload} perms={perms} onOpenSub={setSub} onOpenCustomer={setCust} />}
                {current === 'log' && <CdOperations reload={reload} perms={perms} onOpenSub={setSub} />}
            </>}
            <CdSubscriptionDrawer id={sub} perms={perms} onClose={() => setSub(null)} onChanged={changed} onOpenCustomer={id => { setSub(null); setCust(id); }} />
            <CdCustomerDrawer id={cust} perms={perms} onClose={() => setCust(null)} onOpenSub={id => setSub(id)} onChanged={changed}
                onPurchase={id => { setCust(null); setBuyFor(id); go('purchase'); }} />
        </Box>
    );
};

export default CdataPage;
