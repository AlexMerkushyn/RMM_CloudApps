import React, { useEffect, useRef, useState } from 'react';
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, ToggleButton, ToggleButtonGroup, Tooltip } from '@mui/material';
import { Brush as PenIcon, CropSquare as RectIcon, NorthEast as ArrowIcon, Undo as UndoIcon } from '@mui/icons-material';

type Tool = 'rect' | 'arrow' | 'pen';
type Shape = { tool: Tool; points: [number, number][]; color: string };
const COLORS = ['#e53935', '#fdd835', '#1e88e5', '#43a047'];

interface Props {
    image: Blob | null;
    onClose: () => void;
    onSave: (blob: Blob) => void;
}

/** Marks up a screenshot (rectangle, arrow, free pen) before it is attached to a report. */
export default function ScreenshotEditor({ image, onClose, onSave }: Props) {
    const canvasRef = useRef<HTMLCanvasElement>(null);
    const [img, setImg] = useState<HTMLImageElement | null>(null);
    const [shapes, setShapes] = useState<Shape[]>([]);
    const [draft, setDraft] = useState<Shape | null>(null);
    const [tool, setTool] = useState<Tool>('rect');
    const [color, setColor] = useState(COLORS[0]);

    // the parent remounts the editor per screenshot (key), so shapes start empty
    useEffect(() => {
        if (!image) return;
        const url = URL.createObjectURL(image);
        const el = new Image();
        el.onload = () => setImg(el);
        el.src = url;
        return () => URL.revokeObjectURL(url);
    }, [image]);

    useEffect(() => {
        const c = canvasRef.current;
        if (!c || !img) return;
        c.width = img.naturalWidth;
        c.height = img.naturalHeight;
        const ctx = c.getContext('2d')!;
        ctx.drawImage(img, 0, 0);
        const lw = Math.max(3, Math.round(img.naturalWidth / 400));
        for (const s of draft ? [...shapes, draft] : shapes) {
            ctx.strokeStyle = s.color;
            ctx.fillStyle = s.color;
            ctx.lineWidth = lw;
            ctx.lineCap = 'round';
            ctx.lineJoin = 'round';
            const [a, b] = [s.points[0], s.points[s.points.length - 1]];
            if (s.tool === 'rect') {
                ctx.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
            } else if (s.tool === 'arrow') {
                ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
                const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
                const head = lw * 5;
                ctx.beginPath();
                ctx.moveTo(b[0], b[1]);
                ctx.lineTo(b[0] - head * Math.cos(ang - 0.45), b[1] - head * Math.sin(ang - 0.45));
                ctx.lineTo(b[0] - head * Math.cos(ang + 0.45), b[1] - head * Math.sin(ang + 0.45));
                ctx.closePath(); ctx.fill();
            } else {
                ctx.beginPath();
                s.points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
                ctx.stroke();
            }
        }
    }, [img, shapes, draft]);

    const pos = (e: React.PointerEvent): [number, number] => {
        const c = canvasRef.current!;
        const r = c.getBoundingClientRect();
        return [((e.clientX - r.left) / r.width) * c.width, ((e.clientY - r.top) / r.height) * c.height];
    };

    const save = () => {
        canvasRef.current?.toBlob(b => b && onSave(b), 'image/png');
    };

    return (
        <Dialog open={!!image} onClose={onClose} maxWidth="lg" fullWidth>
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
                סימון על הצילום
                <ToggleButtonGroup size="small" exclusive value={tool} onChange={(_, v) => v && setTool(v)}>
                    <ToggleButton value="rect"><Tooltip title="מלבן"><RectIcon /></Tooltip></ToggleButton>
                    <ToggleButton value="arrow"><Tooltip title="חץ"><ArrowIcon /></Tooltip></ToggleButton>
                    <ToggleButton value="pen"><Tooltip title="עט חופשי"><PenIcon /></Tooltip></ToggleButton>
                </ToggleButtonGroup>
                <Box sx={{ display: 'flex', gap: 0.5 }}>
                    {COLORS.map(c => (
                        <Box key={c} onClick={() => setColor(c)} sx={{
                            width: 24, height: 24, borderRadius: '50%', bgcolor: c, cursor: 'pointer',
                            outline: color === c ? '3px solid' : 'none', outlineColor: 'text.primary', outlineOffset: 1,
                        }} />
                    ))}
                </Box>
                <Tooltip title="בטל סימון אחרון">
                    <span><IconButton disabled={!shapes.length} onClick={() => setShapes(s => s.slice(0, -1))}><UndoIcon /></IconButton></span>
                </Tooltip>
            </DialogTitle>
            <DialogContent>
                <Box dir="ltr" sx={{ textAlign: 'center' }}>
                    <canvas
                        ref={canvasRef}
                        aria-label="צילום מסך לסימון"
                        style={{ maxWidth: '100%', maxHeight: '70vh', cursor: 'crosshair', touchAction: 'none', border: '1px solid #ddd' }}
                        onPointerDown={e => { (e.target as HTMLElement).setPointerCapture(e.pointerId); setDraft({ tool, color, points: [pos(e)] }); }}
                        onPointerMove={e => draft && setDraft({ ...draft, points: tool === 'pen' ? [...draft.points, pos(e)] : [draft.points[0], pos(e)] })}
                        onPointerUp={() => { if (draft && draft.points.length > 1) setShapes(s => [...s, draft]); setDraft(null); }}
                    />
                </Box>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" onClick={save}>שמור</Button>
            </DialogActions>
        </Dialog>
    );
}
