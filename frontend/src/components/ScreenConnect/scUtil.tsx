/**
 * Labels, formatting and the computer columns of the ScreenConnect screens (no components — the grid / drawer use them).
 * docs/screenconnect/README.md; the fields are what ScreenConnect returns (DISCOVERY.md §4).
 */
import { Chip, Tooltip } from '@mui/material';
import type { GridColDef } from '@mui/x-data-grid';
import type { ScLastSync, ScMachine, ScStatus } from '../../types/screenconnect';
import { ago, dt } from '../Acronis/acrUtil';

export { ago, dt };

export const STATUS: Record<ScStatus, { label: string; color: 'success' | 'default' | 'warning' }> = {
    online: { label: 'מחובר', color: 'success' },
    offline: { label: 'לא מחובר', color: 'default' },
    never: { label: 'לא התחבר מעולם', color: 'warning' },
};

/** CustomProperty1..8 as they are named in our ScreenConnect (SessionProperty.CustomN.LabelText in its Script.ashx, 2026-10-18) */
export const PROP_LABELS = ['קבוצה (Company)', 'אתר (Site)', 'מחלקה (Department)', 'סוג מכשיר (Device Type)', 'CustomProperty5', 'CustomProperty6',
    'CustomProperty7', 'Tag (CustomProperty8)'];
/** the subgroups of a computer in its group: Site (CustomProperty2) and / or Tag (CustomProperty8 — some customers use it instead) */
export const siteOf = (m: { props?: string[] }) => (m.props?.[1] || '').replace(/\s+/g, ' ').trim();
export const tagOf = (m: { props?: string[] }) => (m.props?.[7] || '').replace(/\s+/g, ' ').trim();

export const ram = (mb?: number | null) => (mb ? (mb >= 1024 ? `${Math.round(mb / 1024)} GB` : `${mb} MB`) : '—');

export const shortOs = (os?: string | null) => (os || '').replace(/^Microsoft\s+/i, '').trim() || '—';

const vt = (v?: string | null) => (v || '').split('.').map(n => Number(n) || 0);
/** older than the newest agent version on the server's computers */
export const isOldAgent = (m: ScMachine, newest?: string | null) => {
    if (!newest || m.status === 'never' || !m.client_version) return false;
    const a = vt(m.client_version), b = vt(newest);
    for (let i = 0; i < Math.max(a.length, b.length); i++) {
        if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) < (b[i] || 0);
    }
    return false;
};

export const lastSeen = (m: ScMachine) => (m.status === 'online' ? `מחובר ${m.online_since ? ago(m.online_since).replace('לפני', 'מ-') : ''}`.trim()
    : m.status === 'never' ? 'אף פעם' : ago(m.last_connected_at));

export const matches = (m: ScMachine, q: string) => {
    const s = q.trim().toLowerCase();
    if (!s) return true;
    return [m.machine_name, m.name, m.company, m.group, m.user_name, m.os_name, m.private_ip, m.public_ip, m.serial, m.mac, m.domain, m.model, m.manufacturer, m.cpu, ...(m.props || [])]
        .some(x => (x || '').toLowerCase().includes(s));
};

/** the columns of a computers grid; `company` adds the company / group column. The order is the owner's (2026-10-18), right to
 *  left: name in ScreenConnect, computer name, state, external IP, internal IP, user, system, CPU, memory, manufacturer; the rest
 *  start hidden (HIDDEN) and are switched on in «עמודות». */
