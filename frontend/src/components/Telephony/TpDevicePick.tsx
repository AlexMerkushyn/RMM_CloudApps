/**
 * «מאיזה מכשיר להתקשר?» — the one picker of my devices for a call through the PBX (owner 2026-11-22: the ticket asks like «שיחות»).
 * Used by the call journal (TpCalls.tsx) and by «התקשרות» in a «קריאות שירות» ticket (ServiceCalls/SvcCalls.tsx). The chosen device rings;
 * when it is answered the PBX dials the number. «כל המכשירים שלי» rings them all. `children` goes above the list (the ticket's number choice).
 */
import React from 'react';
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, List, ListItemButton, ListItemIcon, ListItemText, Typography } from '@mui/material';
import {
    Computer as DesktopIcon, DeviceUnknown as OtherIcon, Headset as SoftIcon, Phone as DeskIcon, PhoneAndroid as MobileIcon, SettingsPhone as AllIcon,
} from '@mui/icons-material';
import type { TpMyDevice } from '../../types/telephony';

const KIND_ICON: Record<TpMyDevice['kind'], React.ReactNode> = {
    desk: <DeskIcon />, mobile: <MobileIcon />, desktop: <DesktopIcon />, softphone: <SoftIcon />, other: <OtherIcon />,
};

export const DevicePickDialog: React.FC<{
    open: boolean; number?: string | null; devices: TpMyDevice[]; busy?: boolean; onPick: (device: TpMyDevice | null) => void; onClose: () => void;
    children?: React.ReactNode; footer?: React.ReactNode;
}> = ({ open, number, devices, busy, onPick, onClose, children, footer }) => (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
        <DialogTitle>מאיזה מכשיר להתקשר{number ? <> ל-<span dir="ltr">{number}</span></> : ''}?</DialogTitle>
        <DialogContent sx={{ pt: '0 !important' }}>
            {children}
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>המכשיר שתבחרו יצלצל; כשתרימו, המרכזייה תחייג ללקוח.</Typography>
            <List dense data-testid="tp-dial-devices">
                {devices.map(d => (
                    <ListItemButton key={d.id} disabled={busy} onClick={() => onPick(d)} data-testid="tp-dial-device">
                        <ListItemIcon>{KIND_ICON[d.kind]}</ListItemIcon>
                        <ListItemText primary={d.label} secondary={`${d.kind_label}${d.ip ? ` · ${d.ip}` : ''}`} />
                    </ListItemButton>
                ))}
                <ListItemButton disabled={busy} onClick={() => onPick(null)} data-testid="tp-dial-all">
                    <ListItemIcon><AllIcon /></ListItemIcon>
                    <ListItemText primary="כל המכשירים שלי" secondary="יצלצלו כולם, והראשון שעונה מתחיל את השיחה" />
                </ListItemButton>
            </List>
            {footer && <Box sx={{ mt: 1, pt: 1, borderTop: 1, borderColor: 'divider' }}>{footer}</Box>}
        </DialogContent>
        <DialogActions><Button onClick={onClose}>ביטול</Button></DialogActions>
    </Dialog>
);
