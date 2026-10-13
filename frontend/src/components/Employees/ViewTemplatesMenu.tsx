/**
 * Column-view templates of «עובדים» for every company (backend services/employee_view_templates.py): apply one to this
 * company (portfolio.employees write); Creator also saves the view on the screen as a template, applies one to every
 * company and deletes templates. A template holds column references, so it fits companies whose own fields differ.
 */
import React, { useState } from 'react';
import {
    Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, IconButton, ListItemText,
    Menu, MenuItem, TextField, Tooltip, Typography,
} from '@mui/material';
import { DeleteOutline as DeleteIcon, LibraryBooks as TemplatesIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api, type EmpViewTemplate } from '../../api/client';
import type { EmpSettings } from './employeeFields';
import { apiErrorText } from '../../utils/passwords';

interface Props {
    companyId: string;
    columns: string[];                 // the field keys of the view on the screen
    currentName: string;
    isCreator: boolean;
    onApplied: (settings: EmpSettings | undefined, viewId: string) => void;
}

export const ViewTemplatesMenu: React.FC<Props> = ({ companyId, columns, currentName, isCreator, onApplied }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [items, setItems] = useState<EmpViewTemplate[] | null>(null);
    const [saveDlg, setSaveDlg] = useState(false);
    const [name, setName] = useState('');
    const [all, setAll] = useState(true);
    const [main, setMain] = useState(false);
    const open = async (el: HTMLElement) => {
        setAnchor(el);
        try { setItems(await api.listEmployeeViewTemplates()); } catch { setItems([]); }
    };
    const err = (e: unknown, t: string) => enqueueSnackbar(apiErrorText(e, t), { variant: 'error' });
    const applyHere = async (t: EmpViewTemplate) => {
        setAnchor(null);
        try {
            const r = await api.applyEmployeeViewTemplate(t.id, companyId, false);
            onApplied(r.settings, 'v_' + t.id.slice(2));
            enqueueSnackbar(`התבנית «${t.name}» נוספה לתצוגות של החברה`, { variant: 'success' });
        } catch (e) { err(e, 'ההחלה נכשלה'); }
    };
    const applyAll = async (t: EmpViewTemplate) => {
        if (!window.confirm(`להוסיף את התצוגה «${t.name}» לכל החברות? תצוגה באותו שם תוחלף.`)) return;
        setAnchor(null);
        try {
            const r = await api.applyEmployeeViewTemplate(t.id, null, false);
            onApplied(undefined, 'v_' + t.id.slice(2));
            enqueueSnackbar(`נוספה ל-${r.companies} חברות${r.skipped ? ` (${r.skipped} בלי אף עמודה מתאימה — דולגו)` : ''}`, { variant: 'success' });
        } catch (e) { err(e, 'ההחלה נכשלה'); }
    };
    const remove = async (t: EmpViewTemplate) => {
        if (!window.confirm(`למחוק את התבנית «${t.name}»? התצוגות שכבר נוספו לחברות נשארות.`)) return;
        try { await api.deleteEmployeeViewTemplate(t.id); setItems(x => (x || []).filter(y => y.id !== t.id)); } catch (e) { err(e, 'המחיקה נכשלה'); }
    };
    const save = async () => {
        try {
            const r = await api.saveEmployeeViewTemplate({ name: name.trim(), company_id: companyId, columns, apply_all: all, main });
            setSaveDlg(false);
            onApplied(undefined, 'v_' + r.template.id.slice(2));
            enqueueSnackbar(all ? `התבנית נשמרה ונוספה ל-${r.companies} חברות${r.skipped ? ` (${r.skipped} דולגו)` : ''}` : 'התבנית נשמרה ונוספה לחברה הזו', { variant: 'success' });
        } catch (e) { err(e, 'השמירה נכשלה'); }
    };

    return (
        <>
            <Tooltip title="תצוגות משותפות לכל החברות">
                <Button size="small" startIcon={<TemplatesIcon />} onClick={e => open(e.currentTarget)} data-testid="emp-templates">תבניות</Button>
            </Tooltip>
            <Menu anchorEl={anchor} open={!!anchor} onClose={() => setAnchor(null)}>
                {items === null && <MenuItem disabled>טוען…</MenuItem>}
                {items?.length === 0 && <MenuItem disabled>אין עדיין תבניות</MenuItem>}
                {items?.map(t => (
                    <MenuItem key={t.id} onClick={() => applyHere(t)} sx={{ gap: 1 }}>
                        <ListItemText primary={t.name} secondary={`${t.columns.length} עמודות — לחצו להוספה לחברה הזו`} />
                        {isCreator && <Button size="small" onClick={e => { e.stopPropagation(); applyAll(t); }}>לכל החברות</Button>}
                        {isCreator && <IconButton size="small" color="error" aria-label="מחיקת תבנית" onClick={e => { e.stopPropagation(); remove(t); }}><DeleteIcon fontSize="small" /></IconButton>}
                    </MenuItem>
                ))}
                {isCreator && <Divider />}
                {isCreator && <MenuItem onClick={() => { setAnchor(null); setName(currentName); setSaveDlg(true); }} data-testid="emp-template-save">
                    שמירת התצוגה הנוכחית כתבנית…</MenuItem>}
            </Menu>
            <Dialog open={saveDlg} onClose={() => setSaveDlg(false)} maxWidth="xs" fullWidth>
                <DialogTitle>תבנית תצוגה לכל החברות</DialogTitle>
                <DialogContent sx={{ display: 'grid', gap: 1, pt: '8px !important' }}>
                    <Typography variant="body2" color="text.secondary">{columns.length} העמודות שעל המסך, בסדר הזה. בחברה שאין לה עמודה מסוימת — היא פשוט לא תופיע.</Typography>
                    <TextField autoFocus size="small" label="שם" value={name} onChange={e => setName(e.target.value)} inputProps={{ maxLength: 60 }} />
                    <FormControlLabel control={<Checkbox checked={all} onChange={e => setAll(e.target.checked)} />} label="להוסיף עכשיו לכל החברות" />
                    <FormControlLabel control={<Checkbox checked={main} onChange={e => setMain(e.target.checked)} />} label="כתצוגה הראשית (הדף ייפתח בה)" />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setSaveDlg(false)}>ביטול</Button>
                    <Button variant="contained" disabled={!name.trim() || !columns.length} onClick={save}>שמירה</Button>
                </DialogActions>
            </Dialog>
        </>
    );
};