export const machineColumns = (opts: { company: boolean; newest?: string | null }): GridColDef<ScMachine>[] => {
    const cols: GridColDef<ScMachine>[] = [
        { field: 'name', headerName: 'שם ב-ScreenConnect', minWidth: 170, flex: 1, renderCell: p => <span dir="auto">{p.row.name || '—'}</span> },
        { field: 'machine_name', headerName: 'שם מחשב', minWidth: 140, flex: 0.8, renderCell: p => <b dir="ltr">{p.row.machine_name || '—'}</b> },
        { field: 'status', headerName: 'מצב', width: 130, valueGetter: (_v, r) => STATUS[r.status]?.label,
            renderCell: p => <Chip size="small" label={STATUS[p.row.status]?.label} color={STATUS[p.row.status]?.color} variant={p.row.status === 'online' ? 'filled' : 'outlined'} /> },
    ];
    if (opts.company) cols.push({ field: 'company', headerName: 'חברה', minWidth: 150, flex: 0.8, valueGetter: (_v, r) => r.company || r.group || '',
        renderCell: p => (p.row.company ? p.row.company : <Tooltip title="הקבוצה ב-ScreenConnect לא משויכת לחברה"><span>
            <Chip size="small" variant="outlined" label={p.row.group || 'ללא קבוצה'} /></span></Tooltip>) });
    cols.push(
        { field: 'public_ip', headerName: 'IP חיצוני', width: 125, renderCell: p => <span dir="ltr">{p.row.public_ip || ''}</span> },
        { field: 'private_ip', headerName: 'IP פנימי', width: 125, renderCell: p => <span dir="ltr">{p.row.private_ip || ''}</span> },
        { field: 'user_name', headerName: 'משתמש', minWidth: 140, flex: 0.8, renderCell: p => <span dir="ltr">{p.row.user_name || ''}</span> },
        { field: 'os_name', headerName: 'מערכת הפעלה', minWidth: 170, flex: 1, valueGetter: (_v, r) => shortOs(r.os_name) },
        { field: 'cpu', headerName: 'מעבד', minWidth: 180, flex: 1 },
        { field: 'ram_mb', headerName: 'זיכרון', width: 85, type: 'number', renderCell: p => ram(p.row.ram_mb) },
        { field: 'manufacturer', headerName: 'יצרן', width: 120 },
        // hidden at first
        { field: 'site', headerName: 'אתר (Site)', minWidth: 120, valueGetter: (_v, r) => siteOf(r) },
        { field: 'tag', headerName: 'Tag', minWidth: 110, valueGetter: (_v, r) => tagOf(r) },
        { field: 'department', headerName: 'מחלקה', width: 120, valueGetter: (_v, r) => r.props?.[2] || '' },
        { field: 'device_type', headerName: 'סוג מכשיר', width: 120, valueGetter: (_v, r) => r.props?.[3] || '' },
        { field: 'model', headerName: 'דגם', minWidth: 140 },
        { field: 'serial', headerName: 'מספר סידורי', width: 150, renderCell: p => <span dir="ltr">{p.row.serial || ''}</span> },
        { field: 'mac', headerName: 'MAC', width: 150, renderCell: p => <span dir="ltr">{p.row.mac || ''}</span> },
        { field: 'domain', headerName: 'דומיין', width: 140, renderCell: p => <span dir="ltr">{p.row.domain || ''}</span> },
        { field: 'cpu_cores', headerName: 'ליבות', width: 70, type: 'number' },
        { field: 'client_version', headerName: 'גרסת סוכן', width: 120, renderCell: p => (isOldAgent(p.row, opts.newest)
            ? <Tooltip title={`ישנה מהגרסה החדשה בשרת (${opts.newest})`}><Chip size="small" color="warning" variant="outlined" label={p.row.client_version} /></Tooltip>
            : <span dir="ltr">{p.row.client_version === '0.0' ? '—' : p.row.client_version}</span>) },
        { field: 'last_connected_at', headerName: 'חיבור אחרון', width: 140, valueGetter: (_v, r) => (r.status === 'online' ? '9' : r.last_connected_at || ''),
            renderCell: p => lastSeen(p.row) },
        { field: 'last_boot_at', headerName: 'הפעלה אחרונה', width: 140, valueGetter: (_v, r) => r.last_boot_at || '', renderCell: p => (p.row.last_boot_at ? dt(p.row.last_boot_at) : '—') },
    );
    return cols;
};

/** columns hidden at first (the «עמודות» button shows them) */
export const HIDDEN: Record<string, boolean> = {
    site: false, tag: false, department: false, device_type: false, model: false, serial: false, mac: false, domain: false, cpu_cores: false,
    client_version: false, last_connected_at: false, last_boot_at: false,
};

/** a cell for the CSV export: what the column shows, as text */
export const csvCell = (col: GridColDef<ScMachine>, r: ScMachine): string => {
    let v: unknown;
    if (col.field === 'ram_mb') v = r.ram_mb ?? '';
    else if (col.field === 'last_connected_at') v = lastSeen(r);
    else if (col.field === 'last_boot_at') v = r.last_boot_at ? dt(r.last_boot_at) : '';
    else if (col.valueGetter) v = (col.valueGetter as (v: unknown, r: ScMachine) => unknown)(undefined, r);
    else v = (r as unknown as Record<string, unknown>)[col.field];
    return v === null || v === undefined ? '' : String(v);
};

