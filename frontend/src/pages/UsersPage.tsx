import React, { useEffect, useState } from 'react';
import {
    Box, Typography, Paper, Button, Table, TableBody, TableCell,
    TableContainer, TableHead, TableRow, IconButton, Chip, Dialog,
    DialogTitle, DialogContent, DialogActions, TextField,
    Select, MenuItem, FormControl, InputLabel, Alert, Switch, FormControlLabel, Tooltip, Checkbox, InputAdornment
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
import { generatePassword } from '../components/Users/passwordGen';
import { api, User, UserGroup } from '../api/client';
import { useSnackbar } from 'notistack';
import RbacManagementModal from '../components/RbacManagementModal';
import AuditLogModal from '../components/AuditLogModal';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { apiErrorText, PASSWORD_HINT, PASSWORD_MIN_LENGTH } from '../utils/passwords';

const RANK: Record<string, number> = { none: 0, read: 1, write: 2 };

interface FormState {
    username: string;
    email: string;
    password: string;
    full_name: string;
    group_id: string;
    is_active: boolean;
    force_password_change: boolean;
}

const EMPTY_FORM: FormState = {
    username: '', email: '', password: '', full_name: '', group_id: '', is_active: true, force_password_change: true,
};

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
        canWriteUsers && (isSuperuser || (u.id !== currentUser?.id && groupWithinMine(u.group)));

    const handleOpen = (u?: User) => {
        if (u) {
            setEditingUser(u);
            setFormData({
                username: u.username, email: u.email, password: '', full_name: u.full_name || '',
                group_id: u.group_id || '', is_active: u.is_active, force_password_change: u.force_password_change,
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
        if (!formData.group_id) {
            enqueueSnackbar('יש לבחור קבוצה', { variant: 'error' });
            return;
        }
        try {
            if (editingUser) {
                await api.updateUser(editingUser.id, {
                    full_name: formData.full_name,
                    email: formData.email,
                    group_id: formData.group_id,
                    is_active: formData.is_active,
                    force_password_change: formData.force_password_change,
                });
                enqueueSnackbar('המשתמש עודכן', { variant: 'success' });
            } else {
                if (formData.password.length < PASSWORD_MIN_LENGTH) {
                    enqueueSnackbar(`הסיסמה הזמנית חייבת להכיל לפחות ${PASSWORD_MIN_LENGTH} תווים`, { variant: 'error' });
                    return;
                }
                const created = await api.createUser({
                    username: formData.username, email: formData.email, password: formData.password,
                    full_name: formData.full_name, group_id: formData.group_id, send_email: sendEmail, mfa_enabled: duoActive && newMfa,
                });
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
                                        {u.username}
                                        {u.id === currentUser?.id && <Chip size="small" label="את/ה" sx={{ mr: 1 }} />}
                                    </TableCell>
                                    <TableCell>{u.full_name}</TableCell>
                                    <TableCell>{u.email}</TableCell>
                                    <TableCell>
                                        <Chip label={u.group?.name || '—'} color={u.group?.is_superuser ? 'secondary' : 'primary'} size="small" />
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
                        <FormControl fullWidth>
                            <InputLabel>קבוצה</InputLabel>
                            <Select
                                value={formData.group_id || ''}
                                label="קבוצה"
                                onChange={(e) => setFormData({ ...formData, group_id: e.target.value as string })}
                            >
                                {assignableGroups.map((g) => (
                                    <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>
                                ))}
                            </Select>
                        </FormControl>
                        {!isSuperuser && (
                            <Typography variant="caption" color="text.secondary">
                                מוצגות רק קבוצות שהרשאותיהן אינן גבוהות משלך.
                            </Typography>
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
