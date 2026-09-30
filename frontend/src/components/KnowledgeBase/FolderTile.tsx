/** Folder tile of the KB / KMS sidebars: rounded tinted square with the folder glyph (palette in folderColors.ts). */
import React from 'react';
import { Box } from '@mui/material';
import { FolderOpenRounded, FolderRounded } from '@mui/icons-material';
import { folderColor } from './folderColors';

/** The folder tile. `size` is the tile side in px. */
export const FolderTile: React.FC<{ color?: string | null; open?: boolean; size?: number }> = ({ color, open, size = 26 }) => {
    const c = folderColor(color);
    const Icon = open ? FolderOpenRounded : FolderRounded;
    return (
        <Box aria-hidden sx={{
            width: size, height: size, borderRadius: `${Math.round(size * 0.3)}px`, flexShrink: 0,
            display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            bgcolor: c.bg, color: c.main, transition: 'transform .15s',
        }}>
            <Icon sx={{ fontSize: Math.round(size * 0.66) }} />
        </Box>
    );
};
