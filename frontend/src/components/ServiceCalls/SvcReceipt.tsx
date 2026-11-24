/**
 * «קבלה למעבדה» to print (CONCEPT.md §6.3, stage 5a-2): the ticket number, the customer, the device and what came with it, the date
 * and a QR link to the ticket — the server leaves out contacts and internal notes. «הדפסה» prints only the receipt (window.print).
 */
import React, { useState } from 'react';
import { Box, Button, Dialog, DialogActions, DialogContent, GlobalStyles, IconButton, Typography, Tooltip } from '@mui/material';
import { Print as PrintIcon } from '@mui/icons-material';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { apiErrorText } from '../../utils/passwords';

type Receipt = Awaited<ReturnType<typeof api.svcLabReceipt>>;
const when = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '—');

const Line: React.FC<{ label: string; value?: React.ReactNode }> = ({ label, value }) => (value ? (
    <Box sx={{ display: 'flex', gap: 2, py: 0.5, borderBottom: '1px solid #ddd' }}>
        <Typography variant="body2" sx={{ minWidth: 120, color: '#555' }}>{label}</Typography>
        <Typography variant="body2" sx={{ flex: 1 }}>{value}</Typography>
    </Box>
) : null);

/** `icon` — a printer icon only (the boards' cards, «Service Calls v3»: an icon keeps its hover text) */
export const ReceiptButton: React.FC<{ jobId: number; icon?: boolean }> = ({ jobId, icon }) => {
    const { enqueueSnackbar } = useSnackbar();
    const [r, setR] = useState<Receipt | null>(null);
    const open = async () => { try { setR(await api.svcLabReceipt(jobId)); } catch (e) { enqueueSnackbar(apiErrorText(e, 'לא ניתן להכין את הקבלה'), { variant: 'error' }); } };
    const dev = r?.device;
    return (
        <>
            {icon
                ? <Tooltip title="קבלה להדפסה"><IconButton size="small" aria-label="קבלה להדפסה" onClick={e => { e.stopPropagation(); open(); }} data-testid="svc-lab-receipt" sx={{ width: 32, height: 32 }}><PrintIcon fontSize="small" /></IconButton></Tooltip>
                : <Button size="small" startIcon={<PrintIcon />} onClick={open} data-testid="svc-lab-receipt">קבלה להדפסה</Button>}
            <Dialog open={!!r} onClose={() => setR(null)} maxWidth="sm" fullWidth>
                <GlobalStyles styles={{ '@media print': { 'body *': { visibility: 'hidden' }, '.svc-receipt, .svc-receipt *': { visibility: 'visible' },
                    '.svc-receipt': { position: 'absolute', insetInlineStart: 0, top: 0, width: '100%' } } }} />
                <DialogContent>
                    {r && <Box className="svc-receipt" sx={{ p: 2, color: '#000', bgcolor: '#fff' }} data-testid="svc-receipt">
                        <Box sx={{ display: 'flex', gap: 2, alignItems: 'flex-start', mb: 2 }}>
                            <Box sx={{ flex: 1 }}>
                                <Typography variant="h6" fontWeight={700}>קבלת מכשיר למעבדה</Typography>
                                <Typography variant="h5" fontWeight={700} sx={{ mt: 0.5 }}><bdi dir="ltr">{r.docno}</bdi></Typography>
                                <Typography variant="body2" sx={{ mt: 0.5 }}>{r.company || ''}</Typography>
                            </Box>
                            <Box component="img" src={r.qr} alt={`קישור לקריאה ${r.docno}`} sx={{ width: 120, height: 120 }} />
                        </Box>
                        <Line label="התקבל" value={when(r.received_at)} />
                        <Line label="המכשיר" value={dev && [dev.kind, dev.model, dev.name].filter(Boolean).join(' · ')} />
                        <Line label="מספר סידורי" value={dev?.serial && <bdi dir="ltr">{dev.serial}</bdi>} />
                        <Line label="מה התקבל איתו" value={r.received_items} />
                        <Line label="מצב המכשיר" value={r.condition} />
                        <Line label="התקלה" value={r.complaint || r.details} />
                        <Line label="איך הגיע" value={r.how_arrived} />
                        <Line label="קיבל" value={r.received_by} />
                        <Typography variant="caption" sx={{ display: 'block', mt: 2, color: '#555' }}>יש לשמור את הקבלה עד החזרת המכשיר. סריקת הקוד פותחת את הקריאה בפורטל (לצוות).</Typography>
                    </Box>}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setR(null)}>סגירה</Button>
                    <Button variant="contained" startIcon={<PrintIcon />} onClick={() => window.print()}>הדפסה</Button>
                </DialogActions>
            </Dialog>
        </>
    );
};
