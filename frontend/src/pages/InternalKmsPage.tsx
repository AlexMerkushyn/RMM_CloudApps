import React, { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Box, Typography, Tabs, Tab } from '@mui/material';
import { useSettings } from '../contexts/SettingsContext';
import { PermissionGuard } from '../components/PermissionGuard';
import { KmsLayout } from '../components/InternalKms/KmsLayout';

export function InternalKmsPage() {
    const { settings } = useSettings();
    const location = useLocation();
    // links copied from the sidebar carry ?zone=general&open=<id>
    const [activeZone, setActiveZone] = useState<'personal' | 'general'>(
        () => (new URLSearchParams(location.search).get('zone') === 'general' ? 'general' : 'personal'));

    // Check if module is globally enabled
    if (!settings?.internal_kms) {
        return (
            <Box display="flex" justifyContent="center" alignItems="center" height="50vh">
                <Typography variant="h5" color="textSecondary">המודול מנותק</Typography>
            </Box>
        );
    }

    const handleZoneChange = (event: React.SyntheticEvent, newValue: 'personal' | 'general') => {
        setActiveZone(newValue);
    };

    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 120px)' }}>
            <Box sx={{ borderBottom: 1, borderColor: 'divider', mb: 2, display: 'flex', alignItems: 'center', gap: 2 }}>
                <Typography variant="h5" sx={{ fontWeight: 'bold', mr: 2 }}>בסיס ידע פנימי</Typography>
                <Tabs value={activeZone} onChange={handleZoneChange}>
                    <Tab label="אישי" value="personal" />
                    <PermissionGuard module="kms.general">
                        <Tab label="כללי" value="general" />
                    </PermissionGuard>
                </Tabs>
            </Box>

            {/* Check if trying to view general without permission, fallback to personal */}
            {activeZone === 'general' ? (
                <PermissionGuard module="kms.general" fallback={
                    <Box p={3}><Typography color="error">אין לך הרשאה לאזור הכללי.</Typography></Box>
                }>
                    <KmsLayout zone={activeZone} />
                </PermissionGuard>
            ) : (
                <KmsLayout zone={activeZone} />
            )}
        </Box>
    );
}
