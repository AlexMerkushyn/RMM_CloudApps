/**
 * One section of «דף הבית»: fields (typed values with a link / copy button), contacts or free text.
 * View mode shows the data; edit mode edits the section in the page draft (saved by CompanyHome).
 */
import React, { useState } from 'react';
import {
    Box, Chip, Divider, FormControlLabel, IconButton, Link, ListItemText, Menu, MenuItem, Paper, Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import {
    Add as AddIcon, AutoAwesome as AutoIcon, ArrowDownward as DownIcon, ArrowUpward as UpIcon, ContentCopy as CopyIcon, Delete as DeleteIcon,
    DragIndicator as DragIcon, Email as EmailIcon, Phone as PhoneIcon,
} from '@mui/icons-material';
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { SortableContext, arrayMove, rectSortingStrategy, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useSnackbar } from 'notistack';
import type { HomeAuto, HomeContact, HomeDomain, HomeField, HomeSection, HomeWidgets } from '../../types/portfolioHome';
import { HomeDomains } from './HomeDomains';
import { FIELD_TYPES, SECTION_PRESETS, WIDGET_LABELS, WIDTHS, fmtDate, href, isDomainField, newContact, newField, newId, yesNo } from './homeUtil';

const COPYABLE = new Set(['text', 'phone', 'email', 'url', 'ip', 'number', 'priority']);

const useCopy = () => {
    const { enqueueSnackbar } = useSnackbar();
    return (v: string) => navigator.clipboard?.writeText(v).then(() => enqueueSnackbar('הועתק', { variant: 'success', autoHideDuration: 1500 })).catch(() => undefined);
};

/* ---------------- view ---------------- */

export const FieldValue: React.FC<{ field: HomeField }> = ({ field }) => {
    const v = field.value.trim();
    if (!v) return <Typography variant="body2" color="text.disabled">—</Typography>;
    if (field.type === 'priority') {
        return <Tooltip title="מספר הלקוח ב-Priority — מקשר את החברה ללקוח (אנשי קשר מ-Microsoft 365, WhatsApp, Mail2Priority)">
            <Chip size="small" label={<bdi dir="ltr">{v.toUpperCase()}</bdi>} color="primary" variant="outlined" sx={{ height: 22, fontFamily: 'monospace' }} /></Tooltip>;
    }
    if (field.type === 'yesno') {
        const b = yesNo(v);
        return b === null ? <Typography variant="body2">{v}</Typography>
            : <Chip size="small" label={b ? 'כן' : 'לא'} color={b ? 'success' : 'default'} variant={b ? 'filled' : 'outlined'} sx={{ height: 22 }} />;
    }
    const link = href(field.type, v);
    const ltr = ['phone', 'email', 'url', 'ip', 'number'].includes(field.type);
    const text = field.type === 'date' ? fmtDate(v) : v;
    const body = link ? <Link href={link} target={field.type === 'url' ? '_blank' : undefined} rel="noopener noreferrer" underline="hover">{text}</Link> : text;
    return (
        <Typography variant="body2" component="div"
            sx={{ whiteSpace: field.type === 'multiline' ? 'pre-wrap' : undefined, wordBreak: 'break-word', fontFamily: field.type === 'ip' ? 'monospace' : undefined }}>
            {ltr ? <bdi dir="ltr">{body}</bdi> : body}
        </Typography>
    );
};

const SOURCE: Record<string, string> = { m365: 'Microsoft 365', ad: 'Active Directory' };

/** the company's domains from «מעקב דומיינים» for the «דומיין» field (absent: no permission / the module off) */
export interface DomainsCtx { list: HomeDomain[]; companyId: string; page?: 'full' | 'portfolio' }

const FieldRow: React.FC<{ field: HomeField; auto?: HomeAuto; domains?: DomainsCtx }> = ({ field, auto, domains }) => {
    const copy = useCopy();
    const canCopy = COPYABLE.has(field.type) && !!field.value.trim();
    const filled = auto && auto.value === field.value && field.value ? Object.keys(auto.by).map(k => SOURCE[k] || k).join(' + ') : '';
    return (
        <Box sx={{ display: 'grid', gridTemplateColumns: 'minmax(90px, 38%) 1fr auto', gap: 1, alignItems: 'center', py: 0.75, borderBottom: 1, borderColor: 'divider',
            '&:last-of-type': { borderBottom: 0 }, '&:hover .copy': { opacity: 1 } }}>
            <Typography variant="body2" color="text.secondary" sx={{ wordBreak: 'break-word' }}><bdi>{field.label}</bdi>
                {filled && <Tooltip title={`מולא אוטומטית מ-${filled}${auto?.at ? ` · ${fmtDate(auto.at)}` : ''} — מתעדכן כל עוד לא שונה ידנית`}>
                    <AutoIcon data-testid="home-auto" sx={{ fontSize: 13, color: 'primary.light', verticalAlign: 'middle', ms: 0.5 }} /></Tooltip>}</Typography>
            {domains && isDomainField(field.label) && field.type !== 'yesno'
                ? <HomeDomains value={field.value} domains={domains.list} companyId={domains.companyId} page={domains.page} />
                : <FieldValue field={field} />}
            <Box sx={{ width: 28 }}>
                {canCopy && <Tooltip title="העתקה"><IconButton className="copy" size="small" sx={{ opacity: { xs: 1, md: 0 }, transition: 'opacity .15s' }}
                    onClick={() => copy(field.value.trim())} aria-label={`העתקת ${field.label}`}><CopyIcon sx={{ fontSize: 15 }} /></IconButton></Tooltip>}
            </Box>
        </Box>
    );
};

const ContactRow: React.FC<{ c: HomeContact }> = ({ c }) => (
    <Box sx={{ py: 1, borderBottom: 1, borderColor: 'divider', '&:last-of-type': { borderBottom: 0 } }}>
        <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, flexWrap: 'wrap' }}>
            <Typography variant="body2" fontWeight={700}>{c.name || '—'}</Typography>
            {c.role && <Typography variant="caption" color="text.secondary">{c.role}</Typography>}
        </Box>
        <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mt: 0.25 }}>
            {c.phone && <Link href={href('phone', c.phone) || undefined} underline="hover" variant="body2" dir="ltr" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}><PhoneIcon sx={{ fontSize: 15 }} />{c.phone}</Link>}
            {c.email && <Link href={href('email', c.email) || undefined} underline="hover" variant="body2" dir="ltr" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, wordBreak: 'break-all' }}><EmailIcon sx={{ fontSize: 15 }} />{c.email}</Link>}
        </Box>
        {c.note && <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: 'pre-wrap', display: 'block', mt: 0.25 }}>{c.note}</Typography>}
    </Box>
);

