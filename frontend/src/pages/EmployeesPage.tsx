/**
 * Company employees (docs/PROJECT_STATE.md §5.3): a table built from the company's field schema
 * (components/Employees/*), search, status filter, bulk actions, typed add / edit form, field editor,
 * Excel import wizard with column mapping, export and template.
 * Rendered inside the portfolio (company passed in) or at /companies/:id/employees (loaded here).
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link as RouterLink, useParams, useSearchParams } from 'react-router-dom';
import { DataGrid, gridExpandedSortedRowIdsSelector, useGridApiRef, type GridColDef, type GridRenderCellParams, type GridRowSelectionModel } from '@mui/x-data-grid';
import { heIL } from '@mui/x-data-grid/locales';
import {
    Alert, Badge, Box, Button, Chip, CircularProgress, IconButton, InputAdornment, ListItemIcon, ListItemText, Menu, MenuItem,
    Paper, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, CheckBoxOutlined as YesIcon, DeleteOutline as DeleteIcon, Download as DownloadIcon,
    EditOutlined as EditIcon, Close as ClearIcon, PersonOff as LeftIcon, PersonOutline as ActiveIcon,
    Search as SearchIcon, TableChart as TemplateIcon, Tune as FieldsIcon, UploadFile as ImportIcon,
    ViewColumn as ViewIcon, Star as StarIcon, SupportAgent as ServiceMainIcon, CloudUpload as PushIcon, Undo as DiscardIcon, Public as SiteAccessIcon, Star as VipIcon,
    CallMerge as MergeIcon, VisibilityOff as HiddenIcon, Link as SuggestIcon,
    Keyboard as SrcManualIcon, AccountTree as SrcAdIcon,
    CheckCircle as StSyncedIcon, ErrorOutline as StErrorIcon, ReportProblem as StConflictIcon, Block as StBlockedIcon, CloudOff as StNewIcon,
    HourglassTop as PendingIcon, TaskAlt as ApprovedIcon, History as HistoryIcon, Password as PasswordIcon, MailOutline as MailIcon, PendingActions as StWaitingIcon,
} from '@mui/icons-material';
import { SitePasswordCell } from '../components/Employees/SitePasswordCell';
import { DevicesCell, EmployeeDevicesDialog } from '../components/Employees/EmployeeDevices';
import { ScMachineActions } from '../components/ScreenConnect/ScMachineActions';
import { machineLabel } from '../components/Employees/importSources';
import { ExcelSourceIcon, M365SourceIcon, PrioritySourceIcon } from '../components/Employees/sourceIcons';
import { ViewTemplatesMenu } from '../components/Employees/ViewTemplatesMenu';
import { EmployeeViewDialog } from '../components/Employees/EmployeeViewDialog';
import type { EmpView } from '../components/Employees/employeeFields';
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { useSnackbar } from 'notistack';
import { api, type Company, type EmpDevices, type EmpScMachine, type EmpWaiting, type Employee } from '../api/client';
import { MergeDialog, type MergeTarget } from '../components/Employees/MergeDialog';
import { EmployeeMailDialog } from '../components/Employees/EmployeeMailDialog';
import { ConflictDialog, HiddenDialog, HistoryDialog, SuggestionsDialog } from '../components/Employees/EmployeeSyncDialogs';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { fieldValue, formatValue, type EmpField, type EmpSettings } from '../components/Employees/employeeFields';
import { EmployeeFieldsDialog } from '../components/Employees/EmployeeFieldsDialog';
import { EmployeeFormDialog } from '../components/Employees/EmployeeFormDialog';
import { EmployeeImportDialog } from '../components/Employees/EmployeeImportDialog';
import { EmployeesSyncBar } from '../components/PrioritySync/EmployeesSyncBar';
import { useSettings } from '../contexts/SettingsContext';
import { apiErrorText } from '../utils/passwords';
import { COMPACT_BAR_SX } from '../utils/compactBar';
import type { EmployeeDeleteResult } from '../types/prioritySync';

interface EmployeesPageProps {
    company?: Company;
    onCompanyUpdate?: () => void;
}

type StatusFilter = 'all' | 'active' | 'left';
/** one state per row against Priority (owner 2026-10-19: intuitive — what is it, what will happen, why not) */
interface PState { label: string; color: 'default' | 'success' | 'info' | 'warning' | 'error'; tip: string; open?: 'conflict' | 'suggestions'; testid: string;
    icon: React.ElementType; count?: number }
/** where the row came from — a small icon, the name on hover (owner 2026-10-20) */
const SOURCE: Record<string, { label: string; icon: React.ElementType; color: string }> = {
    '': { label: 'הוזן בפורטל', icon: SrcManualIcon, color: '#607d8b' }, manual: { label: 'הוזן בפורטל', icon: SrcManualIcon, color: '#607d8b' },
    excel: { label: 'ייבוא מ-Excel', icon: ExcelSourceIcon, color: '#1d6f42' }, m365: { label: 'Microsoft 365', icon: M365SourceIcon, color: '#0078d4' },
    ad: { label: 'Active Directory', icon: SrcAdIcon, color: '#5c6bc0' }, priority: { label: 'Priority', icon: PrioritySourceIcon, color: '#8e24aa' },
};
const EMPTY_SELECTION: GridRowSelectionModel = { type: 'include', ids: new Set() };

const ValueCell: React.FC<{ field: EmpField; value: unknown }> = ({ field, value }) => {
    const text = formatValue(field, value);
    if (!text) return null;
    const link = { color: 'primary.main', textDecoration: 'none', '&:hover': { textDecoration: 'underline' } };
    if (field.type === 'email') return <Box component="a" href={`mailto:${text}`} dir="ltr" sx={link} onClick={e => e.stopPropagation()}>{text}</Box>;
    if (field.type === 'phone') return <Box component="a" href={`tel:${text.replace(/[^\d+]/g, '')}`} dir="ltr" sx={link} onClick={e => e.stopPropagation()}>{text}</Box>;
    if (field.type === 'url') return <Box component="a" href={/^https?:/i.test(text) ? text : `https://${text}`} target="_blank" rel="noopener" dir="ltr" sx={link} onClick={e => e.stopPropagation()}>{text}</Box>;
    if (field.type === 'checkbox') return value ? <YesIcon fontSize="small" color="success" /> : <Typography variant="body2" color="text.disabled">—</Typography>;
    return <span title={text}>{text}</span>;
};

const SERVICE_MAIN = 'EPIL_SITESERVMAIN';
const SITE_ACCESS = 'EPIL_SITESERV';     // «גישה לאתר הלקוחות» — a click writes it to Priority at once (owner 2026-10-18)
const VIP = 'POSITIONCODE';              // «קוד תפקיד» = VIP: faint = empty in Priority, bright = «VIP» (owner 2026-10-18)
const isVip = (v: unknown) => String(v ?? '').trim().toUpperCase() === 'VIP';
const KIND_LABEL: Record<string, string> = { fields: 'שינויים בפרטים', new: 'איש קשר חדש', approved: 'אושר מ-M365 / AD', password: 'סיסמה לאתר', status: 'סטטוס',
    conflict: 'סתירה', refused: 'ערך ש-Priority סירבה לו' };
