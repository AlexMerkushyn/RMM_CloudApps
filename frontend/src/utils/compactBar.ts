/**
 * One size for a filter line (owner 2026-10-22: «עובדים» like WhatsApp, the search included): toggles, buttons, the search
 * and selects in 13px and 32px high. Put on the line's Box: `sx={{ ...COMPACT_BAR_SX, display: 'flex', … }}`.
 */
export const COMPACT_BAR_SX = {
    '& .MuiToggleButton-root': { fontSize: 13, lineHeight: 1.2, height: 32, py: 0, px: 1.25 },
    '& .MuiButton-root': { fontSize: 13, height: 32 },
    '& .MuiInputBase-root': { fontSize: 13, height: 32 },
    '& .MuiInputBase-input': { fontSize: 13, py: 0 },
    '& .MuiSelect-select': { display: 'flex', alignItems: 'center' },
    '& .MuiTypography-root': { fontSize: 13 },
} as const;
