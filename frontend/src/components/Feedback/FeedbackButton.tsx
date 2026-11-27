import React, { useEffect, useRef, useState } from 'react';
import {
    Alert, Box, Button, Checkbox, CircularProgress, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Fab,
    FormControlLabel, IconButton, MenuItem, Stack, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import {
    AddPhotoAlternate as AddImageIcon, BugReport as BugIcon, Close as CloseIcon, Delete as DeleteIcon, Edit as EditIcon,
    HelpOutline as QuestionIcon, Lightbulb as IdeaIcon, PhotoCamera as CameraIcon, ScreenshotMonitor as ScreenIcon,
} from '@mui/icons-material';
import { toCanvas } from 'html-to-image';
import { useLocation } from 'react-router-dom';
import { useSnackbar } from 'notistack';
import { api } from '../../api/client';
import { useAuth } from '../../contexts/AuthContext';
import { collectDiagnostics, recordPage } from '../../utils/diagnostics';
import { apiErrorText } from '../../utils/passwords';
import { APP_VERSION } from '../../version';
import RedPandaIcon from './RedPandaIcon';
import ScreenshotEditor from './ScreenshotEditor';

type Kind = 'bug' | 'suggestion' | 'question';
interface Shot { id: number; blob: Blob; url: string; name: string }

const MAX_FILES = 6;
const FAB = 60;               // the button's size (px)
const DRAG_START = 5;         // px the pointer must move before a press becomes a drag (a plain click still opens the form)
const EMPTY = { title: '', description: '', steps: '', expected: '', actual: '', severity: 'normal' };
let shotSeq = 0;

const makeShot = (blob: Blob, name: string): Shot => ({ id: ++shotSeq, blob, url: URL.createObjectURL(blob), name });

/** Screenshot of what the user sees (the visible part of the page), without the feedback UI itself. */
async function capturePage(): Promise<Blob> {
    const full = await toCanvas(document.body, {
        pixelRatio: 1,
        cacheBust: true,
        backgroundColor: getComputedStyle(document.body).backgroundColor || '#ffffff',
        filter: node => !(node instanceof HTMLElement && node.dataset.feedbackIgnore !== undefined),
    });
    const w = Math.min(window.innerWidth, full.width);
    const h = Math.min(window.innerHeight, full.height);
    const out = document.createElement('canvas');
    out.width = w;
    out.height = h;
    out.getContext('2d')!.drawImage(full, window.scrollX, window.scrollY, w, h, 0, 0, w, h);
    return new Promise((resolve, reject) => out.toBlob(b => (b ? resolve(b) : reject(new Error('empty'))), 'image/png'));
}

/** A real screen capture through the browser (needs HTTPS or localhost); includes iframes such as draw.io. */
async function captureScreen(): Promise<Blob> {
    const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, preferCurrentTab: true } as DisplayMediaStreamOptions);
    try {
        const video = document.createElement('video');
        video.srcObject = stream;
        video.muted = true;
        await video.play();
        await new Promise(r => setTimeout(r, 300));
        const c = document.createElement('canvas');
        c.width = video.videoWidth;
        c.height = video.videoHeight;
        c.getContext('2d')!.drawImage(video, 0, 0);
        return await new Promise((resolve, reject) => c.toBlob(b => (b ? resolve(b) : reject(new Error('empty'))), 'image/png'));
    } finally {
        stream.getTracks().forEach(t => t.stop());
    }
}

/**
 * Floating red-panda button on every page (signed-in users): opens a bug / suggestion form with an
 * automatic screenshot of the current screen, markup, pasted images and technical data.
 * Backend: POST /api/feedback (routers/feedback.py) — stored and e-mailed to Creator.
 * The button can be dragged anywhere (owner 2026-11-18: it covered things); the place is kept only in memory — a reload puts it back.
 * It stays above open dialogs (owner 2026-11-27) so a report can be made from inside one — the screenshot then shows the dialog.
 */
