import React, { useRef, useState } from 'react';
import { useEditorState, type Editor } from '@tiptap/react';
import {
    Box, ButtonBase, Divider, IconButton, Tooltip, Select, MenuItem, Popover, Button, Dialog, DialogTitle,
    DialogContent, DialogActions, TextField, Menu, ListItemIcon, ListItemText,
} from '@mui/material';
import UndoIcon from '@mui/icons-material/Undo';
import RedoIcon from '@mui/icons-material/Redo';
import FormatBoldIcon from '@mui/icons-material/FormatBold';
import FormatItalicIcon from '@mui/icons-material/FormatItalic';
import FormatUnderlinedIcon from '@mui/icons-material/FormatUnderlined';
import StrikethroughSIcon from '@mui/icons-material/StrikethroughS';
import CodeIcon from '@mui/icons-material/Code';
import SubscriptIcon from '@mui/icons-material/Subscript';
import SuperscriptIcon from '@mui/icons-material/Superscript';
import FormatColorTextIcon from '@mui/icons-material/FormatColorText';
import BorderColorIcon from '@mui/icons-material/BorderColor';
import FormatClearIcon from '@mui/icons-material/FormatClear';
import FormatAlignRightIcon from '@mui/icons-material/FormatAlignRight';
import FormatAlignCenterIcon from '@mui/icons-material/FormatAlignCenter';
import FormatAlignLeftIcon from '@mui/icons-material/FormatAlignLeft';
import FormatAlignJustifyIcon from '@mui/icons-material/FormatAlignJustify';
import FormatTextdirectionRToLIcon from '@mui/icons-material/FormatTextdirectionRToL';
import FormatTextdirectionLToRIcon from '@mui/icons-material/FormatTextdirectionLToR';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import FormatListBulletedIcon from '@mui/icons-material/FormatListBulleted';
import FormatListNumberedIcon from '@mui/icons-material/FormatListNumbered';
import ChecklistIcon from '@mui/icons-material/Checklist';
import FormatIndentIncreaseIcon from '@mui/icons-material/FormatIndentIncrease';
import FormatIndentDecreaseIcon from '@mui/icons-material/FormatIndentDecrease';
import FormatQuoteIcon from '@mui/icons-material/FormatQuote';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline';
import DataObjectIcon from '@mui/icons-material/DataObject';
import HorizontalRuleIcon from '@mui/icons-material/HorizontalRule';
import LinkIcon from '@mui/icons-material/Link';
import ArticleIcon from '@mui/icons-material/Article';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import ImageIcon from '@mui/icons-material/Image';
import TableChartIcon from '@mui/icons-material/TableChart';
import HtmlIcon from '@mui/icons-material/Html';
import { CODE_LANGUAGES } from '../../utils/lowlight';
import { insertImage, type CalloutVariant } from './extensions';
import { HtmlBlockDialog } from '../HtmlBlock/HtmlBlockDialog';

const TEXT_COLORS = ['#1a2332', '#546e7a', '#c62828', '#ad1457', '#6a1b9a', '#1565c0', '#0277bd', '#00838f', '#2e7d32', '#9e9d24', '#ef6c00', '#4e342e'];
const HIGHLIGHT_COLORS = ['#fff3a3', '#ffe0b2', '#ffcdd2', '#f8bbd0', '#e1bee7', '#bbdefb', '#b2ebf2', '#c8e6c9', '#dcedc8', '#eeeeee'];

const CALLOUTS: { variant: CalloutVariant; label: string; icon: React.ReactNode }[] = [
    { variant: 'info', label: 'מידע', icon: <InfoOutlinedIcon fontSize="small" color="info" /> },
    { variant: 'warning', label: 'אזהרה', icon: <WarningAmberIcon fontSize="small" color="warning" /> },
    { variant: 'success', label: 'הצלחה / טיפ', icon: <CheckCircleOutlineIcon fontSize="small" color="success" /> },
    { variant: 'danger', label: 'חשוב מאוד', icon: <ErrorOutlineIcon fontSize="small" color="error" /> },
];

interface ToolbarProps {
    editor: Editor;
    uploadImage?: (file: File) => Promise<string>;
    onRequestWikiLink?: () => void;
    onRequestDiagramLink?: () => void;
    onError?: (message: string) => void;
    compact?: boolean;
}

