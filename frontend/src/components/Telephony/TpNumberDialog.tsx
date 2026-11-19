/**
 * «קישור המספר» (PBX report 2026-11-19): ties a number of the journal to a company and, optionally, to one of its people — then the journal
 * shows the name and the phone screen (`/cid`) shows «name - company». The same dialog changes or removes an existing binding, and says what
 * the number shows without it (the people of «עובדים» who have it). Saved in telephony only — never in «עובדים» or Priority.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { Alert, Autocomplete, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api, type Company } from '../../api/client';
import type { TpNumberInfo } from '../../types/telephony';
import { apiErrorText } from '../../utils/passwords';

type Emp = NonNullable<TpNumberInfo['employees']>[number];

export const TpNumberDialog: React.FC<{ number: string | null; onClose: () => void; onSaved: () => void }> = ({ number, onClose, onSaved }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [info, setInfo] = useState<TpNumberInfo | null>(null);
    const [companies, setCompanies] = useState<Company[]>([]);
    const [company, setCompany] = useState<Company | null>(null);
    const [employees, setEmployees] = useState<Emp[]>([]);
    const [employee, setEmployee] = useState<Emp | null>(null);
    const [busy, setBusy] = useState(false);
    const [wantEmp, setWantEmp] = useState<string | null>(null);         // the person to select once the company's list is in

    useEffect(() => {
        if (!number) return;
        setInfo(null); setCompany(null); setEmployee(null); setEmployees([]);
        Promise.all([api.tpNumberInfo(number), companies.length ? Promise.resolve(companies) : api.getCompanies()])
            .then(([i, cs]) => {
                setInfo(i); setCompanies(cs);
                const shared = new Set(i.people.map(p => p.company_id));
                const cid = i.bound?.company_id || (shared.size === 1 ? i.people[0].company_id : null);
                setCompany(cs.find(c => c.id === cid) || null);
                setWantEmp(i.bound ? i.bound.employee_id : i.people.length === 1 ? i.people[0].employee_id : null);
            })
            .catch(e => { enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון את פרטי המספר'), { variant: 'error' }); onClose(); });
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [number]);

    useEffect(() => {
        if (!number || !company) { setEmployees([]); setEmployee(null); return; }
        let live = true;
        api.tpNumberInfo(number, company.id).then(i => {
            if (!live) return;
            const list = i.employees || [];
            setEmployees(list);
            setEmployee(list.find(e => e.employee_id === wantEmp) || null);
            setWantEmp(null);
        }).catch(() => live && setEmployees([]));
        return () => { live = false; };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [number, company?.id]);

    const screen = useMemo(() => (company ? (employee ? `${employee.full_name} - ${company.name}` : company.name) : ''), [company, employee]);
    const companiesOfPeople = new Set((info?.people || []).map(p => p.company_id)).size;

    const save = async () => {
        if (!number || !company) return;
        setBusy(true);
        try {
            const r = await api.tpBindNumber(number, company.id, employee?.employee_id);
            enqueueSnackbar(`המספר קושר ל-${screen} (${r.calls_updated} שיחות עודכנו)`, { variant: 'success' });
            onSaved();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הקישור נכשל'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const unbind = async () => {
        if (!info?.bound) return;
        setBusy(true);
        try {
            const r = await api.tpUnbindNumber(info.number_key);
            enqueueSnackbar(`הקישור הוסר (${r.calls_updated} שיחות עודכנו)`, { variant: 'success' });
            onSaved();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'הסרת הקישור נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };

    return (
        <Dialog open={!!number} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>קישור המספר <span dir="ltr">{number}</span></DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 2, pt: '8px !important' }} data-testid="tp-number-dialog">
                {!info ? <Box sx={{ display: 'flex', justifyContent: 'center', py: 3 }}><CircularProgress size={24} /></Box> : <>
                    <Typography variant="body2" color="text.secondary">
                        השיחות מהמספר הזה (גם הקודמות ביומן) יוצגו עם החברה והעובד שתבחרו, וכך גם מסך הטלפון בשיחה נכנסת. הקישור נשמר בטלפוניה בלבד — לא ב«עובדים» ולא ב-Priority.
                    </Typography>
                    {info.bound && <Alert severity="info" data-testid="tp-number-bound">
                        מקושר עכשיו ל{info.bound.employee_name ? `«${info.bound.employee_name}» ב` : ''}«{info.bound.company_name}»{info.bound.created_by ? ` (קישר: ${info.bound.created_by})` : ''}.
                    </Alert>}
                    <Autocomplete options={companies} getOptionLabel={o => o.name} value={company} isOptionEqualToValue={(a, b) => a.id === b.id}
                        onChange={(_e, v) => { setCompany(v); setEmployee(null); }} renderInput={p => <TextField {...p} label="חברה" size="small" />} data-testid="tp-number-company" />
                    <Autocomplete options={employees} disabled={!company} value={employee} isOptionEqualToValue={(a, b) => a.employee_id === b.employee_id}
                        getOptionLabel={o => o.full_name} onChange={(_e, v) => setEmployee(v)}
                        groupBy={o => (o.has_number ? 'עם המספר הזה ב«עובדים»' : 'עובדים נוספים')}
                        renderOption={(props, o) => <li {...props} key={o.employee_id}>{o.full_name}{o.position ? <Typography component="span" variant="caption" color="text.secondary" sx={{ ml: 1 }}>{o.position}</Typography> : null}</li>}
                        renderInput={p => <TextField {...p} label="עובד (לא חובה)" size="small" helperText="בלי עובד יוצג שם החברה בלבד" />} data-testid="tp-number-employee" />
                    {company && <Typography variant="body2">על מסך הטלפון יוצג: <b>{screen}</b></Typography>}
                    {info.bound && <Typography variant="body2" color="text.secondary" data-testid="tp-number-without">
                        בלי הקישור: {info.without_binding ? <>יוצג «{info.without_binding}»</> : <>יוצג המספר בלבד</>}
                        {info.people_total > 1 && companiesOfPeople > 1 && <> — המספר מופיע ב«עובדים» אצל {info.people_total} אנשים בחברות שונות ({info.people.map(p => `${p.full_name} / ${p.company_name}`).join(', ')}).</>}
                    </Typography>}
                </>}
            </DialogContent>
            <DialogActions>
                {info?.bound && <Button color="error" onClick={unbind} disabled={busy} sx={{ mr: 'auto' }} data-testid="tp-number-unbind">הסרת הקישור</Button>}
                <Button onClick={onClose}>סגירה</Button>
                <Button variant="contained" onClick={save} disabled={!company || busy} data-testid="tp-bind-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};