export const SectionView: React.FC<{ s: HomeSection; hideEmpty: boolean; auto?: Record<string, HomeAuto>; domains?: DomainsCtx }> = ({ s, hideEmpty, auto, domains }) => {
    const fields = (s.fields || []).filter(f => !hideEmpty || f.value.trim() || (domains?.list.length && isDomainField(f.label)));
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, height: '100%' }} data-testid="home-section">
            <Typography variant="subtitle1" fontWeight={700} color="primary" sx={{ mb: 1 }}>{s.title}</Typography>
            {s.kind === 'fields' && (fields.length ? fields.map(f => <FieldRow key={f.id} field={f} auto={auto?.[f.id]} domains={domains} />)
                : <Typography variant="body2" color="text.secondary">אין פרטים</Typography>)}
            {s.kind === 'contacts' && ((s.contacts || []).length ? (s.contacts || []).map(c => <ContactRow key={c.id} c={c} />)
                : <Typography variant="body2" color="text.secondary">לא הוגדרו אנשי קשר</Typography>)}
            {s.kind === 'text' && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }} color={s.text ? undefined : 'text.secondary'}>{s.text || 'אין תוכן'}</Typography>}
        </Paper>
    );
};

/* ---------------- edit ---------------- */

/** Drag to reorder (owner 2026-10-21; the arrows stay): `items` — ids in order; `onReorder` gets the new order of ids.
 *  Only the handle drags, so typing in the inputs is never a drag. */
