/**
 * cloudapps Design System - MUI Theme Configuration
 * Variant: Cloud Professional
 * 
 * Modern light theme with blue/cyan color palette
 */

import { createTheme, ThemeOptions } from '@mui/material/styles';
import { colors } from './colors';
import { typography } from './typography';

const themeOptions: ThemeOptions = {
    direction: 'rtl',
    palette: {
        mode: 'light',
        primary: colors.primary,
        secondary: colors.secondary,
        error: colors.error,
        warning: colors.warning,
        info: colors.info,
        success: colors.success,
        background: {
            default: colors.background.default,
            paper: colors.background.paper,
        },
        text: {
            primary: colors.text.primary,
            secondary: colors.text.secondary,
            disabled: colors.text.disabled,
        },
        divider: colors.divider,
    },
    typography,
    shape: {
        borderRadius: 8, // Slightly rounded corners for modern look
    },
    shadows: [
        'none',
        `0 2px 8px ${colors.shadow.low}`,
        `0 3px 10px ${colors.shadow.low}`,
        `0 4px 12px ${colors.shadow.low}`,
        `0 4px 16px ${colors.shadow.medium}`,
        `0 6px 18px ${colors.shadow.medium}`,
        `0 6px 20px ${colors.shadow.medium}`,
        `0 8px 24px ${colors.shadow.medium}`,
        `0 8px 28px ${colors.shadow.high}`,
        `0 10px 32px ${colors.shadow.high}`,
        `0 12px 36px ${colors.shadow.high}`,
        `0 14px 40px ${colors.shadow.high}`,
        `0 16px 44px ${colors.shadow.high}`,
        `0 18px 48px ${colors.shadow.high}`,
        `0 20px 52px ${colors.shadow.high}`,
        `0 22px 56px ${colors.shadow.high}`,
        `0 24px 60px ${colors.shadow.high}`,
        `0 26px 64px ${colors.shadow.high}`,
        `0 28px 68px ${colors.shadow.high}`,
        `0 30px 72px ${colors.shadow.high}`,
        `0 32px 76px ${colors.shadow.high}`,
        `0 34px 80px ${colors.shadow.high}`,
        `0 36px 84px ${colors.shadow.high}`,
        `0 38px 88px ${colors.shadow.high}`,
        `0 40px 92px ${colors.shadow.high}`,
    ],
    components: {
        // owner 2026-11-24: hover hints appear only when the pointer rests (MUI's default is 100 ms, then 0 for the next one)
        MuiTooltip: {
            defaultProps: { enterDelay: 1000, enterNextDelay: 1000 },
        },
        MuiAppBar: {
            styleOverrides: {
                root: {
                    backgroundColor: colors.background.paper,
                    color: colors.text.primary,
                    boxShadow: `0 2px 8px ${colors.shadow.low}`,
                },
            },
        },
        MuiButton: {
            styleOverrides: {
                root: {
                    borderRadius: 8,
                    textTransform: 'none',
                    fontWeight: 500,
                    padding: '8px 20px',
                    transition: 'all 300ms cubic-bezier(0.4, 0, 0.2, 1)',
                    '&:hover': {
                        transform: 'translateY(-1px)',
                    },
                },
                contained: {
                    boxShadow: `0 2px 8px ${colors.shadow.medium}`,
                    '&:hover': {
                        boxShadow: `0 4px 16px ${colors.shadow.high}`,
                    },
                },
                containedPrimary: {
                    background: `linear-gradient(135deg, ${colors.primary.main} 0%, ${colors.accent.cyan} 100%)`,
                    '&:hover': {
                        background: `linear-gradient(135deg, ${colors.primary.dark} 0%, ${colors.primary.main} 100%)`,
                    },
                },
                outlined: {
                    borderWidth: 2,
                    '&:hover': {
                        borderWidth: 2,
                        backgroundColor: colors.accent.skyBlue,
                    },
                },
            },
        },
        MuiCard: {
            styleOverrides: {
                root: {
                    borderRadius: 12,
                    boxShadow: `0 2px 8px ${colors.shadow.low}`,
                    transition: 'all 300ms cubic-bezier(0.4, 0, 0.2, 1)',
                    borderLeft: `4px solid ${colors.primary.main}`,
                    '&:hover': {
                        boxShadow: `0 4px 16px ${colors.shadow.medium}`,
                        transform: 'translateY(-2px)',
                    },
                },
            },
        },
        MuiPaper: {
            styleOverrides: {
                root: {
                    backgroundImage: 'none',
                },
                elevation1: {
                    boxShadow: `0 2px 8px ${colors.shadow.low}`,
                },
                elevation2: {
                    boxShadow: `0 4px 12px ${colors.shadow.low}`,
                },
                elevation3: {
                    boxShadow: `0 4px 16px ${colors.shadow.medium}`,
                },
            },
        },
        MuiTextField: {
            styleOverrides: {
                root: {
                    '& .MuiOutlinedInput-root': {
                        borderRadius: 8,
                        transition: 'all 300ms cubic-bezier(0.4, 0, 0.2, 1)',
                        '&:hover': {
                            backgroundColor: colors.background.elevated,
                        },
                        '&.Mui-focused': {
                            backgroundColor: colors.background.paper,
                            '& .MuiOutlinedInput-notchedOutline': {
                                borderColor: colors.primary.main,
                                borderWidth: 2,
                                boxShadow: `0 0 0 3px ${colors.accent.skyBlue}`,
                            },
                        },
                    },
                },
            },
        },
        MuiChip: {
            styleOverrides: {
                root: {
                    borderRadius: 6,
                },
                filled: {
                    fontWeight: 500,
                },
            },
        },
        MuiTableHead: {
            styleOverrides: {
                root: {
                    backgroundColor: colors.background.elevated,
                    '& .MuiTableCell-head': {
                        fontWeight: 600,
                        color: colors.text.primary,
                    },
                },
            },
        },
        MuiTableRow: {
            styleOverrides: {
                root: {
                    '&:hover': {
                        backgroundColor: colors.accent.skyBlue,
                    },
                },
            },
        },
        MuiAlert: {
            styleOverrides: {
                root: {
                    borderRadius: 8,
                },
                standardInfo: {
                    backgroundColor: colors.accent.skyBlue,
                    color: colors.text.primary,
                },
            },
        },
        MuiIconButton: {
            styleOverrides: {
                root: {
                    transition: 'all 200ms cubic-bezier(0.4, 0, 0.2, 1)',
                    '&:hover': {
                        backgroundColor: colors.accent.skyBlue,
                        transform: 'scale(1.05)',
                    },
                },
            },
        },
    },
};

export const theme = createTheme(themeOptions);
