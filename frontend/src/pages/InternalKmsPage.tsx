/**
 * «מאגר מידע פנימי» — the internal knowledge base (docs/INTERNAL_KMS.md). Tabs: «אישי» (everyone, own only),
 * «כללי» (kms.general:read; a badge = articles waiting for my read confirmation) and «בקשות לאישור» (kms.approve;
 * a badge = pending requests). The tab and the open article live in the address: ?zone=general&open=<id>, ?requests=1.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Autocomplete, Badge, Box, Chip, InputAdornment, Tab, Tabs, TextField, Typography } from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { useAuth } from '../contexts/AuthContext';
import { useSettings } from '../contexts/SettingsContext';
import { checkPermission } from '../components/PermissionGuard';
import { KmsLayout } from '../components/InternalKms/KmsLayout';
import { KmsPromotions } from '../components/InternalKms/KmsPromotions';
import { KmsConfirmTracker } from '../components/InternalKms/KmsConfirmTracker';
import { api } from '../api/client';
import { KIND_LABEL, type KmsArticleShort, type KmsCounts, type KmsZone } from '../types/kms';

type TabKey = KmsZone | 'requests' | 'confirmations';

export function InternalKmsPage() {
    const { user } = useAuth();
    const { isModuleEnabled } = useSettings();
    const [params, setParams] = useSearchParams();
    const [counts, setCounts] = useState<KmsCounts | null>(null);
    const canGeneral = checkPermission(user, 'kms.general', 'read');
    const canApprove = checkPermission(user, 'kms.approve', 'write');
    const canRequest = checkPermission(user, 'kms.confirm_request', 'write') && canGeneral;
    const loadCounts = useCallback(() => { api.getKmsCounts().then(setCounts).catch(() => undefined); }, []);
    useEffect(() => { loadCounts(); }, [loadCounts]);
    // «חיפוש בכל המאגר»: my personal articles and the general zone together (backend /kms/search?zone=all)
    const [q, setQ] = useState('');
    const [found, setFound] = useState<KmsArticleShort[]>([]);
    useEffect(() => {
        if (q.trim().length < 2) return;
        const t = window.setTimeout(() => { api.searchKmsArticles('all', q.trim()).then(setFound).catch(() => setFound([])); }, 300);
        return () => window.clearTimeout(t);
    }, [q]);

    if (!isModuleEnabled('internal_kms')) {
        return <Box sx={{ p: { xs: 1.5, md: 3 } }}><Typography variant="h6" color="text.secondary">המודול כבוי</Typography></Box>;
    }
    const wanted: TabKey = params.get('requests') ? 'requests' : params.get('confirmations') ? 'confirmations' : params.get('zone') === 'general' ? 'general' : 'personal';
    const tab: TabKey = (wanted === 'general' && !canGeneral) || (wanted === 'requests' && !canApprove) || (wanted === 'confirmations' && !canRequest) ? 'personal' : wanted;
    const go = (t: TabKey) => setParams(t === 'requests' ? { requests: '1' } : t === 'confirmations' ? { confirmations: '1' } : t === 'general' ? { zone: 'general' } : {});
    const open = (id: string, zone: KmsZone) => setParams({ ...(zone === 'general' ? { zone: 'general' } : {}), open: id });

    return (
        <Box sx={{ p: { xs: 1.5, md: 3 }, display: 'flex', flexDirection: 'column', height: { md: 'calc(100vh - 72px)' }, minHeight: 0 }} data-testid="kms-page">
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap', mb: 2 }}>
                <Box sx={{ flex: 1, minWidth: 220 }}>
                    <Typography variant="h4" fontWeight={700}>מאגר מידע פנימי</Typography>
                    <Typography variant="body2" color="text.secondary">«אישי» — הידע שלך: הוראות, סקריפטים וקוד. «כללי» — הידע של כל הארגון.</Typography>
                </Box>
                <Autocomplete<KmsArticleShort, false, false, false> sx={{ width: { xs: '100%', sm: 300 } }} size="small" options={q.trim().length < 2 ? [] : found}
                    filterOptions={x => x} getOptionLabel={o => o.title} inputValue={q} onInputChange={(_, v) => setQ(v)} value={null}
                    noOptionsText={q.trim().length < 2 ? 'לפחות 2 תווים' : 'לא נמצא'}
                    onChange={(_, o) => { if (o) { open(o.id, o.zone); setQ(''); } }}
                    renderOption={(props, o) => <li {...props} key={o.id}><Box sx={{ display: 'flex', gap: 1, alignItems: 'center', width: '100%' }}>
                        <Typography variant="body2" sx={{ flex: 1 }}>{o.title}</Typography>
                        <Chip size="small" variant="outlined" label={KIND_LABEL[o.kind]} />
                        <Chip size="small" color={o.zone === 'general' ? 'primary' : 'default'} label={o.zone === 'general' ? 'כללי' : 'אישי'} />
                    </Box></li>}
                    renderInput={p => <TextField {...p} placeholder="חיפוש בכל המאגר…" inputProps={{ ...p.inputProps, 'data-testid': 'kms-search-all' }}
                        InputProps={{ ...p.InputProps, startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }} />} />
                <Tabs value={tab} onChange={(_, v) => go(v)} variant="scrollable" allowScrollButtonsMobile>
                    <Tab value="personal" label="אישי" data-testid="kms-tab-personal" />
                    {canGeneral && <Tab value="general" data-testid="kms-tab-general"
                        label={<Badge color="warning" badgeContent={counts?.to_confirm || 0} sx={{ '& .MuiBadge-badge': { insetInlineEnd: -12 } }}>כללי</Badge>} />}
                    {canRequest && <Tab value="confirmations" label="אישורי קריאה" data-testid="kms-tab-confirmations" />}
                    {canApprove && <Tab value="requests" data-testid="kms-tab-requests"
                        label={<Badge color="error" badgeContent={counts?.to_approve || 0} sx={{ '& .MuiBadge-badge': { insetInlineEnd: -12 } }}>בקשות לאישור</Badge>} />}
                </Tabs>
            </Box>
            {tab === 'requests'
                ? <Box sx={{ overflowY: 'auto' }}><KmsPromotions onDecided={loadCounts} onOpen={open} /></Box>
                : tab === 'confirmations' ? <Box sx={{ overflowY: 'auto' }}><KmsConfirmTracker onOpen={id => open(id, 'general')} /></Box>
                : <KmsLayout key={tab} zone={tab} onCountsChanged={loadCounts} onOpen={open} />}
        </Box>
    );
}
