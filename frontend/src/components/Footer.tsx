import React from 'react';
import { Box, Typography } from '@mui/material';
import { APP_VERSION } from '../version';

export const Footer = () => {
    return (
        <Box
            component="footer"
            sx={{
                position: 'fixed',
                bottom: 0,
                right: 0,
                left: 'auto',
                padding: '6px 12px',
                display: 'flex',
                alignItems: 'center',
                gap: 0.8,
                zIndex: 1000,
                background: 'linear-gradient(135deg, rgba(0, 168, 232, 0.05) 0%, rgba(0, 212, 255, 0.08) 100%)',
                backdropFilter: 'blur(8px)',
                borderTopLeftRadius: 8,
                borderLeft: '1.5px solid rgba(0, 168, 232, 0.15)',
                borderTop: '1.5px solid rgba(0, 168, 232, 0.15)',
                boxShadow: '0 -1px 8px rgba(0, 168, 232, 0.06)',
                transition: 'all 300ms cubic-bezier(0.4, 0, 0.2, 1)',
                '&:hover': {
                    background: 'linear-gradient(135deg, rgba(0, 168, 232, 0.08) 0%, rgba(0, 212, 255, 0.12) 100%)',
                    boxShadow: '0 -2px 10px rgba(0, 168, 232, 0.1)',
                    borderColor: 'rgba(0, 168, 232, 0.25)',
                }
            }}
        >
            {/* Version */}
            <Typography
                variant="caption"
                sx={{
                    fontWeight: 600,
                    fontSize: '0.6rem',
                    letterSpacing: '0.3px',
                    fontFamily: 'monospace',
                    px: 0.7,
                    py: 0.2,
                    borderRadius: 0.7,
                    background: 'linear-gradient(135deg, #00A8E8 0%, #00D4FF 100%)',
                    color: 'white',
                    boxShadow: '0 1px 3px rgba(0, 168, 232, 0.2)',
                }}
            >
                v{APP_VERSION}
            </Typography>

            {/* Separator */}
            <Box
                sx={{
                    width: '1px',
                    height: '10px',
                    background: 'linear-gradient(180deg, rgba(0, 168, 232, 0.2) 0%, rgba(0, 168, 232, 0.4) 50%, rgba(0, 168, 232, 0.2) 100%)',
                }}
            />

            {/* Author */}
            <Typography
                variant="caption"
                sx={{
                    fontSize: '0.6rem',
                    color: 'text.secondary',
                    fontWeight: 500,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 0.4,
                    direction: 'ltr', // Ensure correct order: "by Alex" not "Alex by"
                    '& .by': {
                        opacity: 0.6,
                        fontSize: '0.55rem',
                    },
                    '& .name': {
                        color: 'primary.dark',
                        fontWeight: 600,
                        background: 'linear-gradient(135deg, #00A8E8 0%, #0277BD 100%)',
                        WebkitBackgroundClip: 'text',
                        WebkitTextFillColor: 'transparent',
                        backgroundClip: 'text',
                    }
                }}
            >
                <span className="name">Alex</span>
                <span className="by">by</span>
            </Typography>
        </Box>
    );
};
