/**
 * Shared pieces of «חיוב ושימוש» (usage report, profitability, SKU): money formatting, the explanation of every Acronis metric
 * (what it is, is it on Acronis's invoice), the hover hint and the click dialog every figure gets.
 */
import React from 'react';
import { Box, Chip, Dialog, DialogContent, DialogTitle, IconButton, Tooltip, Typography } from '@mui/material';
import { Close as CloseIcon, InfoOutlined as InfoIcon } from '@mui/icons-material';
import type { AcrMetricSku } from '../../types/acronis';
import { billState, metricText, price, type BillState } from './acrFinText';

export const Ltr: React.FC<{ children: React.ReactNode; bold?: boolean; color?: string }> = ({ children, bold, color }) =>
    <Box component="span" dir="ltr" sx={{ fontWeight: bold ? 700 : undefined, color, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>{children}</Box>;

const BILL: Record<BillState, { label: string; color: 'success' | 'default' | 'warning'; text: string }> = {
    billed: { label: 'מחויב', color: 'success', text: 'נכלל בחשבונית של Acronis' },
    free: { label: 'SKU ללא חיוב', color: 'warning', text: 'יש לו SKU, אבל הוא לא במחירון ולא בחשבוניות — Acronis לא גובה עליו' },
    info: { label: 'מידע בלבד', color: 'default', text: 'אין לו SKU — לא נכלל בחשבונית של Acronis' },
};
export const BillChip: React.FC<{ state: BillState }> = ({ state }) =>
    <Chip size="small" variant={state === 'billed' ? 'filled' : 'outlined'} color={BILL[state].color} label={BILL[state].label} sx={{ height: 18, fontSize: 11, '& .MuiChip-label': { px: 0.75 } }} />;
export const SkuChip: React.FC<{ sku: string; muted?: boolean }> = ({ sku, muted }) =>
    <Chip size="small" variant="outlined" label={sku} sx={{ height: 18, fontSize: 11, fontFamily: 'monospace', direction: 'ltr', opacity: muted ? 0.6 : 1, '& .MuiChip-label': { px: 0.75 } }} />;

/** The hover card of a metric: what it is, its SKU per edition, the price, and whether Acronis charges for it */
export const MetricTip: React.FC<{ metric: string; skus?: AcrMetricSku[] | null; tier?: string | null; children: React.ReactElement }> = ({ metric, skus, tier, children }) => {
    const state = billState(skus);
    return (
        <Tooltip placement="top" arrow slotProps={{ tooltip: { sx: { maxWidth: 420, p: 1.25 } } }} title={
            <Box sx={{ display: 'grid', gap: 0.75 }} data-testid="acr-metric-tip">
                <Typography variant="caption" dir="ltr" sx={{ fontWeight: 700, textAlign: 'left' }}>{metric}</Typography>
                <Typography variant="caption">{metricText(metric)}</Typography>
                <Typography variant="caption" sx={{ fontWeight: 700 }}>{BILL[state].label} — {BILL[state].text}</Typography>
                {(skus || []).map(s => (
                    <Typography key={`${s.edition}:${s.sku}`} variant="caption" component="div">
                        {s.edition || 'ללא Edition'} · <span dir="ltr" style={{ fontFamily: 'monospace' }}>{s.sku}</span> ·{' '}
                        {s.price != null ? <><span dir="ltr">{price(s.price)}</span> ליחידה{tier ? ` (${tier})` : ''}</> : 'Acronis לא גובה'}
                    </Typography>
                ))}
            </Box>}>{children}</Tooltip>
    );
};

/** A label with a hover explanation (dotted underline + a small «i») */
export const Hint: React.FC<{ text: React.ReactNode; children: React.ReactNode; icon?: boolean }> = ({ text, children, icon }) => (
    <Tooltip arrow placement="top" title={text} slotProps={{ tooltip: { sx: { maxWidth: 380 } } }}>
        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, borderBottom: icon ? undefined : '1px dotted', borderColor: 'text.disabled', cursor: 'help' }}>
            {children}{icon && <InfoIcon sx={{ fontSize: 14, color: 'text.disabled' }} />}
        </Box>
    </Tooltip>
);

/** The click window of a figure: what stands behind it */
export const InfoDialog: React.FC<{ open: boolean; title: React.ReactNode; subtitle?: React.ReactNode; onClose: () => void; wide?: boolean; testid?: string; children: React.ReactNode }> =
    ({ open, title, subtitle, onClose, wide, testid, children }) => (
        <Dialog open={open} onClose={onClose} maxWidth={wide ? 'lg' : 'md'} fullWidth>
            <DialogTitle sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography variant="h6" fontWeight={700}>{title}</Typography>
                    {subtitle && <Typography variant="body2" color="text.secondary">{subtitle}</Typography>}
                </Box>
                <IconButton onClick={onClose} aria-label="סגירה"><CloseIcon /></IconButton>
            </DialogTitle>
            <DialogContent sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: 'minmax(0, 1fr)', pb: 3 }} data-testid={testid}>{children}</DialogContent>
        </Dialog>
    );