const PROPOSAL_SRC: Record<string, string> = { m365: 'Microsoft 365', ad: 'Active Directory', excel: 'ייבוא Excel', manual: 'עריכה בפורטל', merge: 'איחוד', priority: 'Priority' };
const activeProposals = (e: Employee) => Object.fromEntries(Object.entries(e.proposed || {}).filter(([, p]) => !p.dismissed));
/** approved on the M365 / AD tab, not sent to Priority yet (owner 2026-10-17) */
const approvedWaiting = (e: Employee) => !!e.m365_pending?.approved;
/** typed / Excel without a contact: created in Priority only by «שליחה ל-Priority» (owner 2026-10-17) */
const newForPriority = (e: Employee) => !e.priority_linked && !['m365', 'ad'].includes(e.source || '') && !e.terminated_date && !e.delete_due_at;
/** a field with a change waiting for «שליחה ל-Priority»: Priority's value + an orange dot; the new one on hover */
type Proposal = NonNullable<Employee['proposed']>[string];
const ProposalCell: React.FC<{ field: EmpField; value: unknown; proposal: Proposal }> = ({ field, value, proposal }) => (
    <Tooltip title={<Box sx={{ p: 0.5 }}>
        <div>ב-Priority: <b>{formatValue(field, value) || '(ריק)'}</b></div>
        <div>בפורטל: <b>{formatValue(field, proposal.new) || '(ריק)'}</b></div>
        <div style={{ opacity: 0.8 }}>מקור: {PROPOSAL_SRC[proposal.src] || proposal.src} · {new Date(proposal.at).toLocaleString('he-IL')}</div>
        {proposal.conflict ? <div style={{ marginTop: 4 }}><b>סתירה:</b> {proposal.conflict.why}</div>
            : proposal.refused ? <div style={{ marginTop: 4 }}><b>Priority סירבה:</b> {proposal.refused}</div>
                : <div style={{ opacity: 0.8 }}>יישלח רק בלחיצה על «שליחה ל-Priority»</div>}
    </Box>}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, width: '100%', minWidth: 0 }} data-testid="emp-proposal">
            <Box component="span" sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: proposal.conflict || proposal.refused ? 'error.main' : 'warning.main', flex: 'none' }} />
            <Box sx={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}><ValueCell field={field} value={value} /></Box>
        </Box>
    </Tooltip>
);
const VipCell: React.FC<{ value: unknown; onToggle: () => void }> = ({ value, onToggle }) => {
    const on = isVip(value);
    const other = !on && String(value ?? '').trim();
    if (other) return <Tooltip title="קוד תפקיד אחר ב-Priority — לא VIP"><span>{other}</span></Tooltip>;
    return (
        <Tooltip title={on ? 'VIP — לחצו להסרה (מתעדכן ב-Priority)' : 'סימון כ-VIP (ב-Priority ייכתב VIP בקוד התפקיד)'}>
            <IconButton size="small" onClick={ev => { ev.stopPropagation(); onToggle(); }} aria-label="VIP" data-testid="emp-vip"
                sx={{ opacity: on ? 1 : 0.3, color: on ? '#f9a825' : undefined }}><VipIcon fontSize="small" /></IconButton>
        </Tooltip>
    );
};
/** a customer-site flag switched by a click and written to Priority at once (routers/employee_site.py) */
const SiteFlagCell: React.FC<{ on: boolean; onToggle: () => void; access?: boolean }> = ({ on, onToggle, access }) => {
    const name = access ? 'גישה לאתר הלקוחות' : 'משתמש ראשי באתר הלקוחות';
    return (
        <Tooltip title={on ? `${name} — לחצו להסרה (מתעדכן ב-Priority)` : `סימון: ${name} (מתעדכן ב-Priority)`}>
            <IconButton size="small" color={on ? (access ? 'success' : 'primary') : 'default'} onClick={ev => { ev.stopPropagation(); onToggle(); }}
                aria-label={name} data-testid={access ? 'emp-site-access' : 'emp-service-main'} sx={{ opacity: on ? 1 : 0.35 }}>
                {access ? <SiteAccessIcon fontSize="small" /> : <ServiceMainIcon fontSize="small" />}</IconButton>
        </Tooltip>
    );
};

