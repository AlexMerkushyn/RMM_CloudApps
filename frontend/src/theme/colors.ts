/**
 * cloudapps Design System - Color Palette
 * Variant: Cloud Professional
 * 
 * Light theme with blue/cyan colors derived from cloudapps logo
 */

export const colors = {
    // Primary colors - from cloudapps logo
    primary: {
        main: '#00A8E8',      // Bright blue from "apps" text
        light: '#4FC3F7',     // Lighter sky blue
        dark: '#0277BD',      // Deep ocean blue
        contrastText: '#FFFFFF',
    },

    // Secondary colors - from cloudapps logo
    secondary: {
        main: '#1E3A5F',      // Dark blue from "cloud" text
        light: '#546E7A',     // Blue grey
        dark: '#0D1F35',
        contrastText: '#FFFFFF',
    },

    // Accent colors
    accent: {
        cyan: '#00D4FF',      // Electric cyan for highlights
        skyBlue: '#E1F5FE',   // Very light blue for backgrounds
        hover: '#B3E5FC',     // Hover states
    },

    // Background colors
    background: {
        default: '#FAFBFC',   // Main background - very light grey
        paper: '#FFFFFF',     // Cards and surfaces
        elevated: '#F5F9FC',  // Elevated surfaces with blue tint
    },

    // Text colors
    text: {
        primary: '#1A2332',   // Main text - dark blue-grey
        secondary: '#546E7A', // Secondary text
        disabled: '#90A4AE',
        hint: '#78909C',
    },

    // Status colors
    success: {
        main: '#00C853',
        light: '#69F0AE',
        dark: '#00A344',
        contrastText: '#FFFFFF',
    },

    error: {
        main: '#FF5252',
        light: '#FF8A80',
        dark: '#D32F2F',
        contrastText: '#FFFFFF',
    },

    warning: {
        main: '#FFB300',
        light: '#FFD54F',
        dark: '#FF8F00',
        contrastText: '#000000',
    },

    info: {
        main: '#00A8E8',
        light: '#4FC3F7',
        dark: '#0277BD',
        contrastText: '#FFFFFF',
    },

    // Dividers and borders
    divider: '#E3F2FD',
    border: {
        light: '#E3F2FD',
        main: '#B3E5FC',
        dark: '#4FC3F7',
    },

    // Shadows (for custom elevation)
    shadow: {
        low: 'rgba(0, 168, 232, 0.08)',
        medium: 'rgba(0, 168, 232, 0.12)',
        high: 'rgba(0, 168, 232, 0.16)',
    },
} as const;

// CSS Custom Properties for use in CSS files
export const cssVariables = {
    '--color-primary-main': colors.primary.main,
    '--color-primary-light': colors.primary.light,
    '--color-primary-dark': colors.primary.dark,
    '--color-secondary-main': colors.secondary.main,
    '--color-accent-cyan': colors.accent.cyan,
    '--color-bg-default': colors.background.default,
    '--color-bg-paper': colors.background.paper,
    '--color-text-primary': colors.text.primary,
    '--color-text-secondary': colors.text.secondary,
} as const;
