/**
 * «קריאות שירות» — the queue's tools (CONCEPT.md §9, stage 2e): saved views («תצוגות», personal or shared) and mass actions on
 * the marked tickets («שיבוץ ל…» for a manager, «שחרור» of my own) — always a preview first, then a result per ticket.
 * «שינוי מצב» (owner 2026-11-22): «נסגרה» / «ממתינה» for several tickets — only with «שינוי מצב לכמה קריאות»
 * (`service_calls.bulk_state`); the server decides per ticket (backend `queue.bulk` → `actions.move(bulk=True)`).
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, ListItemText, Menu, MenuItem,
    Paper, TextField, Tooltip, Typography,
} from '@mui/material';
import { Bookmark as BookmarkIcon, DeleteOutline as DeleteIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';
import type { SvcBulkResult, SvcViewQuery, SvcViews } from '../../types/serviceCalls';
import { IncidentBulkButton } from './SvcIncidents';

/** «תצוגות»: apply a saved view, save the current filters, delete one's own */
export const ViewsMenu: React.FC<{ current: SvcViewQuery; onApply: (q: SvcViewQuery) => void }> = ({ current, onApply }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [data, setData] = useState<SvcViews | null>(null);
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [saving, setSaving] = useState(false);
    const [name, setName] = useState('');
    const [shared, setShared] = useState(false);
    useEffect(() => {
        let alive = true;
        api.svcViews().then(x => { if (alive) setData(x); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    const act = async (fn: () => Promise<SvcViews>, ok?: string) => {
        try { setData(await fn()); if (ok) enqueueSnackbar(ok, { variant: 'success' }); return true; } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); return false; }
    };
    return (
        <>
            <Tooltip describeChild title="תצוגות — מסננים שמורים בשם: לחיצה על תצוגה מחילה אותה, ו«שמירת המסננים הנוכחיים…» שומרת את מה שמסונן עכשיו">
                <Button size="small" variant="outlined" startIcon={<BookmarkIcon />} onClick={e => setAnchor(e.currentTarget)} data-testid="svc-views">תצוגות</Button>
            </Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)} data-testid="svc-views-menu">
                {(data?.views || []).map(v => (
                    <MenuItem key={v.id} onClick={() => { onApply(v.query); setAnchor(null); }} title={`החלת התצוגה «${v.name}» על התור`}>
                        <ListItemText primary={v.name} secondary={v.shared ? `משותפת${v.by ? ` · ${v.by}` : ''}` : undefined} />
                        {v.can_delete && <IconButton size="small" aria-label={`מחיקת ${v.name}`} title="מחיקת התצוגה (אחרי אישור)" sx={{ ml: 1 }} onClick={e => {
                            e.stopPropagation();
                            if (window.confirm(`למחוק את התצוגה «${v.name}»?`)) act(() => api.svcViewDelete(v.id));
                        }}><DeleteIcon fontSize="small" /></IconButton>}
                    </MenuItem>
                ))}
                {data && data.views.length === 0 && <MenuItem disabled>אין עדיין תצוגות שמורות</MenuItem>}
                <MenuItem onClick={() => { setAnchor(null); setName(''); setShared(false); setSaving(true); }} data-testid="svc-view-save" title="שומר את החיפוש והמסננים של עכשיו בשם; שם קיים — מתעדכן">שמירת המסננים הנוכחיים…</MenuItem>
            </Menu>
            <Dialog open={saving} onClose={() => setSaving(false)} maxWidth="xs" fullWidth>
                <DialogTitle>שמירת תצוגה</DialogTitle>
                <DialogContent sx={{ pt: '8px !important' }}>
                    <TextField autoFocus fullWidth size="small" label="שם" value={name} onChange={e => setName(e.target.value)} inputProps={{ 'data-testid': 'svc-view-name', maxLength: 80 }} />
                    {data?.can_share && <FormControlLabel sx={{ mt: 1 }} control={<Checkbox checked={shared} onChange={e => setShared(e.target.checked)} />} label="משותפת לכל מי שעובד על קריאות" />}
                    <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>נשמרים: החיפוש, פתוחות / סגורות, המצב, VIP, «הלקוח השיב», «הקריאות שלי», «ללא טכנאי». שם קיים — מתעדכן.</Typography>
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setSaving(false)}>ביטול</Button>
                    <Button variant="contained" disabled={!name.trim()} onClick={async () => { if (await act(() => api.svcViewSave(name, current, shared), 'התצוגה נשמרה')) setSaving(false); }}>שמירה</Button>
                </DialogActions>
            </Dialog>
        </>
    );
};

