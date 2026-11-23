/**
 * «קריאות שירות» — «מסך טלוויזיה» (CONCEPT.md §13, screen 01; stage 2d): a read-only office screen without the portal's menus —
 * the numbers, the tickets nobody took and who is available. Never a contact's name / phone / e-mail and never an action; it is
 * meant for a separate portal user with only «מסך טלוויזיה» (service_calls.tv). Refreshes itself every 30 seconds.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Box, Chip, Paper, Typography } from '@mui/material';
import { Circle as CircleIcon } from '@mui/icons-material';
import { api } from '../api/client';
import type { SvcTv } from '../types/serviceCalls';

const TILES: [string, string][] = [
    ['unassigned', 'בלי מטפל'], ['vip_unassigned', 'VIP בלי מטפל'], ['open', 'פתוחות'], ['in_progress', 'בטיפול'],
    ['replied', 'הלקוח השיב'], ['onsite_pool', 'ממתינות להגעה'], ['lab', 'במעבדה'], ['quotes_open', 'הצעות פתוחות'],
];
const TILE_HINT: Record<string, string> = {
    unassigned: 'קריאות פתוחות שאף אחד לא לקח', vip_unassigned: 'קריאות VIP פתוחות שאף אחד לא לקח', open: 'כל הקריאות הפתוחות',
    in_progress: 'קריאות במצב «בטיפול»', replied: 'קריאות שהלקוח השיב בהן אחרי הפעולה האחרונה של טכנאי', onsite_pool: 'קריאות שמחכות ליציאה ללקוח',
    lab: 'מכשירים במעבדה', quotes_open: 'הצעות מחיר שעוד לא נענו',
};
const DOT: Record<string, string> = { available: '#66bb6a', busy: '#42a5f5', onsite: '#ffa726', break: '#bdbdbd', unavailable: '#ef5350', done: '#9e9e9e' };
const age = (m: number | null) => (m == null ? '' : m < 60 ? `${m} דק׳` : m < 48 * 60 ? `${Math.floor(m / 60)} שע׳` : `${Math.floor(m / 1440)} ימים`);

const ServiceCallsTvPage: React.FC = () => {
    const [d, setD] = useState<SvcTv | null>(null);
    const [failed, setFailed] = useState(false);
    const [now, setNow] = useState(() => new Date());
    const load = useCallback(() => { api.svcTv().then(x => { setD(x); setFailed(false); }).catch(() => setFailed(true)); }, []);
    useEffect(() => {
        load();
        const a = setInterval(load, 30000);
        const b = setInterval(() => setNow(new Date()), 1000);
        return () => { clearInterval(a); clearInterval(b); };
    }, [load]);
    return (
        <Box sx={{ minHeight: '100vh', bgcolor: '#101820', color: '#f5f5f5', p: { xs: 1.5, md: 3 } }} data-testid="svc-tv">
            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h4" fontWeight={700} sx={{ flex: 1 }}>קריאות שירות</Typography>
                {d?.duty && <Typography variant="h6">מנהל תורן: {d.duty}</Typography>}
                <Typography variant="h4" fontWeight={700}><bdi dir="ltr">{now.toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' })}</bdi></Typography>
            </Box>
            {failed && <Typography sx={{ color: '#ffb74d', mb: 1 }}>אין חיבור לשרת — מוצג המצב האחרון{d ? ` (${new Date(d.at).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' })})` : ''}</Typography>}
            {d && <>
                <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(8, 1fr)' }, mb: 2 }}>
                    {TILES.map(([k, label]) => {
                        const n = d.tiles[k] ?? 0;
                        const hot = (k === 'vip_unassigned' || k === 'unassigned') && n > 0;
                        return (
                            <Paper key={k} title={TILE_HINT[k]} sx={{ p: 1.5, borderRadius: 3, bgcolor: hot ? '#5d1f1f' : '#1c2733', color: 'inherit' }} data-testid={`svc-tv-${k}`}>
                                <Typography sx={{ fontSize: { xs: 32, md: 48 }, fontWeight: 700, lineHeight: 1.1 }}>{n}</Typography>
                                <Typography sx={{ fontSize: 16, opacity: 0.85 }}>{label}</Typography>
                            </Paper>
                        );
                    })}
                </Box>
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '3fr 2fr' } }}>
                    <Paper sx={{ p: 2, borderRadius: 3, bgcolor: '#1c2733', color: 'inherit' }}>
                        <Typography variant="h5" fontWeight={700} gutterBottom title="הקריאות הפתוחות שאף אחד לא לקח — VIP מסומנות; מימין — כמה זמן הן מחכות">מחכות למטפל</Typography>
                        {d.queue.length === 0 && <Typography sx={{ opacity: 0.8 }}>אין קריאות בלי מטפל.</Typography>}
                        {d.queue.map(q => (
                            <Box key={q.docno} sx={{ display: 'flex', gap: 1.5, alignItems: 'center', py: 0.75, borderBottom: '1px solid rgba(255,255,255,0.1)', fontSize: 18 }}>
                                {q.vip && <Chip label="VIP" size="small" sx={{ bgcolor: '#ffb300', color: '#000', fontWeight: 700 }} />}
                                <bdi dir="ltr" style={{ minWidth: 110 }}>{q.docno}</bdi>
                                <Box sx={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{q.company || ''}{q.details ? ` · ${q.details}` : ''}</Box>
                                <Box title="כמה זמן הקריאה מחכה" sx={{ opacity: 0.85, whiteSpace: 'nowrap' }}>{age(q.age_min)}</Box>
                            </Box>
                        ))}
                    </Paper>
                    <Paper sx={{ p: 2, borderRadius: 3, bgcolor: '#1c2733', color: 'inherit' }}>
                        <Typography variant="h5" fontWeight={700} gutterBottom title="מי התחיל יום, הזמינות והמקום, הטיימר שרץ וכמה קריאות פתוחות אצלו">הצוות</Typography>
                        {d.team.length === 0 && <Typography sx={{ opacity: 0.8 }}>אף אחד עוד לא התחיל יום.</Typography>}
                        {d.team.map((t, i) => (
                            <Box key={i} sx={{ display: 'flex', gap: 1, alignItems: 'center', py: 0.75, borderBottom: '1px solid rgba(255,255,255,0.1)', fontSize: 18 }}>
                                <CircleIcon sx={{ fontSize: 14, color: DOT[t.status || ''] || '#757575' }} />
                                <Box sx={{ flex: 1 }}>{t.name}</Box>
                                <Box>{t.status_label}{t.place_label ? ` · ${t.place_label}` : ''}</Box>
                                {t.running && <Chip size="small" title="הקריאה שהטיימר שלו רץ עליה עכשיו" label={<bdi dir="ltr">{t.running}</bdi>} sx={{ bgcolor: '#37474f', color: 'inherit' }} />}
                                <Box sx={{ opacity: 0.8, minWidth: 60, textAlign: 'left' }}>{t.open} פתוחות</Box>
                            </Box>
                        ))}
                    </Paper>
                </Box>
            </>}
        </Box>
    );
};

export default ServiceCallsTvPage;