export default function FeedbackButton() {
    const { user } = useAuth();
    const location = useLocation();
    const { enqueueSnackbar } = useSnackbar();
    const [open, setOpen] = useState(false);
    const [capturing, setCapturing] = useState(false);
    const [kind, setKind] = useState<Kind>('bug');
    const [form, setForm] = useState(EMPTY);
    const [shots, setShots] = useState<Shot[]>([]);
    const [editing, setEditing] = useState<Shot | null>(null);
    const [withDiag, setWithDiag] = useState(true);
    const [showDiag, setShowDiag] = useState(false);
    const [sending, setSending] = useState(false);
    const [page, setPage] = useState({ url: '', title: '' });
    const fileRef = useRef<HTMLInputElement>(null);
    const [pos, setPos] = useState<{ x: number; y: number } | null>(null);       // null = the usual corner; never stored
    const drag = useRef<{ dx: number; dy: number; sx: number; sy: number; moved: boolean } | null>(null);
    const dragged = useRef(false);

    useEffect(() => { recordPage(location.pathname + location.search); }, [location]);
    useEffect(() => {                                                              // a smaller window must not hide the panda
        if (!pos) return undefined;
        const keep = () => setPos(p => (p ? { x: Math.min(p.x, window.innerWidth - FAB), y: Math.min(p.y, window.innerHeight - FAB) } : p));
        window.addEventListener('resize', keep);
        return () => window.removeEventListener('resize', keep);
    }, [pos]);

    if (!user || location.pathname === '/login') return null;

    const addBlobs = (items: { blob: Blob; name: string }[]) => {
        setShots(prev => {
            const room = MAX_FILES - prev.length;
            if (items.length > room) enqueueSnackbar(`אפשר לצרף עד ${MAX_FILES} תמונות`, { variant: 'warning' });
            return [...prev, ...items.slice(0, Math.max(0, room)).map(i => makeShot(i.blob, i.name))];
        });
    };

    const takePageShot = async (reopen: boolean) => {
        setCapturing(true);
        if (reopen) setOpen(false);
        await new Promise(r => setTimeout(r, 350));   // let the dialog close
        try {
            addBlobs([{ blob: await capturePage(), name: `screen-${new Date().toISOString().slice(11, 19).replace(/:/g, '')}.png` }]);
        } catch {
            enqueueSnackbar('לא הצלחתי לצלם את העמוד אוטומטית. אפשר להדביק צילום (Ctrl+V) או לצרף קובץ.', { variant: 'warning' });
        } finally {
            setCapturing(false);
            setOpen(true);
        }
    };

    const openForm = async () => {
        setPage({ url: window.location.href, title: document.title });
        if (shots.length === 0) await takePageShot(false);
        else setOpen(true);
    };

    const takeScreen = async () => {
        setOpen(false);
        try {
            addBlobs([{ blob: await captureScreen(), name: 'screen-capture.png' }]);
        } catch {
            /* the user cancelled the browser dialog */
        } finally {
            setOpen(true);
        }
    };

    const onPaste = (e: React.ClipboardEvent) => {
        const files = Array.from(e.clipboardData.files).filter(f => f.type.startsWith('image/'));
        if (files.length) {
            e.preventDefault();
            addBlobs(files.map(f => ({ blob: f, name: f.name || 'pasted.png' })));
        }
    };

    const onDrop = (e: React.DragEvent) => {
        e.preventDefault();
        addBlobs(Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('image/')).map(f => ({ blob: f, name: f.name })));
    };

    const removeShot = (id: number) => setShots(prev => {
        const s = prev.find(x => x.id === id);
        if (s) URL.revokeObjectURL(s.url);
        return prev.filter(x => x.id !== id);
    });

    const reset = () => {
        shots.forEach(s => URL.revokeObjectURL(s.url));
        setShots([]);
        setForm(EMPTY);
        setKind('bug');
        setWithDiag(true);
    };

    const send = async () => {
        if (form.title.trim().length < 3 || form.description.trim().length < 5) {
            enqueueSnackbar('יש למלא כותרת ותיאור', { variant: 'warning' });
            return;
        }
        setSending(true);
        try {
            const r = await api.sendFeedback({
                kind, severity: kind === 'bug' ? form.severity : 'normal',
                title: form.title.trim(), description: form.description.trim(),
                steps: kind === 'bug' ? form.steps.trim() || null : null,
                expected: kind === 'bug' ? form.expected.trim() || null : null,
                actual: kind === 'bug' ? form.actual.trim() || null : null,
                page_url: page.url, page_title: page.title, app_version: APP_VERSION,
                diagnostics: withDiag ? collectDiagnostics() : null,
            }, shots.map(s => ({ blob: s.blob, name: s.name })));
            enqueueSnackbar(`תודה! הדיווח #${r.number} נשלח`, { variant: 'success' });
            reset();
            setOpen(false);
        } catch (e) {
            enqueueSnackbar(apiErrorText(e, 'שליחת הדיווח נכשלה'), { variant: 'error' });
        } finally {
            setSending(false);
        }
    };

    const onPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
        if (e.button !== 0) return;
        const r = e.currentTarget.getBoundingClientRect();
        drag.current = { dx: e.clientX - r.left, dy: e.clientY - r.top, sx: e.clientX, sy: e.clientY, moved: false };
        e.currentTarget.setPointerCapture(e.pointerId);
    };
    const onPointerMove = (e: React.PointerEvent<HTMLButtonElement>) => {
        const d = drag.current;
        if (!d) return;
        if (!d.moved && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < DRAG_START) return;
        d.moved = true;
        setPos({ x: Math.min(Math.max(e.clientX - d.dx, 0), window.innerWidth - FAB), y: Math.min(Math.max(e.clientY - d.dy, 0), window.innerHeight - FAB) });
    };
    const onPointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
        dragged.current = !!drag.current?.moved;                                    // the click that ends a drag does not open the form
        drag.current = null;
    };
    const onFabClick = () => {
        if (dragged.current) { dragged.current = false; return; }
        void openForm();
    };

    const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement>) => setForm(f => ({ ...f, [k]: e.target.value }));
    const canScreen = !!navigator.mediaDevices?.getDisplayMedia && window.isSecureContext;
    const diag = open && showDiag ? collectDiagnostics() : null;

    return (
        <>
            <Tooltip title="דיווח על באג או הצעה לשיפור · אפשר לגרור למקום אחר" placement="left">
                <Fab
                    data-feedback-ignore=""
                    data-testid="feedback-fab"
                    onClick={onFabClick}
                    onPointerDown={onPointerDown}
                    onPointerMove={onPointerMove}
                    onPointerUp={onPointerUp}
                    onPointerCancel={onPointerUp}
                    disabled={capturing}
                    aria-label="דיווח על באג או הצעה"
                    // the dragged place as inline style: physical left / top, untouched by the RTL flip of `sx`
                    style={pos ? { left: pos.x, top: pos.y, right: 'auto', bottom: 'auto' } : undefined}
                    sx={{
                        // above every open dialog (owner 2026-11-27: it was under the backdrop and could not be pressed),
                        // except its own form; under snackbars (1400) and tooltips (1500)
                        position: 'fixed', bottom: 44, right: 20, zIndex: t => (open || editing ? 1250 : t.zIndex.modal + 1),
                        width: FAB, height: FAB, touchAction: 'none', cursor: 'grab',
                        '&:active': { cursor: 'grabbing' },
                        bgcolor: '#fff', border: '2px solid #D65A2A', boxShadow: '0 4px 14px rgba(214,90,42,.35)',
                        '&:hover': { bgcolor: '#fff4ee' },
                        '& .rp-ear': { transition: 'transform .25s', transformBox: 'fill-box', transformOrigin: 'bottom center' },
                        '&:hover .rp-ear-left': { transform: 'rotate(-12deg)' },
                        '&:hover .rp-ear-right': { transform: 'rotate(12deg)' },
                        '@media print': { display: 'none' },
                    }}
                >
                    {capturing ? <CircularProgress size={28} sx={{ color: '#D65A2A' }} /> : <RedPandaIcon size={46} />}
                </Fab>
            </Tooltip>

            <Dialog open={open} onClose={() => !sending && setOpen(false)} maxWidth="md" fullWidth data-feedback-ignore="" onPaste={onPaste}>
                <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                    <RedPandaIcon size={36} />
                    <Box sx={{ flexGrow: 1 }}>
                        <Typography variant="h6" component="div">דיווח על באג או הצעה</Typography>
                        <Typography variant="caption" color="text.secondary" component="div" dir="ltr" sx={{ textAlign: 'right' }} noWrap>{page.url}</Typography>
                    </Box>
                    <IconButton onClick={() => setOpen(false)} disabled={sending}><CloseIcon /></IconButton>
                </DialogTitle>
                <DialogContent dividers>
                    <Stack spacing={2}>
                        <ToggleButtonGroup exclusive color="primary" value={kind} onChange={(_, v) => v && setKind(v)} fullWidth>
                            <ToggleButton value="bug"><BugIcon sx={{ ml: 1 }} />באג</ToggleButton>
                            <ToggleButton value="suggestion"><IdeaIcon sx={{ ml: 1 }} />הצעה לשיפור</ToggleButton>
                            <ToggleButton value="question"><QuestionIcon sx={{ ml: 1 }} />שאלה</ToggleButton>
                        </ToggleButtonGroup>
                        <Box sx={{ display: 'flex', gap: 2 }}>
                            <TextField label="כותרת קצרה" required fullWidth value={form.title} onChange={set('title')} inputProps={{ maxLength: 200 }}
                                placeholder={kind === 'bug' ? 'לדוגמה: כפתור "בדיקה מלאה" לא מגיב בדף הדומיין' : ''} autoFocus />
                            {kind === 'bug' && (
                                <TextField select label="חומרה" value={form.severity} onChange={set('severity')} sx={{ minWidth: 150 }}>
                                    <MenuItem value="low">נמוכה</MenuItem>
                                    <MenuItem value="normal">רגילה</MenuItem>
                                    <MenuItem value="high">גבוהה — מפריע לעבודה</MenuItem>
                                    <MenuItem value="critical">קריטית — לא ניתן לעבוד</MenuItem>
                                </TextField>
                            )}
                        </Box>
                        <TextField label={kind === 'bug' ? 'מה קרה? תאר את הבעיה' : kind === 'suggestion' ? 'מה כדאי לשפר ולמה?' : 'השאלה'}
                            required multiline minRows={3} value={form.description} onChange={set('description')} />
                        {kind === 'bug' && (
                            <>
                                <TextField label="איך לשחזר? (שלב אחרי שלב)" multiline minRows={3} value={form.steps} onChange={set('steps')}
                                    placeholder={'1. נכנסתי ל...\n2. לחצתי על...\n3. ...'} />
                                <Box sx={{ display: 'flex', gap: 2, flexDirection: { xs: 'column', sm: 'row' } }}>
                                    <TextField label="מה ציפית שיקרה?" multiline minRows={2} fullWidth value={form.expected} onChange={set('expected')} />
                                    <TextField label="מה קרה בפועל?" multiline minRows={2} fullWidth value={form.actual} onChange={set('actual')}
                                        placeholder="הודעת שגיאה, מה הופיע במסך..." />
                                </Box>
                            </>
                        )}

                        <Box onDragOver={e => e.preventDefault()} onDrop={onDrop}
                            sx={{ border: '2px dashed', borderColor: 'divider', borderRadius: 2, p: 1.5 }}>
                            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: shots.length ? 1.5 : 0 }}>
                                <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>צילומי מסך ({shots.length}/{MAX_FILES})</Typography>
                                <Button size="small" startIcon={<CameraIcon />} onClick={() => takePageShot(true)} disabled={shots.length >= MAX_FILES}>צלם את העמוד</Button>
                                {canScreen && (
                                    <Tooltip title="צילום אמיתי דרך הדפדפן (כולל תוכן שלא נתפס בצילום העמוד, כמו דיאגרמות)">
                                        <span><Button size="small" startIcon={<ScreenIcon />} onClick={takeScreen} disabled={shots.length >= MAX_FILES}>צילום מסך מלא</Button></span>
                                    </Tooltip>
                                )}
                                <Button size="small" startIcon={<AddImageIcon />} onClick={() => fileRef.current?.click()} disabled={shots.length >= MAX_FILES}>צרף תמונה</Button>
                                <input ref={fileRef} type="file" hidden multiple accept="image/png,image/jpeg,image/webp,image/gif"
                                    onChange={e => { addBlobs(Array.from(e.target.files || []).map(f => ({ blob: f, name: f.name }))); e.target.value = ''; }} />
                            </Box>
                            {shots.length === 0 && (
                                <Typography variant="caption" color="text.secondary">אפשר גם להדביק צילום (Ctrl+V) או לגרור תמונה לכאן.</Typography>
                            )}
                            <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
                                {shots.map(s => (
                                    <Box key={s.id} sx={{ position: 'relative', width: 180, border: 1, borderColor: 'divider', borderRadius: 1, overflow: 'hidden' }}>
                                        <Box component="img" src={s.url} alt={s.name} onClick={() => setEditing(s)}
                                            sx={{ width: '100%', height: 110, objectFit: 'cover', display: 'block', cursor: 'pointer' }} />
                                        <Box sx={{ display: 'flex', justifyContent: 'space-between', bgcolor: 'background.paper' }}>
                                            <Tooltip title="סמן על הצילום"><IconButton size="small" onClick={() => setEditing(s)}><EditIcon fontSize="small" /></IconButton></Tooltip>
                                            <Tooltip title="הסר"><IconButton size="small" color="error" onClick={() => removeShot(s.id)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                                        </Box>
                                    </Box>
                                ))}
                            </Box>
                        </Box>

                        <Box>
                            <FormControlLabel control={<Checkbox checked={withDiag} onChange={e => setWithDiag(e.target.checked)} />}
                                label="צרף מידע טכני: דפדפן, גודל מסך, עמודים אחרונים, שגיאות אחרונות בדף ובשרת" />
                            <Button size="small" onClick={() => setShowDiag(!showDiag)}>{showDiag ? 'הסתר' : 'מה יישלח?'}</Button>
                            <Collapse in={showDiag}>
                                <Box component="pre" dir="ltr" sx={{ fontSize: 11, maxHeight: 200, overflow: 'auto', bgcolor: 'action.hover', p: 1, borderRadius: 1 }}>
                                    {diag && JSON.stringify(diag, null, 2)}
                                </Box>
                            </Collapse>
                        </Box>
                        <Alert severity="info" icon={false} sx={{ py: 0 }}>
                            הדיווח נשלח למנהל המערכת במייל ונשמר בפורטל. כדאי לכתוב בדיוק מה עשית — זה עוזר לתקן מהר.
                        </Alert>
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => { reset(); setOpen(false); }} disabled={sending} color="inherit">נקה וסגור</Button>
                    <Box sx={{ flexGrow: 1 }} />
                    <Button onClick={() => setOpen(false)} disabled={sending}>סגור (הטיוטה נשמרת)</Button>
                    <Button variant="contained" onClick={send} disabled={sending}
                        startIcon={sending ? <CircularProgress size={16} color="inherit" /> : undefined}>שלח דיווח</Button>
                </DialogActions>
            </Dialog>

            <ScreenshotEditor key={editing?.id ?? 0} image={editing?.blob ?? null} onClose={() => setEditing(null)} onSave={blob => {
                const target = editing;
                setEditing(null);
                if (!target) return;
                setShots(prev => prev.map(s => {
                    if (s.id !== target.id) return s;
                    URL.revokeObjectURL(s.url);
                    return { ...s, blob, url: URL.createObjectURL(blob) };
                }));
            }} />
        </>
    );
}
