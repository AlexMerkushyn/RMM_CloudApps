/**
 * The gear in a module's header: its settings live in «ניהול» → «מודולים ואינטגרציות» (docs/MODULES_HUB.md, 2026-10-08).
 * Shown by the module page only to users with the module's settings permission.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@mui/material';
import { Settings as SettingsIcon } from '@mui/icons-material';

export const ModuleSettingsLink: React.FC<{ module: string }> = ({ module }) => (
    <Button component={Link} to={`/admin/modules/${module}`} variant="outlined" size="small" startIcon={<SettingsIcon />} data-testid="module-settings-link">
        הגדרות
    </Button>
);
