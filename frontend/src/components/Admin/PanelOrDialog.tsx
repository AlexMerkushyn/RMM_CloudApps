/**
 * A settings window that opens as a dialog or sits inline as a card on a «ניהול» page
 * (the same component serves both; DialogTitle / DialogContent / DialogActions work in either).
 */
import React from 'react';
import { Dialog, Paper, type DialogProps } from '@mui/material';

type Props = Omit<DialogProps, 'open'> & { open: boolean; inline?: boolean };

export const PanelOrDialog: React.FC<Props> = ({ inline, open, children, onClose, maxWidth, fullWidth, PaperProps, ...rest }) => {
    if (inline) {
        return (
            <Paper variant="outlined" sx={{ borderRadius: 3, overflow: 'hidden', bgcolor: 'background.paper' }} data-testid="admin-panel">
                {children}
            </Paper>
        );
    }
    return <Dialog open={open} onClose={onClose} maxWidth={maxWidth} fullWidth={fullWidth} PaperProps={PaperProps} {...rest}>{children}</Dialog>;
};
