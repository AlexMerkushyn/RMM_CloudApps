/**
 * «הסכמי שירות» of «קריאות שירות» (CONCEPT.md §11, stage 3a): the companies' agreements with every version, and the plans.
 * Permission service_calls.agreements (read = see, write = create / change). The default policies are in the module settings («SLA»).
 */
import React from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Typography } from '@mui/material';
import { SvcAgreementsPanel } from '../components/ServiceCalls/SvcSla';

const ServiceCallsAgreementsPage: React.FC = () => (
    <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-agreements-page">
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
            <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>הסכמי שירות ו-SLA</Typography>
            <Button component={RouterLink} to="/service-calls" size="small" variant="outlined">לתור הקריאות</Button>
        </Box>
        <SvcAgreementsPanel />
    </Box>
);

export default ServiceCallsAgreementsPage;
