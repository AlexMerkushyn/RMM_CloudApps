/** Helpers of «דף הבית» (docs/PORTFOLIO_HOME.md): field types, section presets, links, the text used by the company search. */
import type { HomeContact, HomeField, HomeFieldType, HomeSection, HomeWidgets } from '../../types/portfolioHome';

export const FIELD_TYPES: { key: HomeFieldType; label: string }[] = [
    { key: 'text', label: 'טקסט' }, { key: 'multiline', label: 'טקסט ארוך' }, { key: 'phone', label: 'טלפון' }, { key: 'email', label: 'אימייל' },
    { key: 'url', label: 'קישור' }, { key: 'ip', label: 'כתובת IP' }, { key: 'yesno', label: 'כן / לא' }, { key: 'date', label: 'תאריך' },
    { key: 'number', label: 'מספר' }, { key: 'priority', label: 'מספר לקוח ב-Priority' },
];
export const WIDTHS: { key: HomeSection['width']; label: string }[] = [
    { key: 'quarter', label: 'רבע' }, { key: 'third', label: 'שליש' }, { key: 'half', label: 'חצי' }, { key: 'full', label: 'רוחב מלא' },
];
/** grid columns (of 12) per width on md / lg */
export const SPAN: Record<HomeSection['width'], { md: number; lg: number }> = { quarter: { md: 6, lg: 3 }, third: { md: 6, lg: 4 }, half: { md: 6, lg: 6 }, full: { md: 12, lg: 12 } };

export const newId = () => Math.random().toString(16).slice(2, 12).padEnd(10, '0');

const f = (label: string, type: HomeFieldType = 'text'): HomeField => ({ id: newId(), label, value: '', type });

/** «הוספת סעיף» — ready sections; the user can rename / change everything afterwards */
export const SECTION_PRESETS: { key: string; title: string; hint: string; make: () => Omit<HomeSection, 'id'> }[] = [
    { key: 'fields', title: 'סעיף שדות ריק', hint: 'שם וערך — הוסיפו שדות לפי הצורך', make: () => ({ title: 'סעיף חדש', kind: 'fields', width: 'third', fields: [f('')] }) },
    { key: 'contacts', title: 'אנשי קשר', hint: 'שם, תפקיד, טלפון ואימייל', make: () => ({ title: 'אנשי קשר', kind: 'contacts', width: 'half', contacts: [] }) },
    { key: 'text', title: 'טקסט חופשי', hint: 'הערות, נהלים, הנחיות לטכנאי', make: () => ({ title: 'חשוב לדעת', kind: 'text', width: 'full', text: '' }) },
    { key: 'general', title: 'מידע כללי', hint: 'מספר לקוח ב-Priority, טלפון, כתובת, אימייל, אתר', make: () => ({ title: 'מידע כללי', kind: 'fields', width: 'third', fields: [f('מספר לקוח ב-Priority', 'priority'), f('טלפון', 'phone'), f('כתובת'), f('אימייל מרכזי', 'email'), f('אתר', 'url'), f('שעות פעילות')] }) },
    { key: 'network', title: 'רשת ואינטרנט', hint: 'ספק, קו, IP חיצוני, חומת אש, WiFi', make: () => ({ title: 'רשת ואינטרנט', kind: 'fields', width: 'third', fields: [f('ספק אינטרנט'), f('קו אינטרנט'), f('כתובת IP חיצונית', 'ip'), f('חומת אש'), f('רשת WiFi')] }) },
    { key: 'location', title: 'מיקום שירותים', hint: 'דואר, שרתים, גיבוי, דומיין', make: () => ({ title: 'מיקום שירותים', kind: 'fields', width: 'third', fields: [f('דואר'), f('שרתים'), f('גיבוי'), f('דומיין')] }) },
    { key: 'services', title: 'שירותים בשימוש', hint: 'כן / לא לכל שירות', make: () => ({ title: 'שירותים בשימוש', kind: 'fields', width: 'third', fields: ['Acronis', 'Threatlocker', 'Eset', 'DUO', 'Antispam'].map(n => f(n, 'yesno')) }) },
    { key: 'remote', title: 'גישה מרחוק', hint: 'כלי, מזהה, VPN', make: () => ({ title: 'גישה מרחוק', kind: 'fields', width: 'third', fields: [f('כלי גישה'), f('מזהה / כתובת'), f('VPN'), f('הערות', 'multiline')] }) },
    { key: 'licenses', title: 'רישוי ומנויים', hint: 'Microsoft 365, אנטי-וירוס, חידושים', make: () => ({ title: 'רישוי ומנויים', kind: 'fields', width: 'third', fields: [f('Microsoft 365'), f('מספר רישיונות', 'number'), f('אנטי-וירוס'), f('תאריך חידוש', 'date')] }) },
    { key: 'vendors', title: 'ספקים', hint: 'ספקי תקשורת, מדפסות, טלפוניה', make: () => ({ title: 'ספקים', kind: 'contacts', width: 'half', contacts: [] }) },
    { key: 'contract', title: 'הסכם שירות', hint: 'סוג הסכם, שעות, תוקף', make: () => ({ title: 'הסכם שירות', kind: 'fields', width: 'third', fields: [f('סוג הסכם'), f('שעות בחודש', 'number'), f('תחילת הסכם', 'date'), f('סיום הסכם', 'date')] }) },
];

