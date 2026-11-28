/**
 * «הפרופיל שלי» (header menu, owner 2026-10-22): the user's own name, e-mail, picture (a photo or one of the icons), phone,
 * city, address, gender — PUT /users/me, POST/DELETE /users/me/photo. The groups are shown, never changed here.
 * «חתימה למיילים» (owner 2026-11-28, `SignatureSection`): saved with «שמירה» (PUT /users/me/signature), the picture at once.
 */
import React, { useEffect, useState } from 'react';
import { Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, MenuItem, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api, type MailSignature } from '../../api/client';
import { SignatureSection } from './SignatureSection';
import { useAuth } from '../../contexts/AuthContext';
import { apiErrorText } from '../../utils/passwords';
import { AvatarPicker } from './avatars';
import { GENDERS } from './avatarList';
import { useSettings } from '../../contexts/SettingsContext';
import { checkAnyPermission, checkPermission } from '../PermissionGuard';
import { TpQrButton } from '../Telephony/TpQr';

export const ProfileDialog: React.FC<{ open: boolean; onClose: () => void }> = ({ open, onClose }) => {
    const { user, refreshUser } = useAuth();
    const { enqueueSnackbar } = useSnackbar();
    const { isModuleEnabled } = useSettings();
    const blank = { full_name: '', email: '', phone: '', city: '', address: '', gender: '', avatar: '' };
    const [form, setForm] = useState(blank);
    const [seen, setSeen] = useState(false);
    const [popup, setPopup] = useState('auto');
    const [busy, setBusy] = useState(false);
    const [sig, setSig] = useState<MailSignature | null>(null);
    const [sigText, setSigText] = useState('');
    const [sigPlace, setSigPlace] = useState('side');
    useEffect(() => {
        if (!open) return undefined;
        let alive = true;
        api.mySignature().then(s => { if (alive) { setSig(s); setSigText(s.text); setSigPlace(s.image_place || 'side'); } }).catch(() => undefined);
        return () => { alive = false; };
    }, [open]);
    if (open !== seen) {                    // each opening starts from the current user
        setSeen(open);
        if (open && user) setPopup(user.pbx_popup_mode || 'auto');
        if (open && user) setForm({ full_name: user.full_name || '', email: user.email || '', phone: user.phone || '', city: user.city || '',
            address: user.address || '', gender: user.gender || '', avatar: user.avatar || '' });
    }
    if (!user) return null;
    const set = (k: keyof typeof blank) => (e: React.ChangeEvent<HTMLInputElement>) => setForm(f => ({ ...f, [k]: e.target.value }));
    const save = async () => {
        setBusy(true);
        try {
            await api.updateProfile(form);
            if (sig && (sigText !== sig.text || sigPlace !== sig.image_place)) await api.saveMySignature({ text: sigText, image_place: sigPlace });
            await refreshUser();
            enqueueSnackbar('הפרופיל נשמר', { variant: 'success' });
            onClose();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'השמירה נכשלה'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const groups = [user.group, ...(user.extra_groups || [])].filter(Boolean) as { id: string; name: string }[];
    return (
        <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
            <DialogTitle>הפרופיל שלי</DialogTitle>
            <DialogContent dividers data-testid="profile-dialog">
                <Box sx={{ display: 'grid', gap: 2 }}>
                    <AvatarPicker user={user} value={form.avatar} onChange={avatar => setForm(f => ({ ...f, avatar }))}
                        onUpload={async file => {
                            try { await api.uploadMyPhoto(file); await refreshUser(); setForm(f => ({ ...f, avatar: 'photo' })); }
                            catch (e) { enqueueSnackbar(apiErrorText(e, 'העלאת התמונה נכשלה'), { variant: 'error' }); }
                        }}
                        onRemovePhoto={async () => { await api.deleteMyPhoto(); await refreshUser(); setForm(f => ({ ...f, avatar: f.avatar === 'photo' ? '' : f.avatar })); }} />
                    <Divider />
                    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
                        <TextField label="שם מלא" value={form.full_name} onChange={set('full_name')} />
                        <TextField label="אימייל" value={form.email} onChange={set('email')} inputProps={{ dir: 'ltr' }} />
                        <TextField label="טלפון" value={form.phone} onChange={set('phone')} inputProps={{ dir: 'ltr', maxLength: 40, 'data-testid': 'profile-phone' }} />
                        <TextField select label="מגדר" value={form.gender} onChange={set('gender')}>
                            {GENDERS.map(g => <MenuItem key={g.value} value={g.value}>{g.label}</MenuItem>)}
                        </TextField>
                        <TextField label="עיר" value={form.city} onChange={set('city')} inputProps={{ maxLength: 120, 'data-testid': 'profile-city' }} />
                        <TextField label="כתובת" value={form.address} onChange={set('address')} inputProps={{ maxLength: 255 }} />
                    </Box>
                    <Divider />
                    <SignatureSection sig={sig} text={sigText} place={sigPlace} onText={setSigText} onPlace={setSigPlace}
                        onImage={s => setSig(x => ({ ...s, text: x?.text ?? s.text, image_place: x?.image_place ?? s.image_place }))} />
                    <Divider />
                    {user.pbx_extension && isModuleEnabled('telephony') && <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }} data-testid="profile-pbx">
                        <Typography variant="body2">מספר פנימי במרכזייה: <b dir="ltr">{user.pbx_extension}</b></Typography>
                        {checkPermission(user, 'telephony.provision_own', 'write') && <TpQrButton ext={user.pbx_extension} testId="profile-qr" />}
                    </Box>}
                    {user.pbx_extension && isModuleEnabled('telephony') && checkAnyPermission(user, ['telephony.calls_own', 'telephony.calls_all'], 'read') && (
                        <TextField select size="small" label="כשעונים לשיחה במרכזייה" value={popup} data-testid="profile-popup"
                            onChange={async e => { setPopup(e.target.value); try { await api.tpSetPopup(e.target.value); await refreshUser(); } catch (err) { enqueueSnackbar(apiErrorText(err, 'השמירה נכשלה'), { variant: 'error' }); } }}
                            helperText="הפורטל פותח את «בית» של חברת המתקשר בלשונית חדשה. אם הדפדפן חוסם — תופיע כפתור, ואז צריך לאשר חלונות קופצים לאתר.">
                            <MenuItem value="auto">לפתוח לשונית חדשה אוטומטית</MenuItem>
                            <MenuItem value="button">להציג כרטיס עם כפתור «פתח»</MenuItem>
                            <MenuItem value="off">לא להציג כלום</MenuItem>
                        </TextField>
                    )}
                    <Box>
                        <Typography variant="caption" color="text.secondary">שם משתמש: <b dir="ltr">{user.username}</b> · קבוצות הרשאה: </Typography>
                        {groups.map(g => <Chip key={g.id} size="small" label={g.name} sx={{ ml: 0.5 }} />)}
                    </Box>
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={save} disabled={busy} data-testid="profile-save">שמירה</Button>
            </DialogActions>
        </Dialog>
    );
};
