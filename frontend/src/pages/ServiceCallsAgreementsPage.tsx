/**
 * «הסכמי שירות» of «קריאות שירות» (CONCEPT.md §11, stage 3a): the companies' agreements with every version, and the plans.
 * Permission service_calls.agreements (read = see, write = create / change). The default policies are in the module settings («SLA»).
 */
import React from 'react';
import { Box } from '@mui/material';
import { SvcAgreementsPanel } from '../components/ServiceCalls/SvcSla';
import { SvcModuleNav } from '../components/ServiceCalls/SvcModuleNav';

const ServiceCallsAgreementsPage: React.FC = () => (
    <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-agreements-page">
        <SvcModuleNav />
        <SvcAgreementsPanel />
    </Box>
);

export default ServiceCallsAgreementsPage;
