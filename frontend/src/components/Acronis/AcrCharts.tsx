/**
 * Small SVG charts for the Acronis trends (no chart library): a line chart with a hover crosshair + tooltip and a
 * stacked daily bar chart with per-bar tooltips. Status colors are the reserved status steps (good / warning /
 * critical) and always come with a text label in the legend and the tooltip — never color alone.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Box, Typography } from '@mui/material';

export interface Series { key: string; label: string; color: string }

const INK = '#52514e';
const GRID = '#e6e5e0';
const H = 200;
const PAD = { l: 52, r: 16, t: 12, b: 26 };

const useWidth = () => {
    const ref = useRef<HTMLDivElement>(null);
    const [w, setW] = useState(600);
    useEffect(() => {
        if (!ref.current) return;
        const ro = new ResizeObserver(e => setW(Math.max(280, e[0].contentRect.width)));
        ro.observe(ref.current);
        return () => ro.disconnect();
    }, []);
    return [ref, w] as const;
};

const niceMax = (v: number) => {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    const n = v / p;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
};
const dayLabel = (d: string) => { const [, m, dd] = d.split('-'); return `${Number(dd)}/${Number(m)}`; };

const Legend: React.FC<{ series: Series[] }> = ({ series }) => (
    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mb: 0.5 }}>
        {series.map(s => (
            <Box key={s.key} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                <Box sx={{ width: 12, height: 3, borderRadius: 2, bgcolor: s.color }} />
                <Typography variant="caption" color="text.secondary">{s.label}</Typography>
            </Box>
        ))}
    </Box>
);

const Tip: React.FC<{ x: number; width: number; title: string; rows: [string, string, string][] }> = ({ x, width, title, rows }) => (
    <Box sx={{ position: 'absolute', top: 4, [x > width / 2 ? 'right' : 'left']: x > width / 2 ? width - x + 12 : x + 12,
        bgcolor: 'background.paper', border: 1, borderColor: 'divider', borderRadius: 1.5, px: 1.25, py: 0.75, boxShadow: 2, pointerEvents: 'none',
        fontSize: 12.5, minWidth: 130, zIndex: 2 }} dir="rtl">
        <Typography variant="caption" fontWeight={700} display="block">{title}</Typography>
        {rows.map(([label, value, color]) => (
            <Box key={label} sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: color }} />
                <span style={{ flex: 1 }}>{label}</span><b>{value}</b>
            </Box>
        ))}
    </Box>
);

/** Lines over days. `fmt` formats values (axis + tooltip). Single-point data is drawn as markers. */
export const LineChart: React.FC<{ data: Record<string, unknown>[]; series: Series[]; fmt?: (v: number) => string; empty?: string }> =
    ({ data, series, fmt = v => String(Math.round(v)), empty = 'אין עדיין נתונים' }) => {
        const [ref, W] = useWidth();
        const [hover, setHover] = useState<number | null>(null);
        if (!data.length) return <Typography variant="body2" color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>{empty}</Typography>;
        const max = niceMax(Math.max(...data.flatMap(d => series.map(s => Number(d[s.key]) || 0))));
        const iw = W - PAD.l - PAD.r, ih = H - PAD.t - PAD.b;
        // RTL page, but time still runs left → right (the convention of charts)
        const x = (i: number) => PAD.l + (data.length === 1 ? iw / 2 : (i * iw) / (data.length - 1));
        const y = (v: number) => PAD.t + ih - (v / max) * ih;
        const ticks = [0, 0.25, 0.5, 0.75, 1].map(t => t * max);
        const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(iw / 70))));
        return (
            <Box ref={ref} sx={{ position: 'relative', width: '100%' }} dir="ltr">
                <Box dir="rtl"><Legend series={series} /></Box>
                <svg width={W} height={H} role="img" aria-label={series.map(s => s.label).join(', ')}
                    onMouseMove={e => {
                        const r = (e.currentTarget as SVGElement).getBoundingClientRect();
                        const px = e.clientX - r.left;
                        const i = data.length === 1 ? 0 : Math.round(((px - PAD.l) / iw) * (data.length - 1));
                        setHover(Math.min(data.length - 1, Math.max(0, i)));
                    }} onMouseLeave={() => setHover(null)}>
                    {ticks.map(t => (
                        <g key={t}>
                            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
                            <text x={PAD.l - 6} y={y(t) + 4} textAnchor="end" fontSize={11} fill={INK}>{fmt(t)}</text>
                        </g>
                    ))}
                    {data.map((d, i) => (i % every === 0 || i === data.length - 1) && (
                        <text key={i} x={x(i)} y={H - 6} textAnchor="middle" fontSize={11} fill={INK}>{dayLabel(String(d.day))}</text>
                    ))}
                    {series.map(s => (
                        <g key={s.key}>
                            {data.length > 1 && <polyline fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
                                points={data.map((d, i) => `${x(i)},${y(Number(d[s.key]) || 0)}`).join(' ')} />}
                            {(data.length === 1 || hover !== null) && data.map((d, i) => (data.length === 1 || i === hover) && (
                                <circle key={i} cx={x(i)} cy={y(Number(d[s.key]) || 0)} r={4} fill={s.color} stroke="#fff" strokeWidth={2} />
                            ))}
                        </g>
                    ))}
                    {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={PAD.t + ih} stroke={INK} strokeDasharray="3 3" strokeWidth={1} />}
                </svg>
                {hover !== null && data[hover] && (
                    <Tip x={x(hover)} width={W} title={dayLabel(String(data[hover].day))}
                        rows={series.map(s => [s.label, fmt(Number(data[hover][s.key]) || 0), s.color])} />
                )}
            </Box>
        );
    };

