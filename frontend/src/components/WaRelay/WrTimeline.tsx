/**
 * The life of one «בוט טכנאים» request as a chat seen from above: the customer's side on the right, the technician's
 * on the left (what each sent — white, what the bot sent to each — green), the bot's steps in the middle.
 */
import React from 'react';
import { Box, Chip, Tooltip, Typography } from '@mui/material';
import { ErrorOutline as ErrorIcon, Settings as SystemIcon } from '@mui/icons-material';
import type { WrEvent } from '../../types/waRelay';
import { DELIVERY_MARK, fmtClock } from '../WhatsApp/waCommon';
import { wrKindLabel } from './wrCommon';

type Btn = { id: string; title: string };

export const WrTimeline: React.FC<{ events: WrEvent[]; labels?: Record<string, string>; showSystem?: boolean; techName?: string | null; clientName?: string | null }> =
    ({ events, labels = {}, showSystem = true, techName, clientName }) => (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.75, p: 1.5, bgcolor: '#efeae2', borderRadius: 2, minHeight: 120 }} data-testid="wr-timeline">
            <Box sx={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: 'text.secondary', px: 0.5 }}>
                <span>לקוח{clientName ? `: ${clientName}` : ''}</span><span>טכנאי{techName ? `: ${techName}` : ''}</span>
            </Box>
            {events.length === 0 && <Typography variant="body2" color="text.secondary" textAlign="center" py={3}>אין עדיין אירועים</Typography>}
            {events.map(e => {
                if ((e.direction === 'in' || e.direction === 'out') && e.party) {
                    const client = e.party === 'client';
                    const fromBot = e.direction === 'out';
                    const buttons = (Array.isArray(e.details?.buttons) ? e.details.buttons : []) as Btn[];
                    const file = (e.details?.file as string) || ((e.details?.media as Record<string, string> | undefined)?.filename);
                    const who = fromBot ? `בוט ← ${client ? 'לקוח' : 'טכנאי'}` : client ? 'לקוח' : 'טכנאי';
                    return (
                        <Box key={e.id} sx={{ display: 'flex', justifyContent: client ? 'flex-start' : 'flex-end' }} data-testid={`wr-msg-${e.party}-${e.direction}`}>
                            <Box sx={{
                                maxWidth: '75%', px: 1.5, py: 1, borderRadius: 2.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 14, lineHeight: 1.55,
                                boxShadow: '0 1px 1px rgba(0,0,0,.08)', bgcolor: fromBot ? '#d9fdd3' : client ? '#ffffff' : '#e3f2fd',
                            }}>
                                <Typography variant="caption" fontWeight={700} color={fromBot ? 'success.dark' : 'text.secondary'} display="block">
                                    {who}{fromBot && e.kind.startsWith('message:') ? ` · ${wrKindLabel(e.kind, labels)}` : ''}{e.kind.startsWith('template:') ? ' · תבנית Meta' : ''}
                                </Typography>
                                {file && <Chip size="small" label={`📎 ${file}`} sx={{ mb: 0.5 }} />}
                                {e.text || (!file && <i>({e.kind})</i>)}
                                {buttons.length > 0 && (
                                    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }}>
                                        {buttons.map(b => <Chip key={b.id} size="small" label={b.title} sx={{ bgcolor: '#fff', color: '#027eb5' }} />)}
                                    </Box>
                                )}
                                <Typography variant="caption" color="text.secondary" display="block" sx={{ textAlign: 'end', mt: 0.25 }}>
                                    {fmtClock(e.created_at)}{fromBot && e.delivery ? ` · ${DELIVERY_MARK[e.delivery] || e.delivery}` : ''}
                                </Typography>
                            </Box>
                        </Box>
                    );
                }
                if (!showSystem && e.ok) return null;
                const bad = !e.ok || e.direction === 'error';
                return (
                    <Box key={e.id} sx={{ display: 'flex', justifyContent: 'center' }}>
                        <Tooltip title={e.details ? <pre dir="ltr" style={{ margin: 0, fontSize: 11, whiteSpace: 'pre-wrap' }}>{JSON.stringify(e.details, null, 2)}</pre> : ''}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, px: 1.25, py: 0.5, borderRadius: 2, maxWidth: '92%', fontSize: 12.5,
                                bgcolor: bad ? '#fdecea' : 'rgba(255,255,255,.75)' }} data-testid={`wr-sys-${e.direction}`}>
                                {bad ? <ErrorIcon fontSize="small" color="error" /> : <SystemIcon fontSize="small" color="action" />}
                                <Chip size="small" label={wrKindLabel(e.kind, labels)} variant="outlined" sx={{ height: 20, fontSize: 11 }} />
                                <span>{e.text}</span>
                                <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{fmtClock(e.created_at)}</Typography>
                            </Box>
                        </Tooltip>
                    </Box>
                );
            })}
        </Box>
    );
