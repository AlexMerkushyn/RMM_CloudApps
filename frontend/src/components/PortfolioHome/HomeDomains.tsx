/**
 * The «דומיין» field of «דף הבית» (owner 2026-10-17): every domain of the company from «מעקב דומיינים» — a small link that
 * opens the site, a coloured mark when the certificate or the registration is about to end (or has ended), the dates on
 * hover; values typed in the field that are not tracked are shown too.
 */
import React from 'react';
import { Box, IconButton, Link, Tooltip, Typography } from '@mui/material';
import { NotificationsOff as MutedIcon, OpenInNew as OpenIcon } from '@mui/icons-material';
import { Link as RouterLink } from 'react-router-dom';
import type { HomeDomain } from '../../types/portfolioHome';


const days = (d: string | null) => (d ? Math.round((new Date(d).getTime() - new Date(new Date().toDateString()).getTime()) / 86400000) : null);
const when = (n: number) => (n < 0 ? `פג לפני ${-n} ימים` : n === 0 ? 'פג היום' : `בעוד ${n} ימים`);
const fmt = (d: string) => new Date(d).toLocaleDateString('he-IL');

/** red: ended or ≤ 7 days; orange: ≤ 30 days (the domain list's thresholds) */
const level = (n: number | null) => (n === null ? null : n <= 7 ? 'error' : n <= 30 ? 'warning' : null);

export const HomeDomains: React.FC<{ value: string; domains: HomeDomain[]; companyId: string; page?: 'full' | 'portfolio' }> = ({ value, domains, companyId, page }) => {
    const tracked = new Set(domains.map(d => d.url.toLowerCase()));
    const typed = value.split(/[\s,;]+/).map(x => x.trim().replace(/^https?:\/\//i, '').replace(/\/.*$/, '').toLowerCase())
        .filter(x => x && x.includes('.') && !tracked.has(x));
    if (!domains.length && !typed.length) return <Typography variant="body2" color="text.disabled">—</Typography>;
    return (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, minWidth: 0 }} data-testid="home-domains">
            {domains.map(d => {
                const ssl = days(d.ssl_expiry), reg = days(d.domain_expiry);
                const sslL = d.muted.includes('ssl_expiry') ? null : level(ssl);
                const regL = d.muted.includes('domain_expiry') ? null : level(reg);
                const worst = sslL === 'error' || regL === 'error' ? 'error' : sslL || regL;
                const tip = (
                    <Box sx={{ p: 0.25 }}>
                        <div><b dir="ltr">{d.url}</b></div>
                        <div>תעודת SSL: {d.ssl_expiry ? `${fmt(d.ssl_expiry)} · ${when(ssl!)}` : 'לא ידוע'}{d.muted.includes('ssl_expiry') ? ' (בלי התראות — לא מחודשת בכוונה)' : ''}</div>
                        <div>רישום הדומיין: {d.domain_expiry ? `${fmt(d.domain_expiry)} · ${when(reg!)}` : 'לא ידוע'}{d.muted.includes('domain_expiry') ? ' (בלי התראות)' : ''}</div>
                        {worst && <div style={{ marginTop: 4 }}>{worst === 'error' ? 'דורש טיפול מיידי' : 'מתקרב לסיום'}</div>}
                    </Box>
                );
                return (
                    <Box key={d.id} sx={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', columnGap: 0.5, minWidth: 0, '&:hover .dm-open': { opacity: 1 } }}>
                        <Tooltip title={tip}>
                            <Box component="span" sx={{ width: 8, height: 8, borderRadius: '50%', flex: 'none',
                                bgcolor: worst === 'error' ? 'error.main' : worst === 'warning' ? 'warning.main' : 'success.light' }} data-testid={`home-domain-mark-${worst || 'ok'}`} />
                        </Tooltip>
                        <Tooltip title={tip}>
                            <Link href={`https://${d.url}`} target="_blank" rel="noopener noreferrer" underline="hover" variant="body2" dir="ltr"
                                sx={{ wordBreak: 'break-all', color: worst === 'error' ? 'error.main' : undefined, fontWeight: worst ? 600 : undefined }}>
                                {d.url}</Link>
                        </Tooltip>
                        {(d.muted.length > 0) && <Tooltip title="התראות התוקף הושתקו בכוונה"><MutedIcon sx={{ fontSize: 14, color: 'text.disabled' }} /></Tooltip>}
                        <Tooltip title="פתיחה במעקב דומיינים">
                            <IconButton className="dm-open" size="small" component={RouterLink} to={page === 'full' ? `/domains/${d.id}` : `/portfolio/${companyId}/domains`}
                                sx={{ p: 0.25, opacity: { xs: 1, md: 0 }, transition: 'opacity .15s' }} aria-label={`פתיחת ${d.url} במעקב דומיינים`}>
                                <OpenIcon sx={{ fontSize: 14 }} /></IconButton>
                        </Tooltip>
                        {worst && <Typography variant="caption" color={`${worst}.main`} sx={{ width: '100%', ps: 1.75, lineHeight: 1.2, mt: -0.25 }}>
                            {sslL && regL ? 'SSL + רישום' : sslL ? `SSL ${when(ssl!)}` : `רישום ${when(reg!)}`}</Typography>}
                    </Box>
                );
            })}
            {typed.map(x => (
                <Link key={x} href={`https://${x}`} target="_blank" rel="noopener noreferrer" underline="hover" variant="body2" dir="ltr" sx={{ alignSelf: 'flex-start' }}>{x}</Link>
            ))}
        </Box>
    );
};
