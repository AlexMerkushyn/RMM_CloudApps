/** Ready-made Acronis reports (the «דוחות» gallery). Each one is a full report config + a short explanation. */
import type { AcrReportConfig } from '../../types/acronis';

export type PresetCategory = 'health' | 'storage' | 'usage' | 'inventory' | 'alerts' | 'plans' | 'management';

export interface Preset {
    key: string;
    category: PresetCategory;
    name: string;
    description: string;
    config: Partial<AcrReportConfig>;
}

export const CATEGORIES: { key: PresetCategory; label: string; hint: string }[] = [
    { key: 'health', label: 'תקינות הגיבויים', hint: 'מה נכשל, מה לא רץ ומה לא מוגן' },
    { key: 'management', label: 'סיכום להנהלה וללקוחות', hint: 'תמונת מצב קצרה לכל לקוח' },
    { key: 'plans', label: 'תוכניות הגנה', hint: 'איך כל תוכנית מתפקדת' },
    { key: 'storage', label: 'נפח ואחסון', hint: 'כמה מקום תופסים הגיבויים ואיפה' },
    { key: 'usage', label: 'שימוש וחיוב', hint: 'צריכה מול מכסות לחשבונית ולרישוי' },
    { key: 'alerts', label: 'התראות', hint: 'מה Acronis דיווח בתקופה' },
    { key: 'inventory', label: 'מלאי מכשירים', hint: 'מערכות הפעלה, חומרה וגרסאות סוכן' },
];

const DEV = ['machine', 'vm'];