export const SortableList: React.FC<{ items: string[]; onReorder: (ids: string[]) => void; grid?: boolean; children: React.ReactNode }> = ({ items, onReorder, grid, children }) => {
    const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
        useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));
    const end = (e: DragEndEvent) => {
        if (!e.over || e.active.id === e.over.id) return;
        const from = items.indexOf(String(e.active.id)), to = items.indexOf(String(e.over.id));
        if (from >= 0 && to >= 0) onReorder(arrayMove(items, from, to));
    };
    return (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={end}>
            <SortableContext items={items} strategy={grid ? rectSortingStrategy : verticalListSortingStrategy}>{children}</SortableContext>
        </DndContext>
    );
};

/** A sortable item: `render(handle)` puts the drag handle where it belongs */
export const SortableItem: React.FC<{ id: string; sx?: object; render: (handle: React.ReactNode) => React.ReactNode }> = ({ id, sx, render }) => {
    const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
    const handle = (
        <Tooltip title="גררו כדי לשנות את הסדר">
            <IconButton size="small" {...attributes} {...listeners} aria-label="גרירה לשינוי הסדר" data-testid="home-drag" sx={{ cursor: 'grab', touchAction: 'none' }}>
                <DragIcon fontSize="inherit" />
            </IconButton>
        </Tooltip>
    );
    return (
        <Box ref={setNodeRef} sx={{ transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.6 : 1, position: 'relative',
            zIndex: isDragging ? 2 : undefined, ...sx }}>
            {render(handle)}
        </Box>
    );
};

const reorder = <T extends { id: string }>(list: T[], ids: string[]): T[] => ids.map(id => list.find(x => x.id === id)!).filter(Boolean);

const move = <T,>(list: T[], i: number, d: -1 | 1): T[] => {
    const j = i + d;
    if (j < 0 || j >= list.length) return list;
    const next = [...list];
    [next[i], next[j]] = [next[j], next[i]];
    return next;
};

const FieldEditor: React.FC<{ f: HomeField; first: boolean; last: boolean; structure?: boolean; onChange: (f: HomeField) => void; onMove: (d: -1 | 1) => void; onDelete: () => void;
    handle?: React.ReactNode }> =
    ({ f, first, last, structure, onChange, onMove, onDelete, handle }) => (
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', sm: structure ? '1.4fr 1fr auto' : '1.1fr 0.8fr 1.6fr auto' }, gap: 1, alignItems: 'start', py: 0.75, borderBottom: 1, borderColor: 'divider' }}>
            <TextField size="small" placeholder="שם השדה" value={f.label} onChange={e => onChange({ ...f, label: e.target.value })} inputProps={{ 'aria-label': 'שם השדה' }} />
            <TextField select size="small" value={f.type} onChange={e => onChange({ ...f, type: e.target.value as HomeField['type'] })} inputProps={{ 'aria-label': 'סוג' }}>
                {FIELD_TYPES.map(t => <MenuItem key={t.key} value={t.key}>{t.label}</MenuItem>)}
            </TextField>
            {structure ? null : f.type === 'yesno' ? (
                <TextField select size="small" value={yesNo(f.value) === true ? 'כן' : yesNo(f.value) === false ? 'לא' : f.value ? f.value : '-'}
                    onChange={e => onChange({ ...f, value: e.target.value === '-' ? '' : e.target.value })} inputProps={{ 'aria-label': 'ערך' }} sx={{ gridColumn: { xs: '1 / -1', sm: 'auto' } }}>
                    <MenuItem value="-">לא צוין</MenuItem><MenuItem value="כן">כן</MenuItem><MenuItem value="לא">לא</MenuItem>
                    {f.value && yesNo(f.value) === null && <MenuItem value={f.value}>{f.value}</MenuItem>}
                </TextField>
            ) : (
                <TextField size="small" placeholder="ערך" value={f.value} onChange={e => onChange({ ...f, value: e.target.value })} inputProps={{ 'aria-label': 'ערך', dir: ['phone', 'email', 'url', 'ip'].includes(f.type) ? 'ltr' : undefined }}
                    type={f.type === 'date' ? 'date' : f.type === 'number' ? 'number' : 'text'} multiline={f.type === 'multiline'} minRows={f.type === 'multiline' ? 2 : undefined}
                    sx={{ gridColumn: { xs: '1 / -1', sm: 'auto' } }} />
            )}
            <Box sx={{ display: 'flex', gridColumn: { xs: '1 / -1', sm: 'auto' }, justifyContent: 'flex-end' }}>
                {handle}
                <IconButton size="small" disabled={first} onClick={() => onMove(-1)} aria-label="הזזה למעלה"><UpIcon fontSize="inherit" /></IconButton>
                <IconButton size="small" disabled={last} onClick={() => onMove(1)} aria-label="הזזה למטה"><DownIcon fontSize="inherit" /></IconButton>
                <IconButton size="small" color="error" onClick={onDelete} aria-label="מחיקת שדה"><DeleteIcon fontSize="inherit" /></IconButton>
            </Box>
        </Box>
    );

