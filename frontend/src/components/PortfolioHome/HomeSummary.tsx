/**
 * The «at a glance» part of «דף הבית»: a row of tiles of the other company modules (each opens its tab) with the Acronis
 * backup state, and the knowledge-base card (pinned + recently changed articles). Each part comes from GET
 * /portfolio-home/{id} only when the user may see it and the module is on.
 */
import React from 'react';
import { Box, Link, Paper, Typography } from '@mui/material';
import {
    AccountTree as TopologyIcon, Backup as BackupIcon, Description as ArticleIcon, People as PeopleIcon, PushPin as PinIcon,
    Microsoft as MsIcon, Schema as DiagramIcon, StickyNote2 as NoteIcon,
} from '@mui/icons-material';
import { Link as RouterLink } from 'react-router-dom';
import type { HomePage } from '../../types/portfolioHome';
import { ago, bytes } from '../Acronis/acrUtil';

const Tile: React.FC<{ icon: React.ReactNode; label: string; value: React.ReactNode; sub?: React.ReactNode; to?: string; onClick?: () => void; testid?: string }> =
    ({ icon, label, value, sub, to, onClick, testid }) => (
        <Paper variant="outlined" component={to ? RouterLink : 'div'} {...(to ? { to } : {})} onClick={onClick} data-testid={testid}
            sx={{ p: 1.5, borderRadius: 3, display: 'flex', gap: 1.25, alignItems: 'center', textDecoration: 'none', color: 'inherit',
                cursor: to || onClick ? 'pointer' : 'default', transition: 'border-color .15s, box-shadow .15s',
                '&:hover': to || onClick ? { borderColor: 'primary.main', boxShadow: 1 } : undefined }}>
            <Box sx={{ width: 38, height: 38, borderRadius: 2, bgcolor: 'rgba(25,118,210,.08)', color: 'primary.main', display: 'grid', placeItems: 'center', flexShrink: 0 }}>{icon}</Box>
            <Box sx={{ minWidth: 0 }}>
                <Typography variant="caption" color="text.secondary" display="block">{label}</Typography>
                <Typography variant="h6" fontWeight={700} lineHeight={1.2}>{value}</Typography>
                {sub && <Typography variant="caption" color="text.secondary" display="block" noWrap>{sub}</Typography>}
            </Box>
        </Paper>
    );

