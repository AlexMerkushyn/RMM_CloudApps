/**
 * «תבנית M7» — the shared settings of all ALE M7 phones (docs/asterisc/INTEGRATION_PLAN.md, stage 2). Import the XML exported from a reference phone
 * (Maintenance → Config File → All Settings → Export), see what saving would change, then save. The PBX throws away the personal and secret keys.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Chip, Paper, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { TpTemplate, TpTemplatePreview } from '../../types/telephony';
import { TpBlfEditor } from './TpBlfEditor';
import { apiErrorText } from '../../utils/passwords';

const SOURCE: Record<string, string> = { portal: 'נשמר מהפורטל', restore: 'שחזור גרסה', pbx: 'כפי שהיה במרכזייה' };
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL') : '—');

export const TpTemplatePanel: React.FC<{ canWrite: boolean }> = ({ canWrite }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [t, setT] = useState<TpTemplate | null>(null);
    const [error, setError] = useState('');
    const [xml, setXml] = useState('');
    const [preview, setPreview] = useState<TpTemplatePreview | null>(null);
    const [busy, setBusy] = useState(false);
    const file = useRef<HTMLInputElement>(null);
    const load = useCallback(async () => {
        try { setT(await api.tpTemplate()); setError(''); } catch (e) { setError(apiErrorText(e, 'לא ניתן לקרוא את התבנית מהמרכזייה')); }
    }, []);
    useEffect(() => { load(); }, [load]);
    const pick = async (f?: File) => {
        if (!f) return;
        setXml(await f.text());
        setPreview(null);
    };
    const doPreview = async () => {
        setBusy(true);
        try { setPreview(await api.tpTemplatePreview(xml)); } catch (e) { setPreview(null); enqueueSnackbar(apiErrorText(e, 'ההשוואה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const [fixed, setFixed] = useState<{ id: string; old: string; new: string }[] | null>(null);
    const unmirror = async () => {
        setBusy(true);
        try {
            const r = await api.tpTemplateUnmirror();
            setFixed(r.changed);
            if (!r.changed.length) { enqueueSnackbar('אין ערכים בעברית לתיקון', { variant: 'info' }); return; }
            setXml(r.xml);
            setPreview(await api.tpTemplatePreview(r.xml));
        } catch (e) { setPreview(null); enqueueSnackbar(apiErrorText(e, 'התיקון נכשל'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const fromBlf = async (xmlNew: string) => {
        setXml(xmlNew); setFixed(null);
        setBusy(true);
        try { setPreview(await api.tpTemplatePreview(xmlNew)); } catch (e) { setPreview(null); enqueueSnackbar(apiErrorText(e, 'ההשוואה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const save = async () => {
        if (!preview || !window.confirm(`לשמור את התבנית? ${preview.settings} הגדרות ישלחו לכל הטלפונים (בקריאה הבאה שלהם, עד יממה).`)) return;
        setBusy(true);
        try {
            const r = await api.tpTemplateSave(xml);
            enqueueSnackbar(`נשמר — ${r.settings} הגדרות${r.dropped.length ? `, ${r.dropped.length} מפתחות אישיים/סודיים נזרקו` : ''}`, { variant: 'success' });
            setXml(''); setPreview(null); await load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const restore = async (id: number) => {
        if (!window.confirm('לשחזר את הגרסה הזו? היא תישלח לכל הטלפונים.')) return;
        setBusy(true);
        try { await api.tpTemplateRestore(id); enqueueSnackbar('הגרסה שוחזרה', { variant: 'success' }); await load(); }
        catch (e) { enqueueSnackbar(apiErrorText(e, 'השחזור נכשל'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Box sx={{ display: 'grid', gap: 2 }}>
            {error && <Alert severity="warning">{error}</Alert>}
            {t && <Alert severity="info">התבנית הנוכחית במרכזייה: {t.settings} הגדרות. היא נשלחת לכל טלפוני M7 (כל טלפון קורא אותה פעם ביממה). הגדרות אישיות — מספר, שם, סיסמה — לא נכללות: הן נלקחות ממרכזיית ה-FreePBX.</Alert>}
            {canWrite && <TpBlfEditor key={t?.versions[0]?.id ?? 0} onGenerated={fromBlf} />}
            {canWrite && <Paper variant="outlined" sx={{ p: 2, display: 'grid', gap: 1.5 }}>
                <Typography fontWeight={600}>טעינת תבנית חדשה</Typography>
                <Typography variant="body2" color="text.secondary">בטלפון לדוגמה: Maintenance ← Config File ← All Settings ← Export, ואז טעינת קובץ ה-XML כאן (או הדבקה).</Typography>
                <Box sx={{ display: 'flex', gap: 1 }}>
                    <input ref={file} type="file" accept=".xml,text/xml" hidden onChange={e => pick(e.target.files?.[0])} data-testid="tp-tpl-file" />
                    <Button variant="outlined" onClick={() => file.current?.click()}>טעינת קובץ XML</Button>
                </Box>
                <TextField multiline minRows={4} maxRows={12} value={xml} onChange={e => { setXml(e.target.value); setPreview(null); }} placeholder="<config> … </config>"
                    slotProps={{ htmlInput: { dir: 'ltr', style: { fontFamily: 'monospace', fontSize: 12 }, 'data-testid': 'tp-tpl-xml' } }} />
                <Alert severity="info" sx={{ alignItems: 'center' }} action={<Button size="small" onClick={unmirror} disabled={busy} data-testid="tp-tpl-unmirror">תיקון עברית הפוכה</Button>}>
                    בעבר הכתובות נכתבו הפוך (כי הטלפון היה באנגלית). בטלפון בעברית כותבים רגיל: הכפתור לוקח את התבנית הנוכחית וכותב כל ערך בעברית בסדר הנכון. שום דבר לא נשמר עד לחיצה על «שמירה».
                </Alert>
                {fixed && fixed.length > 0 && <Typography variant="body2" data-testid="tp-tpl-fixed">הערכים שיתוקנו ({fixed.length}): {fixed.slice(0, 6).map(c => `${c.old} ← ${c.new}`).join(' · ')}{fixed.length > 6 ? ' …' : ''}</Typography>}
                <Box sx={{ display: 'flex', gap: 1 }}>
                    <Button variant="outlined" onClick={doPreview} disabled={busy || !xml.trim()} data-testid="tp-tpl-preview">השוואה לתבנית הנוכחית</Button>
                    <Button variant="contained" onClick={save} disabled={busy || !preview} data-testid="tp-tpl-save">שמירה</Button>
                </Box>
                {preview && <Box data-testid="tp-tpl-diff" sx={{ display: 'grid', gap: 1 }}>
                    <Typography variant="body2">יישמרו {preview.settings} הגדרות · ללא שינוי {preview.unchanged} · חדשות {preview.added.length} · יוסרו {preview.removed.length} · ישתנו {preview.changed.length}</Typography>
                    {preview.dropped.length > 0 && <Alert severity="warning">יידחו מהקובץ (אישיים או סודיים): {preview.dropped.join(', ')}</Alert>}
                    {preview.added.length > 0 && <Typography variant="body2">חדשות: <span dir="ltr">{preview.added.join(', ')}</span></Typography>}
                    {preview.removed.length > 0 && <Typography variant="body2">יוסרו: <span dir="ltr">{preview.removed.join(', ')}</span></Typography>}
                    {preview.changed.length > 0 && <Table size="small"><TableHead><TableRow><TableCell>הגדרה</TableCell><TableCell>היום</TableCell><TableCell>אחרי השמירה</TableCell></TableRow></TableHead>
                        <TableBody>{preview.changed.map(c => <TableRow key={c.id}><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{c.id}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{c.old}</TableCell><TableCell dir="ltr" sx={{ textAlign: 'right' }}>{c.new}</TableCell></TableRow>)}</TableBody></Table>}
                </Box>}
            </Paper>}
            {t && <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                    <TableHead><TableRow><TableCell>גרסה</TableCell><TableCell>מקור</TableCell><TableCell>הגדרות</TableCell><TableCell>נזרקו</TableCell><TableCell>מי</TableCell><TableCell>מתי</TableCell><TableCell /></TableRow></TableHead>
                    <TableBody>
                        {t.versions.map((v, i) => (
                            <TableRow key={v.id}>
                                <TableCell>{v.id}{i === 0 && <Chip size="small" color="primary" label="נוכחית" sx={{ ml: 1 }} />}</TableCell>
                                <TableCell>{SOURCE[v.source] || v.source}</TableCell><TableCell>{v.settings}</TableCell><TableCell>{v.dropped.length || ''}</TableCell>
                                <TableCell>{v.created_by || '—'}</TableCell><TableCell>{when(v.created_at)}</TableCell>
                                <TableCell align="right">{canWrite && i > 0 && <Button size="small" onClick={() => restore(v.id)} disabled={busy}>שחזור</Button>}</TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </Paper>}
        </Box>
    );
};