const ContactEditor: React.FC<{ c: HomeContact; onChange: (c: HomeContact) => void; onDelete: () => void; handle?: React.ReactNode }> = ({ c, onChange, onDelete, handle }) => (
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1, py: 1, borderBottom: 1, borderColor: 'divider', position: 'relative' }}>
        <TextField size="small" label="שם" value={c.name} onChange={e => onChange({ ...c, name: e.target.value })} />
        <TextField size="small" label="תפקיד" value={c.role} onChange={e => onChange({ ...c, role: e.target.value })} />
        <TextField size="small" label="טלפון" value={c.phone} onChange={e => onChange({ ...c, phone: e.target.value })} inputProps={{ dir: 'ltr' }} />
        <TextField size="small" label="אימייל" value={c.email} onChange={e => onChange({ ...c, email: e.target.value })} inputProps={{ dir: 'ltr' }} />
        <TextField size="small" label="הערה" value={c.note} onChange={e => onChange({ ...c, note: e.target.value })} sx={{ gridColumn: '1 / -1' }}
            InputProps={{ endAdornment: <>{handle}<IconButton size="small" color="error" onClick={onDelete} aria-label="מחיקת איש קשר"><DeleteIcon fontSize="small" /></IconButton></> }} />
    </Box>
);

/** `structure` — the template editor: names, types, order and width only (no values / contacts / text). */
export const SectionEditor: React.FC<{ s: HomeSection; first: boolean; last: boolean; structure?: boolean; onChange: (s: HomeSection) => void; onMove: (d: -1 | 1) => void; onDelete: () => void;
    handle?: React.ReactNode }> =
    ({ s, first, last, structure, onChange, onMove, onDelete, handle }) => {
        const [confirm, setConfirm] = useState(false);
        const fields = s.fields || [], contacts = s.contacts || [];
        return (
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3, height: '100%', borderStyle: 'dashed', borderColor: 'primary.light' }} data-testid="home-section-edit">
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1, flexWrap: 'wrap' }}>
                    {handle}
                    <TextField size="small" label="כותרת הסעיף" value={s.title} onChange={e => onChange({ ...s, title: e.target.value })} sx={{ flex: 1, minWidth: 160 }} />
                    <TextField select size="small" label="רוחב" value={s.width} onChange={e => onChange({ ...s, width: e.target.value as HomeSection['width'] })} sx={{ width: 110 }}>
                        {WIDTHS.map(w => <MenuItem key={w.key} value={w.key}>{w.label}</MenuItem>)}
                    </TextField>
                    <Tooltip title="הזזה אחורה"><span><IconButton size="small" disabled={first} onClick={() => onMove(-1)} aria-label="הזזת הסעיף אחורה"><UpIcon fontSize="small" /></IconButton></span></Tooltip>
                    <Tooltip title="הזזה קדימה"><span><IconButton size="small" disabled={last} onClick={() => onMove(1)} aria-label="הזזת הסעיף קדימה"><DownIcon fontSize="small" /></IconButton></span></Tooltip>
                    {confirm ? (
                        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                            <Typography variant="caption" color="error">למחוק?</Typography>
                            <Chip size="small" color="error" label="מחיקה" onClick={onDelete} />
                            <Chip size="small" label="ביטול" onClick={() => setConfirm(false)} />
                        </Box>
                    ) : <Tooltip title="מחיקת הסעיף"><IconButton size="small" color="error" onClick={() => setConfirm(true)} aria-label="מחיקת הסעיף"><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                </Box>
                {s.kind === 'fields' && <>
                    <SortableList items={fields.map(f => f.id)} onReorder={ids => onChange({ ...s, fields: reorder(fields, ids) })}>
                        {fields.map((f, i) => (
                            <SortableItem key={f.id} id={f.id} render={h => (
                                <FieldEditor f={f} first={i === 0} last={i === fields.length - 1} structure={structure} handle={h}
                                    onChange={nf => onChange({ ...s, fields: fields.map(x => (x.id === f.id ? nf : x)) })}
                                    onMove={d => onChange({ ...s, fields: move(fields, i, d) })}
                                    onDelete={() => onChange({ ...s, fields: fields.filter(x => x.id !== f.id) })} />)} />
                        ))}
                    </SortableList>
                    <Chip icon={<AddIcon />} label="הוספת שדה" variant="outlined" onClick={() => onChange({ ...s, fields: [...fields, newField()] })} sx={{ mt: 1 }} />
                </>}
                {structure && s.kind !== 'fields' && (
                    <Typography variant="body2" color="text.secondary">{s.kind === 'contacts' ? 'אנשי הקשר ימולאו בדף של כל חברה' : 'הטקסט ימולא בדף של כל חברה'}</Typography>
                )}
                {!structure && s.kind === 'contacts' && <>
                    <SortableList items={contacts.map(c => c.id)} onReorder={ids => onChange({ ...s, contacts: reorder(contacts, ids) })}>
                        {contacts.map(c => (
                            <SortableItem key={c.id} id={c.id} render={h => (
                                <ContactEditor c={c} handle={h} onChange={nc => onChange({ ...s, contacts: contacts.map(x => (x.id === c.id ? nc : x)) })}
                                    onDelete={() => onChange({ ...s, contacts: contacts.filter(x => x.id !== c.id) })} />)} />
                        ))}
                    </SortableList>
                    <Chip icon={<AddIcon />} label="הוספת איש קשר" variant="outlined" onClick={() => onChange({ ...s, contacts: [...contacts, newContact()] })} sx={{ mt: 1 }} />
                </>}
                {!structure && s.kind === 'text' && <TextField fullWidth multiline minRows={3} placeholder="טקסט חופשי…" value={s.text || ''} onChange={e => onChange({ ...s, text: e.target.value })} />}
            </Paper>
        );
    };

