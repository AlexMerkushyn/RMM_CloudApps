/**
 * «קריאות שירות» — «היום שלי» (Т24, stage 2c): my time today (with gaps of 30 minutes and more), my open tickets, my tasks and
 * my visits. Backend: GET /service-calls/my-day.
 */
import React, { useEffect, useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { Box, Button, Chip, CircularProgress, Link, Paper, Typography } from '@mui/material';
import { Star as StarIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../api/client';
import type { SvcMyDay } from '../types/serviceCalls';
import { apiErrorText } from '../utils/passwords';
import { PresenceChip } from '../components/ServiceCalls/SvcPresence';

const tm = (v?: string | null) => (v ? new Date(v).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' }) : '');
const hm = (m: number) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;
const T: React.FC<{ d: string }> = ({ d }) => <Link component={RouterLink} to={`/service-calls?t=${d}`}><bdi dir="ltr">{d}</bdi></Link>;

const Block: React.FC<{ title: string; children: React.ReactNode; testid?: string }> = ({ title, children, testid }) => (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }} data-testid={testid}>
        <Typography variant="h6" fontWeight={700} gutterBottom>{title}</Typography>
        {children}
    </Paper>
);

const ServiceCallsMyDayPage: React.FC = () => {
    const { enqueueSnackbar } = useSnackbar();
    const [d, setD] = useState<SvcMyDay | null>(null);
    useEffect(() => {
        let alive = true;
        api.svcMyDay().then(x => { if (alive) setD(x); }).catch(e => enqueueSnackbar(apiErrorText(e, 'לא ניתן לטעון'), { variant: 'error' }));
        return () => { alive = false; };
    }, [enqueueSnackbar]);
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }} data-testid="svc-myday">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, flexWrap: 'wrap' }}>
                <Typography variant="h5" fontWeight={700} sx={{ flex: 1 }}>היום שלי</Typography>
                <PresenceChip onPage />
                <Button component={RouterLink} to="/service-calls" size="small" variant="outlined">לתור הקריאות</Button>
            </Box>
            {d && d.transfers.length > 0 && (
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, mb: 2, borderColor: 'warning.main' }} data-testid="svc-myday-transfers">
                    <Typography variant="h6" fontWeight={700} gutterBottom>הועברו אליי — ממתינות לקבלה</Typography>
                    {d.transfers.map(x => (
                        <Typography key={x.id} variant="body2" sx={{ py: 0.25 }}>
                            <T d={x.docno} /> · {x.company || ''} · {x.details || ''} · מ{x.from || '?'}: {x.reason}
                        </Typography>
                    ))}
                    <Typography variant="caption" color="text.secondary">«קבלה» או «דחייה» — בכרטיס הקריאה.</Typography>
                </Paper>
            )}
            {!d ? <Box textAlign="center" py={4}><CircularProgress /></Box> : (
                <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' } }}>
                    <Block title={`הזמן שלי היום · ${hm(d.total_min)}`} testid="svc-myday-time">
                        {d.time.length === 0 && <Typography variant="body2" color="text.secondary">עוד לא נרשם זמן היום.</Typography>}
                        {d.time.map(x => (
                            <Typography key={x.id} variant="body2" sx={{ py: 0.25 }}>
                                {tm(x.started_at)}–{x.running ? <Chip size="small" color="warning" label="רץ" /> : tm(x.ended_at)} · {hm(x.minutes)} · <T d={x.docno} /> · {x.kind_label}{x.description ? ` · ${x.description}` : ''}
                            </Typography>
                        ))}
                        {d.gaps.length > 0 && <Typography variant="caption" color="warning.main" display="block" sx={{ mt: 1 }}>
                            פערים: {d.gaps.map(g => `${tm(g.from)}–${tm(g.to)} (${hm(g.minutes)})`).join(' · ')}
                        </Typography>}
                    </Block>
                    <Block title="הקריאות שלי" testid="svc-myday-tickets">
                        {d.tickets.length === 0 && <Typography variant="body2" color="text.secondary">אין קריאות פתוחות אצלך.</Typography>}
                        {d.tickets.map(x => (
                            <Box key={x.docno} sx={{ py: 0.5, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                                {x.vip && <StarIcon fontSize="small" color="warning" />}<T d={x.docno} />
                                <Typography variant="body2" sx={{ flex: 1 }}>{x.company || ''} · {x.details || ''}</Typography>
                                {x.replied && <Chip size="small" color="error" label="הלקוח השיב" />}
                                <Chip size="small" label={x.state_label} />
                            </Box>
                        ))}
                    </Block>
                    <Block title="המשימות שלי" testid="svc-myday-tasks">
                        {d.tasks.length === 0 && <Typography variant="body2" color="text.secondary">אין משימות פתוחות.</Typography>}
                        {d.tasks.map(k => (
                            <Typography key={k.id} variant="body2" color={k.late ? 'error' : 'text.primary'} sx={{ py: 0.25 }}>
                                {k.title} · <T d={k.docno} />{k.due_at ? ` · עד ${new Date(k.due_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}` : ''}{k.required ? ' · חובה' : ''}
                            </Typography>
                        ))}
                    </Block>
                    <Block title="היציאות שלי היום" testid="svc-myday-visits">
                        {d.visits.length === 0 && <Typography variant="body2" color="text.secondary">אין.</Typography>}
                        {d.visits.map(v => <Typography key={v.id} variant="body2">{v.order_no}. <T d={v.docno} /> · {v.address}{v.outcome_label ? ` · ${v.outcome_label}` : ''}</Typography>)}
                        {d.visits.length > 0 && <Button component={RouterLink} to="/service-calls/boards?tab=my" size="small" sx={{ mt: 1 }}>ל«היציאה שלי»</Button>}
                    </Block>
                </Box>
            )}
        </Box>
    );
};

export default ServiceCallsMyDayPage;