export const EmployeesPage = ({ company: companyProp, onCompanyUpdate }: EmployeesPageProps) => {
    const { enqueueSnackbar, closeSnackbar } = useSnackbar();
    const { user } = useAuth();
    const params = useParams();
    const canEdit = checkPermission(user, 'portfolio.employees', 'write');
    const canSeePw = checkPermission(user, 'portfolio.employee_passwords', 'read');      // «סיסמה לאתר» (every view is audited)
    const canPw = checkPermission(user, 'portfolio.employee_passwords', 'write');
    const canMail = checkPermission(user, 'portfolio.employee_mail', 'write');             // «שליחת מייל» to the marked (owner 2026-10-27)
    const canApprove = checkPermission(user, 'portfolio.employee_approve', 'write');   // «שליחה ל-Priority» / «ביטול» (owner 2026-10-17)
    const syncModuleOn = useSettings().isModuleEnabled('priority_sync');   // «ניהול» → «מודולים»: the sync bar only while it is on

    // /companies/:id/employees renders the page without a company: load it (the route used to load forever)
    const [loadedCompany, setLoadedCompany] = useState<Company | null>(null);
    useEffect(() => {
        if (!companyProp && params.id) api.getCompany(params.id).then(setLoadedCompany).catch(() => enqueueSnackbar('החברה לא נמצאה', { variant: 'error' }));
    }, [companyProp, params.id, enqueueSnackbar]);
    const company = companyProp ?? loadedCompany ?? undefined;

    const [employees, setEmployees] = useState<Employee[]>([]);
    const [settings, setSettings] = useState<EmpSettings | null>(null);
    const [loading, setLoading] = useState(true);
    const [search, setSearch] = useState('');
    const [status, setStatus] = useState<StatusFilter>('all');
    const [selection, setSelection] = useState<GridRowSelectionModel>(EMPTY_SELECTION);
    const [editing, setEditing] = useState<Employee | null | undefined>(undefined);   // undefined = closed, null = new
    const [fieldsOpen, setFieldsOpen] = useState(false);
    const [importOpen, setImportOpen] = useState(false);
    const [exportAnchor, setExportAnchor] = useState<HTMLElement | null>(null);
    const [siteAnchor, setSiteAnchor] = useState<HTMLElement | null>(null);
    const [siteBusy, setSiteBusy] = useState(false);
    const [syncKey, setSyncKey] = useState(0);

    // what Microsoft 365 / AD brought and is not approved yet: it waits on its own tab, not here (owner 2026-10-13)
    const [waiting, setWaiting] = useState<EmpWaiting | null>(null);
    // «הצעות קישור», «איחוד», contradictions, «מוסתרים» (owner 2026-10-19); ?suggestions=1 — the bell's link opens the list
    const [searchParams] = useSearchParams();
    const [suggOpen, setSuggOpen] = useState(searchParams.get('suggestions') === '1');
    const [mergeTarget, setMergeTarget] = useState<MergeTarget | null>(null);
    const [conflictFor, setConflictFor] = useState<Employee | null>(null);
    const [hiddenOpen, setHiddenOpen] = useState(false);
    const [mailOpen, setMailOpen] = useState(false);
    const [historyFor, setHistoryFor] = useState<Employee | null>(null);
    // computers (owner 2026-11-26): ScreenConnect ↔ employees, Acronis ↔ ScreenConnect — the column shows only with the ScreenConnect right
    const [devices, setDevices] = useState<EmpDevices | null>(null);
    const [devicesFor, setDevicesFor] = useState<Employee | null>(null);
    const [scFor, setScFor] = useState<{ m: EmpScMachine; e: Employee } | null>(null);     // one click on a computer's icon
    const loadDevices = useCallback(() => {
        if (company) api.employeeDevices(company.id).then(setDevices).catch(() => setDevices(null));
    }, [company]);
    useEffect(() => { loadDevices(); }, [loadDevices, employees]);        // again after every reload (a merge moves computers)
    const changesRef = React.useRef(-1);        // the «changes» count the list was read with (the minute check below)
    const load = useCallback(async () => {
        if (!company) return;
        try {
            const [list, s] = await Promise.all([api.getEmployees(company.id), api.getEmployeeSettings(company.id)]);
            setEmployees(list);
            setSettings(s);
            api.employeesWaiting(company.id).then(w => { setWaiting(w); changesRef.current = w.changes; }).catch(() => setWaiting(null));
        } catch {
            enqueueSnackbar('שגיאה בטעינת עובדים', { variant: 'error' });
        } finally {
            setLoading(false);
        }
    }, [company, enqueueSnackbar]);
    useEffect(() => { setLoading(true); setSelection(EMPTY_SELECTION); load(); }, [load]);
    // changes that arrive while the page is open (the M365 / AD sync, another user) — the «שליחה ל-Priority» buttons
    // appear without a reload (owner 2026-10-18): a light check every minute, the list is read again only when it changed
    useEffect(() => {
        if (!company) return;
        const t = window.setInterval(() => {
            if (document.hidden) return;
            api.employeesWaiting(company.id).then(w => {
                if (changesRef.current !== -1 && w.changes !== changesRef.current) load();
                changesRef.current = w.changes;
            }).catch(() => undefined);
        }, 60000);
        return () => window.clearInterval(t);
    }, [company, load]);

    const visible = useMemo(() => settings?.fields.filter(f => f.visible) ?? [], [settings]);
    // column views (owner 2026-10-13): '' = the fields «in the table», 'priority' = every Priority column as in Priority,
    // or a saved view; the choice is remembered per company in this browser, the main one comes from the settings
    const viewKey = `emp.view.${company?.id || ''}`;
    const [viewPick, setViewPick] = useState<string | null>(() => { try { return localStorage.getItem(viewKey); } catch { return null; } });
    const [viewDlg, setViewDlg] = useState<{ view: EmpView | null } | null>(null);
    const views = useMemo(() => settings?.views || [], [settings]);
    const viewId = viewPick !== null && (viewPick === '' || viewPick === 'priority' || views.some(v => v.id === viewPick)) ? viewPick : (settings?.default_view || '');
    const pickView = (id: string) => { setViewPick(id); try { localStorage.setItem(viewKey, id); } catch { /* private mode */ } };
    const colFields = useMemo(() => {
        const all = settings?.fields || [];
        if (viewId === 'priority') {
            const order = settings?.priority_order || [];
            return all.filter(f => f.priority).sort((a, b) => order.indexOf(a.priority as string) - order.indexOf(b.priority as string));
        }
        const v = views.find(x => x.id === viewId);
        if (v) return v.columns.map(k => all.find(f => f.key === k)).filter((f): f is NonNullable<typeof f> => !!f);
        return visible.filter(f => f.in_table);
    }, [settings, viewId, views, visible]);
    const saveViews = async (next: EmpView[], main: string) => {
        if (!company) return;
        try { const s2 = await api.saveEmployeeViews(company.id, next, main); setSettings(st => (st ? { ...st, views: s2.views, default_view: s2.default_view } : st)); enqueueSnackbar('התצוגה נשמרה', { variant: 'success' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); throw e; }
    };
    const counts = useMemo(() => ({
        all: employees.length,
        active: employees.filter(e => !e.terminated_date).length,
        left: employees.filter(e => !!e.terminated_date).length,
    }), [employees]);

    const rows = useMemo(() => {
        const q = search.trim().toLowerCase();
        return employees.filter(e => {
            if (status === 'active' && e.terminated_date) return false;
            if (status === 'left' && !e.terminated_date) return false;
            if (!q) return true;
            return [e.full_name, ...visible.map(f => formatValue(f, fieldValue(e, f)))].some(v => String(v || '').toLowerCase().includes(q));
        });
    }, [employees, search, status, visible]);

    // ?emp=<id> — the contact's link in a ticket (owner 2026-11-26): that employee is shown (search / status cleared if they
    // hide it), the grid goes to its page and scrolls to it, and the row stays marked
    const focusId = searchParams.get('emp');
    const gridApi = useGridApiRef();
    const focusDone = React.useRef<string | null>(null);
    useEffect(() => {
        if (!focusId || focusDone.current === focusId || loading) return;
        if (!employees.some(e => e.id === focusId)) return;
        if (!rows.some(r => r.id === focusId)) { setSearch(''); setStatus('all'); return; }
        focusDone.current = focusId;
        const go = () => {
            const api = gridApi.current;
            if (!api) return;
            const idx = gridExpandedSortedRowIdsSelector(gridApi).indexOf(focusId);
            if (idx < 0) return;
            const size = api.state.pagination.paginationModel.pageSize;
            api.setPage(Math.floor(idx / size));
            setTimeout(() => api.scrollToIndexes({ rowIndex: idx }), 50);
        };
        setTimeout(go, 50);
    }, [focusId, loading, employees, rows, gridApi]);

    const selectedIds = useMemo(() => {
        if (selection.type === 'exclude') return rows.map(r => r.id).filter(id => !selection.ids.has(id));
        return Array.from(selection.ids).map(String).filter(id => rows.some(r => r.id === id));
    }, [selection, rows]);

    // Employees with a contact in Priority wait N days (cancellable) before they are deleted here and there (Priority sync)
    const deleted = (r: EmployeeDeleteResult) => {
        const parts = [];
        if (r.deleted) parts.push(`${r.deleted} עובדים נמחקו והוסתרו — הסנכרון לא יחזיר אותם (אפשר לשחזר ב«מוסתרים»)`);
        if (r.pending) parts.push(`${r.pending} עובדים מקושרים ל-Priority יימחקו בעוד ${r.delay_days} ימים — עד אז אפשר לבטל`);
        enqueueSnackbar(parts.join(' · ') || 'לא נמחק דבר', { variant: 'success', autoHideDuration: 9000 });
        if (r.mail_error) enqueueSnackbar(`המייל לקבוצת Creator לא נשלח: ${r.mail_error}`, { variant: 'warning' });
        setSyncKey(k => k + 1);
        load();
    };
    const remove = async (e: Employee) => {
        if (!company) return;
        const msg = e.priority_linked ? `למחוק את העובד «${e.full_name}»? הוא מקושר לאיש קשר ב-Priority — יימחק גם שם אחרי תקופת ההמתנה, ובפורטל יוסתר.`
            : `למחוק את העובד «${e.full_name}»? הוא יוסתר ולא יחזור בסנכרון (אפשר לשחזר ב«מוסתרים»).`;
        if (!window.confirm(msg)) return;
        try { deleted(await api.deleteEmployee(company.id, e.id)); }
        catch (err) { enqueueSnackbar(apiErrorText(err, 'שגיאה במחיקה'), { variant: 'error' }); }
    };
    const bulkDelete = async () => {
        if (!company || !selectedIds.length) return;
        const linked = employees.filter(e => selectedIds.includes(e.id) && e.priority_linked).length;
        if (!window.confirm(`למחוק ${selectedIds.length} עובדים?${linked ? ` ${linked} מהם מקושרים ל-Priority — יימחקו גם שם אחרי תקופת ההמתנה.` : ''}`)) return;
        try {
            deleted(await api.bulkDeleteEmployees(company.id, selectedIds));
            setSelection(EMPTY_SELECTION);
        } catch (err) { enqueueSnackbar(apiErrorText(err, 'שגיאה במחיקה'), { variant: 'error' }); }
    };
    const bulkStatus = async (left: boolean) => {
        if (!company || !selectedIds.length) return;
        try {
            const r = await api.bulkEmployeeStatus(company.id, selectedIds, left ? new Date().toISOString() : null);
            enqueueSnackbar(left ? `${r.updated} עובדים סומנו כלא פעילים` : `${r.updated} עובדים חזרו לפעילים`, { variant: 'success' });
            setSelection(EMPTY_SELECTION);
            load();
        } catch {
            enqueueSnackbar('שגיאה בעדכון הסטטוס', { variant: 'error' });
        }
    };
    // «סיסמה חדשה למסומנים» (owner 2026-10-20): new site passwords for the marked employees; optionally sent to Priority at once
    const bulkPasswords = async () => {
        if (!company || !selectedIds.length) return;
        const linked = employees.filter(e => selectedIds.includes(e.id) && e.has_site_password).length;
        if (!window.confirm(`ליצור סיסמה חדשה לאתר הלקוחות ל-${selectedIds.length} עובדים?${linked ? ` ל-${linked} מהם כבר יש סיסמה — היא תוחלף.` : ''}`)) return;
        try {
            const r = await api.newEmployeePasswords(company.id, selectedIds);
            enqueueSnackbar(`נוצרו ${r.count} סיסמאות — הן ממתינות ל«שליחה ל-Priority»`, { variant: 'success' });
            await load();
            if (canApprove && syncModuleOn && waiting?.uses_priority && r.count
                && window.confirm(`לשלוח עכשיו ל-Priority את ${r.count} הסיסמאות (וכל שינוי אחר שממתין אצל העובדים האלה)?`)) await pushProposals(r.ids);
        } catch (err) { enqueueSnackbar(apiErrorText(err, 'יצירת הסיסמאות נכשלה'), { variant: 'error' }); }
    };
    // «גישה לאתר» for the marked ones (owner 2026-10-22): one Priority write per employee whose flag changes
    const bulkSiteAccess = async (value: boolean) => {
        setSiteAnchor(null);
        if (!company || !selectedIds.length) return;
        const linked = employees.filter(e => selectedIds.includes(e.id) && e.priority_linked).length;
        if (!linked) { enqueueSnackbar('אף אחד מהמסומנים עוד לא איש קשר ב-Priority — הגישה תיקבע כשייווצרו שם', { variant: 'info' }); return; }
        if (!window.confirm(`${value ? 'לתת' : 'להסיר'} «גישה לאתר הלקוחות» ל-${linked} עובדים? זה נכתב ב-Priority מיד, לכל עובד בנפרד`
            + ` (מי שכבר ${value ? 'עם גישה' : 'בלי גישה'} — בלי פנייה ל-Priority).${selectedIds.length > linked ? ` ${selectedIds.length - linked} מסומנים אינם ב-Priority ולא ישתנו.` : ''}`)) return;
        setSiteBusy(true);
        try {
            const r = await api.bulkSiteAccess(company.id, selectedIds, value);
            const parts = [r.done ? `${r.done} עודכנו` : '', r.same ? `${r.same} כבר היו כך` : '', r.skipped.length ? `${r.skipped.length} לא ב-Priority` : '',
                r.failed.length ? `${r.failed.length} נכשלו: ${r.failed.slice(0, 3).map(f => `${f.name} — ${f.error}`).join('; ')}` : ''].filter(Boolean);
            enqueueSnackbar(`גישה לאתר הלקוחות: ${parts.join(' · ') || 'אין שינוי'}`, { variant: r.failed.length ? 'warning' : 'success', autoHideDuration: r.failed.length ? 15000 : 5000 });
            await load();
        } catch (err) { enqueueSnackbar(apiErrorText(err, 'העדכון נכשל'), { variant: 'error' }); } finally { setSiteBusy(false); }
    };
    const exportAs = async (format: 'excel' | 'csv') => {
        setExportAnchor(null);
        if (!company) return;
        try {
            await api.exportEmployees(company.id, format, colFields.map(f => f.key));   // the columns of the chosen view
        } catch {
            enqueueSnackbar('שגיאה בייצוא', { variant: 'error' });
        }
    };

    // «שליחה ל-Priority» / «ביטול» of the changes waiting on Priority-linked employees (backend services/employee_proposals.py)
    const [pushing, setPushing] = useState(false);
    const pushProposals = async (ids: string[]) => {
        if (pushing) return;                    // one sending at a time (2026-10-20: a second click said «nothing sent»)
        setPushing(true);
        const wait = enqueueSnackbar(`שולח ל-Priority (${ids.length} עובדים)…`, { variant: 'info', persist: true });
        try {
            const r = await api.pushEmployeeProposals(company!.id, ids);
            // what really happened, not how many were asked (owner 2026-10-19: «15 synced» while nothing reached Priority)
            const c = r.counts as Record<string, number>;
            const bad = r.rows.filter(x => x.status === 'error');
            const skipped = r.rows.filter(x => x.status === 'skipped');
            const done = (c.create || 0) + (c.update || 0) + (c.deactivate || 0);
            const parts = [c.create ? `${c.create} נוצרו` : '', c.update ? `${c.update} עודכנו` : '', c.deactivate ? `${c.deactivate} סומנו לא פעילים` : '',
                bad.length ? `${bad.length} נכשלו: ${bad[0].message}` : '', skipped.length ? `${skipped.length} לא נשלחו: ${skipped[0].message || 'אין מה לשלוח'}` : ''].filter(Boolean);
            const upToDate = !parts.length && r.rows.length > 0 && r.rows.every(x => x.action === 'unchanged');
            enqueueSnackbar(parts.length ? `Priority: ${parts.join(' · ')}` : upToDate ? 'הכול כבר מעודכן ב-Priority — לא היה מה לשלוח' : 'לא נשלח דבר ל-Priority',
                { variant: bad.length || skipped.length ? 'warning' : upToDate || done ? 'success' : 'warning', autoHideDuration: bad.length || skipped.length ? 12000 : 6000 });
            load();
        } catch (err) { enqueueSnackbar(apiErrorText(err, 'השליחה ל-Priority נכשלה'), { variant: 'error' }); }
        finally { closeSnackbar(wait); setPushing(false); }
    };
    const discardProposals = async (ids: string[]) => {
        const one = ids.length === 1 ? employees.find(x => x.id === ids[0]) : undefined;
        const msg = one && approvedWaiting(one)
            ? `לבטל את האישור של «${one.full_name}»? העובד יוסר מ«עובדים», יחזור ללשונית האישור (${one.source === 'ad' ? 'Active Directory' : 'Microsoft 365'}) ולא יישלח ל-Priority.`
            : ids.length > 1 ? `לבטל את השינויים / האישורים של ${ids.length} עובדים? שום דבר לא יישלח ל-Priority; עובדים שאושרו יחזרו ללשונית האישור.` : 'לבטל את השינויים? הם לא יישלחו ל-Priority.';
        if (!window.confirm(msg)) return;
        try { await api.discardEmployeeProposals(company!.id, ids); load(); } catch (err) { enqueueSnackbar(apiErrorText(err, 'הביטול נכשל'), { variant: 'error' }); }
    };
    /** something waits for «שליחה ל-Priority»: field changes, an approved person, a new one, a password, a status (backend priority_changes) */
    const changesOf = (e: Employee) => (e.priority_changes || []).filter(x => x !== 'new' || !!waiting?.uses_priority);
    const waits = (e: Employee) => changesOf(e).length > 0;
    const priorityState = (e: Employee): PState | null => {
        if (!waiting?.uses_priority || !syncModuleOn) return null;
        const blocked = e.priority_blocked || [];
        if (e.priority_error) return { label: 'שגיאה מ-Priority', color: 'error', testid: 'emp-state-error', icon: StErrorIcon,
            tip: `בשליחה האחרונה (${new Date(e.priority_error.at).toLocaleString('he-IL')}) Priority סירבה:\n${e.priority_error.text}` };
        const conflict = blocked.find(x => x.kind === 'conflict' || x.kind === 'refused');
        if (conflict) return { label: conflict.kind === 'conflict' ? 'סתירה — לבחירה' : 'Priority סירבה לערך', color: 'error', open: 'conflict', testid: 'emp-state-conflict', icon: StConflictIcon,
            tip: `${conflict.blocked}\nלחצו כדי לראות ולבחור.` };
        if (e.link_suggestions) return { label: 'הצעת קישור', color: 'warning', open: 'suggestions', testid: 'emp-state-suggestion', icon: SuggestIcon,
            tip: 'נמצא עובד / איש קשר ב-Priority שנראה כמו אותו אדם. לחצו כדי להשוות ולאחד — או לסמן «לא אותו אדם».' };
        const ch = changesOf(e);
        if (ch.length) return { label: `ממתין לשליחה (${ch.length})`, color: 'info', testid: 'emp-state-waiting', icon: StWaitingIcon, count: ch.length,
            tip: `ממתין ל«שליחה ל-Priority»: ${ch.map(k => KIND_LABEL[k] || k).join(', ')}${blocked.length ? `\nלא יישלח: ${blocked.map(x => x.blocked).join(' · ')}` : ''}` };
        if (blocked.length) return { label: 'לא יישלח', color: 'default', testid: 'emp-state-blocked', icon: StBlockedIcon, tip: blocked.map(x => x.blocked).join('\n') };
        if (e.priority_linked) return { label: 'מסונכרן עם Priority', color: 'success', testid: 'emp-state-synced', icon: StSyncedIcon, tip: 'מקושר לאיש קשר ב-Priority ואין שינויים שממתינים' };
        if (newForPriority(e)) return { label: 'עוד לא ב-Priority', color: 'default', testid: 'emp-new-for-priority', icon: StNewIcon, tip: 'אין לו איש קשר ב-Priority' };
        return null;
    };
    const patchEmployee = (id: string, patch: Partial<Employee>) => setEmployees(prev => prev.map(x => (x.id === id ? { ...x, ...patch } : x)));
    // «קוד תפקיד» = VIP: written to Priority at once (backend routers/employee_site.py, POST …/vip)
    const toggleVip = async (e: Employee, f: EmpField) => {
        const on = !isVip(fieldValue(e, f));
        try {
            await api.setVip(company!.id, e.id, on);
            const v = on ? 'VIP' : null;
            patchEmployee(e.id, f.builtin ? { [f.key]: v } as Partial<Employee> : { extra_data: { ...(e.extra_data || {}), [f.key]: v } });
            enqueueSnackbar(on ? `«${e.full_name}» סומן VIP ועודכן ב-Priority` : 'סימון ה-VIP הוסר ועודכן ב-Priority', { variant: 'success' });
        } catch (err) { enqueueSnackbar(apiErrorText(err, 'העדכון ב-Priority נכשל'), { variant: 'error' }); }
    };
    // «משתמש ראשי באתר הלקוחות» / «גישה לאתר הלקוחות»: written to Priority at once (backend routers/employee_site.py)
    const toggleSiteFlag = async (e: Employee, f: EmpField) => {
        const on = !fieldValue(e, f);
        const access = f.priority === SITE_ACCESS;
        try {
            await (access ? api.setSiteAccess : api.setServiceMain)(company!.id, e.id, on);
            patchEmployee(e.id, f.builtin ? { [f.key]: on } as Partial<Employee> : { extra_data: { ...(e.extra_data || {}), [f.key]: on } });
            const name = access ? 'גישה לאתר הלקוחות' : 'משתמש ראשי באתר הלקוחות';
            enqueueSnackbar(on ? `«${e.full_name}»: ${name} — סומן ועודכן ב-Priority` : `${name}: הסימון הוסר ועודכן ב-Priority`, { variant: 'success' });
        } catch (err) {
            enqueueSnackbar(apiErrorText(err, 'השליחה ל-Priority נכשלה'), { variant: 'error' });
        }
    };

    const columns: GridColDef[] = useMemo(() => [
        ...colFields.map((f): GridColDef => ({
            field: `f_${f.key}`,
            headerName: f.label,
            flex: f.type === 'textarea' ? 1.6 : 1,
            minWidth: f.type === 'checkbox' ? 90 : 130,
            valueGetter: (_v: unknown, row: Employee) => {
                const v = fieldValue(row, f);
                return f.type === 'number' || f.type === 'checkbox' ? v : formatValue(f, v);
            },
            renderCell: (p: GridRenderCellParams) => {
                const e = p.row as Employee;
                if (f.priority === VIP && canEdit && syncModuleOn && e.priority_linked)
                    return <VipCell value={fieldValue(e, f)} onToggle={() => toggleVip(e, f)} />;
                if ((f.priority === SERVICE_MAIN || f.priority === SITE_ACCESS) && canEdit && syncModuleOn && e.priority_linked)
                    return <SiteFlagCell on={!!fieldValue(e, f)} access={f.priority === SITE_ACCESS} onToggle={() => toggleSiteFlag(e, f)} />;
                const pr = f.priority ? activeProposals(e)[f.priority] : undefined;
                if (!pr) return <ValueCell field={f} value={fieldValue(e, f)} />;
                return <ProposalCell field={f} value={fieldValue(e, f)} proposal={pr} />;
            },
        })),
        ...(canSeePw ? [{
            field: 'site_password', headerName: 'סיסמה לאתר', width: 200, sortable: false, filterable: false,
            renderCell: (p: GridRenderCellParams) => <SitePasswordCell companyId={company!.id} employee={p.row as Employee} canWrite={canPw}
                onChanged={patch => { patchEmployee((p.row as Employee).id, patch); load(); }} />,
        } as GridColDef] : []),
        {
            // where the employee came from, and whether it waits for the M365 / AD approval
            field: 'origin', headerName: 'מקור', width: 74, sortable: true,
            valueGetter: (_v: unknown, row: Employee) => SOURCE[row.source || '']?.label || 'הוזן בפורטל',
            renderCell: (p: GridRenderCellParams) => {
                const e = p.row as Employee;
                const src = SOURCE[e.source || ''] || SOURCE[''];
                const Icon = src.icon;
                return (
                    <Box sx={{ display: 'flex', gap: 0.25, alignItems: 'center', height: '100%' }}>
                        <Tooltip title={`מקור: ${src.label}`}><Icon fontSize="small" sx={{ color: src.color }} data-testid={`emp-src-${e.source || 'manual'}`} /></Tooltip>
                        {approvedWaiting(e) ? <Tooltip title={`אושר${e.m365_pending?.approved?.by ? ` ע״י ${e.m365_pending.approved.by}` : ''} בלשונית ${src.label} — ל-Priority עוד לא נשלח. «שליחה ל-Priority» שולחת, «ביטול» מחזיר ללשונית.`}>
                            <ApprovedIcon fontSize="small" color="info" data-testid="emp-approved" /></Tooltip>
                            : e.m365_pending && <Tooltip title={e.m365_pending.new ? `הגיע מ-${src.label} — ממתין לאישור בלשונית ${src.label}` : `שינויים מ-${src.label} ממתינים לאישור`}>
                                <PendingIcon fontSize="small" color="warning" /></Tooltip>}
                    </Box>
                );
            },
        },
        {
            // one state against Priority (owner 2026-10-19): synced / waits to be sent (what) / will not go (why) / error
            field: 'priority_state', headerName: 'Priority', description: 'מצב מול Priority — מעבר עם העכבר על הסמל מסביר', width: 112, sortable: true,
            valueGetter: (_v: unknown, row: Employee) => priorityState(row)?.label || '',
            renderCell: (p: GridRenderCellParams) => {
                const e = p.row as Employee;
                const st = priorityState(e);
                if (!st) return null;
                const clickable = !!st.open && (st.open === 'suggestions' || canEdit);
                const Icon = st.icon;
                const color = st.color === 'default' ? 'action' : st.color;
                return (
                    <Box sx={{ display: 'flex', gap: 0.25, alignItems: 'center', height: '100%' }}>
                        <Tooltip title={<span style={{ whiteSpace: 'pre-line' }}><b>{st.label}</b>{'\n'}{st.tip}{clickable ? '\n(לחצו)' : ''}</span>}>
                            <IconButton size="small" data-testid={st.testid} aria-label={st.label} disableRipple={!clickable} sx={{ p: 0.25, cursor: clickable ? 'pointer' : 'default' }}
                                onClick={clickable ? ev => { ev.stopPropagation(); if (st.open === 'conflict') setConflictFor(e); else setSuggOpen(true); } : undefined}>
                                <Badge badgeContent={st.count} color="info" invisible={!st.count || st.count < 2}><Icon fontSize="small" color={color} /></Badge>
                            </IconButton>
                        </Tooltip>
                        {canApprove && syncModuleOn && waits(e) && <>
                            <Tooltip title="שליחה ל-Priority — רק של העובד הזה"><IconButton size="small" color="warning" disabled={pushing} onClick={ev => { ev.stopPropagation(); pushProposals([e.id]); }}
                                aria-label="שליחה ל-Priority" data-testid="emp-proposal-push" sx={{ p: 0.25 }}><PushIcon fontSize="small" /></IconButton></Tooltip>
                            {(Object.keys(activeProposals(e)).length > 0 || approvedWaiting(e)) && <Tooltip title="ביטול השינויים — לא לשלוח ל-Priority"><IconButton size="small" onClick={ev => { ev.stopPropagation(); discardProposals([e.id]); }}
                                aria-label="ביטול השינויים" data-testid="emp-proposal-discard" sx={{ p: 0.25 }}><DiscardIcon fontSize="small" /></IconButton></Tooltip>}
                        </>}
                    </Box>
                );
            },
        },
        ...(devices?.rights.sc ? [{
            field: 'devices', headerName: 'מחשבים', description: 'מחשבי ScreenConnect של העובד, וגיבוי Acronis של המחשב', width: 96, sortable: true,
            valueGetter: (_v: unknown, row: Employee) => (devices.links[row.id] || []).length,
            renderCell: (p: GridRenderCellParams) => {
                const e = p.row as Employee;
                const ids = devices.links[e.id] || [];
                return <DevicesCell machines={devices.machines.filter(m => ids.includes(m.session_id))} canOpen onOpen={() => setDevicesFor(e)}
                    onMachine={m => setScFor({ m, e })} />;
            },
        } as GridColDef] : []),
        {
            field: 'status', headerName: 'סטטוס', width: 130,
            valueGetter: (_v: unknown, row: Employee) => (row.terminated_date ? 1 : 0),
            renderCell: (p: GridRenderCellParams) => {
                const d = (p.row as Employee).terminated_date;
                const due = (p.row as Employee).delete_due_at;
                if (due) return <Tooltip title="נמחק — ממתין לתקופת ההמתנה (אפשר לבטל)"><Chip size="small" color="warning" label={`יימחק ${new Date(due).toLocaleDateString('he-IL')}`} /></Tooltip>;
                return d
                    ? <Chip size="small" color="error" variant="outlined" label={`לא פעיל מ-${new Date(d).toLocaleDateString('he-IL')}`} />
                    : <Chip size="small" color="success" variant="outlined" label="פעיל" />;
            },
        },
        {
            field: 'actions', headerName: '', width: canEdit ? 120 : 48, sortable: false, filterable: false, disableColumnMenu: true,
            renderCell: (p: GridRenderCellParams) => (
                <Box sx={{ display: 'flex', flexWrap: 'nowrap', alignItems: 'center', height: '100%' }}>
                    <Tooltip title="היסטוריה — מה השתנה, מתי, ממי ומאיפה"><IconButton size="small" onClick={() => setHistoryFor(p.row as Employee)} aria-label="היסטוריה" data-testid="emp-history"><HistoryIcon fontSize="small" /></IconButton></Tooltip>
                    {canEdit && <Tooltip title="עריכה"><IconButton size="small" onClick={() => setEditing(p.row as Employee)} aria-label="עריכה"><EditIcon fontSize="small" /></IconButton></Tooltip>}
                    {canEdit && !(p.row as Employee).delete_due_at && <Tooltip title="מחיקה"><IconButton size="small" color="error" onClick={() => remove(p.row as Employee)} aria-label="מחיקה"><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
            ),
        } as GridColDef,
        // eslint-disable-next-line react-hooks/exhaustive-deps
    ], [colFields, canEdit, canSeePw, canPw, canApprove, syncModuleOn, company, waiting, pushing, devices]);

    if (!company || !settings) {
        return <Box display="flex" justifyContent="center" mt={6}>{loading || !company ? <CircularProgress /> : null}</Box>;
    }

    return (
        <LocalizationProvider dateAdapter={AdapterDateFns}>
            <Box sx={{ p: { xs: 1.5, md: 3 } }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, flexWrap: 'wrap' }}>
                    <Typography variant="h5" fontWeight={600} sx={{ flexGrow: 1, minWidth: 180 }}>
                        {settings.page_title || 'ניהול עובדים'}
                    </Typography>
                    <Button variant="outlined" startIcon={<DownloadIcon />} onClick={e => setExportAnchor(e.currentTarget)}>ייצוא</Button>
                    {canEdit && <Button variant="outlined" startIcon={<ImportIcon />} onClick={() => setImportOpen(true)}>ייבוא מ-Excel</Button>}
                    {canEdit && <Button variant="outlined" startIcon={<FieldsIcon />} onClick={() => setFieldsOpen(true)}>שדות</Button>}
                    {canEdit && <Button variant="contained" startIcon={<AddIcon />} onClick={() => setEditing(null)}>הוספת עובד</Button>}
                </Box>

                {syncModuleOn && (() => {
                    // what waits for Priority (owner 2026-10-18 / 2026-10-19): what goes, what will not (why), what a person decides
                    const all = employees.filter(waits);
                    const marked = all.filter(e => selectedIds.includes(e.id));
                    const blockedN = employees.filter(e => (e.priority_blocked || []).length).length;
                    const sugg = waiting?.suggestions || 0;
                    if (!all.length && !blockedN && !sugg) return null;
                    return (
                        <Alert severity={sugg || blockedN ? 'warning' : 'info'} sx={{ mb: 1.5, alignItems: 'center' }} data-testid="employees-changes"
                            action={<Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                                {sugg > 0 && <Button color="warning" variant="outlined" size="small" startIcon={<SuggestIcon />} onClick={() => setSuggOpen(true)} data-testid="emp-suggestions">
                                    הצעות קישור ({sugg})</Button>}
                                {canApprove && all.length > 0 && <>
                                    <Button color="warning" variant="contained" size="small" startIcon={pushing ? <CircularProgress size={14} color="inherit" /> : <PushIcon />} data-testid="emp-push-all" disabled={pushing}
                                        onClick={() => { if (window.confirm(`לשלוח ל-Priority את כל השינויים של ${all.length} עובדים?`)) pushProposals(all.map(e => e.id)); }}>
                                        שליחת כל השינויים ל-Priority ({all.length})</Button>
                                    <Tooltip title={marked.length ? '' : 'סמנו בטבלה את העובדים שתרצו לשלוח'}><span>
                                        <Button color="warning" variant="outlined" size="small" startIcon={<PushIcon />} disabled={!marked.length || pushing} data-testid="emp-push-marked"
                                            onClick={() => pushProposals(marked.map(e => e.id))}>שליחת המסומנים ({marked.length})</Button></span></Tooltip>
                                </>}
                            </Box>}>
                            {all.length > 0 && <div>ל-{all.length} עובדים יש שינויים שממתינים לשליחה ל-Priority. בטבלה מוצגים הערכים של Priority; שדה שהשתנה מסומן בנקודה (כתומה — ממתין, אדומה — סתירה).</div>}
                            {blockedN > 0 && <div>ל-{blockedN} עובדים יש משהו שלא יישלח עד שתחליטו — הסיבה בעמודה «מצב מול Priority» (לחיצה פותחת את הבחירה).</div>}
                            {sugg > 0 && <div>{sugg} התאמות אפשריות בין עובדים / אנשי קשר ממתינות להחלטה — הפורטל לא מחבר אנשים לבד.</div>}
                        </Alert>
                    );
                })()}
                {waiting && (waiting.m365 > 0 || waiting.ad > 0) && (
                    <Alert severity="info" sx={{ mb: 1.5 }} data-testid="employees-waiting">
                        כאן מוצגים העובדים של החברה{waiting.uses_priority ? ' שנמצאים ב-Priority' : ''} (ומי שהוזנו בפורטל).
                        {' '}חדשים ממערכות אחרות מאז האישור האחרון — ממתינים לאישור בלשונית שלהם:
                        {waiting.m365 > 0 && <> <RouterLink to={`/portfolio/${company.id}/m365?tab=priority`}>{waiting.m365} מ-Microsoft 365</RouterLink></>}
                        {waiting.m365 > 0 && waiting.ad > 0 && ' ·'}
                        {waiting.ad > 0 && <> <RouterLink to={`/portfolio/${company.id}/ad?tab=approve`}>{waiting.ad} מ-Active Directory</RouterLink></>}
                        {waiting.uses_priority ? ' — אחרי האישור הם נוצרים ב-Priority ומופיעים כאן.' : ' — אחרי האישור הם מופיעים כאן.'}
                    </Alert>
                )}
                {syncModuleOn && <EmployeesSyncBar companyId={company.id} reloadKey={syncKey} onChanged={load}
                    labels={Object.fromEntries(settings.fields.filter(f => f.priority).map(f => [f.priority as string, f.label]))} />}

                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }} data-testid="emp-views">
                    <ViewIcon color="action" />
                    <TextField select size="small" label="תצוגת עמודות" value={viewId} onChange={e => pickView(e.target.value)} sx={{ minWidth: 220 }}
                        inputProps={{ 'data-testid': 'emp-view-select' }}>
                        <MenuItem value="">שדות הטבלה{settings.default_view === '' ? ' ★' : ''}</MenuItem>
                        <MenuItem value="priority">כמו ב-Priority — כל העמודות{settings.default_view === 'priority' ? ' ★' : ''}</MenuItem>
                        {views.map(v => <MenuItem key={v.id} value={v.id}>{v.name}{settings.default_view === v.id ? ' ★' : ''}</MenuItem>)}
                    </TextField>
                    {canEdit && <Button size="small" onClick={() => setViewDlg({ view: null })} data-testid="emp-view-new">תצוגה חדשה</Button>}
                    {canEdit && views.some(v => v.id === viewId) && <Button size="small" onClick={() => setViewDlg({ view: views.find(v => v.id === viewId) || null })}>עריכה</Button>}
                    {canEdit && settings.default_view !== viewId && <Tooltip title="הדף ייפתח בתצוגה הזו לכולם">
                        <Button size="small" startIcon={<StarIcon />} onClick={() => saveViews(views, viewId).catch(() => undefined)} data-testid="emp-view-main">קביעה כראשית</Button>
                    </Tooltip>}
                    {canEdit && <ViewTemplatesMenu companyId={company.id} columns={colFields.map(f => f.key)} isCreator={!!user?.is_superuser}
                        currentName={views.find(v => v.id === viewId)?.name || (viewId === 'priority' ? 'כמו ב-Priority' : '')}
                        onApplied={(s2, vid) => {
                            if (s2) { setSettings(st => (st ? { ...st, views: s2.views, default_view: s2.default_view } : st)); pickView(vid); }
                            else api.getEmployeeSettings(company.id).then(s3 => { setSettings(s3); pickView(vid); }).catch(() => undefined);
                        }} />}
                </Box>
                <Box sx={{ ...COMPACT_BAR_SX, display: 'flex', alignItems: 'center', gap: 1.5, mb: 1.5, flexWrap: 'wrap' }} data-testid="emp-filter-bar">
                    <ToggleButtonGroup size="small" exclusive value={status} onChange={(_, v) => v && setStatus(v)} aria-label="סינון לפי סטטוס">
                        <ToggleButton value="all">הכל ({counts.all})</ToggleButton>
                        <ToggleButton value="active">פעילים ({counts.active})</ToggleButton>
                        <ToggleButton value="left">לא פעילים ({counts.left})</ToggleButton>
                    </ToggleButtonGroup>
                    <TextField size="small" placeholder="חיפוש בכל השדות…" value={search} onChange={e => setSearch(e.target.value)} sx={{ width: { xs: '100%', sm: 260 } }}
                        inputProps={{ 'aria-label': 'חיפוש עובדים' }}
                        InputProps={{
                            startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment>,
                            endAdornment: search ? <InputAdornment position="end"><IconButton size="small" onClick={() => setSearch('')} aria-label="ניקוי"><ClearIcon fontSize="small" /></IconButton></InputAdornment> : undefined,
                        }} />

                    {(waiting?.hidden || 0) > 0 && <Button size="small" color="inherit" startIcon={<HiddenIcon />} onClick={() => setHiddenOpen(true)} data-testid="emp-hidden">
                        מוסתרים ({waiting?.hidden})</Button>}
                    {canEdit && selectedIds.length > 0 && (
                        <Paper variant="outlined" sx={{ display: 'flex', alignItems: 'center', gap: 0.5, px: 1, py: 0.25, borderRadius: 2 }}>
                            <Typography variant="body2" fontWeight={600} sx={{ mx: 1 }}>נבחרו {selectedIds.length}</Typography>
                            <Button size="small" startIcon={<LeftIcon />} onClick={() => bulkStatus(true)}>סימון כלא פעילים</Button>
                            <Button size="small" startIcon={<ActiveIcon />} onClick={() => bulkStatus(false)}>החזרה לפעילים</Button>
                            {syncModuleOn && canApprove && (() => {
                                const ids = employees.filter(e => selectedIds.includes(e.id) && waits(e)).map(e => e.id);
                                return ids.length > 0 && <Button size="small" color="warning" startIcon={<PushIcon />} disabled={pushing} onClick={() => pushProposals(ids)} data-testid="emp-proposals-push-selected">
                                    שליחה ל-Priority ({ids.length})</Button>;
                            })()}
                            {syncModuleOn && <Button size="small" startIcon={siteBusy ? <CircularProgress size={14} /> : <SiteAccessIcon />} disabled={siteBusy}
                                onClick={e => setSiteAnchor(e.currentTarget)} data-testid="emp-bulk-site">גישה לאתר</Button>}
                            <Menu anchorEl={siteAnchor} open={!!siteAnchor} onClose={() => setSiteAnchor(null)}>
                                <MenuItem onClick={() => bulkSiteAccess(true)} data-testid="emp-bulk-site-on">לתת גישה לאתר הלקוחות</MenuItem>
                                <MenuItem onClick={() => bulkSiteAccess(false)} data-testid="emp-bulk-site-off">להסיר גישה לאתר הלקוחות</MenuItem>
                            </Menu>
                            {canPw && <Tooltip title="סיסמה חדשה לאתר הלקוחות לכל המסומנים (לפי כללי הסיסמה). הן ממתינות ל«שליחה ל-Priority»">
                                <Button size="small" startIcon={<PasswordIcon />} onClick={bulkPasswords} data-testid="emp-bulk-password">סיסמה חדשה למסומנים</Button></Tooltip>}
                            {canMail && <Tooltip title="שליחת מייל לעובדים המסומנים — נושא וטקסט עם שדות מהנתונים של כל עובד, תבניות וקבצים מצורפים">
                                <Button size="small" startIcon={<MailIcon />} onClick={() => setMailOpen(true)} data-testid="emp-bulk-mail">שליחת מייל</Button></Tooltip>}
                            {selectedIds.length >= 2 && <Tooltip title="השוואה של העובדים המסומנים ואיחוד לעובד אחד — שדות ריקים מושלמים, בשדות שונים בוחרים">
                                <Button size="small" startIcon={<MergeIcon />} onClick={() => setMergeTarget({ kind: 'ids', ids: selectedIds })} data-testid="emp-merge">איחוד</Button></Tooltip>}
                            <Button size="small" color="error" startIcon={<DeleteIcon />} onClick={bulkDelete}>מחיקה</Button>
                            <IconButton size="small" onClick={() => setSelection(EMPTY_SELECTION)} aria-label="ביטול הבחירה"><ClearIcon fontSize="small" /></IconButton>
                        </Paper>
                    )}
                </Box>

                <Paper variant="outlined" sx={{ height: 'calc(100vh - 330px)', minHeight: 420, borderRadius: 2 }}>
                    <DataGrid
                        rows={rows}
                        columns={columns}
                        loading={loading}
                        checkboxSelection={canEdit}
                        disableRowSelectionOnClick
                        rowSelectionModel={selection}
                        onRowSelectionModelChange={setSelection}
                        onRowDoubleClick={p => canEdit && setEditing(p.row as Employee)}
                        apiRef={gridApi}
                        getRowClassName={p => [(p.row as Employee).delete_due_at ? 'emp-del' : (p.row as Employee).terminated_date ? 'emp-left' : '',
                            p.id === focusId ? 'emp-focus' : ''].filter(Boolean).join(' ')}
                        initialState={{ pagination: { paginationModel: { pageSize: 50 } } }}
                        pageSizeOptions={[25, 50, 100]}
                        localeText={{ ...heIL.components.MuiDataGrid.defaultProps.localeText,
                            noRowsLabel: employees.length ? 'אין עובדים מתאימים' : 'אין עדיין עובדים — הוסיפו עובד או ייבאו מ-Excel' }}
                        sx={{ border: 0, '& .emp-left': { bgcolor: 'rgba(225, 29, 72, 0.05)', color: 'text.secondary' },
                            '& .emp-del': { bgcolor: 'rgba(245, 158, 11, 0.10)', color: 'text.secondary', textDecoration: 'line-through' },
                            '& .emp-focus, & .emp-focus:hover': { bgcolor: 'rgba(250, 204, 21, 0.28)', boxShadow: 'inset 4px 0 0 #f59e0b', fontWeight: 600 },
                            '& .MuiDataGrid-columnHeaderTitle': { fontWeight: 700 } }}
                    />
                </Paper>

                <Menu anchorEl={exportAnchor} open={!!exportAnchor} onClose={() => setExportAnchor(null)}>
                    <MenuItem onClick={() => exportAs('excel')}><ListItemIcon><DownloadIcon fontSize="small" /></ListItemIcon><ListItemText>Excel ‏(‎.xlsx)</ListItemText></MenuItem>
                    <MenuItem onClick={() => exportAs('csv')}><ListItemIcon><DownloadIcon fontSize="small" /></ListItemIcon><ListItemText>CSV</ListItemText></MenuItem>
                    <MenuItem onClick={() => { setExportAnchor(null); api.downloadEmployeeTemplate(company.id); }}>
                        <ListItemIcon><TemplateIcon fontSize="small" /></ListItemIcon><ListItemText>תבנית ריקה לייבוא</ListItemText>
                    </MenuItem>
                </Menu>

                <EmployeeViewDialog open={!!viewDlg} view={viewDlg?.view || null} fields={settings.fields} initial={colFields.map(f => f.key)}
                    isMain={!!viewDlg?.view && settings.default_view === viewDlg.view.id} onClose={() => setViewDlg(null)}
                    onSave={async (v, main) => {
                        const next = viewDlg?.view ? views.map(x => (x.id === v.id ? v : x)) : [...views, v];
                        const cur = settings.default_view || '';
                        await saveViews(next, main ? v.id : (cur === v.id ? '' : cur));
                        pickView(v.id); setViewDlg(null);
                    }}
                    onDelete={viewDlg?.view ? async () => {
                        const id = viewDlg.view!.id;
                        await saveViews(views.filter(x => x.id !== id), settings.default_view === id ? '' : (settings.default_view || ''));
                        pickView(''); setViewDlg(null);
                    } : undefined} />
                <EmployeeFormDialog open={editing !== undefined} companyId={company.id} settings={settings} employee={editing ?? null}
                    onClose={() => setEditing(undefined)} onSaved={() => { setEditing(undefined); load(); }} />
                <EmployeeFieldsDialog open={fieldsOpen} companyId={company.id} settings={settings} employees={employees}
                    onClose={() => setFieldsOpen(false)}
                    onSaved={s => { setSettings(s); setFieldsOpen(false); load(); onCompanyUpdate?.(); }} />
                <SuggestionsDialog companyId={company.id} open={suggOpen} canDecide={canEdit || canApprove} onClose={() => setSuggOpen(false)} onChanged={load} />
                <MergeDialog companyId={company.id} target={mergeTarget} onClose={() => setMergeTarget(null)}
                    onDone={() => { setMergeTarget(null); setSelection(EMPTY_SELECTION); load(); }} />
                <ConflictDialog companyId={company.id} employee={conflictFor ? employees.find(x => x.id === conflictFor.id) || conflictFor : null} settings={settings}
                    onClose={() => setConflictFor(null)} onChanged={load} />
                {mailOpen && <EmployeeMailDialog open companyId={company.id} onClose={() => setMailOpen(false)}
                    recipients={employees.filter(e => selectedIds.includes(e.id)).map(e => ({ id: e.id, full_name: e.full_name, email: e.email }))} />}
                <HiddenDialog companyId={company.id} open={hiddenOpen} canEdit={canEdit} onClose={() => setHiddenOpen(false)} onChanged={load} />
                <HistoryDialog companyId={company.id} employee={historyFor} onClose={() => setHistoryFor(null)} />
                <ScMachineActions machine={scFor && { ...scFor.m, name: machineLabel(scFor.m) }} companyId={company.id} onClose={() => setScFor(null)}>
                    <Button variant="text" onClick={() => { const e = scFor?.e; setScFor(null); if (e) setDevicesFor(e); }} data-testid="sc-actions-devices">
                        המחשבים של {scFor?.e.full_name}…
                    </Button>
                </ScMachineActions>
                <EmployeeDevicesDialog companyId={company.id} employee={devicesFor} data={devices} canEdit={canEdit}
                    names={Object.fromEntries(employees.map(e => [e.id, e.full_name]))} onClose={() => setDevicesFor(null)} onChanged={loadDevices} />
                <EmployeeImportDialog open={importOpen} companyId={company.id} settings={settings}
                    onClose={() => setImportOpen(false)} onDone={() => { load(); loadDevices(); onCompanyUpdate?.(); }} />
            </Box>
        </LocalizationProvider>
    );
};
