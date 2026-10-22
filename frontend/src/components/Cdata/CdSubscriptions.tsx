/**
 * «מנויים»: every subscription of every customer from our copy (the sync keeps it), filters in one line above the
 * table (COMPACT_BAR_SX) and the CSV export. A click opens the subscription drawer with its live details and actions.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { Box, Button, Chip, InputAdornment, MenuItem, TextField, Tooltip, Typography } from '@mui/material';
import { Download as ExportIcon, Search as SearchIcon } from '@mui/icons-material';
import { DataGrid, type GridColDef } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import { api } from '../../api/client';
import type { CdSub } from '../../types/cdata';
import { COMPACT_BAR_SX } from '../../utils/compactBar';
import { KIND, daysTo, day, money, stateOf } from './cdUtil';
import { EndChip, KindChip, StateChip, Tip } from './cdParts';

type Quick = 'all' | 'ending' | 'refund' | 'failed' | 'terminate' | 'protection';
const QUICK: { key: Quick; label: string; help: string; test: (s: CdSub) => boolean }[] = [
    { key: 'all', label: 'הכול', help: 'כל המנויים לפי הסינון', test: () => true },
    { key: 'ending', label: 'מסתיימים ב-30 יום', help: 'תקופת ההתחייבות נגמרת בחודש הקרוב — להחליט על כמות לחידוש', test: s => { const d = daysTo(s.contract_end); return d !== null && d >= 0 && d <= 30; } },
    { key: 'refund', label: 'בחלון הביטול', help: 'נרכשו / הוגדלו בימים האחרונים — עד סוף החלון אפשר לבטל או להקטין עם החזר', test: s => { const d = daysTo(s.full_refund_end); return d !== null && d >= 0; } },
    { key: 'failed', label: 'אספקה נכשלה', help: 'C-Data לא הצליחה להפעיל אצל Microsoft', test: s => !!s.provisioning && !['Completed', 'Provisioned'].includes(s.provisioning) },
    { key: 'terminate', label: 'לא יתחדשו', help: 'מסומנים להסתיים בסוף התקופה', test: s => s.end_action === 'Terminate' },
    { key: 'protection', label: 'הגנת מחיר מסתיימת', help: 'הגנת המחיר נגמרת ב-60 הימים הקרובים', test: s => { const d = daysTo(s.price_protection_end); return d !== null && d >= 0 && d <= 60; } },
];

const csv = (rows: CdSub[]) => {
    const esc = (v: unknown) => { const s = v === null || v === undefined ? '' : String(v); return /[",\n]/.test(s) || /^[=+\-@]/.test(s) ? `"${(/^[=+\-@]/.test(s) ? "'" : '') + s.replace(/"/g, '""')}"` : s; };
    const head = ['לקוח', 'מוצר', 'סוג', 'מצב', 'כמות', 'סוג חיוב', 'סוף תקופה', 'בסוף התקופה', 'מחיר ליחידה', 'עלות ליחידה', 'מטבע', 'OfferId', 'מזהה'];
    const lines = rows.map(s => [s.customer, s.display_name, KIND[s.kind], stateOf(s.state).label, s.quantity, s.billing_type, day(s.contract_end), s.end_action,
        s.unit_price, s.unit_cost, s.currency, s.offer_id, s.account_id].map(esc).join(','));
    const blob = new Blob(['﻿' + [head.join(','), ...lines].join('\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'cdata-subscriptions.csv';
    a.click();
    URL.revokeObjectURL(a.href);
};

export const CdSubscriptions: React.FC<{ reload: number; onOpen: (id: number) => void; customerId?: number }> = ({ reload, onOpen, customerId }) => {
    const [rows, setRows] = useState<CdSub[] | null>(null);
    const [kind, setKind] = useState<string>('licence');
    const [state, setState] = useState<string>('Active');
    const [q, setQ] = useState('');
    const [quick, setQuick] = useState<Quick>('all');
    const [removed, setRemoved] = useState(false);
    useEffect(() => {
        api.cdSubscriptions({ kind: kind || undefined, state: state || undefined, customer_id: customerId, include_removed: removed }).then(setRows).catch(() => setRows([]));
    }, [kind, state, removed, customerId, reload]);
    const base = useMemo(() => (rows || []).filter(s => {
        const t = q.trim().toLowerCase();
        return !t || [s.customer, s.display_name, s.service_name, s.offer_id, s.billing_type, String(s.account_id), s.tenant_id].some(x => (x || '').toLowerCase().includes(t));
    }), [rows, q]);
    const shown = useMemo(() => base.filter(QUICK.find(x => x.key === quick)!.test), [base, quick]);
    const columns: GridColDef<CdSub>[] = useMemo(() => [
        ...(customerId ? [] : [{ field: 'customer', headerName: 'לקוח', minWidth: 170, flex: 1, renderCell: p => <span dir="auto">{p.row.customer || p.row.customer_id}</span> } as GridColDef<CdSub>]),
        { field: 'display_name', headerName: 'מוצר', minWidth: 220, flex: 1.4, renderCell: p => <Tooltip title={`${p.row.service_name}${p.row.offer_id ? ` · ${p.row.offer_id}` : ''}`}><b dir="auto">{p.row.display_name}</b></Tooltip> },
        { field: 'kind', headerName: 'סוג', width: 120, valueGetter: (_v, r) => KIND[r.kind], renderCell: p => <KindChip kind={p.row.kind} /> },
        { field: 'state', headerName: 'מצב', width: 170, valueGetter: (_v, r) => stateOf(r.state).label, renderCell: p => <StateChip state={p.row.state} provisioning={p.row.provisioning} error={p.row.error} /> },
        { field: 'quantity', headerName: 'כמות', width: 80, type: 'number' },
        { field: 'billing_type', headerName: 'חיוב', minWidth: 170, flex: 0.8, renderCell: p => <Typography variant="body2" dir="ltr" noWrap title={p.row.billing_type || ''}>{p.row.billing_type || '—'}</Typography> },
        { field: 'contract_end', headerName: 'סוף תקופה', width: 190, renderCell: p => <EndChip s={p.row} /> },
        { field: 'unit_price', headerName: 'מחיר ליחידה', width: 120, type: 'number', renderCell: p => money(p.row.unit_price, p.row.currency) },
        { field: 'monthly', headerName: 'בחודש', width: 120, type: 'number', valueGetter: (_v, r) => (r.unit_price ?? 0) * (r.quantity ?? 0),
            renderCell: p => <Tooltip title={`רווח: ${money(p.row.monthly_margin, p.row.currency)}`}><span>{money((p.row.unit_price ?? 0) * (p.row.quantity ?? 0), p.row.currency)}</span></Tooltip> },
    ], [customerId]);
    if (!rows) return null;
    return (
        <Box data-testid="cd-subscriptions">
            <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 1 }}>
                <TextField size="small" placeholder="חיפוש: לקוח, מוצר, SKU, tenant…" value={q} onChange={e => setQ(e.target.value)} sx={{ width: { xs: '100%', sm: 280 } }}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} inputProps={{ 'data-testid': 'cd-sub-search' }} />
                <Tip title="סוג המנוי: רישיונות, tenants של Microsoft, תוספות"><TextField select size="small" value={kind} onChange={e => setKind(e.target.value)} sx={{ width: 140 }}>
                    <MenuItem value="licence">רישיונות</MenuItem><MenuItem value="tenant">Tenants</MenuItem><MenuItem value="addon">תוספות</MenuItem>
                    <MenuItem value="other">אחר</MenuItem><MenuItem value="">כל הסוגים</MenuItem>
                </TextField></Tip>
                <Tip title="המצב ב-C-Data"><TextField select size="small" value={state} onChange={e => setState(e.target.value)} sx={{ width: 120 }}>
                    <MenuItem value="Active">פעילים</MenuItem><MenuItem value="Suspended">מושהים</MenuItem><MenuItem value="Terminated">בוטלו</MenuItem><MenuItem value="">כל המצבים</MenuItem>
                </TextField></Tip>
                {QUICK.map(x => <Tip key={x.key} title={x.help}><Chip size="small" label={`${x.label} (${base.filter(x.test).length})`} color={quick === x.key ? 'primary' : 'default'}
                    variant={quick === x.key ? 'filled' : 'outlined'} onClick={() => setQuick(x.key)} data-testid={`cd-quick-${x.key}`} /></Tip>)}
                <Tip title="גם מנויים שנעלמו מ-C-Data (לא הופיעו בסנכרון האחרון)"><Chip size="small" label="כולל שהוסרו" color={removed ? 'primary' : 'default'}
                    variant={removed ? 'filled' : 'outlined'} onClick={() => setRemoved(!removed)} /></Tip>
                <Box sx={{ flex: 1 }} />
                <Typography variant="body2" color="text.secondary">{shown.length} מנויים · {shown.reduce((n, s) => n + (s.quantity || 0), 0).toLocaleString()} רישיונות</Typography>
                <Tip title="הטבלה כפי שהיא מסוננת — קובץ CSV ל-Excel"><Button size="small" startIcon={<ExportIcon />} onClick={() => csv(shown)} disabled={!shown.length}>ייצוא</Button></Tip>
            </Box>
            <Box sx={{ height: customerId ? 520 : 'calc(100vh - 330px)', minHeight: 380 }}>
                <DataGrid rows={shown} columns={columns} getRowId={r => r.account_id} density="compact" disableRowSelectionOnClick
                    localeText={heIL.components.MuiDataGrid.defaultProps.localeText} pageSizeOptions={[25, 50, 100]}
                    initialState={{ pagination: { paginationModel: { pageSize: 100 } } }}
                    onRowClick={p => onOpen(Number(p.id))} sx={{ '& .MuiDataGrid-row': { cursor: 'pointer' } }} />
            </Box>
        </Box>
    );
};