export const PRESETS: Preset[] = [
    { key: 'stale', category: 'health', name: 'מכשירים בלי גיבוי מוצלח', description: 'מכשירים עם תוכנית הגנה שהגיבוי המוצלח האחרון שלהם ישן מ-2 ימים (או שלא היה מעולם). הסף ניתן לשינוי.',
      config: { level: 'device', device_types: DEV, filters: { no_success_days: 2, has_plan: 'yes' }, columns: ['customer', 'unit', 'device', 'status', 'plans', 'last_backup', 'last_success', 'days_since_success', 'next_backup', 'online', 'storage_types'], group_by: 'customer', sort: { by: 'days_since_success', dir: 'desc' } } },
    { key: 'failed', category: 'health', name: 'מכשירים במצב קריטי או שגיאה', description: 'כל המכשירים שמצב ההגנה שלהם ב-Acronis הוא קריטי או שגיאה, עם תוכנית ותאריכי הגיבוי.',
      config: { level: 'device', device_types: DEV, filters: { status: ['critical', 'error'] }, columns: ['customer', 'device', 'status', 'plans', 'last_backup', 'last_success', 'days_since_success', 'online', 'alerts_7d'], group_by: 'customer', sort: { by: 'days_since_success', dir: 'desc' } } },
    { key: 'unprotected', category: 'health', name: 'מכשירים ללא תוכנית הגנה', description: 'מכשירים שיש עליהם סוכן Acronis אבל לא מוחלת עליהם אף תוכנית — הם לא מגובים.',
      config: { level: 'device', device_types: DEV, filters: { has_plan: 'no' }, columns: ['customer', 'unit', 'device', 'type', 'os', 'ip', 'online', 'agent_version'], group_by: 'customer', sort: { by: 'device', dir: 'asc' } } },
    { key: 'no_next', category: 'health', name: 'אין גיבוי מתוזמן', description: 'מכשירים עם תוכנית הגנה שאין להם גיבוי הבא בלוח הזמנים (תוכנית מושבתת, הרצה ידנית בלבד וכד׳).',
      config: { level: 'device', device_types: DEV, filters: { no_next: true }, columns: ['customer', 'device', 'status', 'plans', 'last_success', 'days_since_success', 'online'], group_by: 'customer', sort: { by: 'customer', dir: 'asc' } } },
    { key: 'offline', category: 'health', name: 'מכשירים מנותקים', description: 'מכשירים שהסוכן שלהם לא מחובר ל-Acronis כרגע — לא יגבו עד שיחזרו.',
      config: { level: 'device', device_types: DEV, filters: { online: 'offline' }, columns: ['customer', 'device', 'os', 'ip', 'status', 'plans', 'last_success', 'days_since_success', 'agent_version'], group_by: 'customer', sort: { by: 'days_since_success', dir: 'desc' } } },
    { key: 'customer_summary', category: 'management', name: 'סיכום מצב לפי לקוח', description: 'שורה לכל לקוח: כמה מכשירים, כמה תקינים / באזהרה / קריטיים, כמה בלי גיבוי, נפח והתראות.',
      config: { level: 'customer', device_types: DEV, filters: { no_success_days: 2 }, columns: ['customer', 'devices', 'ok', 'warning', 'error', 'critical', 'ok_pct', 'stale', 'offline', 'storage_size', 'last_backup', 'alerts_7d'], group_by: 'none', sort: { by: 'ok_pct', dir: 'asc' } } },
    { key: 'full_status', category: 'management', name: 'מצב גיבויים מלא ללקוח', description: 'כל מכשירי הלקוח עם כל נתוני הגיבוי — מתאים לשליחה ללקוח. בחרו לקוח בשלב 2.',
      config: { level: 'device', device_types: DEV, filters: {}, columns: ['customer', 'unit', 'device', 'type', 'os', 'status', 'plans', 'last_success', 'next_backup', 'archives', 'backups', 'storage_size', 'original_size', 'storage_types'], group_by: 'customer', sort: { by: 'device', dir: 'asc' } } },
    { key: 'plans', category: 'plans', name: 'סיכום לפי תוכנית הגנה', description: 'כל תוכנית אצל כל לקוח: על כמה מכשירים היא מוחלת, כמה מהם תקינים, הנפח והגיבוי האחרון.',
      config: { level: 'plan', device_types: DEV, filters: { no_success_days: 2 }, columns: ['plan', 'customer', 'devices', 'ok', 'warning', 'error', 'critical', 'ok_pct', 'stale', 'storage_size', 'last_success', 'storage_types'], group_by: 'none', sort: { by: 'ok_pct', dir: 'asc' } } },
    { key: 'plans_bad', category: 'plans', name: 'תוכניות עם כשלים', description: 'רק תוכניות שיש בהן מכשירים קריטיים או בשגיאה.',
      config: { level: 'plan', device_types: DEV, filters: { only_problems: true, no_success_days: 2 }, columns: ['plan', 'customer', 'devices', 'critical', 'error', 'warning', 'stale', 'oldest_success'], group_by: 'none', sort: { by: 'critical', dir: 'desc' } } },
    { key: 'customers_bad', category: 'management', name: 'לקוחות עם בעיות', description: 'רק לקוחות שיש להם לפחות מכשיר אחד במצב קריטי או בשגיאה.',
      config: { level: 'customer', device_types: DEV, filters: { only_problems: true, no_success_days: 2 }, columns: ['customer', 'devices', 'critical', 'error', 'warning', 'stale', 'oldest_success', 'critical_alerts_7d'], group_by: 'none', sort: { by: 'critical', dir: 'desc' } } },
    { key: 'storage_customer', category: 'storage', name: 'נפח גיבוי לפי לקוח', description: 'כמה נפח תופסים הגיבויים של כל לקוח, מול השימוש בענן שמחויב.',
      config: { level: 'customer', device_types: DEV, filters: {}, columns: ['customer', 'devices', 'archives', 'backups', 'storage_size', 'cloud_usage', 'last_backup'], group_by: 'none', sort: { by: 'storage_size', dir: 'desc' } } },
    { key: 'archives_big', category: 'storage', name: 'הארכיונים הגדולים', description: 'שרשראות הגיבוי הגדולות ביותר, עם יחס דחיסה ומספר נקודות שחזור.',
      config: { level: 'archive', filters: { min_size_gb: 100 }, columns: ['customer', 'device', 'plan', 'storage_type', 'vault', 'size', 'original_size', 'ratio', 'backups', 'last_backup'], group_by: 'none', sort: { by: 'size', dir: 'desc' } } },
    { key: 'archives_old', category: 'storage', name: 'ארכיונים שלא התעדכנו 30 יום', description: 'ארכיונים שהגיבוי האחרון שלהם ישן מ-30 יום — לרוב מכשיר שהוחלף או תוכנית שבוטלה, ותופסים מקום.',
      config: { level: 'archive', filters: { no_success_days: 30 }, columns: ['customer', 'device', 'plan', 'storage_type', 'size', 'backups', 'last_backup', 'days_since_backup'], group_by: 'customer', sort: { by: 'size', dir: 'desc' } } },
    { key: 'cloud_vs_local', category: 'storage', name: 'ענן מול מקומי', description: 'כל הארכיונים לפי יעד: ענן Acronis, תיקייה מקומית, תיקיית רשת.',
      config: { level: 'archive', filters: {}, columns: ['storage_type', 'customer', 'device', 'plan', 'size', 'backups', 'last_backup'], group_by: 'none', sort: { by: 'storage_type', dir: 'asc' } } },
    { key: 'usage', category: 'usage', name: 'שימוש ומכסות החודש', description: 'כל השירותים של כל לקוח החודש: שימוש, מכסה ואחוז מהמכסה.',
      config: { level: 'usage', filters: {}, columns: ['customer', 'tenant', 'service', 'value', 'unit', 'quota', 'pct'], group_by: 'customer', sort: { by: 'customer', dir: 'asc' } } },
    { key: 'usage_storage', category: 'usage', name: 'אחסון בענן לחיוב', description: 'רק אחסון הענן של כל לקוח החודש — הבסיס לחשבונית.',
      config: { level: 'usage', filters: { q: 'אחסון בענן' }, columns: ['customer', 'tenant', 'service', 'value', 'unit', 'quota', 'pct'], group_by: 'none', sort: { by: 'value', dir: 'desc' } } },
    { key: 'alerts_critical', category: 'alerts', name: 'התראות קריטיות — 7 ימים', description: 'כל ההתראות הקריטיות והשגיאות של השבוע, מכל הקטגוריות.',
      config: { level: 'alert', filters: { period_days: 7, severity: ['critical', 'error'] }, columns: ['customer', 'updated', 'severity', 'category', 'title', 'device', 'plan'], group_by: 'customer', sort: { by: 'updated', dir: 'desc' } } },
    { key: 'alerts_backup', category: 'alerts', name: 'התראות גיבוי — 30 יום', description: 'התראות מקטגוריית הגיבוי בלבד (גיבוי נכשל, לא התחיל, וכד׳).',
      config: { level: 'alert', filters: { period_days: 30, category: 'Backup' }, columns: ['customer', 'updated', 'severity', 'title', 'device', 'plan', 'description'], group_by: 'customer', sort: { by: 'updated', dir: 'desc' } } },
    { key: 'inventory', category: 'inventory', name: 'מלאי מכשירים מלא', description: 'מערכת הפעלה, כתובת, מעבד, זיכרון, דיסק, דומיין וגרסת סוכן לכל מכשיר.',
      config: { level: 'device', device_types: DEV, filters: {}, columns: ['customer', 'unit', 'device', 'type', 'os', 'ip', 'domain', 'cpu', 'memory', 'disk_size', 'used_disk', 'agent_version', 'online'], group_by: 'customer', sort: { by: 'device', dir: 'asc' } } },
    { key: 'agents', category: 'inventory', name: 'גרסאות סוכן', description: 'גרסת הסוכן של כל מכשיר — למציאת סוכנים ישנים.',
      config: { level: 'device', device_types: DEV, filters: {}, columns: ['agent_version', 'customer', 'device', 'os', 'online'], group_by: 'none', sort: { by: 'agent_version', dir: 'asc' } } },
    { key: 'cyberfit', category: 'inventory', name: 'CyberFit נמוך', description: 'מכשירים עם ציון CyberFit עד 600 — המלצות האבטחה של Acronis לא מיושמות.',
      config: { level: 'device', device_types: DEV, filters: { min_cyberfit: 600 }, columns: ['customer', 'device', 'os', 'cyberfit', 'status', 'plans'], group_by: 'none', sort: { by: 'cyberfit', dir: 'asc' } } },
];
