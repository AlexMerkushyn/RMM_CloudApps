import React, { useEffect, useState } from 'react';
import {
    Box, Typography, Paper, Button, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, IconButton, Chip, Dialog,
    DialogTitle, DialogContent, DialogActions, TextField,
    MenuItem, Alert, Switch, FormControlLabel, Tooltip, Checkbox, InputAdornment, Autocomplete, Divider
} from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import EditIcon from '@mui/icons-material/Edit';
import AddIcon from '@mui/icons-material/Add';
import KeyIcon from '@mui/icons-material/Key';
import LogoutIcon from '@mui/icons-material/Logout';
import HistoryIcon from '@mui/icons-material/History';
import SecurityIcon from '@mui/icons-material/Security';
import DuoSettingsDialog from '../components/Mfa/DuoSettingsDialog';
import MailIcon from '@mui/icons-material/MailOutline';
import GenerateIcon from '@mui/icons-material/Autorenew';
import ShowIcon from '@mui/icons-material/Visibility';
import HideIcon from '@mui/icons-material/VisibilityOff';
import { MailTemplatesDialog } from '../components/Users/MailTemplatesDialog';
import { AvatarPicker, UserAvatar } from '../components/Users/avatars';
import { GENDERS } from '../components/Users/avatarList';
import { generatePassword } from '../components/Users/passwordGen';
import { api, User, UserGroup } from '../api/client';
import { useSnackbar } from 'notistack';
import RbacManagementModal from '../components/RbacManagementModal';
import AuditLogModal from '../components/AuditLogModal';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { TpQrButton } from '../components/Telephony/TpQr';
import { useSettings } from '../contexts/SettingsContext';
import { apiErrorText, PASSWORD_HINT, PASSWORD_MIN_LENGTH } from '../utils/passwords';

const RANK: Record<string, number> = { none: 0, read: 1, write: 2 };

interface FormState {
    username: string;
    email: string;
    password: string;
    full_name: string;
    /** the first is the main group (users.group_id), the rest are extra — the permissions of all apply (2026-10-22) */
    group_ids: string[];
    is_active: boolean;
    force_password_change: boolean;
    phone: string; city: string; address: string; gender: string; avatar: string;
}

const EMPTY_FORM: FormState = {
    username: '', email: '', password: '', full_name: '', group_ids: [], is_active: true, force_password_change: true,
    phone: '', city: '', address: '', gender: '', avatar: '',
};
const groupsOf = (u: User): UserGroup[] => [...(u.group ? [u.group] : []), ...((u.extra_groups || []) as UserGroup[])];

/**
 * Users administration. Mirrors the backend rules (app/routers/users.py): users:write manages
 * accounts whose group does not exceed the admin's own permissions, never their own account;
 * only Creator resets passwords. Everyone changes their own password from the header menu.
 */