/** Stacked bars per day (series stacked bottom → top in the given order). */
export const StackedBars: React.FC<{ data: Record<string, unknown>[]; series: Series[]; empty?: string }> = ({ data, series, empty = 'אין נתונים' }) => {
    const [ref, W] = useWidth();
    const [hover, setHover] = useState<number | null>(null);
    if (!data.length) return <Typography variant="body2" color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>{empty}</Typography>;
    const totals = data.map(d => series.reduce((a, s) => a + (Number(d[s.key]) || 0), 0));
    const max = niceMax(Math.max(...totals));
    const iw = W - PAD.l - PAD.r, ih = H - PAD.t - PAD.b;
    const slot = iw / data.length;
    const bw = Math.max(3, Math.min(28, slot - 2));       // 2px gap between bars
    const y = (v: number) => (v / max) * ih;
    const ticks = [0, 0.5, 1].map(t => t * max);
    const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(iw / 70))));
    return (
        <Box ref={ref} sx={{ position: 'relative', width: '100%' }} dir="ltr">
            <Box dir="rtl"><Legend series={series} /></Box>
            <svg width={W} height={H} role="img" aria-label={series.map(s => s.label).join(', ')} onMouseLeave={() => setHover(null)}>
                {ticks.map(t => (
                    <g key={t}>
                        <line x1={PAD.l} x2={W - PAD.r} y1={PAD.t + ih - y(t)} y2={PAD.t + ih - y(t)} stroke={GRID} />
                        <text x={PAD.l - 6} y={PAD.t + ih - y(t) + 4} textAnchor="end" fontSize={11} fill={INK}>{Math.round(t)}</text>
                    </g>
                ))}
                {data.map((d, i) => {
                    let acc = 0;
                    const cx = PAD.l + slot * i + (slot - bw) / 2;
                    return (
                        <g key={i} onMouseEnter={() => setHover(i)}>
                            <rect x={PAD.l + slot * i} y={PAD.t} width={slot} height={ih} fill="transparent" />
                            {series.map((s, k) => {
                                const v = Number(d[s.key]) || 0;
                                if (!v) return null;
                                const h = Math.max(1, y(v) - (k ? 2 : 0));        // 2px surface gap between stacked segments
                                const top = PAD.t + ih - y(acc) - h - (k ? 2 : 0);
                                acc += v;
                                return <rect key={s.key} x={cx} y={top} width={bw} height={h} rx={k === series.length - 1 || acc === totals[i] ? 3 : 0} fill={s.color} opacity={hover === null || hover === i ? 1 : 0.55} />;
                            })}
                            {(i % every === 0 || i === data.length - 1) && <text x={cx + bw / 2} y={H - 6} textAnchor="middle" fontSize={11} fill={INK}>{dayLabel(String(d.day))}</text>}
                        </g>
                    );
                })}
            </svg>
            {hover !== null && data[hover] && (
                <Tip x={PAD.l + slot * hover + slot / 2} width={W} title={dayLabel(String(data[hover].day))}
                    rows={[...series.map(s => [s.label, String(Number(data[hover][s.key]) || 0), s.color] as [string, string, string]),
                           ['סה"כ', String(totals[hover]), INK]]} />
            )}
        </Box>
    );
};
