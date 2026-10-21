/**
 * Named «דף הבית» templates (backend routers/portfolio_home.py, docs/PORTFOLIO_HOME.md § Шаблоны):
 *   TemplateEditor      — the structure of a template (sections, fields, types, widths, what is shown)
 *   ApplyTemplateDialog — apply a template to a company, asking about its sub-companies; filled values never change
 *   SaveTemplateDialog  — save the structure of a page as a new template or over an existing one
 */
import React, { useEffect, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem,
    Paper, Radio, RadioGroup, TextField, Typography,
} from '@mui/material';
import { Add as AddIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import type { HomeData, HomeSection, HomeTemplate } from '../../types/portfolioHome';
import { apiErrorText } from '../../utils/passwords';
import { SPAN } from './homeUtil';
import { AddSectionMenu, SectionEditor, SortableItem, SortableList, WidgetSwitches } from './SectionCard';

const editSpan = (w: HomeSection['width']) => {
    const x = w === 'quarter' || w === 'third' ? 'half' : w;          // editors need room
    return { gridColumn: { xs: 'span 12', md: `span ${SPAN[x].md}`, lg: `span ${SPAN[x].lg}` } };
};

export const TemplateEditor: React.FC<{ data: HomeData; onChange: (d: HomeData) => void }> = ({ data, onChange }) => {
    const [addEl, setAddEl] = useState<HTMLElement | null>(null);
    const sections = data.sections;
    const move = (i: number, d: -1 | 1) => {
        const list = [...sections], j = i + d;
        if (j < 0 || j >= list.length) return;
        [list[i], list[j]] = [list[j], list[i]];
        onChange({ ...data, sections: list });
    };
    return (
        <Box>
            <Typography variant="body2" fontWeight={700} sx={{ mb: 0.5 }}>מה מוצג בדף</Typography>
            <WidgetSwitches widgets={data.widgets} onChange={w => onChange({ ...data, widgets: w })} />
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(12, 1fr)', gap: 2, mt: 2 }}>
                <SortableList grid items={sections.map(s => s.id)} onReorder={ids => onChange({ ...data, sections: ids.map(id => sections.find(x => x.id === id)!).filter(Boolean) })}>
                    {sections.map((s, i) => (
                        <SortableItem key={s.id} id={s.id} sx={editSpan(s.width)} render={h => (
                            <SectionEditor s={s} structure handle={h} first={i === 0} last={i === sections.length - 1} onMove={d => move(i, d)}
                                onChange={ns => onChange({ ...data, sections: sections.map(x => (x.id === s.id ? ns : x)) })}
                                onDelete={() => onChange({ ...data, sections: sections.filter(x => x.id !== s.id) })} />)} />
                    ))}
                </SortableList>
                <Box sx={editSpan('half')}>
                    <Button fullWidth variant="outlined" startIcon={<AddIcon />} onClick={e => setAddEl(e.currentTarget)} data-testid="template-add-section"
                        sx={{ height: '100%', minHeight: 80, borderStyle: 'dashed', borderRadius: 3 }}>הוספת סעיף</Button>
                </Box>
            </Box>
            <AddSectionMenu anchor={addEl} onClose={() => setAddEl(null)} onAdd={s => onChange({ ...data, sections: [...sections, s] })} />
        </Box>
    );
};

export const ApplyTemplateDialog: React.FC<{ open: boolean; companyId: string; companyName: string; descendants: number; onClose: () => void; onApplied: () => void }> =
    ({ open, companyId, companyName, descendants, onClose, onApplied }) => {
        const { enqueueSnackbar } = useSnackbar();
        const [list, setList] = useState<HomeTemplate[] | null>(null);
        const [chosen, setChosen] = useState<number | null>(null);
        const [children, setChildren] = useState<'no' | 'yes' | ''>('');
        const [busy, setBusy] = useState(false);
        useEffect(() => {
            if (!open) return;
            setChildren(''); setList(null);
            api.homeTemplates().then(l => { setList(l); setChosen(l.find(t => t.is_default)?.id ?? l[0]?.id ?? null); })
                .catch(e => enqueueSnackbar(apiErrorText(e, 'טעינת התבניות נכשלה'), { variant: 'error' }));
        }, [open, enqueueSnackbar]);
        const apply = async () => {
            if (!chosen) return;
            setBusy(true);
            try {
                const r = await api.applyHomeTemplate(companyId, chosen, children === 'yes');
                enqueueSnackbar(`התבנית «${r.template}» הוחלה על ${r.companies} ${r.companies === 1 ? 'חברה' : 'חברות'}: נשמרו ${r.kept} ערכים, נוספו ${r.added} שדות, הוסרו ${r.removed} שדות ריקים`,
                    { variant: 'success', autoHideDuration: 8000 });
                onApplied();
                onClose();
            } catch (e) { enqueueSnackbar(apiErrorText(e, 'החלת התבנית נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
        };
        return (
            <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
                <DialogTitle>החלת תבנית על «{companyName}»</DialogTitle>
                <DialogContent dividers>
                    <Alert severity="info" sx={{ mb: 2 }}>
                        שדות שכבר מולאו לא ישתנו. שדות וסעיפים שחסרים בדף יתווספו, וכאלה שאינם בתבנית יוסרו — רק אם הם ריקים.
                        סדר הסעיפים, הרוחב ומה מוצג בדף ייקבעו לפי התבנית.
                    </Alert>
                    {!list ? <Box textAlign="center" py={3}><CircularProgress /></Box> : (
                        <RadioGroup value={chosen ?? ''} onChange={e => setChosen(Number(e.target.value))}>
                            {list.map(t => (
                                <Paper key={t.id} variant="outlined" sx={{ px: 1.5, py: 0.5, mb: 1, borderRadius: 2, borderColor: chosen === t.id ? 'primary.main' : undefined }}>
                                    <FormControlLabel value={t.id} control={<Radio size="small" />} sx={{ width: '100%' }} label={
                                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                            <Typography fontWeight={600}>{t.name}</Typography>
                                            {t.is_default && <Chip size="small" color="primary" variant="outlined" label="ברירת מחדל" />}
                                            <Typography variant="caption" color="text.secondary">{t.sections} סעיפים · {t.fields} שדות</Typography>
                                        </Box>
                                    } />
                                </Paper>
                            ))}
                        </RadioGroup>
                    )}
                    {descendants > 0 && (
                        <Box sx={{ mt: 2 }} data-testid="apply-children">
                            <Typography variant="subtitle2">ל«{companyName}» יש {descendants} חברות בנות. להחיל את התבנית גם עליהן?</Typography>
                            <RadioGroup value={children} onChange={e => setChildren(e.target.value as 'no' | 'yes')}>
                                <FormControlLabel value="no" control={<Radio size="small" />} label="רק על החברה הזו" />
                                <FormControlLabel value="yes" control={<Radio size="small" />} label={`גם על כל החברות הבנות (${descendants})`} />
                            </RadioGroup>
                        </Box>
                    )}
                </DialogContent>
                <DialogActions>
                    <Button onClick={onClose} disabled={busy}>ביטול</Button>
                    <Button variant="contained" onClick={apply} disabled={busy || !chosen || (descendants > 0 && !children)} data-testid="apply-template-run"
                        startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}>החלה</Button>
                </DialogActions>
            </Dialog>
        );
    };

export const SaveTemplateDialog: React.FC<{ open: boolean; data: HomeData | null; onClose: () => void }> = ({ open, data, onClose }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [list, setList] = useState<HomeTemplate[]>([]);
    const [mode, setMode] = useState<'new' | 'over'>('new');
    const [name, setName] = useState('');
    const [over, setOver] = useState<number | ''>('');
    const [makeDefault, setMakeDefault] = useState(false);
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (!open) return;
        setMode('new'); setName(''); setOver(''); setMakeDefault(false);
        api.homeTemplates().then(setList).catch(() => setList([]));
    }, [open]);
    const save = async () => {
        if (!data) return;
        setBusy(true);
        try {
            const t = mode === 'new' ? await api.createHomeTemplate({ name: name.trim(), data, is_default: makeDefault })
                : await api.updateHomeTemplate(Number(over), { data, ...(makeDefault ? { is_default: true } : {}) });
            enqueueSnackbar(`התבנית «${t.name}» נשמרה`, { variant: 'success' });
            onClose();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'שמירת התבנית נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    return (
        <Dialog open={open} onClose={() => !busy && onClose()} maxWidth="xs" fullWidth>
            <DialogTitle>שמירת המבנה כתבנית</DialogTitle>
            <DialogContent dividers>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>נשמרים הסעיפים, השדות, הסוגים, הרוחב ומה מוצג בדף — בלי הערכים.</Typography>
                <RadioGroup value={mode} onChange={e => setMode(e.target.value as 'new' | 'over')}>
                    <FormControlLabel value="new" control={<Radio size="small" />} label="תבנית חדשה" />
                    {mode === 'new' && <TextField size="small" autoFocus label="שם התבנית" value={name} onChange={e => setName(e.target.value)} sx={{ mb: 1, mr: 4 }} inputProps={{ maxLength: 120 }} />}
                    <FormControlLabel value="over" control={<Radio size="small" />} label="במקום תבנית קיימת" disabled={!list.length} />
                    {mode === 'over' && (
                        <TextField select size="small" label="תבנית" value={over} onChange={e => setOver(Number(e.target.value))} sx={{ mb: 1, mr: 4 }}>
                            {list.map(t => <MenuItem key={t.id} value={t.id}>{t.name}{t.is_default ? ' (ברירת מחדל)' : ''}</MenuItem>)}
                        </TextField>
                    )}
                </RadioGroup>
                <FormControlLabel control={<Checkbox size="small" checked={makeDefault} onChange={e => setMakeDefault(e.target.checked)} />}
                    label={<Typography variant="body2">לקבוע כברירת מחדל (לחברות חדשות ולדפים שלא מולאו)</Typography>} />
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={busy}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={busy || (mode === 'new' ? !name.trim() : !over)} data-testid="save-template-run">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};
