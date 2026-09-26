import React, { useState } from 'react';
import {
    Dialog, DialogTitle, DialogContent, DialogActions, Button, TextField, Box, Typography, Alert, Paper,
} from '@mui/material';
import CodeIcon from '@mui/icons-material/Code';
import { SmartArticleRenderer } from '../SmartArticleRenderer';

/** Render only while open (`{state.open && <HtmlBlockDialog …/>}`): state is initialized on mount. */
interface HtmlBlockDialogProps {
    open: boolean;
    initialHtml?: string;
    /** true when editing an existing block (shows "remove") */
    editing?: boolean;
    onClose: () => void;
    onSave: (html: string) => void;
    onRemove?: () => void;
}

const EXAMPLE = `<div style="border:1px solid #00A8E8; border-radius:8px; padding:12px; background:#f0f9ff">
  <strong>שימו לב:</strong> יש להפעיל מחדש את השירות לאחר ההתקנה.
</div>`;

export const HtmlBlockDialog: React.FC<HtmlBlockDialogProps> = ({ open, initialHtml = '', editing = false, onClose, onSave, onRemove }) => {
    // Mounted per opening by the parent, so the initial value is simply the initial state
    const [html, setHtml] = useState(initialHtml);

    const canSave = html.trim().length > 0;

    return (
        <Dialog open={open} onClose={onClose} fullWidth maxWidth="lg" dir="rtl">
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <CodeIcon color="primary" />
                {editing ? 'עריכת בלוק HTML' : 'הוספת בלוק HTML'}
            </DialogTitle>
            <DialogContent dividers>
                <Alert severity="info" sx={{ mb: 2 }}>
                    ניתן להדביק HTML מכל מקור: טבלאות, תיבות מעוצבות, רשימות, תגיות &lt;details&gt; ועוד.
                    סקריפטים, טפסים ו-iframe מוסרים אוטומטית. הבלוק נשמר כפי שהוא ואינו נערך בעורך הרגיל.
                </Alert>
                <Box display="grid" gridTemplateColumns={{ xs: '1fr', md: '1fr 1fr' }} gap={2}>
                    <Box>
                        <Typography variant="subtitle2" gutterBottom>קוד HTML</Typography>
                        <TextField
                            value={html}
                            onChange={e => setHtml(e.target.value)}
                            multiline
                            minRows={14}
                            maxRows={24}
                            fullWidth
                            placeholder={EXAMPLE}
                            inputProps={{
                                dir: 'ltr',
                                spellCheck: false,
                                style: { fontFamily: "'JetBrains Mono', 'Courier New', monospace", fontSize: 13, lineHeight: 1.5 },
                            }}
                        />
                    </Box>
                    <Box>
                        <Typography variant="subtitle2" gutterBottom>תצוגה מקדימה</Typography>
                        <Paper variant="outlined" sx={{ p: 2, minHeight: 320, maxHeight: 520, overflow: 'auto', borderRadius: 2 }}>
                            {html.trim()
                                ? <SmartArticleRenderer content={html} />
                                : <Typography color="text.secondary" variant="body2">התצוגה תופיע כאן</Typography>}
                        </Paper>
                    </Box>
                </Box>
            </DialogContent>
            <DialogActions sx={{ px: 3, py: 2, gap: 1 }}>
                {editing && onRemove && (
                    <Button color="error" onClick={onRemove} sx={{ marginInlineEnd: 'auto' }}>הסר בלוק</Button>
                )}
                <Button onClick={onClose}>ביטול</Button>
                <Button variant="contained" disabled={!canSave} onClick={() => onSave(html.trim())}>
                    {editing ? 'עדכן' : 'הוסף'}
                </Button>
            </DialogActions>
        </Dialog>
    );
};