/** Hebrew labels of the GuestInfo / session fields (unknown ones are shown by their own name) */
export const GUEST_LABELS: Record<string, string> = {
    MachineName: 'שם המחשב', MachineDomain: 'דומיין / קבוצת עבודה', MachineDescription: 'תיאור', LoggedOnUserName: 'משתמש מחובר',
    LoggedOnUserDomain: 'דומיין המשתמש', PrivateNetworkAddress: 'IP פנימי', HardwareNetworkAddress: 'MAC', MachineSerialNumber: 'מספר סידורי',
    MachineManufacturerName: 'יצרן', MachineModel: 'דגם', MachineProductNumber: 'מק״ט', ProcessorName: 'מעבד', ProcessorVirtualCount: 'ליבות לוגיות',
    ProcessorArchitecture: 'ארכיטקטורה', SystemMemoryTotalMegabytes: 'זיכרון (MB)', SystemMemoryAvailableMegabytes: 'זיכרון פנוי (MB)',
    OperatingSystemName: 'מערכת הפעלה', OperatingSystemVersion: 'גרסת מערכת', OperatingSystemManufacturerName: 'יצרן המערכת',
    OperatingSystemLanguage: 'שפת המערכת', OperatingSystemInstallationTime: 'התקנת המערכת', TimeZoneName: 'אזור זמן', TimeZoneOffsetHours: 'הפרש שעות',
    LastBootTime: 'הפעלה אחרונה', LastActivityTime: 'פעילות אחרונה של המשתמש', IsLocalAdminPresent: 'מנהל מקומי', Attributes: 'מאפיינים',
};
export const SESSION_LABELS: Record<string, string> = {
    SessionType: 'סוג', Host: 'מארח', IsPublic: 'ציבורית', Code: 'קוד', IsEnded: 'הסתיימה', IsDeleted: 'נמחקה', Attributes: 'מאפיינים',
    GuestClientVersion: 'גרסת סוכן', GuestNetworkAddress: 'IP חיצוני', GuestInfoUpdateTime: 'עדכון פרטי המחשב', FirstEventTime: 'נוצר ב-ScreenConnect',
    LastEventTime: 'אירוע אחרון', LastConnectedEventTime: 'התחברות אחרונה (כלשהי)', LastDisconnectedEventTime: 'ניתוק אחרון (כלשהו)',
    LastGuestConnectedEventTime: 'התחברות אחרונה של הסוכן', LastGuestDisconnectedEventTime: 'ניתוק אחרון של הסוכן',
    LastHostConnectedEventTime: 'התחברות אחרונה של טכנאי', LastInitiatedJoinEventTime: 'בקשת התחברות אחרונה', LastInitiatedJoinEventHost: 'הטכנאי האחרון',
    LastAcknowledgementEventTime: 'אישור אחרון', LastNeedsAcknowledgementEventTime: 'ממתין לאישור', LastConsentRequiredModifiedTime: 'שינוי דרישת הסכמה',
    LastRanAutoReinstallEventTime: 'התקנה מחדש אוטומטית אחרונה',
};

/** a value of the «all fields» table: times in Israel time, booleans in words */
export const fieldValue = (v: unknown): string => {
    if (v === null || v === undefined || v === '') return '—';
    if (typeof v === 'boolean') return v ? 'כן' : 'לא';
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(v)) return dt(v.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(v) ? v : `${v}Z`);
    if (typeof v === 'object') return JSON.stringify(v);
    return String(v);
};

/** one line about the last sync */
export const syncText = (s?: ScLastSync) => {
    if (!s?.at) return 'עוד לא היה סנכרון';
    const c = s.counts || {};
    const what = s.kind === 'full' ? `רשימה מלאה: ${c.total ?? 0} מחשבים, ${c.added ?? 0} חדשים${c.removed ? `, ${c.removed} הוסרו` : ''}` : `שינויים: ${c.total ?? 0} מחשבים`;
    return `${ago(s.at)} · ${s.ok ? what : 'נכשל'}`;
};

/** the icon colour of a ScreenConnect computer: green when connected (the same in every table, owner 2026-11-26) */
export const SC_COLOR: Record<string, string> = { online: '#16a34a', offline: '#64748b', never: '#94a3b8' };
