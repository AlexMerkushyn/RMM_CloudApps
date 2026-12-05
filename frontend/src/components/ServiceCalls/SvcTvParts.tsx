/**
 * The pieces of «מסך טלוויזיה» (pages/ServiceCallsTvPage.tsx; redesign owner 2026-12-05 — light, for the big screen in the
 * technicians' room). Everything is sized in `em` from the page's root font size, which follows the screen's width — the same
 * layout on a laptop and on a 65" TV. Read-only: no buttons, no contact's name / phone / e-mail / address.
 */
import React, { useEffect, useState } from 'react';
import { Box } from '@mui/material';
import {
    AccessTime as ClockIcon, CheckCircle as DoneIcon, DirectionsCar as CarIcon, Inbox as InboxIcon, MailOutline as MailIcon,
    PersonOff as NoOwnerIcon, Place as PlaceIcon, Star as StarIcon, Timer as TimerIcon, TrendingUp as TodayIcon, WarningAmber as WarnIcon,
} from '@mui/icons-material';
import type { SvcTv, SvcTvMember, SvcTvTicket } from '../../types/serviceCalls';
import { STATE_STYLE } from './svcStyle';
import { TV } from './svcTvStyle';


/** the bars of «פתוחות לפי מצב» — one colour per state; the legend always names it */
const STATE_BAR: Record<string, string> = {
    unassigned: '#F2A93B', assigned: '#7CC4F0', in_progress: '#0277BD', waiting: '#B0BEC5', onsite: '#7E57C2', quote: '#26A69A', lab: '#8D6E63',
};
const STATE_ORDER = ['unassigned', 'assigned', 'in_progress', 'waiting', 'onsite', 'quote', 'lab'];
const DOT: Record<string, string> = { available: '#2E9D5B', busy: '#0277BD', onsite: '#7E57C2', break: '#F2A93B', unavailable: '#D32F2F', done: '#B0BEC5' };

const age = (m: number | null) => (m == null ? '' : m < 60 ? `${m} דק׳` : m < 48 * 60 ? `${Math.floor(m / 60)} שע׳` : `${Math.floor(m / 1440)} ימים`);
const ageTone = (m: number | null) => (m == null ? TV.sub : m >= 24 * 60 ? TV.red : m >= 4 * 60 ? TV.amber : TV.sub);
const initial = (name: string) => name.trim().charAt(0) || '?';

export const Card: React.FC<{ title?: React.ReactNode; aside?: React.ReactNode; children: React.ReactNode; sx?: object; testid?: string }> = ({ title, aside, children, sx, testid }) => (
    <Box data-testid={testid} sx={{ bgcolor: TV.card, borderRadius: '1.1em', boxShadow: TV.shadow, p: '1em 1.2em', display: 'flex', flexDirection: 'column', minHeight: 0, ...sx }}>
        {title && <Box sx={{ display: 'flex', alignItems: 'baseline', gap: '0.6em', mb: '0.6em' }}>
            <Box sx={{ fontSize: '1.25em', fontWeight: 700, color: TV.text, flex: 1 }}>{title}</Box>
            {aside && <Box sx={{ fontSize: '0.95em', color: TV.sub }}>{aside}</Box>}
        </Box>}
        {children}
    </Box>
);

const Avatar: React.FC<{ name: string; tone?: string; bg?: string; size?: string }> = ({ name, tone = TV.blue, bg = TV.sky, size = '2em' }) => (
    <Box sx={{ width: size, height: size, borderRadius: '50%', bgcolor: bg, color: tone, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, fontSize: '0.95em' }}>{initial(name)}</Box>
);

