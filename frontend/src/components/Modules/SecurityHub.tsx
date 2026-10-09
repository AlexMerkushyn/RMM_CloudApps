/**
 * «ניהול» → «אבטחה וגישה» (docs/MODULES_HUB.md § אבטחה וגישה, 2026-10-09): SSL, login (Duo) and remote access as cards
 * with their live state — the same cards / pages / wizards as the modules hub, without switches. Creator only.
 */
import React from 'react';
import { Alert, Box, Button, Typography } from '@mui/material';
import { api } from '../../api/client';
import { ModuleCard } from './ModulesHub';
import { SECURITY } from './securityCatalog';
import { useModulesStatus } from './moduleState';

export const SecurityHub: React.FC = () => {
    const { data, error, load } = useModulesStatus(api.securityStatus);
    return (
        <Box data-testid="security-hub">
            <Typography variant="h5" fontWeight={700}>אבטחה וגישה</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>איך נכנסים לפורטל ומאיפה: הצפנה (SSL), אימות דו-שלבי וגישה מבחוץ. כל חלק עם אשף שמסביר כל שלב.</Typography>
            {error && <Alert severity="error" sx={{ mb: 2 }} action={<Button onClick={() => load()}>ניסיון נוסף</Button>}>{error}</Alert>}
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)', xl: 'repeat(3, 1fr)' } }}>
                {SECURITY.map(d => <ModuleCard key={d.key} def={d} status={data?.[d.key]} canToggle={false} canSettings busy={false} onToggle={() => undefined} base="/admin/security" />)}
            </Box>
        </Box>
    );
};