export const StatsRow: React.FC<{ page: HomePage; showAcronis: boolean; showM365?: boolean; onNotes: () => void }> = ({ page, showAcronis, showM365 = false, onNotes }) => {
    const { stats, acronis } = page;
    const base = `/portfolio/${page.company.id}`;
    const tiles: React.ReactNode[] = [];
    if (stats.employees !== undefined) tiles.push(<Tile key="e" icon={<PeopleIcon />} label="עובדים" value={stats.employees} to={`${base}/employees`} testid="home-stat-employees" />);
    if (stats.articles !== undefined) tiles.push(<Tile key="a" icon={<ArticleIcon />} label="מאמרים במאגר" value={stats.articles} to={`${base}/kb`} />);
    if (stats.topologies !== undefined) tiles.push(<Tile key="t" icon={<TopologyIcon />} label="מפות רשת" value={stats.topologies} to={`${base}/topology`} />);
    if (stats.diagrams !== undefined) tiles.push(<Tile key="d" icon={<DiagramIcon />} label="דיאגרמות" value={stats.diagrams} to={`${base}/diagram`} />);
    if (stats.notes !== undefined) tiles.push(<Tile key="n" icon={<NoteIcon />} label="הערות" value={stats.notes} onClick={onNotes} />);
    if (showAcronis && acronis) {
        if (!acronis.linked) {
            tiles.push(<Tile key="acr" icon={<BackupIcon />} label="גיבויים (Acronis)" value={<Typography component="span" variant="body2" color="text.secondary">לא משויך</Typography>}
                sub="לשיוך — בלשונית Acronis" to={`${base}/acronis`} testid="home-acronis" />);
        } else {
            const problems = acronis.problems || 0, warn = acronis.warning || 0;
            const value = acronis.no_access ? <Typography component="span" variant="body2" color="warning.dark">אין גישה</Typography>
                : <Box component="span" sx={{ display: 'inline-flex', gap: 1, alignItems: 'baseline' }}>
                    {acronis.devices}
                    <Typography component="span" variant="body2" fontWeight={700} color={problems ? 'error.main' : warn ? 'warning.dark' : 'success.main'}>
                        {problems ? `${problems} בתקלה` : warn ? `${warn} באזהרה` : 'הכול תקין'}
                    </Typography>
                </Box>;
            tiles.push(<Tile key="acr" icon={<BackupIcon />} label="מכשירים מגובים (Acronis)" value={value} to={`${base}/acronis`} testid="home-acronis"
                sub={acronis.no_access ? 'הלקוח חסם גישה' : `גיבוי מוצלח ${acronis.last_success ? ago(acronis.last_success) : '—'} · ${bytes(acronis.storage)}`} />);
        }
    }
    const m = page.m365;
    if (showM365 && m) {
        if (!m.connected) {
            tiles.push(<Tile key="m365" icon={<MsIcon />} label="Microsoft 365" value={<Typography component="span" variant="body2" color="text.secondary">לא מחובר</Typography>}
                sub="לחיבור — בלשונית Microsoft 365" to={`${base}/m365`} testid="home-m365" />);
        } else {
            const nomfa = m.mfa_missing || 0;
            tiles.push(<Tile key="m365" icon={<MsIcon />} label="Microsoft 365" to={`${base}/m365`} testid="home-m365"
                value={<Box component="span" sx={{ display: 'inline-flex', gap: 1, alignItems: 'baseline' }}>{m.enabled ?? 0}
                    <Typography component="span" variant="body2" fontWeight={700} color={nomfa ? 'error.main' : 'success.main'}>{nomfa ? `${nomfa} ללא 2FA` : '2FA תקין'}</Typography></Box>}
                sub={`רישיונות ${m.licenses_used ?? 0} מתוך ${m.licenses_total ?? 0}${m.next_renewal ? ` · חידוש ${new Date(m.next_renewal).toLocaleDateString('he-IL')}` : ''}`} />);
        }
    }
    if (!tiles.length) return null;
    return <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr 1fr', md: `repeat(${Math.min(tiles.length, 3)}, 1fr)`, lg: `repeat(${tiles.length}, 1fr)` }, mb: 2 }}>{tiles}</Box>;
};

export const KbCard: React.FC<{ page: HomePage }> = ({ page }) => {
    const kb = page.kb;
    if (!kb) return null;
    const url = (id: string) => `/portfolio/${page.company.id}/kb?open=${id}`;
    const recent = kb.recent.filter(r => !kb.pinned.some(p => p.id === r.id));
    if (!kb.pinned.length && !recent.length) return null;
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, height: '100%' }} data-testid="home-kb">
            <Typography variant="subtitle1" fontWeight={700} color="primary" sx={{ mb: 1 }}>מאגר מידע</Typography>
            {kb.pinned.length > 0 && <>
                <Typography variant="caption" color="text.secondary">מאמרים מוצמדים</Typography>
                {kb.pinned.map(a => (
                    <Link key={a.id} component={RouterLink} to={url(a.id)} underline="hover" variant="body2" sx={{ display: 'flex', alignItems: 'center', gap: 0.75, py: 0.4 }}>
                        <PinIcon sx={{ fontSize: 15, color: 'text.secondary' }} />{a.title}
                    </Link>
                ))}
            </>}
            {recent.length > 0 && <>
                <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: kb.pinned.length ? 1 : 0 }}>עודכנו לאחרונה</Typography>
                {recent.map(a => (
                    <Box key={a.id} sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, py: 0.4 }}>
                        <Link component={RouterLink} to={url(a.id)} underline="hover" variant="body2" noWrap sx={{ minWidth: 0 }}>{a.title}</Link>
                        <Typography variant="caption" color="text.secondary" sx={{ flexShrink: 0 }}>{a.changed_at ? ago(a.changed_at) : ''}</Typography>
                    </Box>
                ))}
            </>}
        </Paper>
    );
};