/** a number tile: icon, the number, its name and one more line */
export const Tile: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode; icon: React.ReactNode; tone: string; bg: string; hot?: boolean; testid: string }> = ({ label, value, sub, icon, tone, bg, hot, testid }) => (
    <Box data-testid={testid} sx={{
        bgcolor: hot ? bg : TV.card, borderRadius: '1.1em', boxShadow: TV.shadow, p: '0.9em 1.1em', display: 'flex', alignItems: 'center', gap: '0.9em', minWidth: 0,
        border: `2px solid ${hot ? tone : 'transparent'}`,
    }}>
        <Box sx={{ width: '2.6em', height: '2.6em', borderRadius: '0.8em', bgcolor: hot ? TV.card : bg, color: tone, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, '& svg': { fontSize: '1.5em' } }}>{icon}</Box>
        <Box sx={{ minWidth: 0 }}>
            <Box sx={{ fontSize: '2.4em', fontWeight: 700, lineHeight: 1.05, color: hot ? tone : TV.text, fontVariantNumeric: 'tabular-nums' }}>{value}</Box>
            <Box sx={{ fontSize: '1em', color: TV.text, fontWeight: 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{label}</Box>
            {sub && <Box sx={{ fontSize: '0.85em', color: TV.sub, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{sub}</Box>}
        </Box>
    </Box>
);

export const Tiles: React.FC<{ d: SvcTv }> = ({ d }) => {
    const t = d.tiles;
    const n = (k: string) => t[k] ?? 0;
    return (
        <Box sx={{ display: 'grid', gap: '0.9em', gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', md: 'repeat(6, minmax(0, 1fr))' } }}>
            <Tile testid="svc-tv-unassigned" label="בלי מטפל" value={n('unassigned')} sub={n('vip_unassigned') ? `מתוכן VIP: ${n('vip_unassigned')}` : 'קריאות שאף אחד לא לקח'}
                icon={<NoOwnerIcon />} tone={TV.red} bg={TV.redBg} hot={n('unassigned') > 0} />
            <Tile testid="svc-tv-sla_breached" label="חריגה מ-SLA" value={n('sla_breached')} sub="עבר היעד שבהסכם" icon={<WarnIcon />} tone={TV.red} bg={TV.redBg} hot={n('sla_breached') > 0} />
            <Tile testid="svc-tv-sla_risk" label="בסיכון SLA" value={n('sla_risk')} sub="קרובות ליעד" icon={<TimerIcon />} tone={TV.amber} bg={TV.amberBg} hot={n('sla_risk') > 0} />
            <Tile testid="svc-tv-replied" label="הלקוח השיב" value={n('replied')} sub="מחכות לתשובה שלנו" icon={<MailIcon />} tone={TV.blue} bg={TV.sky} />
            <Tile testid="svc-tv-open" label="פתוחות" value={n('open')} sub={`בטיפול עכשיו: ${n('in_progress')}`} icon={<InboxIcon />} tone={TV.violet} bg={TV.violetBg} />
            <Tile testid="svc-tv-today" label="היום" value={<><bdi title="נפתחו היום">{d.today.opened}</bdi><Box component="span" sx={{ color: TV.hint, fontWeight: 400, mx: '0.2em' }}>/</Box><Box component="bdi" sx={{ color: TV.green }} title="נסגרו היום">{d.today.closed}</Box></>}
                sub="נפתחו / נסגרו" icon={<TodayIcon />} tone={TV.green} bg={TV.greenBg} />
        </Box>
    );
};

/** the edge colour of a ticket row: what makes it need someone */
const edge = (t: SvcTvTicket) => (t.sla === 'breached' ? TV.red : t.free ? (t.vip ? TV.red : '#F2A93B') : t.sla === 'risk' ? '#F2A93B' : t.replied ? TV.blue : 'transparent');

const TicketRow: React.FC<{ t: SvcTvTicket }> = ({ t }) => {
    const st = STATE_STYLE[t.state] || STATE_STYLE.waiting;
    return (
        <Box data-testid="svc-tv-ticket" sx={{
            display: 'grid', gridTemplateColumns: '7.2em minmax(0, 1fr) 8.5em 9.5em 5em', alignItems: 'center', columnGap: '0.9em',
            borderBottom: `1px solid ${TV.line}`, boxShadow: `inset -0.3em 0 0 ${edge(t)}`, pr: '0.9em', minHeight: 0, overflow: 'hidden',
            bgcolor: t.new ? '#F3FAFF' : 'transparent',
        }}>
            <Box sx={{ fontFamily: 'ui-monospace, Menlo, monospace', fontSize: '0.95em', color: TV.blue, display: 'flex', alignItems: 'center', gap: '0.3em' }}>
                {t.vip && <StarIcon titleAccess="VIP" sx={{ fontSize: '1.1em', color: '#F2A93B' }} />}<bdi dir="ltr">{t.docno}</bdi>
            </Box>
            <Box sx={{ minWidth: 0, lineHeight: 1.3 }}>
                <Box sx={{ fontSize: '1.05em', fontWeight: 600, color: TV.text, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {t.new && <Box component="span" sx={{ bgcolor: TV.blue, color: '#fff', borderRadius: '0.4em', px: '0.45em', fontSize: '0.75em', fontWeight: 700, ml: '0.5em', verticalAlign: 'middle' }}>חדשה</Box>}
                    {t.company || '—'}
                </Box>
                <Box sx={{ fontSize: '0.9em', color: TV.sub, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', display: 'flex', alignItems: 'center', gap: '0.5em' }}>
                    {t.replied && <Box component="span" sx={{ color: TV.blue, display: 'inline-flex', alignItems: 'center', gap: '0.2em', flexShrink: 0, fontWeight: 600 }}><MailIcon sx={{ fontSize: '1.1em' }} />הלקוח השיב</Box>}
                    {t.sla === 'breached' && <Box component="span" sx={{ color: TV.red, fontWeight: 700, flexShrink: 0 }}>חריגה מ-SLA</Box>}
                    {t.sla === 'risk' && <Box component="span" sx={{ color: TV.amber, fontWeight: 700, flexShrink: 0 }}>בסיכון SLA</Box>}
                    <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.details}</Box>
                </Box>
            </Box>
            <Box sx={{ justifySelf: 'start', bgcolor: st.bg, color: st.fg, borderRadius: '0.5em', px: '0.6em', py: '0.2em', fontSize: '0.85em', fontWeight: 600, whiteSpace: 'nowrap', maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.state_label}</Box>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '0.5em', minWidth: 0 }}>
                {t.owner ? <><Avatar name={t.owner} size="1.7em" /><Box sx={{ fontSize: '0.95em', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.owner}</Box></>
                    : <Box sx={{ fontSize: '0.9em', color: t.free ? TV.red : TV.sub, fontWeight: 600, border: `1px dashed ${t.free ? TV.red : TV.hint}`, borderRadius: '0.5em', px: '0.5em' }}>ללא מטפל</Box>}
            </Box>
            <Box sx={{ fontSize: '0.95em', color: ageTone(t.age_min), fontWeight: 600, whiteSpace: 'nowrap', textAlign: 'left', display: 'flex', alignItems: 'center', gap: '0.25em', justifyContent: 'flex-end' }}>
                <ClockIcon sx={{ fontSize: '1em', opacity: 0.7 }} />{age(t.age_min)}
            </Box>
        </Box>
    );
};

const TV_ROWS = 10;
const TV_PAGE_MS = 15000;

/** «קריאות פתוחות»: `TV_ROWS` rows a page, the page turns every `TV_PAGE_MS`; the open ones by state above it */
export const Tickets: React.FC<{ d: SvcTv }> = ({ d }) => {
    const pages = Math.max(1, Math.ceil(d.tickets.length / TV_ROWS));
    const [page, setPage] = useState(0);
    useEffect(() => {
        if (pages <= 1) return undefined;
        const h = setInterval(() => setPage(p => (p + 1) % pages), TV_PAGE_MS);
        return () => clearInterval(h);
    }, [pages]);
    const cur = Math.min(page, pages - 1);
    const rows = d.tickets.slice(cur * TV_ROWS, cur * TV_ROWS + TV_ROWS);
    const totalOpen = d.tiles.open ?? 0;
    return (
        <Card testid="svc-tv-tickets" sx={{ flex: 1 }} title="קריאות פתוחות"
            aside={<Box sx={{ display: 'flex', alignItems: 'center', gap: '0.6em' }}>
                <span>{d.tickets.length < totalOpen ? `${d.tickets.length} הדחופות מתוך ${totalOpen}` : `${totalOpen} קריאות`}</span>
                {pages > 1 && <Box sx={{ display: 'flex', gap: '0.3em' }} data-testid="svc-tv-pages" aria-label={`עמוד ${cur + 1} מתוך ${pages}`}>
                    {Array.from({ length: pages }, (_, i) => <Box key={i} sx={{ width: i === cur ? '1.4em' : '0.5em', height: '0.5em', borderRadius: '0.25em', bgcolor: i === cur ? TV.blue : TV.line, transition: 'width .3s' }} />)}
                </Box>}
            </Box>}>
            <StateBar d={d} />
            <Box sx={{ display: 'grid', gridTemplateColumns: '7.2em minmax(0, 1fr) 8.5em 9.5em 5em', columnGap: '0.9em', pr: '0.9em', pb: '0.35em', fontSize: '0.85em', color: TV.hint, borderBottom: `1px solid ${TV.line}` }}>
                <span>מספר</span><span>לקוח · נושא</span><span>מצב</span><span>מטפל</span><Box sx={{ textAlign: 'left' }}>מחכה</Box>
            </Box>
            {rows.length === 0
                ? <Box sx={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: TV.green, fontSize: '1.4em', gap: '0.4em' }}><DoneIcon sx={{ fontSize: '1.3em' }} />אין קריאות פתוחות</Box>
                : <Box sx={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateRows: `repeat(${TV_ROWS}, minmax(0, 1fr))` }}>{rows.map(t => <TicketRow key={t.docno} t={t} />)}</Box>}
        </Card>
    );
};

/** «פתוחות לפי מצב»: one stacked bar, a legend with the numbers under it */
export const StateBar: React.FC<{ d: SvcTv }> = ({ d }) => {
    const parts = STATE_ORDER.filter(s => (d.states[s] || 0) > 0).map(s => ({ s, n: d.states[s], label: d.state_labels[s] || s }));
    const total = parts.reduce((a, p) => a + p.n, 0);
    if (!total) return null;
    return (
        <Box sx={{ mb: '0.8em' }} data-testid="svc-tv-states">
            <Box sx={{ display: 'flex', height: '0.7em', borderRadius: '0.35em', overflow: 'hidden', gap: '2px', bgcolor: TV.card }}>
                {parts.map(p => <Box key={p.s} title={`${p.label}: ${p.n}`} sx={{ flex: p.n, minWidth: '0.4em', bgcolor: STATE_BAR[p.s] }} />)}
            </Box>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: '1.1em', rowGap: '0.2em', mt: '0.4em', fontSize: '0.85em', color: TV.sub }}>
                {parts.map(p => <Box key={p.s} sx={{ display: 'flex', alignItems: 'center', gap: '0.35em' }}>
                    <Box sx={{ width: '0.65em', height: '0.65em', borderRadius: '0.2em', bgcolor: STATE_BAR[p.s] }} />{p.label}<Box component="b" sx={{ color: TV.text }}>{p.n}</Box>
                </Box>)}
            </Box>
        </Box>
    );
};

const Member: React.FC<{ m: SvcTvMember }> = ({ m }) => (
    <Box data-testid="svc-tv-member" sx={{ display: 'flex', alignItems: 'center', gap: '0.7em', py: '0.45em', borderBottom: `1px solid ${TV.line}`, opacity: m.on_shift ? 1 : 0.55 }}>
        <Box sx={{ position: 'relative' }}>
            <Avatar name={m.name} />
            <Box sx={{ position: 'absolute', bottom: 0, left: 0, width: '0.75em', height: '0.75em', borderRadius: '50%', bgcolor: DOT[m.status || ''] || TV.hint, border: '2px solid #fff' }} />
        </Box>
        <Box sx={{ flex: 1, minWidth: 0, lineHeight: 1.25 }}>
            <Box sx={{ fontSize: '1.05em', fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{m.name}</Box>
            <Box sx={{ fontSize: '0.85em', color: m.onsite_long ? TV.red : TV.sub, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {m.status_label}{m.place_label ? ` · ${m.place_label}` : ''}{m.since && m.on_shift ? ` · מ-${new Date(m.since).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' })}` : ''}
            </Box>
        </Box>
        {m.running && <Box title="הקריאה שהטיימר רץ עליה" sx={{ display: 'flex', alignItems: 'center', gap: '0.25em', bgcolor: TV.sky, color: TV.blue, borderRadius: '0.5em', px: '0.5em', py: '0.1em', fontSize: '0.8em', fontWeight: 600 }}>
            <TimerIcon sx={{ fontSize: '1.1em' }} /><bdi dir="ltr">{m.running}</bdi></Box>}
        <Box sx={{ textAlign: 'center', minWidth: '2.6em' }} title="קריאות פתוחות אצלו">
            <Box sx={{ fontSize: '1.15em', fontWeight: 700, lineHeight: 1 }}>{m.open}</Box>
            <Box sx={{ fontSize: '0.7em', color: TV.hint }}>פתוחות</Box>
        </Box>
    </Box>
);

/** «במשמרת»: who started the day (then who finished), with the availability, the place, the running timer and his open tickets */
export const Team: React.FC<{ d: SvcTv }> = ({ d }) => {
    const on = d.team.filter(m => m.on_shift);
    const onsite = on.filter(m => m.status === 'onsite').length;
    const avail = on.filter(m => m.status === 'available').length;
    return (
        <Card testid="svc-tv-team" sx={{ flex: 1.25 }} title="במשמרת" aside={on.length ? `${on.length} · זמינים ${avail}${onsite ? ` · אצל לקוח ${onsite}` : ''}` : undefined}>
            {d.team.length === 0 ? <Box sx={{ color: TV.sub, fontSize: '1.05em' }}>אף אחד עוד לא התחיל יום.</Box>
                : <Box sx={{ overflow: 'hidden', minHeight: 0 }}>{d.team.map((m, i) => <Member key={i} m={m} />)}</Box>}
        </Card>
    );
};

const VISIT: Record<string, { label: string; tone: string; bg: string }> = {
    planned: { label: 'מתוכנן', tone: TV.sub, bg: '#EEF1F5' }, arrived: { label: 'אצל הלקוח', tone: TV.violet, bg: TV.violetBg }, done: { label: 'בוצע', tone: TV.green, bg: TV.greenBg },
};

/** «יציאות היום»: today's trips — who goes to which customer and how far it got (never the address) */
export const Visits: React.FC<{ d: SvcTv }> = ({ d }) => (
    <Card testid="svc-tv-visits" sx={{ flex: 0.9 }} title={<Box sx={{ display: 'flex', alignItems: 'center', gap: '0.4em' }}><CarIcon sx={{ color: TV.violet }} />יציאות היום</Box>}
        aside={d.visits.length ? `${d.visits.filter(v => v.status === 'done').length} מתוך ${d.visits.length} בוצעו` : undefined}>
        {d.visits.length === 0 ? <Box sx={{ color: TV.sub, fontSize: '1em' }}>אין יציאות מתוכננות להיום.</Box>
            : <Box sx={{ overflow: 'hidden', minHeight: 0 }}>{d.visits.map((v, i) => {
                const s = VISIT[v.status];
                return (
                    <Box key={i} data-testid="svc-tv-visit" sx={{ display: 'flex', alignItems: 'center', gap: '0.6em', py: '0.35em', borderBottom: `1px solid ${TV.line}` }}>
                        <PlaceIcon sx={{ fontSize: '1.2em', color: s.tone }} />
                        <Box sx={{ flex: 1, minWidth: 0, lineHeight: 1.25 }}>
                            <Box sx={{ fontSize: '1em', fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{v.company || v.docno}</Box>
                            <Box sx={{ fontSize: '0.85em', color: TV.sub, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{v.technician || 'טרם נבחר טכנאי'}{v.window ? ` · ${v.window}` : ''}</Box>
                        </Box>
                        <Box sx={{ bgcolor: s.bg, color: s.tone, borderRadius: '0.5em', px: '0.55em', py: '0.1em', fontSize: '0.8em', fontWeight: 600, whiteSpace: 'nowrap' }}>{s.label}</Box>
                    </Box>
                );
            })}</Box>}
    </Card>
);

const OPENED = '#7CC4F0';
const CLOSED = '#1B7F4B';

/** «7 הימים האחרונים»: opened and closed per day — paired bars, a legend, the numbers of today */
export const Week: React.FC<{ d: SvcTv }> = ({ d }) => {
    const max = Math.max(1, ...d.week.flatMap(w => [w.opened, w.closed]));
    const dayName = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('he-IL', { weekday: 'short' });
    return (
        <Card testid="svc-tv-week" sx={{ flex: 0.85 }} title="7 הימים האחרונים"
            aside={<Box sx={{ display: 'flex', gap: '0.8em', fontSize: '0.9em' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: '0.3em' }}><Box sx={{ width: '0.65em', height: '0.65em', borderRadius: '0.2em', bgcolor: OPENED }} />נפתחו</Box>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: '0.3em' }}><Box sx={{ width: '0.65em', height: '0.65em', borderRadius: '0.2em', bgcolor: CLOSED }} />נסגרו</Box>
            </Box>}>
            <Box sx={{ flex: 1, minHeight: '4em', display: 'grid', gridTemplateColumns: `repeat(${d.week.length}, minmax(0, 1fr))`, gap: '0.5em', alignItems: 'end' }}>
                {d.week.map((w, i) => {
                    const last = i === d.week.length - 1;
                    return (
                        <Box key={w.day} title={`${new Date(`${w.day}T12:00:00`).toLocaleDateString('he-IL')}: נפתחו ${w.opened}, נסגרו ${w.closed}`}
                            sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', height: '100%', minHeight: 0 }}>
                            <Box sx={{ flex: 1, minHeight: 0, width: '100%', display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: '2px' }}>
                                {[[w.opened, OPENED], [w.closed, CLOSED]].map(([n, c], k) => (
                                    <Box key={k} sx={{ width: '38%', height: `${Math.max(Number(n) ? 4 : 0, (Number(n) / max) * 100)}%`, bgcolor: c as string, borderRadius: '0.25em 0.25em 0 0', position: 'relative' }}>
                                        {last && Number(n) > 0 && <Box sx={{ position: 'absolute', top: '-1.3em', width: '100%', textAlign: 'center', fontSize: '0.75em', fontWeight: 700, color: TV.text }}>{n}</Box>}
                                    </Box>
                                ))}
                            </Box>
                            <Box sx={{ fontSize: '0.8em', color: last ? TV.text : TV.hint, fontWeight: last ? 700 : 400, mt: '0.25em', borderTop: `1px solid ${TV.line}`, width: '100%', textAlign: 'center', pt: '0.2em' }}>{last ? 'היום' : dayName(w.day)}</Box>
                        </Box>
                    );
                })}
            </Box>
        </Card>
    );
};
