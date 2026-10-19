/**
 * Field schema of the employee list (backend services/employee_fields.py, docs/PROJECT_STATE.md §5.3).
 * Built-in fields are columns of the employee, custom fields live in extra_data[key].
 */
import type { Employee } from '../../api/client';

export type FieldType = 'text' | 'textarea' | 'email' | 'phone' | 'number' | 'date' | 'select' | 'checkbox' | 'url';

export interface EmpField {
    key: string;
    label: string;
    type: FieldType;
    builtin: boolean;
    visible: boolean;
    in_table: boolean;
    required: boolean;
    options: string[];
    /** the Priority contact column it syncs with (set by the sync, never edited here) */
    priority?: string;
}

export interface EmpSettings {
    version: 2;
    page_title: string;
    fields: EmpField[];
    display_name_fields: string[];
    import_mappings: Record<string, string>;
    /** saved column views (backend employee_fields.normalize_views); default_view: '' | 'priority' | a view id */
    views?: EmpView[];
    default_view?: string;
    /** the Priority contact columns in Priority's order (the built-in view «כמו ב-Priority»; not stored) */
    priority_order?: string[];
    /** what Priority keeps per column (backend GET …/employees/settings, 2026-10-19): the form warns about longer values */
    priority_columns?: Record<string, { max: number | null; writable: boolean }>;
}
export interface EmpView { id: string; name: string; columns: string[] }

export const TERMINATED = 'terminated_date';

export const FIELD_TYPES: { value: FieldType; label: string; hint: string }[] = [
    { value: 'text', label: 'טקסט', hint: 'שורה אחת' },
    { value: 'textarea', label: 'טקסט ארוך', hint: 'כמה שורות, למשל הערות' },
    { value: 'email', label: 'דוא"ל', hint: 'נבדק שהכתובת תקינה; קישור לשליחת מייל' },
    { value: 'phone', label: 'טלפון', hint: '0 מוחזר למספר ש-Excel השמיט; קישור לחיוג' },
    { value: 'number', label: 'מספר', hint: 'מספרים בלבד' },
    { value: 'date', label: 'תאריך', hint: 'בחירה מלוח שנה; מזוהה מ-31/12/2025 ומתאריכי Excel' },
    { value: 'select', label: 'בחירה מרשימה', hint: 'ערך אחד מתוך אפשרויות קבועות' },
    { value: 'checkbox', label: 'כן / לא', hint: 'תיבת סימון' },
    { value: 'url', label: 'קישור', hint: 'כתובת אתר' },
];
export const typeLabel = (t: FieldType) => FIELD_TYPES.find(x => x.value === t)?.label ?? t;

export const fieldValue = (e: Employee, f: EmpField): unknown =>
    f.builtin ? (e as unknown as Record<string, unknown>)[f.key] : e.extra_data?.[f.key];

/** Text of a value in the table, search and the export preview. */
export function formatValue(f: EmpField, v: unknown): string {
    if (v === null || v === undefined || v === '') return '';
    if (f.type === 'checkbox') return v ? 'כן' : 'לא';
    if (f.type === 'date') {
        const d = new Date(String(v));
        return isNaN(d.getTime()) ? String(v) : d.toLocaleDateString('he-IL');
    }
    return String(v);
}
