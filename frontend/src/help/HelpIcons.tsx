/** the icons of «מרכז הידע»'s sections (categories.ts → icon) */
import React from 'react';
import {
    AdminPanelSettings, Backup, CardMembership, Computer, Dns, Groups, HelpCenter, LibraryBooks, Lan, Microsoft, People, RocketLaunch, Security,
    SmartToy, SupportAgent, Business,
} from '@mui/icons-material';

const ICONS: Record<string, React.ElementType> = {
    start: RocketLaunch, tickets: SupportAgent, portfolio: Business, employees: People, knowledge: LibraryBooks, domains: Dns, bots: SmartToy,
    microsoft: Microsoft, acronis: Backup, firewall: Security, screenconnect: Computer, cdata: CardMembership, users: Groups, admin: AdminPanelSettings,
    faq: HelpCenter, network: Lan,
};

export const HelpIcon: React.FC<{ name: string; sx?: object; fontSize?: 'small' | 'medium' | 'large' | 'inherit' }> = ({ name, sx, fontSize }) => {
    const I = ICONS[name] || HelpCenter;
    return <I sx={sx} fontSize={fontSize} />;
};
