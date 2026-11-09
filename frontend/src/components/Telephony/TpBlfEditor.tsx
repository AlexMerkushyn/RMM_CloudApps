/**
 * «כפתורי BLF» — the busy-lamp buttons of the M7 phones (a lamp: free / busy / ringing; one press = call or transfer) made from a list of numbers instead of
 * by hand in the reference phone's XML. The list lives in the portal; «יצירה» lays it over the template the PBX has now and hands the XML to the editor below —
 * its difference and «שמירה» (versions, rollback) are the usual ones, so nothing reaches the phones until the person saves. Same buttons on every phone.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Box, Button, IconButton, MenuItem, Paper, TextField, Typography } from '@mui/material';
import { ArrowDownward, ArrowUpward, Delete } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpBlfRow, TpExtension } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

export const TpBlfEditor: React.FC<{ onGenerated: (xml: string) => void }> = ({ onGenerated }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [rows, setRows] = useState<TpBlfRow[]>([]);
    const [slots, setSlots] = useState(0);
    const [max, setMax] = useState(24);
    const [source, setSource] = useState('');
    const [exts, setExts] = useState<TpExtension[]>([]);
    const [add, setAdd] = useState('');
    const [dirty, setDirty] = useState(false);
    const [busy, setBusy] = useState(false);
    const load = useCallback(async () => {
        try {
            const r = await api.tpBlf();
            setRows(r.rows); setSlots(r.slots); setMax(r.label_max); setSource(r.source); setDirty(false);
        } catch { /* the template panel above shows the connection problem */ }
        api.tpExtensions().then(setExts).catch(() => setExts([]));
    }, []);
    useEffect(() => { load(); }, [load]);
    const edit = (next: TpBlfRow[]) => { setRows(next); setDirty(true); };
    const move = (i: number, d: number) => { const n = [...rows]; [n[i], n[i + d]] = [n[i + d], n[i]]; edit(n); };
    const free = exts.filter(e => !rows.some(r => r.ext === e.ext));
    const addExt = (ext: string) => { const e = exts.find(x => x.ext === ext); if (e) edit([...rows, { ext, label: e.name.slice(0, max) }]); setAdd(''); };
    const save = async () => {
        setBusy(true);
        try { await api.tpBlfSave(rows); setDirty(false); setSource('saved'); enqueueSnackbar('הרשימה נשמרה', { variant: 'success' }); return true; }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); return false; } finally { setBusy(false); }
    };
    const generate = async () => {
        if (dirty && !(await save())) return;
        setBusy(true);
        try { const r = await api.tpBlfGenerate(); onGenerated(r.xml); enqueueSnackbar(`נוצרה תבנית עם ${rows.length} כפתורים — בדקו את ההשוואה ושמרו`, { variant: 'info' }); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'היצירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }} data-testid="tp-blf">
            <Typography fontWeight={600}>כפתורי BLF בטלפונים</Typography>
            <Typography variant="body2" color="text.secondary">
                כפתורים עם נורה (פנוי / בשיחה / מצלצל) לחיוג והעברה מהירה. בוחרים מספרים ותוויות בסדר הכפתורים, ו«יצירה» מניחה אותם על התבנית הנוכחית — שאר ההגדרות לא משתנות, כפתורים עודפים מתרוקנים. שום דבר לא נשלח לטלפונים עד «שמירה» אחרי ההשוואה. הכפתורים זהים בכל הטלפונים (גם הכפתור של המספר של הטלפון עצמו).
            </Typography>
            {source === 'template' && <Alert severity="info">עוד לא נשמרה רשימה — מוצגים הכפתורים שבתבנית כיום, אפשר לערוך אותם.</Alert>}
            {slots > 0 && rows.length > slots && <Alert severity="warning">בטלפון יש {slots} כפתורים בלבד.</Alert>}
            <Box sx={{ display: 'grid', gap: 0.75 }}>
                {rows.map((r, i) => (
                    <Box key={r.ext} sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                        <Typography variant="body2" sx={{ width: 24 }}>{i + 1}</Typography>
                        <Typography variant="body2" sx={{ width: 56 }} dir="ltr">{r.ext}</Typography>
                        <TextField size="small" value={r.label} onChange={e => edit(rows.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} sx={{ width: 220 }}
                            slotProps={{ htmlInput: { maxLength: max, 'data-testid': `tp-blf-label-${r.ext}` } }} />
                        <IconButton size="small" disabled={i === 0} onClick={() => move(i, -1)} aria-label="למעלה"><ArrowUpward fontSize="small" /></IconButton>
                        <IconButton size="small" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label="למטה"><ArrowDownward fontSize="small" /></IconButton>
                        <IconButton size="small" onClick={() => edit(rows.filter((_, j) => j !== i))} aria-label="הסרה"><Delete fontSize="small" /></IconButton>
                    </Box>
                ))}
                {!rows.length && <Typography variant="body2" color="text.secondary">אין כפתורים.</Typography>}
            </Box>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                <TextField select size="small" label="הוספת מספר" value={add} onChange={e => addExt(e.target.value)} sx={{ minWidth: 220 }} disabled={!free.length || (slots > 0 && rows.length >= slots)} slotProps={{ htmlInput: { 'data-testid': 'tp-blf-add' } }}>
                    {free.map(e => <MenuItem key={e.ext} value={e.ext}>{e.ext} — {e.name}</MenuItem>)}
                </TextField>
                <Button variant="outlined" onClick={save} disabled={busy || !dirty} data-testid="tp-blf-save">שמירת הרשימה</Button>
                <Button variant="contained" onClick={generate} disabled={busy || !rows.length || (slots > 0 && rows.length > slots)} data-testid="tp-blf-generate">יצירה והשוואה לתבנית</Button>
            </Box>
        </Paper>
    );
};
