/**
 * The hosting firewall in front of the portal lets in only known addresses (owner 2026-10-18): a customer's server
 * (the AD script) or FortiGate reaches the portal only after its public IP is added to the group
 * «Clients IP Address for portal» there — shown prominently in every connect instruction.
 */
import React from 'react';
import { Alert, AlertTitle } from '@mui/material';
import { GppMaybe as WarnIcon } from '@mui/icons-material';

export const HostingIpNotice: React.FC<{ what: string; sx?: object }> = ({ what, sx }) => (
    <Alert severity="error" variant="outlined" icon={<WarnIcon />} sx={{ borderWidth: 2, borderRadius: 2, ...sx }} data-testid="hosting-ip-notice">
        <AlertTitle sx={{ fontWeight: 700 }}>חובה: לפתוח את כתובת ה-IP של החברה בחומת האש של האחסון</AlertTitle>
        בלי זה {what} לא יגיע לפורטל. מוסיפים את כתובת ה-IP הציבורית של הלקוח (שממנה {what} יוצא לאינטרנט) לקבוצה
        {' '}<b dir="ltr">Clients IP Address for portal</b> בחומת האש של האחסון של הפורטל — לפני ההתקנה.
    </Alert>
);