/* ---------------- shared by the page editor and the template editor ---------------- */

export const WidgetSwitches: React.FC<{ widgets: HomeWidgets; onChange: (w: HomeWidgets) => void }> = ({ widgets, onChange }) => (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 3 }}>
        {WIDGET_LABELS.map(x => (
            <FormControlLabel key={x.key} control={<Switch size="small" checked={widgets[x.key]} onChange={e => onChange({ ...widgets, [x.key]: e.target.checked })} />}
                label={<ListItemText primary={x.label} secondary={x.hint || undefined} primaryTypographyProps={{ variant: 'body2' }} secondaryTypographyProps={{ variant: 'caption' }} />} />
        ))}
    </Box>
);

/** «הוספת סעיף» — the ready sections of SECTION_PRESETS */
export const AddSectionMenu: React.FC<{ anchor: HTMLElement | null; onClose: () => void; onAdd: (s: HomeSection) => void }> = ({ anchor, onClose, onAdd }) => (
    <Menu open={!!anchor} anchorEl={anchor} onClose={onClose} slotProps={{ paper: { sx: { maxHeight: 480 } } }}>
        {SECTION_PRESETS.map((p, i) => [
            i === 3 && <Divider key={`d${p.key}`} />,
            <MenuItem key={p.key} onClick={() => { onClose(); onAdd({ id: newId(), ...p.make() }); }}>
                <ListItemText primary={p.title} secondary={p.hint} />
            </MenuItem>,
        ])}
    </Menu>
);
