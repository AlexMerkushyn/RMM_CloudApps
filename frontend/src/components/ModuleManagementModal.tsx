import React, { useState, useEffect } from 'react';
import { 
    DialogTitle, DialogContent, DialogActions, 
    Button, Checkbox, FormControlLabel, List, ListItem, 
    ListItemText, Collapse, IconButton, Typography, Box
} from '@mui/material';
import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import { api } from '../api/client';
import { useSettings, ModuleSettings } from '../contexts/SettingsContext';
import { useSnackbar } from 'notistack';
import { PanelOrDialog } from './Admin/PanelOrDialog';

interface Props {
    open: boolean;
    onClose: () => void;
    inline?: boolean;   // a card on «ניהול» → «מודולים»
}

export const ModuleManagementModal: React.FC<Props> = ({ open, onClose, inline }) => {
    const { settings, refreshSettings } = useSettings();
    const { enqueueSnackbar } = useSnackbar();
    const [localSettings, setLocalSettings] = useState<ModuleSettings | null>(null);
    const [portfolioExpanded, setPortfolioExpanded] = useState(true);

    useEffect(() => {
        if (open && settings) {
            setLocalSettings(JSON.parse(JSON.stringify(settings)));
        }
    }, [open, settings]);

    const handleSave = async () => {
        if (!localSettings) return;
        try {
            await api.updateModules(localSettings);
            await refreshSettings();
            enqueueSnackbar('הגדרות המודולים עודכנו בהצלחה', { variant: 'success' });
            if (!inline) onClose();
        } catch (e) {
            enqueueSnackbar('שגיאה בעדכון הגדרות המודולים', { variant: 'error' });
        }
    };

    const toggleRoot = (key: keyof Pick<ModuleSettings, 'open_ticket' | 'domain_tracking' | 'internal_kms' | 'mail2priority'>) => {
        if (!localSettings) return;
        setLocalSettings({
            ...localSettings,
            [key]: !localSettings[key]
        });
    };

    const togglePortfolio = () => {
        if (!localSettings) return;
        setLocalSettings({
            ...localSettings,
            portfolio: {
                ...localSettings.portfolio,
                enabled: !localSettings.portfolio.enabled
            }
        });
    };

    const toggleSubmodule = (key: keyof ModuleSettings['portfolio']['submodules']) => {
        if (!localSettings) return;
        setLocalSettings({
            ...localSettings,
            portfolio: {
                ...localSettings.portfolio,
                submodules: {
                    ...localSettings.portfolio.submodules,
                    [key]: !localSettings.portfolio.submodules[key]
                }
            }
        });
    };

    if (!localSettings) return null;

    return (
        <PanelOrDialog inline={inline} open={open} onClose={onClose} fullWidth maxWidth="xs">
            <DialogTitle sx={{ fontWeight: 'bold' }}>ניהול מודולים</DialogTitle>
            <DialogContent dividers>
                <Typography variant="body2" color="textSecondary" mb={2}>
                    בחר אילו מודולים יהיו פעילים במערכת. מודול שאינו מסומן יוסתר מכל המשתמשים.
                </Typography>
                <List disablePadding>
                    {/* Open Ticket */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox 
                                    checked={localSettings.open_ticket} 
                                    onChange={() => toggleRoot('open_ticket')} 
                                />
                            }
                            label="פתיחת קריאה"
                        />
                    </ListItem>

                    {/* Domain Tracking */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox 
                                    checked={localSettings.domain_tracking} 
                                    onChange={() => toggleRoot('domain_tracking')} 
                                />
                            }
                            label="מעקב דומיינים"
                        />
                    </ListItem>

                    {/* Mail2Priority */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox
                                    checked={localSettings.mail2priority !== false}
                                    onChange={() => setLocalSettings({ ...localSettings, mail2priority: localSettings.mail2priority === false })}
                                />
                            }
                            label="Mail2Priority (מייל לקריאות Priority)"
                        />
                    </ListItem>

                    {/* WhatsApp → Priority */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox
                                    checked={localSettings.whatsapp !== false}
                                    onChange={() => setLocalSettings({ ...localSettings, whatsapp: localSettings.whatsapp === false })}
                                />
                            }
                            label="WhatsApp (פתיחת קריאות Priority מוואטסאפ)"
                        />
                    </ListItem>

                    {/* Acronis (read-only) */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox
                                    checked={localSettings.acronis !== false}
                                    onChange={() => setLocalSettings({ ...localSettings, acronis: localSettings.acronis === false })}
                                />
                            }
                            label="Acronis Cyber Protect"
                        />
                    </ListItem>

                    {/* Microsoft 365 of the customers (read-only in Microsoft 365) */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox
                                    checked={localSettings.m365 !== false}
                                    onChange={() => setLocalSettings({ ...localSettings, m365: localSettings.m365 === false })}
                                />
                            }
                            label="Microsoft 365 של הלקוחות"
                        />
                    </ListItem>

                    {/* Internal KMS */}
                    <ListItem disablePadding>
                        <FormControlLabel
                            control={
                                <Checkbox 
                                    checked={localSettings.internal_kms} 
                                    onChange={() => toggleRoot('internal_kms')} 
                                />
                            }
                            label="מאגר ידע פנימי (KMS)"
                        />
                    </ListItem>

                    {/* Portfolio */}
                    <ListItem 
                        disablePadding 
                        secondaryAction={
                            <IconButton edge="end" onClick={() => setPortfolioExpanded(!portfolioExpanded)}>
                                {portfolioExpanded ? <ExpandLess /> : <ExpandMore />}
                            </IconButton>
                        }
                    >
                        <FormControlLabel
                            control={
                                <Checkbox 
                                    checked={localSettings.portfolio.enabled} 
                                    onChange={togglePortfolio} 
                                />
                            }
                            label={<strong>תיק לקוח</strong>}
                        />
                    </ListItem>
                    
                    <Collapse in={portfolioExpanded} timeout="auto" unmountOnExit>
                        <List component="div" disablePadding sx={{ pl: 4 }}>
                            <ListItem disablePadding>
                                <FormControlLabel
                                    disabled={!localSettings.portfolio.enabled}
                                    control={
                                        <Checkbox 
                                            size="small"
                                            checked={localSettings.portfolio.submodules.employees} 
                                            onChange={() => toggleSubmodule('employees')} 
                                        />
                                    }
                                    label="עובדים"
                                />
                            </ListItem>
                            <ListItem disablePadding>
                                <FormControlLabel
                                    disabled={!localSettings.portfolio.enabled}
                                    control={
                                        <Checkbox 
                                            size="small"
                                            checked={localSettings.portfolio.submodules.kb} 
                                            onChange={() => toggleSubmodule('kb')} 
                                        />
                                    }
                                    label="מאגר מידע"
                                />
                            </ListItem>
                            <ListItem disablePadding>
                                <FormControlLabel
                                    disabled={!localSettings.portfolio.enabled}
                                    control={
                                        <Checkbox 
                                            size="small"
                                            checked={localSettings.portfolio.submodules.network_map} 
                                            onChange={() => toggleSubmodule('network_map')} 
                                        />
                                    }
                                    label="מפת רשת"
                                />
                            </ListItem>
                            <ListItem disablePadding>
                                <FormControlLabel
                                    disabled={!localSettings.portfolio.enabled}
                                    control={
                                        <Checkbox 
                                            size="small"
                                            checked={localSettings.portfolio.submodules.diagram} 
                                            onChange={() => toggleSubmodule('diagram')} 
                                        />
                                    }
                                    label="דיאגרמה"
                                />
                            </ListItem>
                        </List>
                    </Collapse>
                </List>
            </DialogContent>
            <DialogActions>
                {inline
                    ? <Button onClick={() => settings && setLocalSettings(JSON.parse(JSON.stringify(settings)))} color="inherit">ביטול שינויים</Button>
                    : <Button onClick={onClose} color="inherit">ביטול</Button>}
                <Button onClick={handleSave} variant="contained" color="primary">שמור שינויים</Button>
            </DialogActions>
        </PanelOrDialog>
    );
};