/** a bar over the queue while tickets are marked: «שיבוץ ל…» (a manager) / «שחרור» (my own) / a label / «מועד יעד» (mine, or a manager),
 *  preview → result per ticket */
type BulkAction = 'assign' | 'release' | 'tag_add' | 'tag_remove' | 'due' | 'state';
const BULK_TITLE: Record<BulkAction, string> = { assign: 'שיבוץ ל…', release: 'שחרור', tag_add: 'הוספת תווית', tag_remove: 'הסרת תווית', due: 'מועד יעד', state: 'שינוי מצב' };
const BULK_STATES: Record<string, string> = { closed: 'נסגרה', waiting: 'ממתינה' };

interface BulkStateForm { state: string; close_code: string; wait_reason: string; until: string }

export const BulkBar: React.FC<{
    docnos: string[]; canAssign: boolean; onDone: () => void; onClear: () => void;
    canState?: boolean; closeCodes?: Record<string, string>; waitReasons?: Record<string, string>;
}> = ({ docnos, canAssign, onDone, onClear, canState = false, closeCodes = {}, waitReasons = {} }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [people, setPeople] = useState<{ id: string; name: string }[]>([]);
    const [to, setTo] = useState('');
    const [res, setRes] = useState<SvcBulkResult | null>(null);
    const [action, setAction] = useState<BulkAction>('assign');
    const [tag, setTag] = useState('');
    const [due, setDue] = useState('');
    const [known, setKnown] = useState<string[]>([]);
    const [busy, setBusy] = useState(false);
    const [stateOpen, setStateOpen] = useState(false);
    const [sf, setSf] = useState<BulkStateForm>({ state: 'closed', close_code: '', wait_reason: '', until: '' });
    const stateReady = sf.state === 'closed' ? !!sf.close_code : !!sf.wait_reason;      // the date is optional (owner 2026-11-23)
    useEffect(() => {
        if (!canAssign) return undefined;
        let alive = true;
        api.svcPeople().then(x => { if (alive) setPeople(x); }).catch(() => undefined);
        return () => { alive = false; };
    }, [canAssign]);
    useEffect(() => {
        let alive = true;
        api.svcTagsInUse().then(x => { if (alive) setKnown(x.tags); }).catch(() => undefined);
        return () => { alive = false; };
    }, []);
    const go = async (act: BulkAction, dry: boolean) => {
        setBusy(true);
        try {
            const r = await api.svcBulk({
                action: act, docnos, user_id: act === 'assign' ? to : undefined, dry_run: dry,
                tag: act === 'tag_add' || act === 'tag_remove' ? tag.trim() : undefined,
                due_at: act === 'due' ? (due ? new Date(due).toISOString() : null) : undefined,
                ...(act === 'state' ? {
                    state: sf.state, close_code: sf.state === 'closed' ? sf.close_code : undefined,
                    wait_reason: sf.state === 'waiting' ? sf.wait_reason : undefined,
                    follow_up_at: sf.state === 'waiting' && sf.until ? new Date(sf.until).toISOString() : undefined,
                } : {}),
            });
            setAction(act);
            setRes(r);
            if (!dry) onDone();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הפעולה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ p: 1, mb: 1, borderRadius: 2, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }} data-testid="svc-bulk">
            <Tooltip describeChild title="כמה קריאות מסומנות בתיבות שבתחילת השורות — הפעולות בסרגל חלות עליהן, ותמיד קודם רואים «מה יקרה»">
                <Typography variant="body2" fontWeight={700}>{docnos.length} מסומנות</Typography>
            </Tooltip>
            {canAssign && <>
                <TextField select size="small" label="לשבץ ל" value={to} onChange={e => setTo(e.target.value)} sx={{ minWidth: 160 }}>
                    {people.map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
                </TextField>
                <Tooltip describeChild title="שיבוץ ל… — נותן את הקריאות המסומנות לטכנאי שנבחר ב«לשבץ ל», מיד ובלי קבלה (למנהל התורן ולמי שיש לו «שיבוץ וניהול»)">
                    <span><Button size="small" variant="outlined" disabled={busy || !to} onClick={() => go('assign', true)} data-testid="svc-bulk-assign">שיבוץ ל…</Button></span>
                </Tooltip>
            </>}
            <Tooltip describeChild title="שחרור — הקריאות שאצלך חוזרות ל«ממתינה להקצאה» בלי מטפל">
                <span><Button size="small" variant="outlined" color="inherit" disabled={busy} onClick={() => go('release', true)} data-testid="svc-bulk-release">שחרור</Button></span>
            </Tooltip>
            <TextField size="small" label="תווית" title="תווית פנימית של הפורטל (לא נשלחת ל-Priority) — כותבים או בוחרים מהתוויות שבשימוש" value={tag} onChange={e => setTag(e.target.value)} sx={{ width: 140 }}
                       slotProps={{ htmlInput: { list: 'svc-bulk-tags', maxLength: 30, 'data-testid': 'svc-bulk-tag' } }} />
            <datalist id="svc-bulk-tags">{known.map(t => <option key={t} value={t} />)}</datalist>
            <Tooltip describeChild title="הוספת תווית — מוסיף את התווית שכתובה בשדה «תווית» לקריאות המסומנות">
                <span><Button size="small" variant="outlined" disabled={busy || !tag.trim()} onClick={() => go('tag_add', true)} data-testid="svc-bulk-tag-add">הוספת תווית</Button></span>
            </Tooltip>
            <Tooltip describeChild title="הסרת תווית — מוריד את התווית שכתובה בשדה «תווית» מהקריאות המסומנות">
                <span><Button size="small" variant="outlined" color="inherit" disabled={busy || !tag.trim()} onClick={() => go('tag_remove', true)}>הסרת תווית</Button></span>
            </Tooltip>
            <TextField size="small" type="datetime-local" label="מועד יעד" title="מועד יעד — תאריך פנימי של הפורטל לקריאה (לא נשלח ל-Priority)" value={due} onChange={e => setDue(e.target.value)} sx={{ width: 200 }}
                       slotProps={{ inputLabel: { shrink: true } }} />
            <Tooltip describeChild title={due ? 'קביעת מועד יעד — קובע את התאריך שבשדה «מועד יעד» לקריאות שאצלך (המנהל התורן — לכל קריאה)' : 'ניקוי מועד יעד — מוחק את «מועד יעד» מהקריאות שאצלך (המנהל התורן — מכל קריאה)'}>
                <span><Button size="small" variant="outlined" color="inherit" disabled={busy} onClick={() => go('due', true)}>{due ? 'קביעת מועד יעד' : 'ניקוי מועד יעד'}</Button></span>
            </Tooltip>
            {canState && <Tooltip describeChild title="שינוי מצב — מעביר את הקריאות המסומנות ל«נסגרה» או ל«ממתינה», כל אחת כאילו שינו אותה מהכרטיס שלה">
                <span><Button size="small" variant="outlined" disabled={busy} onClick={() => setStateOpen(true)} data-testid="svc-bulk-state">שינוי מצב</Button></span>
            </Tooltip>}
            {canAssign && <IncidentBulkButton docnos={docnos} onDone={onDone} />}
            <Dialog open={stateOpen} onClose={() => setStateOpen(false)} maxWidth="xs" fullWidth>
                <DialogTitle>שינוי מצב ל-{docnos.length} קריאות</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }} data-testid="svc-bulk-state-dialog">
                    <TextField select size="small" label="מצב חדש" value={sf.state} onChange={e => setSf({ ...sf, state: e.target.value })}
                               slotProps={{ htmlInput: { 'data-testid': 'svc-bulk-state-to' } }}>
                        {Object.entries(BULK_STATES).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                    </TextField>
                    {sf.state === 'closed' ? (
                        <TextField select size="small" label="איך נסגרו" value={sf.close_code} onChange={e => setSf({ ...sf, close_code: e.target.value })}
                                   slotProps={{ htmlInput: { 'data-testid': 'svc-bulk-close-code' } }}>
                            {Object.entries(closeCodes).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                        </TextField>
                    ) : <>
                        <TextField select size="small" label="סיבת המתנה" value={sf.wait_reason} onChange={e => setSf({ ...sf, wait_reason: e.target.value })}>
                            {Object.entries(waitReasons).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                        </TextField>
                        <TextField size="small" type="datetime-local" label="עד מתי (לא חובה)" value={sf.until} onChange={e => setSf({ ...sf, until: e.target.value })}
                                   slotProps={{ inputLabel: { shrink: true } }} />
                    </>}
                    <Typography variant="body2" color="text.secondary">
                        {sf.state === 'closed' ? 'נסגרות גם קריאות של אחרים וקריאות בלי מטפל. ' : 'עוברות גם קריאות של אחרים וקריאות בלי מטפל. '}
                        המטפל נשאר כפי שהוא. קודם רואים מה יקרה לכל קריאה.
                    </Typography>
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setStateOpen(false)}>ביטול</Button>
                    <Tooltip describeChild title="מראה לכל קריאה אם תשתנה, ממה ואצל מי — עוד לא משנה כלום">
                        <span><Button variant="contained" disabled={busy || !stateReady} data-testid="svc-bulk-state-preview"
                            onClick={() => { setStateOpen(false); go('state', true); }}>מה יקרה</Button></span>
                    </Tooltip>
                </DialogActions>
            </Dialog>
            <Tooltip describeChild title="מבטל את הסימון של כל הקריאות"><Button size="small" onClick={onClear}>ניקוי הסימון</Button></Tooltip>
            <Dialog open={!!res} onClose={() => setRes(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{BULK_TITLE[action]} — {res?.dry_run ? 'מה יקרה' : 'התוצאה'}</DialogTitle>
                <DialogContent data-testid="svc-bulk-result">
                    {action === 'state' && res?.dry_run && <Alert severity="warning" sx={{ mb: 1 }}>
                        כל קריאה עוברת ל«{BULK_STATES[sf.state]}» כאילו שינו אותה מהכרטיס שלה, ו«סוג קריאה» נכתב ל-Priority (כש«כתיבה ל-Priority» פעילה).
                    </Alert>}
                    {res?.dry_run && res.ok === 0 && <Alert severity="info" sx={{ mb: 1 }} data-testid="svc-bulk-none">
                        אף קריאה לא תשתנה — הסיבה כתובה ליד כל קריאה (למשל «כבר במצב הזה» או «יש משימת חובה פתוחה»).
                    </Alert>}
                    {res?.rows.map(r => (
                        <Box key={r.docno} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.5 }}>
                            <bdi dir="ltr" style={{ minWidth: 110 }}>{r.docno}</bdi>
                            <Tooltip describeChild title={r.ok ? (res.dry_run ? 'הקריאה תשתנה כשלוחצים «ביצוע»' : 'הקריאה שונתה') : 'הקריאה לא משתנה — הסיבה כתובה לידה'}>
                                <Chip size="small" color={r.ok ? 'success' : 'default'} label={r.ok ? (res.dry_run ? 'יבוצע' : 'בוצע') : 'דילוג'} />
                            </Tooltip>
                            <Typography variant="body2">{r.text}</Typography>
                        </Box>
                    ))}
                </DialogContent>
                <DialogActions>
                    <Button color="inherit" onClick={() => setRes(null)}>{res?.dry_run ? 'ביטול' : 'סגירה'}</Button>
                    {res?.dry_run && <Tooltip describeChild title="מבצע את הפעולה בקריאות שמסומנות «יבוצע» — כל קריאה בנפרד, עם אותן בדיקות כמו מהכרטיס שלה">
                        <span><Button variant="contained" disabled={busy || res.ok === 0} data-testid="svc-bulk-run" onClick={() => go(action, false)}>ביצוע ({res.ok})</Button></span>
                    </Tooltip>}
                </DialogActions>
            </Dialog>
        </Paper>
    );
};