export const newContact = (): HomeContact => ({ id: newId(), name: '', role: '', phone: '', email: '', note: '' });
export const newField = (): HomeField => f('');

export const href = (type: HomeFieldType, v: string): string | null => {
    const s = v.trim();
    if (!s) return null;
    if (type === 'phone') return `tel:${s.replace(/[^\d+*#]/g, '')}`;
    if (type === 'email') return `mailto:${s}`;
    if (type === 'url') return /^[a-z][a-z0-9+.-]*:\/\//i.test(s) ? s : `https://${s}`;
    return null;
};

export const fmtDate = (v: string) => {
    const d = new Date(v);
    return /^\d{4}-\d{2}-\d{2}/.test(v) && !isNaN(d.getTime()) ? d.toLocaleDateString('he-IL') : v;
};

/** «כן» / «לא» from a stored value (v1 pages wrote free text there) */
export const yesNo = (v: string): boolean | null => {
    const s = v.trim().toLowerCase();
    if (!s) return null;
    if (['כן', 'yes', 'true', 'v', '✓', '1', 'יש'].includes(s)) return true;
    if (['לא', 'no', 'false', '0', 'אין'].includes(s)) return false;
    return null;
};

/** All the text of a company page (v2 or the old v1 blocks) — for the company search in the sidebar. */
export const portfolioText = (pd: unknown): string => {
    if (!pd || typeof pd !== 'object') return '';
    const d = pd as Record<string, unknown>;
    const out: string[] = [String(d.about || ''), ...((Array.isArray(d.tags) ? d.tags : []) as string[])];
    const fields = (list: unknown) => (Array.isArray(list) ? list : []).forEach((x: Record<string, unknown>) => out.push(String(x?.label ?? ''), String(x?.value ?? '')));
    (Array.isArray(d.sections) ? d.sections : []).forEach((s: Record<string, unknown>) => {
        out.push(String(s.title || ''), String(s.text || ''));
        fields(s.fields);
        (Array.isArray(s.contacts) ? s.contacts : []).forEach((c: Record<string, unknown>) => out.push(...['name', 'role', 'phone', 'email', 'note'].map(k => String(c?.[k] ?? ''))));
    });
    ['general', 'services_location', 'used_services'].forEach(k => fields(d[k]));
    return out.join('\n').toLowerCase();
};

/** Whether a section has anything to show (with «הסתרת שדות ריקים» an empty one is left out of the page). */
export const sectionHasData = (s: HomeSection) =>
    s.kind === 'fields' ? (s.fields || []).some(f => f.value.trim()) : s.kind === 'contacts' ? (s.contacts || []).length > 0 : !!(s.text || '').trim();

/** «מה מוצג בדף» switches (page settings and the template editor); all but the notes are off by default */
export const WIDGET_LABELS: { key: keyof HomeWidgets; label: string; hint: string }[] = [
    { key: 'stats', label: 'שורת נתונים', hint: 'עובדים, מאמרים, מפות, דיאגרמות, הערות' },
    { key: 'acronis', label: 'מצב הגיבויים (Acronis)', hint: 'בשורת הנתונים' },
    { key: 'm365', label: 'Microsoft 365', hint: 'משתמשים, 2FA ורישיונות — בשורת הנתונים' },
    { key: 'kb', label: 'מאגר מידע', hint: 'מאמרים מוצמדים ומעודכנים' },
    { key: 'notes', label: 'לוח הערות', hint: '' },
    { key: 'hide_empty', label: 'הסתרת שדות ריקים', hint: 'שדות וסעיפים בלי ערך לא יוצגו' },
];

/** the field that shows the company's domains from «מעקב דומיינים» (components/PortfolioHome/HomeDomains.tsx) */
const DOMAIN_LABELS = new Set(['דומיין', 'דומיינים', 'domain', 'domains', 'אתר / דומיין']);
export const isDomainField = (label: string) => DOMAIN_LABELS.has(label.trim().toLowerCase());
