/**
 * «עוזר קולי» — the AI that answers the calls nobody picked up, instead of Shidurit (docs/asterisc/VOICE_AI.md). The page: the switch (off = Shidurit at once,
 * exactly as before), the state, the journal of the calls, the simulator and the voice test. Settings live in «מודולים ואינטגרציות».
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Navigate, useSearchParams } from 'react-router-dom';
import { Alert, Box, Card, CardContent, Chip, CircularProgress, FormControlLabel, Switch, Tab, Tabs, Typography } from '@mui/material';
import { SupportAgent as AgentIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';
import { api } from '../api/client';
import type { VaSettings, VaStatus } from '../types/voiceAi';
import { ModuleSettingsLink } from '../components/Modules/ModuleSettingsLink';
import { ReadinessList } from '../components/VoiceAi/VaSettings';
import { VaCalls } from '../components/VoiceAi/VaCalls';
import { VaSimulator, VaVoiceTest } from '../components/VoiceAi/VaTools';
import { apiErrorText } from '../utils/passwords';

const Stat: React.FC<{ label: string; value: React.ReactNode; tone?: string }> = ({ label, value, tone }) => (
    <Card variant="outlined" sx={{ borderRadius: 3, minWidth: 150 }}><CardContent sx={{ py: 1.5, '&:last-child': { pb: 1.5 } }}>
        <Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="h5" fontWeight={700} color={tone}>{value}</Typography>
    </CardContent></Card>
);

const StatusBar: React.FC<{ canSwitch: boolean }> = ({ canSwitch }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [st, setSt] = useState<VaStatus | null>(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(async () => { try { setSt(await api.vaStatus()); } catch { setSt(null); } }, []);
    useEffect(() => { load(); const t = window.setInterval(load, 20000); return () => window.clearInterval(t); }, [load]);
    if (!st) return <CircularProgress size={24} />;
    const ready = st.readiness.every(r => r.ok);
    const flip = async (on: boolean) => {
        setBusy(true);
        try {
            await api.vaSwitch(on);
            enqueueSnackbar(on ? 'העוזר הקולי פעיל — שיחות שלא נענו יגיעו אליו' : 'העוזר כבוי — כל השיחות הולכות לשידורית כמו קודם', { variant: on ? 'success' : 'info' });
            await load();
        } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן לשנות'), { variant: 'error' }); } finally { setBusy(false); }
    };
    const ctx = [st.contexts.day && 'ביום', st.contexts.night && 'בלילה', st.contexts.holiday && 'בחגים'].filter(Boolean).join(', ') || 'אף פעם';
    return (
        <Box sx={{ display: 'grid', gap: 1.5, mb: 2 }}>
            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'stretch' }}>
                <Card variant="outlined" sx={{ borderRadius: 3, borderColor: st.enabled ? 'success.main' : 'divider', borderWidth: 2 }}>
                    <CardContent sx={{ py: 1, '&:last-child': { pb: 1 } }}>
                        <FormControlLabel control={<Switch checked={st.enabled} disabled={!canSwitch || busy || (!st.enabled && !ready)} onChange={e => flip(e.target.checked)}
                            slotProps={{ input: { 'data-testid': 'va-switch' } as never }} />}
                            label={<Box><Typography fontWeight={700}>{st.enabled ? 'העוזר הקולי פעיל' : 'העוזר הקולי כבוי'}</Typography>
                                <Typography variant="caption" color="text.secondary">{st.enabled ? `מצב ${st.mode === 'C' ? 'C — שיחה חיה' : 'D — הודעה קולית'} · ${ctx}` : 'כל השיחות הולכות לשידורית כמו קודם'}</Typography></Box>} />
                    </CardContent>
                </Card>
                <Stat label="שיחות ב-24 שעות" value={st.day.calls} />
                <Stat label="קריאות שנפתחו" value={st.day.tickets} />
                <Stat label="לטיפול ידני" value={st.day.review} tone={st.day.review ? 'error.main' : undefined} />
                <Stat label="שירות הקול" value={st.service ? <Chip color="success" label={`פועל · ${st.service.active} בשיחה`} /> : <Chip color="warning" label="לא פועל" />} />
            </Box>
            {!ready && <Alert severity="warning">עוד לא אפשר להפעיל. חסר: <ReadinessList items={st.readiness.filter(r => !r.ok)} /></Alert>}
            {st.enabled && !st.service && <Alert severity="error">העוזר מופעל אבל שירות הקול לא פועל — המרכזייה מקבלת «לא» ושולחת כל שיחה לשידורית.</Alert>}
            {st.dry_run && <Alert severity="warning" data-testid="va-dry-run">מצב בדיקה: העוזר עונה ורושם, אבל לא פותח קריאות ב-Priority. מכבים בהגדרות ← «קריאות והתראות».</Alert>}
        </Box>
    );
};

const VoiceAiPage: React.FC = () => {
    const { user } = useAuth();
    const [params, setParams] = useSearchParams();
    const canCalls = checkPermission(user, 'voice_ai.calls', 'read');
    const canCallsWrite = checkPermission(user, 'voice_ai.calls', 'write');
    const canSettings = checkPermission(user, 'voice_ai.settings', 'read');
    const canWrite = checkPermission(user, 'voice_ai.settings', 'write');
    const tabs = [
        { key: 'calls', label: 'שיחות', show: canCalls },
        { key: 'sim', label: 'סימולטור', show: canWrite },
        { key: 'test', label: 'בדיקת קול', show: canWrite },
    ].filter(t => t.show);
    const wanted = params.get('tab');
    const tab = tabs.find(t => t.key === wanted)?.key ?? tabs[0]?.key;
    const [settings, setSettings] = useState<VaSettings | null>(null);
    useEffect(() => { if (tab === 'test' && canSettings && !settings) api.vaSettings().then(setSettings).catch(() => setSettings(null)); }, [tab, canSettings, settings]);
    if (!canCalls && !canSettings) return <Navigate to="/" replace />;
    const sttSecret = Object.fromEntries(Object.entries(settings?.catalog.stt || {}).map(([k, v]) => [k, v.secret]));
    return (
        <Box sx={{ p: { xs: 1.5, md: 3 } }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, flexWrap: 'wrap' }}>
                <AgentIcon color="primary" fontSize="large" />
                <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="h4" fontWeight={600}>עוזר קולי</Typography>
                    <Typography variant="body2" color="text.secondary">בינה מלאכותית (Claude) שעונה במקום שידורית לשיחות שאף אחד לא ענה עליהן, ופותחת קריאת שירות ב-Priority</Typography>
                </Box>
                {canSettings && <ModuleSettingsLink module="voice_ai" />}
            </Box>
            <StatusBar canSwitch={canWrite} />
            {tabs.length > 0 && <Tabs value={tab} onChange={(_e, v) => { const p = new URLSearchParams(params); p.set('tab', v); p.delete('call'); setParams(p, { replace: true }); }}
                sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
                {tabs.map(t => <Tab key={t.key} value={t.key} label={t.label} data-testid={`va-tab-${t.key}`} />)}
            </Tabs>}
            {tab === 'calls' && <VaCalls canWrite={canCallsWrite} />}
            {tab === 'sim' && <VaSimulator />}
            {tab === 'test' && <VaVoiceTest providers={settings?.catalog.stt || null} secrets={settings?.secrets || null} sttSecret={sttSecret} />}
        </Box>
    );
};

export default VoiceAiPage;