export const UsersPage = () => {
    const [users, setUsers] = useState<User[]>([]);
    const [open, setOpen] = useState(false);
    const [editingUser, setEditingUser] = useState<User | null>(null);
    const [resetUser, setResetUser] = useState<User | null>(null);
    const [resetPassword, setResetPassword] = useState('');
    const [sendEmail, setSendEmail] = useState(true);
    const [newMfa, setNewMfa] = useState(true);
    const [duoActive, setDuoActive] = useState(false);
    const [resetSendEmail, setResetSendEmail] = useState(true);
    const [showPassword, setShowPassword] = useState(false);
    const [mailOpen, setMailOpen] = useState(false);
    /** What happened to the login-details e-mail (shown after create / reset) */
    const reportMail = (r: { email_sent?: boolean | null; email_error?: string | null }, to: string) => {
        if (r.email_sent) enqueueSnackbar(`פרטי הכניסה נשלחו במייל אל ${to}`, { variant: 'success' });
        else if (r.email_sent === false) enqueueSnackbar(`${r.email_error || 'המייל לא נשלח'} — מסרו את הסיסמה למשתמש בדרך אחרת`, { variant: 'warning', autoHideDuration: 10000 });
    };
    const passwordAdornment = (set: (v: string) => void) => (
        <InputAdornment position="end">
            <Tooltip title="יצירת סיסמה חזקה">
                <IconButton size="small" aria-label="יצירת סיסמה" onClick={() => { set(generatePassword()); setShowPassword(true); }}><GenerateIcon fontSize="small" /></IconButton>
            </Tooltip>
            <IconButton size="small" aria-label={showPassword ? 'הסתרת הסיסמה' : 'הצגת הסיסמה'} onClick={() => setShowPassword(v => !v)}>
                {showPassword ? <HideIcon fontSize="small" /> : <ShowIcon fontSize="small" />}
            </IconButton>
        </InputAdornment>
    );
    const { enqueueSnackbar } = useSnackbar();
    const { user: currentUser } = useAuth();
    const isSuperuser = !!currentUser?.is_superuser;
    const { isModuleEnabled } = useSettings();
    const canMfa = checkPermission(currentUser, 'users.mfa', 'write');      // turning 2FA on / off for others (Creator always)
    useEffect(() => { api.getMfaStatus().then(s => setDuoActive(!!s.duo_active)).catch(() => undefined); }, []);
    const canReadUsers = checkPermission(currentUser, 'users', 'read');
    const canWriteUsers = checkPermission(currentUser, 'users', 'write');
    const canGroups = checkPermission(currentUser, 'users.groups', 'read');
    const canAudit = checkPermission(currentUser, 'users.audit', 'read');

    const [rbacOpen, setRbacOpen] = useState(false);
    const [duoOpen, setDuoOpen] = useState(false);
    const [auditOpen, setAuditOpen] = useState(false);
    const [groups, setGroups] = useState<UserGroup[]>([]);
    const [formData, setFormData] = useState<FormState>(EMPTY_FORM);

    const fetchUsers = async () => {
        if (!canReadUsers) return;
        try {
            setUsers(await api.getUsers());
        } catch (error) {
            enqueueSnackbar(apiErrorText(error, 'שגיאה בטעינת המשתמשים'), { variant: 'error' });
        }
    };

    const fetchGroups = async () => {
        try {
            setGroups(await api.getGroups());
        } catch (error) {
            console.error('Failed to fetch groups', error);
        }
    };

    useEffect(() => {
        fetchUsers();
        fetchGroups();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    /** Group grants nothing beyond the current user's permissions (Creator: any group) */
    const groupWithinMine = (g?: UserGroup | null) => {
        if (isSuperuser) return true;
        if (!g || g.is_superuser) return false;
        const mine = currentUser?.permissions || {};
        return Object.entries(g.permissions).every(([k, lv]) => RANK[lv] <= RANK[mine[k] || 'none']);
    };
    const assignableGroups = groups.filter(g => groupWithinMine(g));

    const canManage = (u: User) =>
        canWriteUsers && (isSuperuser || (u.id !== currentUser?.id && !!u.group && groupsOf(u).every(g => groupWithinMine(groups.find(x => x.id === g.id) || g))));

    const handleOpen = (u?: User) => {
        if (u) {
            setEditingUser(u);
            setFormData({
                username: u.username, email: u.email, password: '', full_name: u.full_name || '',
                group_ids: [u.group_id, ...(u.extra_groups || []).map(g => g.id)].filter(Boolean) as string[],
                is_active: u.is_active, force_password_change: u.force_password_change,
                phone: u.phone || '', city: u.city || '', address: u.address || '', gender: u.gender || '', avatar: u.avatar || '',
            });
        } else {
            setEditingUser(null);
            setFormData(EMPTY_FORM);
            setSendEmail(true);
            setNewMfa(true);
        }
        setShowPassword(false);
        setOpen(true);
    };

    const handleSubmit = async () => {
        if (!formData.group_ids.length) {
            enqueueSnackbar('יש לבחור קבוצה', { variant: 'error' });
            return;
        }
        const profile = { phone: formData.phone, city: formData.city, address: formData.address, gender: formData.gender, avatar: formData.avatar };
        try {
            if (editingUser) {
                await api.updateUser(editingUser.id, {
                    full_name: formData.full_name,
                    email: formData.email,
                    group_ids: formData.group_ids,
                    is_active: formData.is_active,
                    force_password_change: formData.force_password_change,
                    ...profile,
                });
                enqueueSnackbar('המשתמש עודכן', { variant: 'success' });
            } else {
                if (formData.password.length < PASSWORD_MIN_LENGTH) {
                    enqueueSnackbar(`הסיסמה הזמנית חייבת להכיל לפחות ${PASSWORD_MIN_LENGTH} תווים`, { variant: 'error' });
                    return;
                }
                const created = await api.createUser({
                    username: formData.username, email: formData.email, password: formData.password,
                    full_name: formData.full_name, group_id: formData.group_ids[0], group_ids: formData.group_ids, send_email: sendEmail,
                    mfa_enabled: duoActive && newMfa,
                });
                if (Object.values(profile).some(Boolean)) await api.updateUser(created.id, profile);
                enqueueSnackbar('המשתמש נוצר. בכניסה הראשונה יתבקש להחליף את הסיסמה', { variant: 'success' });
                reportMail(created, formData.email);
            }
            setOpen(false);
            fetchUsers();
            fetchGroups();
        } catch (error) {
            enqueueSnackbar(apiErrorText(error, 'הפעולה נכשלה'), { variant: 'error' });
        }
    };

    const handleDelete = async (u: User) => {
        if (!window.confirm(`למחוק את המשתמש ${u.username}? מומלץ להשבית במקום למחוק — ההיסטוריה נשמרת בכל מקרה.`)) return;
        try {
            await api.deleteUser(u.id);
            enqueueSnackbar('המשתמש נמחק', { variant: 'success' });
            fetchUsers();
            fetchGroups();
        } catch (error) {
            enqueueSnackbar(apiErrorText(error, 'מחיקת המשתמש נכשלה'), { variant: 'error' });
        }
    };

    const handleLogoutEverywhere = async (u: User) => {
        if (!window.confirm(`לנתק את ${u.username} מכל המכשירים?`)) return;
        try {
            await api.logoutUserEverywhere(u.id);
            enqueueSnackbar('כל החיבורים של המשתמש נותקו', { variant: 'success' });
        } catch (error) {
            enqueueSnackbar(apiErrorText(error, 'הפעולה נכשלה'), { variant: 'error' });
        }
    };

    const handleReset = async () => {
        if (!resetUser) return;
        try {
            const r = await api.resetPassword(resetUser.id, resetPassword, resetSendEmail);
            enqueueSnackbar(`הסיסמה של ${resetUser.username} אופסה. עליו להחליף אותה בכניסה הבאה`, { variant: 'success' });
            reportMail(r, resetUser.email);
            setResetUser(null);
            setResetPassword('');
            fetchUsers();
        } catch (error) {
            enqueueSnackbar(apiErrorText(error, 'איפוס הסיסמה נכשל'), { variant: 'error' });
        }
    };

    const editingSelf = !!editingUser && editingUser.id === currentUser?.id;

    /** users.mfa:write (Creator always): turn a user's two-factor login on or off (users can turn it on for themselves, never off). */
    const toggleMfa = async (u: User) => {
        const next = !u.mfa_enabled;
        if (!next && !window.confirm(`לבטל את האימות הדו-שלבי של ${u.username}? מעכשיו יספיק לו רק סיסמה.`)) return;
        if (next && !window.confirm(`להפעיל אימות דו-שלבי (Duo) ל-${u.username}? ודא שהמשתמש קיים ב-Duo, אחרת לא יוכל להיכנס.`)) return;
        try {
            await api.setUserMfa(u.id, next);
            setUsers(list => list.map(x => (x.id === u.id ? { ...x, mfa_enabled: next } : x)));
            enqueueSnackbar(next ? 'האימות הדו-שלבי הופעל' : 'האימות הדו-שלבי בוטל', { variant: 'success' });
        } catch (error) {
            enqueueSnackbar(apiErrorText(error, 'שגיאה בעדכון'), { variant: 'error' });
        }
    };

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box display="flex" justifyContent="space-between" alignItems="center" mb={3} flexWrap="wrap" gap={1}>
                <Typography variant="h4">ניהול משתמשים</Typography>
                <Box display="flex" gap={2}>
                    {canAudit && (
                        <Button variant="outlined" color="info" startIcon={<HistoryIcon />} onClick={() => setAuditOpen(true)}>
                            יומן ביקורת
                        </Button>
                    )}
                    {canGroups && (
                        <Button variant="outlined" onClick={() => setRbacOpen(true)}>קבוצות והרשאות</Button>
                    )}
                    {isSuperuser && (
                        <Button variant="outlined" startIcon={<SecurityIcon />} onClick={() => setDuoOpen(true)}>אימות דו-שלבי (Duo)</Button>
                    )}
                    {isSuperuser && (
                        <Button variant="outlined" startIcon={<MailIcon />} onClick={() => setMailOpen(true)}>מיילים למשתמשים</Button>
                    )}
                    {canWriteUsers && (
                        <Button variant="contained" startIcon={<AddIcon />} onClick={() => handleOpen()}>הוסף משתמש</Button>
                    )}
                </Box>
            </Box>

            {canReadUsers ? (
                <TableContainer component={Paper}>
                    <Table>
                        <TableHead>
                            <TableRow>
                                <TableCell>שם משתמש</TableCell>
                                <TableCell>שם מלא</TableCell>
                                <TableCell>אימייל</TableCell>
                                <TableCell>קבוצה</TableCell>
                                <TableCell>סטטוס</TableCell>
                                <TableCell>2FA</TableCell>
                                <TableCell>פעולות</TableCell>
                            </TableRow>
                        </TableHead>
                        <TableBody>
                            {users.map((u) => (
                                <TableRow key={u.id}>
                                    <TableCell>
                                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                                            <UserAvatar user={u} size={30} />
                                            {u.username}
                                            {u.id === currentUser?.id && <Chip size="small" label="את/ה" />}
                                        </Box>
                                    </TableCell>
                                    <TableCell>{u.full_name}</TableCell>
                                    <TableCell>{u.email}</TableCell>
                                    <TableCell>
                                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }} data-testid="user-groups">
                                            {groupsOf(u).length ? groupsOf(u).map((g, i) => (
                                                <Chip key={g.id} label={g.name} size="small" color={g.is_superuser ? 'secondary' : 'primary'} variant={i === 0 ? 'filled' : 'outlined'} />
                                            )) : '—'}
                                        </Box>
                                    </TableCell>
                                    <TableCell>
                                        <Box display="flex" gap={0.5} flexWrap="wrap">
                                            <Chip
                                                label={u.is_active ? 'פעיל' : 'לא פעיל'}
                                                color={u.is_active ? 'success' : 'error'}
                                                size="small"
                                                variant="outlined"
                                            />
                                            {u.force_password_change && <Chip label="סיסמה זמנית" color="warning" size="small" variant="outlined" />}
                                        </Box>
                                    </TableCell>
                                    <TableCell>
                                        {canMfa ? (
                                            <Tooltip title={u.mfa_enabled ? 'לחץ לביטול האימות הדו-שלבי' : 'לחץ להפעלת אימות דו-שלבי'}>
                                                <Chip size="small" icon={<SecurityIcon />} clickable onClick={() => toggleMfa(u)}
                                                    label={u.mfa_enabled ? 'Duo פעיל' : 'כבוי'} color={u.mfa_enabled ? 'success' : 'default'}
                                                    variant={u.mfa_enabled ? 'filled' : 'outlined'} />
                                            </Tooltip>
                                        ) : (
                                            <Chip size="small" label={u.mfa_enabled ? 'Duo פעיל' : 'כבוי'} color={u.mfa_enabled ? 'success' : 'default'} variant="outlined" />
                                        )}
                                    </TableCell>
                                    <TableCell>
                                        {canManage(u) && (
                                            <>
                                                <Tooltip title="עריכה"><IconButton onClick={() => handleOpen(u)}><EditIcon /></IconButton></Tooltip>
                                                <Tooltip title="ניתוק מכל המכשירים">
                                                    <IconButton onClick={() => handleLogoutEverywhere(u)}><LogoutIcon /></IconButton>
                                                </Tooltip>
                                            </>
                                        )}
                                        {isSuperuser && u.id !== currentUser?.id && (
                                            <Tooltip title="איפוס סיסמה">
                                                <IconButton color="warning" onClick={() => { setResetUser(u); setResetPassword(''); setResetSendEmail(true); setShowPassword(false); }}><KeyIcon /></IconButton>
                                            </Tooltip>
                                        )}
                                        {canManage(u) && u.id !== currentUser?.id && (
                                            <Tooltip title="מחיקה">
                                                <IconButton onClick={() => handleDelete(u)} color="error"><DeleteIcon /></IconButton>
                                            </Tooltip>
                                        )}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </TableContainer>
            ) : (
                <Alert severity="info">אין לך הרשאה לצפות ברשימת המשתמשים.</Alert>
            )}

            <Dialog open={open} onClose={() => setOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>{editingUser ? 'עריכת משתמש' : 'משתמש חדש'}</DialogTitle>
                <DialogContent>
                    <Box display="flex" flexDirection="column" gap={2} mt={1}>
                        <TextField
                            label="שם משתמש"
                            value={formData.username}
                            onChange={(e) => setFormData({ ...formData, username: e.target.value.toLowerCase() })}
                            disabled={!!editingUser}
                            helperText={editingUser ? undefined : 'אותיות לטיניות קטנות, ספרות, נקודה, מקף או קו תחתון'}
                            fullWidth
                            inputProps={{ dir: 'ltr' }}
                        />
                        <TextField
                            label="שם מלא"
                            value={formData.full_name}
                            onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                            fullWidth
                        />
                        <TextField
                            label="אימייל"
                            value={formData.email}
                            onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                            fullWidth
                            inputProps={{ dir: 'ltr' }}
                        />
                        <Autocomplete multiple options={assignableGroups} getOptionLabel={g => g.name} filterSelectedOptions
                            value={formData.group_ids.map(id => groups.find(g => g.id === id)).filter(Boolean) as UserGroup[]}
                            onChange={(_, v) => setFormData({ ...formData, group_ids: v.map(g => g.id) })}
                            isOptionEqualToValue={(a, b) => a.id === b.id}
                            renderTags={(v, getTagProps) => v.map((g, i) => {
                                const { key, ...props } = getTagProps({ index: i });
                                return <Chip key={key} {...props} size="small" color={g.is_superuser ? 'secondary' : 'primary'}
                                    variant={i === 0 ? 'filled' : 'outlined'} label={i === 0 ? `${g.name} (ראשית)` : g.name} />;
                            })}
                            renderInput={p => <TextField {...p} label="קבוצות הרשאה" inputProps={{ ...p.inputProps, 'data-testid': 'user-groups-input' }}
                                helperText={`אפשר כמה קבוצות — המשתמש מקבל את ההרשאות של כולן (הגבוהה מכל הרשאה). הראשונה היא הקבוצה הראשית.${isSuperuser ? '' : ' מוצגות רק קבוצות שהרשאותיהן אינן גבוהות משלך.'}`} />} />
                        <Divider textAlign="right"><Typography variant="caption" color="text.secondary">פרופיל</Typography></Divider>
                        <AvatarPicker user={{ ...(editingUser || {}), username: formData.username, full_name: formData.full_name }} value={formData.avatar}
                            onChange={avatar => setFormData(f => ({ ...f, avatar }))}
                            onUpload={editingUser ? async file => {
                                try { const u = await api.uploadUserPhoto(editingUser.id, file); setEditingUser(u); setFormData(f => ({ ...f, avatar: 'photo' })); fetchUsers(); }
                                catch (e) { enqueueSnackbar(apiErrorText(e, 'העלאת התמונה נכשלה'), { variant: 'error' }); }
                            } : undefined}
                            onRemovePhoto={editingUser ? async () => {
                                const u = await api.deleteUserPhoto(editingUser.id); setEditingUser(u); setFormData(f => ({ ...f, avatar: u.avatar || '' })); fetchUsers();
                            } : undefined} />
                        {!editingUser && <Typography variant="caption" color="text.secondary">תמונה אפשר להעלות אחרי יצירת המשתמש (עריכה), או שהמשתמש יעלה בעצמו ב«הפרופיל שלי».</Typography>}
                        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
                            <TextField label="טלפון" value={formData.phone} onChange={e => setFormData({ ...formData, phone: e.target.value })} inputProps={{ dir: 'ltr', maxLength: 40 }} />
                            <TextField select label="מגדר" value={formData.gender} onChange={e => setFormData({ ...formData, gender: e.target.value })}>
                                {GENDERS.map(g => <MenuItem key={g.value} value={g.value}>{g.label}</MenuItem>)}
                            </TextField>
                            <TextField label="עיר" value={formData.city} onChange={e => setFormData({ ...formData, city: e.target.value })} inputProps={{ maxLength: 120 }} />
                            <TextField label="כתובת" value={formData.address} onChange={e => setFormData({ ...formData, address: e.target.value })} inputProps={{ maxLength: 255 }} />
                        </Box>
                        {editingUser?.pbx_extension && isModuleEnabled('telephony') && (
                            <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }} data-testid="user-pbx">
                                <Typography variant="body2">מספר פנימי במרכזייה: <b dir="ltr">{editingUser.pbx_extension}</b></Typography>
                                {(checkPermission(currentUser, 'telephony.provision_any', 'write') || (editingSelf && checkPermission(currentUser, 'telephony.provision_own', 'write'))) &&
                                    <TpQrButton ext={editingUser.pbx_extension} testId="user-qr" />}
                            </Box>
                        )}
                        {!editingUser && (
                            <>
                                <TextField
                                    label="סיסמה זמנית"
                                    type={showPassword ? 'text' : 'password'}
                                    value={formData.password}
                                    onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                                    helperText={`${PASSWORD_HINT}. המשתמש יחליף אותה בכניסה הראשונה`}
                                    fullWidth
                                    autoComplete="new-password"
                                    inputProps={{ dir: 'ltr' }}
                                    InputProps={{ endAdornment: passwordAdornment(v => setFormData(f => ({ ...f, password: v }))) }}
                                />
                                <FormControlLabel
                                    control={<Checkbox checked={sendEmail} onChange={(e) => setSendEmail(e.target.checked)} />}
                                    label={`שליחת פרטי הכניסה במייל${formData.email ? ` אל ${formData.email}` : ''} (כולל הוראות כניסה והפעלת Duo)`}
                                />
                                <Box data-testid="user-new-mfa">
                                    <FormControlLabel disabled={!duoActive}
                                        control={<Checkbox checked={duoActive && newMfa} onChange={(e) => setNewMfa(e.target.checked)} />}
                                        label="אימות דו-שלבי (Duo) מופעל מההתחלה" />
                                    <Typography variant="caption" color="text.secondary" component="div" sx={{ mr: 4, mt: -0.5 }}>
                                        {duoActive
                                            ? 'בכניסה הראשונה Duo ינחה את המשתמש לרשום את הטלפון — הוא לא צריך להפעיל דבר בעצמו. ביטול — רק למי שיש הרשאת «אימות דו-שלבי של משתמשים».'
                                            : 'Duo לא מוגדר במערכת (אבטחה וגישה ← כניסה ואימות דו-שלבי) — אי אפשר להפעיל עכשיו.'}
                                    </Typography>
                                </Box>
                            </>
                        )}
                        {editingUser && (
                            <>
                                <FormControlLabel
                                    control={
                                        <Switch
                                            checked={formData.is_active}
                                            onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
                                            color="success"
                                            disabled={editingSelf}
                                        />
                                    }
                                    label={formData.is_active ? 'משתמש פעיל' : 'משתמש לא פעיל (כל החיבורים ינותקו)'}
                                />
                                <FormControlLabel
                                    control={
                                        <Switch
                                            checked={formData.force_password_change}
                                            onChange={(e) => setFormData({ ...formData, force_password_change: e.target.checked })}
                                            color="warning"
                                        />
                                    }
                                    label="דרוש החלפת סיסמה בכניסה הבאה"
                                />
                                <Alert severity="info">
                                    {isSuperuser
                                        ? 'לאיפוס סיסמה השתמשו בכפתור המפתח ברשימה.'
                                        : 'רק Creator יכול לאפס סיסמה של משתמש אחר.'}
                                </Alert>
                            </>
                        )}
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setOpen(false)}>ביטול</Button>
                    <Button onClick={handleSubmit} variant="contained">שמור</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={!!resetUser} onClose={() => setResetUser(null)} maxWidth="xs" fullWidth>
                <DialogTitle>איפוס סיסמה: {resetUser?.username}</DialogTitle>
                <DialogContent>
                    <Box display="flex" flexDirection="column" gap={2} mt={1}>
                        <Alert severity="warning">
                            המשתמש ינותק מכל המכשירים ויתבקש להחליף את הסיסמה הזמנית בכניסה הבאה.
                        </Alert>
                        <TextField
                            label="סיסמה זמנית"
                            type={showPassword ? 'text' : 'password'}
                            value={resetPassword}
                            onChange={(e) => setResetPassword(e.target.value)}
                            helperText={PASSWORD_HINT}
                            fullWidth
                            autoFocus
                            autoComplete="new-password"
                            inputProps={{ dir: 'ltr' }}
                            InputProps={{ endAdornment: passwordAdornment(setResetPassword) }}
                        />
                        <FormControlLabel
                            control={<Checkbox checked={resetSendEmail} onChange={(e) => setResetSendEmail(e.target.checked)} />}
                            label={`שליחת הסיסמה הזמנית במייל אל ${resetUser?.email ?? ''}`}
                        />
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setResetUser(null)}>ביטול</Button>
                    <Button onClick={handleReset} variant="contained" color="warning" disabled={resetPassword.length < PASSWORD_MIN_LENGTH}>
                        אפס סיסמה
                    </Button>
                </DialogActions>
            </Dialog>

            {isSuperuser && <DuoSettingsDialog open={duoOpen} onClose={() => setDuoOpen(false)} />}
            {isSuperuser && <MailTemplatesDialog open={mailOpen} onClose={() => setMailOpen(false)} />}
            {canGroups && (
                <RbacManagementModal open={rbacOpen} onClose={() => { setRbacOpen(false); fetchGroups(); fetchUsers(); }} />
            )}
            {canAudit && <AuditLogModal open={auditOpen} onClose={() => setAuditOpen(false)} />}
        </Box>
    );
};
