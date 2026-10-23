/**
 * The hover of a product / licence name: what it includes (owner 2026-10-23). The contents come from Microsoft's
 * licensing list kept by the portal (GET /cdata/plans — services/cdata/plans.py): the main parts in Hebrew, then the
 * rest by Microsoft's names. Read once per name on the first hover and kept for the page's life.
 */
import React, { useState } from 'react';
import { Box, CircularProgress, Tooltip, Typography } from '@mui/material';
import { api } from '../../api/client';
import type { CdPlans } from '../../types/cdata';

const cache = new Map<string, Promise<CdPlans>>();
const load = (name: string, part: string) => {
    const k = `${part}|${name}`;
    if (!cache.has(k)) cache.set(k, api.cdPlans({ name, part }).catch(() => ({ found: false, loaded: false, asked: name })));
    return cache.get(k)!;
};

const Body: React.FC<{ data: CdPlans | null; name: string }> = ({ data, name }) => {
    if (!data) return <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}><CircularProgress size={12} color="inherit" /> טוען מה כלול…</Box>;
    if (!data.found) return <Box sx={{ maxWidth: 380 }}>
        <Typography variant="body2" fontWeight={700} dir="auto">{name}</Typography>
        <Typography variant="body2">{data.note || (data.loaded ? 'המוצר לא נמצא ברשימת הרישוי של Microsoft.'
            : 'רשימת הרישוי של Microsoft עוד לא נטענה — היא מתעדכנת עם סנכרון המחירון (ניהול ← מודולים ← C-Data).')}</Typography>
    </Box>;
    const other = data.other || [];
    return <Box sx={{ maxHeight: '60vh', overflow: 'auto' }} data-testid="cd-plans">
        <Typography variant="body2" fontWeight={700} dir="auto">{name}</Typography>
        {data.product && data.product !== name.replace(/^\(NCE\)\s*/, '') && <Typography variant="caption" sx={{ opacity: 0.8 }} display="block" dir="ltr">
            Microsoft: {data.product}</Typography>}
        {!!data.key?.length && <>
            <Typography variant="caption" sx={{ opacity: 0.8 }} display="block" mt={0.5}>כולל:</Typography>
            <Box component="ul" sx={{ m: 0, pl: 2.5 }}>{data.key.map(k => <li key={k.he}><Typography variant="body2">{k.he}</Typography></li>)}</Box>
        </>}
        {other.length > 0 && <>
            <Typography variant="caption" sx={{ opacity: 0.8 }} display="block" mt={0.5}>{data.key?.length ? `ועוד ${other.length} שירותים:` : 'כולל:'}</Typography>
            <Typography variant="caption" display="block" dir="ltr" sx={{ textAlign: 'left' }}>{other.join(' · ')}</Typography>
        </>}
        <Typography variant="caption" sx={{ opacity: 0.6 }} display="block" mt={0.5}>לפי רשימת הרישוי של Microsoft ({data.count} רכיבים)</Typography>
    </Box>;
};

/** a product name that shows its contents on hover (the dotted underline says there is more) */
export const ProductTip: React.FC<{ name?: string | null; part?: string | null; children?: React.ReactNode }> = ({ name, part, children }) => {
    const [data, setData] = useState<CdPlans | null>(null);
    if (!name && !part) return <>{children ?? '—'}</>;
    const open = () => { if (!data) load(name || '', part || '').then(setData); };
    return <Tooltip arrow enterDelay={300} onOpen={open} title={<Body data={data} name={name || part || ''} />}
        slotProps={{ tooltip: { sx: { maxWidth: 460 } } }}>
        <Box component="span" dir="auto" sx={{ borderBottom: '1px dotted', borderColor: 'text.disabled', cursor: 'help' }} data-testid="cd-product">{children ?? name}</Box>
    </Tooltip>;
};