const Btn: React.FC<{ title: string; active?: boolean; disabled?: boolean; onClick: (anchor: HTMLElement) => void; children: React.ReactNode }> = ({ title, active, disabled, onClick, children }) => (
    <Tooltip title={title} disableInteractive>
        <span>
            <IconButton
                size="small"
                disabled={disabled}
                onMouseDown={e => e.preventDefault()} // keep the editor selection
                onClick={e => onClick(e.currentTarget)}
                className={active ? 'is-active' : undefined}
                aria-pressed={active}
                aria-label={title}
            >
                {children}
            </IconButton>
        </span>
    </Tooltip>
);

const Sep = () => <Divider orientation="vertical" flexItem sx={{ mx: 0.5, my: 0.5 }} />;

export const EditorToolbar: React.FC<ToolbarProps> = ({ editor, uploadImage, onRequestWikiLink, onRequestDiagramLink, onError, compact }) => {
    const s = useEditorState({
        editor,
        selector: ({ editor: e }) => ({
            block: e.isActive('heading', { level: 1 }) ? 'h1' : e.isActive('heading', { level: 2 }) ? 'h2'
                : e.isActive('heading', { level: 3 }) ? 'h3' : e.isActive('heading', { level: 4 }) ? 'h4' : 'p',
            bold: e.isActive('bold'), italic: e.isActive('italic'), underline: e.isActive('underline'),
            strike: e.isActive('strike'), code: e.isActive('code'), sub: e.isActive('subscript'), sup: e.isActive('superscript'),
            alignRight: e.isActive({ textAlign: 'right' }), alignCenter: e.isActive({ textAlign: 'center' }),
            alignLeft: e.isActive({ textAlign: 'left' }), alignJustify: e.isActive({ textAlign: 'justify' }),
            rtl: e.isActive({ dir: 'rtl' }), ltr: e.isActive({ dir: 'ltr' }),
            bullet: e.isActive('bulletList'), ordered: e.isActive('orderedList'), task: e.isActive('taskList'),
            quote: e.isActive('blockquote'), callout: e.isActive('callout'), codeBlock: e.isActive('codeBlock'),
            codeLang: (e.getAttributes('codeBlock').language as string) || '',
            link: e.isActive('link'), table: e.isActive('table'),
            canUndo: e.can().undo(), canRedo: e.can().redo(),
            canSink: e.can().sinkListItem('listItem') || e.can().sinkListItem('taskItem'),
            canLift: e.can().liftListItem('listItem') || e.can().liftListItem('taskItem'),
        }),
    });

    const [colorAnchor, setColorAnchor] = useState<{ el: HTMLElement; kind: 'text' | 'highlight' } | null>(null);
    const [calloutAnchor, setCalloutAnchor] = useState<HTMLElement | null>(null);
    const [linkOpen, setLinkOpen] = useState(false);
    const [linkUrl, setLinkUrl] = useState('');
    const [htmlOpen, setHtmlOpen] = useState(false);
    const fileRef = useRef<HTMLInputElement>(null);
    const chain = () => editor.chain().focus();

    const setBlock = (value: string) => {
        if (value === 'p') chain().setParagraph().run();
        else chain().setHeading({ level: Number(value[1]) as 1 | 2 | 3 | 4 }).run();
    };

    const openLink = () => {
        setLinkUrl((editor.getAttributes('link').href as string) || '');
        setLinkOpen(true);
    };
    const applyLink = () => {
        const url = linkUrl.trim();
        if (!url) chain().extendMarkRange('link').unsetLink().run();
        else if (editor.state.selection.empty && !s.link) chain().insertContent({ type: 'text', text: url, marks: [{ type: 'link', attrs: { href: url } }] }).run();
        else chain().extendMarkRange('link').setLink({ href: url }).run();
        setLinkOpen(false);
    };

    const onPickImage = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (!file || !uploadImage) return;
        try {
            const src = await uploadImage(file);
            insertImage(editor, src, file.name);
        } catch {
            onError?.('שגיאה בהעלאת תמונה');
        }
    };

    return (
        <Box className="kb-editor-toolbar" role="toolbar" aria-label="עיצוב טקסט">
            <Box className="kb-editor-toolbar-row">
                <Btn title="ביטול (Ctrl+Z)" disabled={!s.canUndo} onClick={() => chain().undo().run()}><UndoIcon fontSize="small" /></Btn>
                <Btn title="חזרה (Ctrl+Y)" disabled={!s.canRedo} onClick={() => chain().redo().run()}><RedoIcon fontSize="small" /></Btn>
                <Sep />
                <Select size="small" value={s.block} onChange={e => setBlock(e.target.value)} variant="standard" disableUnderline
                    sx={{ minWidth: 96, fontSize: 14, px: 1 }} MenuProps={{ disableAutoFocusItem: true }}>
                    <MenuItem value="p">טקסט רגיל</MenuItem>
                    <MenuItem value="h1" sx={{ fontSize: 20, fontWeight: 700 }}>כותרת 1</MenuItem>
                    <MenuItem value="h2" sx={{ fontSize: 18, fontWeight: 700 }}>כותרת 2</MenuItem>
                    <MenuItem value="h3" sx={{ fontSize: 16, fontWeight: 700 }}>כותרת 3</MenuItem>
                    <MenuItem value="h4" sx={{ fontSize: 15, fontWeight: 600 }}>כותרת 4</MenuItem>
                </Select>
                <Sep />
                <Btn title="מודגש (Ctrl+B)" active={s.bold} onClick={() => chain().toggleBold().run()}><FormatBoldIcon fontSize="small" /></Btn>
                <Btn title="נטוי (Ctrl+I)" active={s.italic} onClick={() => chain().toggleItalic().run()}><FormatItalicIcon fontSize="small" /></Btn>
                <Btn title="קו תחתון (Ctrl+U)" active={s.underline} onClick={() => chain().toggleUnderline().run()}><FormatUnderlinedIcon fontSize="small" /></Btn>
                <Btn title="קו חוצה" active={s.strike} onClick={() => chain().toggleStrike().run()}><StrikethroughSIcon fontSize="small" /></Btn>
                <Btn title="קוד בתוך שורה" active={s.code} onClick={() => chain().toggleCode().run()}><CodeIcon fontSize="small" /></Btn>
                {!compact && <>
                    <Btn title="כתב עילי" active={s.sup} onClick={() => chain().toggleSuperscript().run()}><SuperscriptIcon fontSize="small" /></Btn>
                    <Btn title="כתב תחתי" active={s.sub} onClick={() => chain().toggleSubscript().run()}><SubscriptIcon fontSize="small" /></Btn>
                </>}
                <Btn title="צבע טקסט" onClick={el => setColorAnchor({ el, kind: 'text' })}><FormatColorTextIcon fontSize="small" /></Btn>
                <Btn title="הדגשת רקע" onClick={el => setColorAnchor({ el, kind: 'highlight' })}><BorderColorIcon fontSize="small" /></Btn>
                <Btn title="ניקוי עיצוב" onClick={() => chain().unsetAllMarks().clearNodes().run()}><FormatClearIcon fontSize="small" /></Btn>
                <Sep />
                <Btn title="יישור לימין" active={s.alignRight} onClick={() => chain().setTextAlign('right').run()}><FormatAlignRightIcon fontSize="small" /></Btn>
                <Btn title="מרכוז" active={s.alignCenter} onClick={() => chain().setTextAlign('center').run()}><FormatAlignCenterIcon fontSize="small" /></Btn>
                <Btn title="יישור לשמאל" active={s.alignLeft} onClick={() => chain().setTextAlign('left').run()}><FormatAlignLeftIcon fontSize="small" /></Btn>
                {!compact && <Btn title="יישור לשני הצדדים" active={s.alignJustify} onClick={() => chain().setTextAlign('justify').run()}><FormatAlignJustifyIcon fontSize="small" /></Btn>}
                <Sep />
                <Btn title="כיוון מימין לשמאל" active={s.rtl} onClick={() => chain().setTextDirection('rtl').run()}><FormatTextdirectionRToLIcon fontSize="small" /></Btn>
                <Btn title="כיוון משמאל לימין" active={s.ltr} onClick={() => chain().setTextDirection('ltr').run()}><FormatTextdirectionLToRIcon fontSize="small" /></Btn>
                <Btn title="כיוון אוטומטי (לפי השפה)" active={!s.rtl && !s.ltr} onClick={() => chain().setTextDirection(null).unsetTextAlign().run()}><AutoFixHighIcon fontSize="small" /></Btn>
                <Sep />
                <Btn title="רשימת תבליטים" active={s.bullet} onClick={() => chain().toggleBulletList().run()}><FormatListBulletedIcon fontSize="small" /></Btn>
                <Btn title="רשימה ממוספרת" active={s.ordered} onClick={() => chain().toggleOrderedList().run()}><FormatListNumberedIcon fontSize="small" /></Btn>
                <Btn title="רשימת משימות" active={s.task} onClick={() => chain().toggleTaskList().run()}><ChecklistIcon fontSize="small" /></Btn>
                <Btn title="הגדלת הזחה (Tab)" disabled={!s.canSink} onClick={() => (editor.isActive('taskItem') ? chain().sinkListItem('taskItem') : chain().sinkListItem('listItem')).run()}><FormatIndentIncreaseIcon fontSize="small" /></Btn>
                <Btn title="הקטנת הזחה (Shift+Tab)" disabled={!s.canLift} onClick={() => (editor.isActive('taskItem') ? chain().liftListItem('taskItem') : chain().liftListItem('listItem')).run()}><FormatIndentDecreaseIcon fontSize="small" /></Btn>
                <Sep />
                <Btn title="ציטוט" active={s.quote} onClick={() => chain().toggleBlockquote().run()}><FormatQuoteIcon fontSize="small" /></Btn>
                <Btn title="תיבת הדגשה (מידע / אזהרה)" active={s.callout} onClick={el => setCalloutAnchor(el)}><InfoOutlinedIcon fontSize="small" /></Btn>
                <Btn title="בלוק קוד" active={s.codeBlock} onClick={() => chain().toggleCodeBlock().run()}><DataObjectIcon fontSize="small" /></Btn>
                <Btn title="קו מפריד" onClick={() => chain().setHorizontalRule().run()}><HorizontalRuleIcon fontSize="small" /></Btn>
                <Sep />
                <Btn title="קישור (Ctrl+K)" active={s.link} onClick={openLink}><LinkIcon fontSize="small" /></Btn>
                {onRequestWikiLink && <Btn title="קישור למאמר אחר" onClick={onRequestWikiLink}><ArticleIcon fontSize="small" /></Btn>}
                {onRequestDiagramLink && <Btn title="קישור לדיאגרמה" onClick={onRequestDiagramLink}><AccountTreeIcon fontSize="small" /></Btn>}
                {uploadImage && <Btn title="הוספת תמונה" onClick={() => fileRef.current?.click()}><ImageIcon fontSize="small" /></Btn>}
                <Btn title="הוספת טבלה" onClick={() => chain().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()}><TableChartIcon fontSize="small" /></Btn>
                <Btn title="בלוק HTML" onClick={() => setHtmlOpen(true)}><HtmlIcon fontSize="small" /></Btn>
            </Box>

            {s.table && (
                <Box className="kb-editor-toolbar-row kb-editor-context">
                    <span className="kb-editor-context-label">טבלה:</span>
                    <Button size="small" onClick={() => chain().addRowBefore().run()}>שורה מעל</Button>
                    <Button size="small" onClick={() => chain().addRowAfter().run()}>שורה מתחת</Button>
                    <Button size="small" onClick={() => chain().addColumnBefore().run()}>עמודה לפני</Button>
                    <Button size="small" onClick={() => chain().addColumnAfter().run()}>עמודה אחרי</Button>
                    <Button size="small" onClick={() => chain().deleteRow().run()}>מחיקת שורה</Button>
                    <Button size="small" onClick={() => chain().deleteColumn().run()}>מחיקת עמודה</Button>
                    <Button size="small" onClick={() => chain().mergeOrSplit().run()}>מיזוג / פיצול תאים</Button>
                    <Button size="small" onClick={() => chain().toggleHeaderRow().run()}>שורת כותרת</Button>
                    <Button size="small" color="error" onClick={() => chain().deleteTable().run()}>מחיקת טבלה</Button>
                </Box>
            )}
            {s.codeBlock && (
                <Box className="kb-editor-toolbar-row kb-editor-context">
                    <span className="kb-editor-context-label">שפת הקוד:</span>
                    <Select size="small" variant="standard" disableUnderline value={s.codeLang}
                        onChange={e => chain().updateAttributes('codeBlock', { language: e.target.value || null }).run()}
                        displayEmpty sx={{ minWidth: 140, fontSize: 14 }}>
                        <MenuItem value="">ללא הדגשה</MenuItem>
                        {CODE_LANGUAGES.map(l => <MenuItem key={l.id} value={l.id}>{l.label}</MenuItem>)}
                    </Select>
                </Box>
            )}

            <input ref={fileRef} type="file" accept="image/*" hidden onChange={onPickImage} />

            <Popover open={!!colorAnchor} anchorEl={colorAnchor?.el} onClose={() => setColorAnchor(null)}
                anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }} transformOrigin={{ vertical: 'top', horizontal: 'center' }}>
                <Box p={1.5} display="grid" gridTemplateColumns="repeat(6, 26px)" gap={0.75}>
                    {(colorAnchor?.kind === 'text' ? TEXT_COLORS : HIGHLIGHT_COLORS).map(c => (
                        // ButtonBase, not a plain <button>: index.css paints every plain button blue (all the swatches looked the same)
                        <ButtonBase key={c} aria-label={c} data-testid="editor-color"
                            onMouseDown={e => e.preventDefault()}
                            onClick={() => {
                                if (colorAnchor?.kind === 'text') chain().setColor(c).run();
                                else chain().toggleHighlight({ color: c }).run();
                                setColorAnchor(null);
                            }}
                            sx={{ width: 26, height: 26, borderRadius: '6px', border: '1px solid rgba(0,0,0,.15)', bgcolor: c, p: 0,
                                '&:hover': { transform: 'scale(1.12)', boxShadow: '0 1px 4px rgba(0,0,0,.25)' }, transition: 'transform .1s' }} />
                    ))}
                </Box>
                <Box px={1.5} pb={1.5}>
                    <Button size="small" fullWidth onClick={() => {
                        if (colorAnchor?.kind === 'text') chain().unsetColor().run();
                        else chain().unsetHighlight().run();
                        setColorAnchor(null);
                    }}>ללא צבע</Button>
                </Box>
            </Popover>

            <Menu anchorEl={calloutAnchor} open={!!calloutAnchor} onClose={() => setCalloutAnchor(null)}>
                {CALLOUTS.map(c => (
                    <MenuItem key={c.variant} onClick={() => {
                        if (s.callout) chain().setCalloutVariant(c.variant).run();
                        else chain().toggleCallout(c.variant).run();
                        setCalloutAnchor(null);
                    }}>
                        <ListItemIcon>{c.icon}</ListItemIcon>
                        <ListItemText>{c.label}</ListItemText>
                    </MenuItem>
                ))}
                {s.callout && (
                    <MenuItem onClick={() => { chain().toggleCallout().run(); setCalloutAnchor(null); }}>
                        <ListItemText sx={{ pl: 4.5 }}>הסרת התיבה</ListItemText>
                    </MenuItem>
                )}
            </Menu>

            <Dialog open={linkOpen} onClose={() => setLinkOpen(false)} fullWidth maxWidth="xs" dir="rtl">
                <DialogTitle>קישור</DialogTitle>
                <DialogContent>
                    <TextField autoFocus fullWidth margin="dense" label="כתובת (URL)" value={linkUrl}
                        onChange={e => setLinkUrl(e.target.value)} onKeyDown={e => e.key === 'Enter' && applyLink()}
                        inputProps={{ dir: 'ltr' }} placeholder="https://" />
                </DialogContent>
                <DialogActions>
                    {s.link && <Button color="error" onClick={() => { chain().extendMarkRange('link').unsetLink().run(); setLinkOpen(false); }} sx={{ marginInlineEnd: 'auto' }}>הסרת קישור</Button>}
                    <Button onClick={() => setLinkOpen(false)}>ביטול</Button>
                    <Button variant="contained" onClick={applyLink}>אישור</Button>
                </DialogActions>
            </Dialog>

            {htmlOpen && (
                <HtmlBlockDialog open onClose={() => setHtmlOpen(false)}
                    onSave={html => { chain().insertHtmlBlock(html).run(); setHtmlOpen(false); }} />
            )}
        </Box>
    );
};
