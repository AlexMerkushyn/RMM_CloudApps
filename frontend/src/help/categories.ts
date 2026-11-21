/**
 * «מרכז הידע» (the portal's Knowledge Base, /help): its sections, in this order. An article lives in
 * src/help/articles/<category id>/<slug>.md (format: src/help/README.md); a folder without an entry here is an error
 * of scripts/help-check.mjs.
 */
export interface HelpCategory {
    id: string;
    title: string;
    description: string;
    icon: string;          // a key of ICONS in HelpIcons.tsx
}

export const CATEGORIES: HelpCategory[] = [
    { id: 'start', title: 'תחילת עבודה', description: 'מה יש בפורטל, כניסה ואימות דו-שלבי, המסך הראשי, הפעמון, החיפוש, הפרופיל והמשוב', icon: 'start' },
    { id: 'portfolio', title: 'תיק לקוח', description: 'דף הבית של החברה, הלשוניות, פתקים, מפת רשת, דיאגרמות ונהלי עבודה', icon: 'portfolio' },
    { id: 'employees', title: 'עובדים וסנכרון עם Priority', description: 'רשימת העובדים, שדות ותצוגות, ייבוא מ-Excel, Microsoft 365 / AD, אנשי קשר ב-Priority ואתר הלקוחות', icon: 'employees' },
    { id: 'knowledge', title: 'מאגרי מידע', description: 'מאגר המידע של כל חברה, העורך, ייבוא קבצים, והמאגר הפנימי של הצוות', icon: 'knowledge' },
    { id: 'domains', title: 'מעקב דומיינים', description: 'סריקת דומיינים, ממצאים וציון, תוקף, התראות ותקציר יומי, אינטגרציות', icon: 'domains' },
    { id: 'service-calls', title: 'קריאות שירות', description: 'הקריאות מ-Priority: התור, כרטיס הקריאה, מצבים, שעות עבודה, טכנאים והסנכרון', icon: 'tickets' },
    { id: 'bots', title: 'דואר ובוטים ל-Priority', description: 'Mail2Priority, בוט WhatsApp לפתיחת קריאות ובוט הטכנאים', icon: 'bots' },
    { id: 'microsoft', title: 'Microsoft 365 ו-Active Directory', description: 'חיבור טננט של לקוח, משתמשים ורישיונות, אבטחה והתראות, AD מקומי', icon: 'microsoft' },
    { id: 'acronis', title: 'Acronis — גיבוי והגנה', description: 'לקוחות ומכשירים, גיבויים והתראות, שימוש וחיוב, חשבוניות לשותפים', icon: 'acronis' },
    { id: 'firewall', title: 'פיירוולים (FortiGate)', description: 'חיבור FortiGate, דיווחים, גיבויי תצורה, קושחה ופגיעויות, התראות', icon: 'firewall' },
    { id: 'screenconnect', title: 'ScreenConnect — מחשבים', description: 'המחשבים של הלקוחות, קבוצות, אתרים ושיוך לחברות', icon: 'screenconnect' },
    { id: 'telephony', title: 'טלפוניה — מרכזיית החברה', description: 'מספרים ומכשירים, שיחות, שיוך מספרים פנימיים, חיפוש לפי טלפון וחיבור הפורטל למרכזייה', icon: 'screenconnect' },
    { id: 'cdata', title: 'C-Data — רישיונות Microsoft', description: 'חשבון הרכש החי: לקוחות, מנויים, רכישה ושינויים, חשבוניות, היסטוריה ויומן', icon: 'cdata' },
    { id: 'users', title: 'משתמשים, קבוצות והרשאות', description: 'ניהול משתמשים, קבוצות הרשאה, כל ההרשאות ויומן הביקורת', icon: 'users' },
    { id: 'admin', title: 'ניהול המערכת', description: 'חברות, דואר יוצא, מודולים ואינטגרציות, גיבוי, אבטחה וגישה, אבחון', icon: 'admin' },
    { id: 'faq', title: 'שאלות נפוצות ופתרון בעיות', description: 'תשובות קצרות לשאלות שחוזרות, ומה עושים כשמשהו לא עובד', icon: 'faq' },
];

export const categoryOf = (id: string) => CATEGORIES.find(c => c.id === id);
