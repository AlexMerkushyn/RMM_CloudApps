/**
 * «ספריית מסמכים» (docs/DOCUMENTS.md, owner 2026-10-27): documents the team uploads and keeps — the list on the right,
 * the open document on the left with its text editable; a document can be attached to the mails sent from the portal.
 */
import React from 'react';
import { Box, Typography } from '@mui/material';
import { DocLayout } from '../components/Documents/DocLayout';

export function DocumentsPage() {
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 }, display: 'flex', flexDirection: 'column', height: { md: 'calc(100vh - 72px)' }, minHeight: 0 }} data-testid="documents-page">
            <Box sx={{ mb: 2 }}>
                <Typography variant="h4" fontWeight={700}>ספריית מסמכים</Typography>
                <Typography variant="body2" color="text.secondary">מדריכים, טפסים ומסמכים לשימוש חוזר — מעלים קובץ, עורכים את הטקסט ומצרפים אותו למיילים בפורטל.</Typography>
            </Box>
            <DocLayout />
        </Box>
    );
}
