/**
 * C-Data screens: labels, formatting, the hover texts of every action (HELP) and who may do what (useCdPerms).
 * docs/cdata/README.md. No components here (they are in cdParts.tsx).
 */
import { useAuth } from '../../contexts/AuthContext';
import { checkPermission } from '../PermissionGuard';
import type { CdAlertKind, CdField, CdLastSync, CdSub } from '../../types/cdata';
import { ago } from '../Acronis/acrUtil';

export { ago, dt } from '../Acronis/acrUtil';

export const money = (v?: number | null, cur?: string | null, digits = 2) =>
    v === null || v === undefined ? '—' : `${v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })} ${cur || ''}`.trim();
export const day = (v?: string | null) => (v ? new Date(v).toLocaleDateString('he-IL') : '—');
export const daysTo = (v?: string | null) => (v ? Math.ceil((new Date(v).getTime() - Date.now()) / 86_400_000) : null);
/** «2026-09» → «09/2026» */
export const periodLabel = (p?: string | null) => (p ? `${p.slice(5, 7)}/${p.slice(0, 4)}` : '—');

/** «לקוחות ומנויים: לפני 5 דקות · חשבוניות: … · מחירון: …» */
export const syncLine = (last: CdLastSync) => (['customers', 'invoices', 'catalog'] as const).map(k => {
    const e = last?.[k];
    const name = { customers: 'לקוחות ומנויים', invoices: 'חשבוניות', catalog: 'מחירון' }[k];
    return e ? `${name}: ${ago(e.at)}${e.ok ? '' : ' (נכשל)'}` : `${name}: עוד לא`;
}).join(' · ');

export const KIND: Record<CdSub['kind'], string> = { tenant: 'Tenant של Microsoft', licence: 'רישיונות', addon: 'תוספת', other: 'אחר' };
export const KIND_HELP: Record<CdSub['kind'], string> = {
    tenant: 'הארגון של הלקוח ב-Microsoft (onmicrosoft.com). כל מנויי הרישיונות של הלקוח תלויים בו — לא מבטלים אותו',
    licence: 'מנוי רישיונות (למשל Microsoft 365 Business Premium): כמות, תקופת התחייבות ומחיר',
    addon: 'תוספת למנוי אחר',
    other: 'מוצר אחר שנרכש דרך C-Data',
};
export const STATE: Record<string, { label: string; color: 'success' | 'default' | 'warning' | 'error' }> = {
    Active: { label: 'פעיל', color: 'success' },
    Suspended: { label: 'מושהה', color: 'warning' },
    Terminated: { label: 'בוטל', color: 'default' },
    Closed: { label: 'סגור', color: 'default' },
};
export const stateOf = (s?: string | null) => STATE[s || ''] || { label: s || '—', color: 'default' as const };
export const END_ACTION: Record<string, string> = { Renew: 'יתחדש אוטומטית', Terminate: 'יסתיים בסוף התקופה' };
export const ALERT_KIND: Record<CdAlertKind, string> = {
    renewal: 'מתחדשים בקרוב', refund: 'בחלון הביטול', provisioning: 'אספקה שלא הושלמה', credit: 'אשראי כמעט מנוצל', protection: 'הגנת מחיר מסתיימת',
    outside: 'שינוי שלא מהפורטל', unused: 'רישיונות פנויים',
};
export const ALERT_HELP: Record<CdAlertKind, string> = {
    renewal: 'תקופת ההתחייבות (NCE) של המנוי מסתיימת בקרוב: זה הזמן להחליט על כמות לחידוש או לא לחדש. אחרי החידוש — שוב שנה (או שלוש) של התחייבות',
    refund: 'המנוי נרכש או הוגדל בימים האחרונים: עד סוף חלון הביטול (7 ימים) Microsoft מחזירה כסף על ביטול או הקטנה. אחרי — לא',
    provisioning: 'C-Data לא הצליחה להפעיל את המנוי אצל Microsoft. אפשר «ניסיון אספקה חוזר» או לפנות לתמיכה של C-Data',
    credit: 'הלקוח ניצל את רוב מסגרת האשראי שלו ב-C-Data — הזמנות חדשות עלולות להיעצר לבדיקת אשראי',
    protection: 'המחיר של המנוי מוגן עד התאריך הזה; אחריו Microsoft רשאית לשנות אותו',
    outside: 'משהו השתנה בחשבון C-Data (כמות, חידוש, מנוי חדש / שנעלם, פרטי לקוח, מסגרת אשראי) ואין פעולה מהפורטל שמסבירה את זה — מישהו עבד באתר של C-Data או במשתמש API אחר. בדקו וסמנו «נבדק» בלשונית «שינויים»',
    unused: 'רישיונות שנקנו דרך C-Data ולא מוקצים לאף משתמש ב-Microsoft 365 של הלקוח (רק לחברות משויכות עם חיבור Microsoft 365) — כסף שהלקוח משלם על כלום',
};

/** where a change in the account came from (services/cdata/changes.py) */
export const CHANGE_SOURCE: Record<string, { label: string; color: 'success' | 'error' | 'default'; help: string }> = {
    outside: { label: 'לא מהפורטל', color: 'error', help: 'החלטה של מישהו (כמות, חידוש, מנוי חדש / שהוסר, פרטי לקוח, אשראי) שאין לה פעולה בפורטל — נעשתה באתר של C-Data או במשתמש API אחר' },
    portal: { label: 'מהפורטל', color: 'success', help: 'פעולה שבוצעה מהפורטל (יומן הפעולות) מסבירה את השינוי' },
    auto: { label: 'אוטומטי', color: 'default', help: 'שינוי שקורה מעצמו: חידוש תקופה (והגדרות החידוש שחלו בו), מחירי C-Data / Microsoft, אספקה, סיום של מנוי שהוגדר לא להתחדש' },
};
/** «יומן פעולות»: the kinds of actions (services/cdata/activity.py CATEGORY) */
export const ACTIVITY_KIND: Record<string, { color: 'default' | 'primary' | 'secondary' | 'success' | 'warning' | 'error' | 'info'; help: string }> = {
    view: { color: 'default', help: 'פתיחת מסך או רשימה מהעותק של הפורטל — בלי קריאה ל-C-Data' },
    live: { color: 'info', help: 'קריאה עכשיו מ-C-Data (פרטי מנוי, טפסים, דוחות…) — קריאה בלבד' },
    preview: { color: 'secondary', help: 'תצוגה מקדימה של פעולה — מה יקרה וכמה זה עולה, בלי לבצע' },
    change: { color: 'error', help: 'פעולה שנשלחה לביצוע בחשבון C-Data (רכישה, כמות, ביטול…)' },
    export: { color: 'primary', help: 'הורדת קובץ Excel' },
    settings: { color: 'warning', help: 'הגדרות, בדיקת חיבור, מתג הבטיחות, סנכרון ידני, הפעלת / כיבוי המודול' },
    link: { color: 'success', help: 'שיוך לקוח C-Data לחברה בפורטל או ביטול השיוך' },
    review: { color: 'success', help: 'סימון שינויים שלא נעשו מהפורטל כנבדקו' },
    system: { color: 'default', help: 'מה שהמערכת עשתה בעצמה: סנכרון מתוזמן, מיילים' },
};
export const CHANGE_EVENT: Record<string, string> = { new: 'חדש', changed: 'שונה', removed: 'הוסר', returned: 'חזר' };
export const CHANGE_FIELD: Record<string, string> = {
    quantity: 'כמות', state: 'מצב', end_action: 'בסוף התקופה', billing_type: 'סוג חיוב', display_name: 'מוצר', scheduled_termination: 'ביטול מתוזמן',
    renew_configured: 'הגדרות חידוש', provisioning: 'אספקה', contract_end: 'סוף התקופה', unit_price: 'המחיר שלנו', unit_cost: 'מחיר הקנייה',
    name: 'שם', vat_id: 'ח.פ', domains: 'דומיינים', email: 'אימייל', city: 'עיר', credit_limit: 'מסגרת אשראי',
};
/** a value of a tracked field as text (dates «2026-10-23», end action, state, renewal settings) */
export const changeValue = (field: string, v: unknown): string => {
    if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return '—';
    if (field === 'end_action') return END_ACTION[String(v)] || String(v);
    if (field === 'state') return stateOf(String(v)).label;
    if (field === 'renew_configured') return v ? 'נקבעו' : 'ברירת מחדל';
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)) return new Date(v).toLocaleDateString('he-IL');
    if (Array.isArray(v)) return v.join(', ');
    return String(v);
};
export const CONFIDENCE: Record<string, { label: string; color: 'success' | 'info' | 'default' }> = {
    high: { label: 'ודאי', color: 'success' }, medium: { label: 'סביר', color: 'info' }, low: { label: 'לבדוק', color: 'default' },
};
export const OP_STATUS: Record<string, { label: string; color: 'success' | 'error' | 'warning' | 'default' }> = {
    done: { label: 'בוצע', color: 'success' }, failed: { label: 'נכשל', color: 'error' }, pending: { label: 'בביצוע', color: 'warning' }, refused: { label: 'נחסם', color: 'default' },
};
export const SOURCE: Record<string, string> = {
    sync: 'סנכרון אוטומטי', 'sync-manual': 'סנכרון ידני', check: 'בדיקת חיבור', live: 'קריאה מהמסך', preview: 'תצוגה מקדימה', operation: 'פעולה',
};

/** the hover text of every action and field (owner 2026-10-22: «при наведении на любую функцию должна быть подсказка») */
export const HELP = {
    sync: 'קורא עכשיו מ-C-Data את הלקוחות, המנויים, החשבוניות והמחירון לעותק של הפורטל. קריאה בלבד — לא משנה דבר ב-C-Data',
    syncPart: { customers: 'לקוחות ומנויים (כמויות, תאריכים, מחירים)', invoices: 'החשבונית של החודש שנסגר, טיוטת החודש הנוכחי, מסגרות אשראי והזמנות שממתינות לאישור',
        catalog: 'המחירונים (marketplaces) והמחירים, רשימת הדוחות, התפקידים והמשתמשים שלנו ב-C-Data' } as Record<string, string>,
    writesOff: '«קריאה בלבד» = מתג הבטיחות כבוי: רואים את כל הנתונים ואת התצוגה המקדימה של כל פעולה, אבל שום שינוי (רכישה, כמות, ביטול, מחירים…) לא נשלח ל-C-Data. להפעלה: Creator נכנס לניהול ← מודולים ← C-Data ← «מתג בטיחות» ומקליד «מאשר» (Creator — לחיצה על התג פותחת את המקום). חוץ מזה, מי שמבצע פעולה צריך הרשאת עריכה לקבוצה שלה: «הזמנות ומנויים», «לקוחות» או «ניהול המשווק» (ניהול ← משתמשים ← קבוצות)',
    writesOn: 'שינויים מותרים (מתג הבטיחות פעיל): כל פעולה עדיין דורשת הרשאה, סיבה ואישור, נרשמת ביומן ונשלחת במייל. כשמסיימים לעבוד — לכבות את המתג (Creator — לחיצה על התג)',
    quantity: 'שינוי מספר הרישיונות במנוי. הגדלה — חיוב מיד ולכל תקופת ההתחייבות; הקטנה — רק בחלון הביטול (7 ימים מהרכישה / ההגדלה)',
    endAction: 'מה יקרה בסוף תקופת ההתחייבות: חידוש אוטומטי לתקופה נוספת, או סיום המנוי',
    renewConfig: 'קובעים מראש באילו תנאים המנוי יתחדש: כמות, סוג חיוב (חודשי / שנתי מראש / שנה / חודש / 3 שנים) ויישור תאריך הסיום',
    renewReset: 'מבטל את הגדרות החידוש שנקבעו מראש — המנוי יתחדש כמו שהוא עכשיו',
    customAction: 'פעולות שמוצר מאפשר (לפי C-Data): השהיה / חידוש של מנוי NCE, הזמנת GDAP, העברה מספק אחר, מעבר ל-NCE, אישור MCA',
    upgrade: 'מעבר למוצר אחר באותה משפחה (למשל Business Basic ← Business Premium). המחיר ותקופת ההתחייבות משתנים',
    terminate: 'ביטול המנוי ב-C-Data וב-Microsoft. בלי החזר אחרי חלון הביטול; לא ניתן לבטל את הביטול',
    retry: 'מבקש מ-C-Data לנסות שוב להפעיל אצל Microsoft מנוי שהאספקה שלו נכשלה',
    updateFields: 'מספר הזמנה (PO) ומספר חוזה של המנוי — לחשבונית ולהתאמה מול ההזמנה של הלקוח',
    specialDeal: 'הנחה מיוחדת ללקוח על המנוי: אחוז הנחה או מחיר קבוע, עד חודש מסוים',
    specialDealDelete: 'מבטל את ההנחה המיוחדת — מהחשבונית הבאה הלקוח משלם לפי המחירון',
    purchase: 'רכישת מנוי חדש ללקוח: בוחרים מוצר, ממלאים את הטופס של C-Data, בודקים ומאשרים. הרכישה מחייבת לכל תקופת ההתחייבות',
    validate: 'C-Data בודקת את הטופס בלי לרכוש דבר',
    link: 'שיוך הלקוח ב-C-Data לחברה בפורטל: המנויים, החשבוניות וההשוואה מול Microsoft 365 יופיעו ב«תיק לקוח» ← «רישיונות»',
    unlink: 'מבטל את השיוך לחברה בפורטל. לא משנה דבר ב-C-Data',
    acceptHigh: 'משייך כל לקוח שההצעה שלו «ודאי» (אותו tenant של Microsoft 365 כמו החיבור של החברה)',
    customerUpdate: 'עדכון פרטי הלקוח ב-C-Data (כתובת, אימייל, ח.פ…). הפורטל קורא את הכרטיס המלא ומשנה רק את מה שבחרתם',
    customerCreate: 'פתיחת לקוח חדש ב-C-Data תחת החשבון שלנו (בלי מנויים). אחרי זה רוכשים לו tenant ורישיונות',
    departmentCreate: 'מחלקה בתוך לקוח ב-C-Data — לחלוקת חשבוניות לפי מחלקות',
    userCreate: 'משתמש בחנות C-Data של הלקוח (לא משתמש Microsoft 365) — יוכל להיכנס לחנות ולראות את המנויים שלו',
    accountTerminate: 'סגירת החשבון ב-C-Data. ללקוח — כל המנויים שלו יבוטלו. לא ניתן לבטל',
    creditLimit: 'מסגרת האשראי של הלקוח ב-C-Data: הזמנה שעוברת אותה נעצרת לאישור שלנו. ריק = בלי בדיקת אשראי',
    creditApprove: 'מאשר הזמנה שנעצרה בבדיקת אשראי — היא תבוצע ותחויב',
    creditDecline: 'דוחה הזמנה שנעצרה בבדיקת אשראי — היא לא תבוצע',
    marketplace: 'מחירון (marketplace) הוא החנות שהלקוחות רואים ב-C-Data: אילו מוצרים ובאיזה מחיר. לכל לקוח מחירון אחד',
    marketplaceCreate: 'מחירון חדש וריק; אחר כך מוסיפים לו מוצרים וקובעים מחירים',
    marketplaceDelete: 'מחיקת המחירון. לקוחות שמשויכים אליו יישארו בלי מחירון',
    marketplaceAdd: 'הוספת מוצרים מהקטלוג של C-Data למחירון',
    marketplaceRemove: 'הסרת מוצרים מהמחירון. מוצר שיש לו מנויים פעילים מוסתר (לא נמחק)',
    marketplacePrices: 'המחיר שלנו (CustomPrice) ללקוחות של המחירון. ריק = לפי ה-MSRP של המחירון',
    marketplaceTerms: 'אישור תנאי השימוש של מוצר במחירון — בלי אישור הלקוחות לא יכולים לרכוש אותו',
    roles: 'תפקידי ההרשאות בחנות C-Data ומי בכל תפקיד',
    resellerUpdate: 'עדכון הפרטים של החברה שלנו (המשווק) ב-C-Data. הפורטל קורא את הכרטיס המלא ומשנה רק את מה שבחרתם',
    resellerCreate: 'משווק משנה (reseller) חדש תחתינו ב-C-Data',
    report: 'C-Data מריצה את הדוח עכשיו ומחזירה טבלה. קריאה בלבד',
    reportExport: 'אותו דוח כקובץ Excel (תאים שמתחילים ב-= נשמרים כטקסט — לא נוסחאות)',
    productAccounts: 'כל החשבונות של מוצר אצל כל הלקוחות עם השדות שלהם (סיסמאות ראשוניות לא נשמרות ולא מוצגות)',
    aggregation: 'שורות החשבונית של חודש: לקוח, ח.פ, מוצר, ימים לחיוב, עלות ומחיר. החודש הנוכחי מתעדכן לכל היותר פעם בשעה',
    invoicesExport: 'כל שורות החשבוניות של התקופה ל-Excel',
    preview: 'טיוטת החשבונית של החודש הנוכחי — C-Data מעדכנת אותה בימי שישי, הסכומים עוד ישתנו',
    reconcile: 'השוואה בין מה שקנינו ב-C-Data לבין מה שיש ב-tenant של Microsoft 365 ומה שמוקצה למשתמשים. כל מנוי ב-C-Data מזוהה במנויי ה-tenant לפי המוצר ויום הרכישה (או הכמות, כשרק מנוי אחד מתאים)',
    operationsLog: 'כל שינוי שנשלח ל-C-Data מהפורטל: מי, מתי, למה, מה נשלח ומה חזר',
    requestsLog: 'כל קריאה של הפורטל ל-C-Data (שם השיטה, זמן, גודל, תוצאה) — בלי תוכן. 30 ימים אחרונים',
    activity: 'כל מה שנעשה במודול ומי עשה: צפייה במסכים, קריאות מ-C-Data, תצוגות מקדימות, שינויים, ייצוא, הגדרות, שיוכים, בדיקת שינויים — וגם מה שהמערכת עשתה בעצמה (סנכרון, מיילים). כולל ניסיונות שנדחו',
    changes: 'מה השתנה בחשבון C-Data בין קריאה לקריאה (כמויות, חידושים, מנויים חדשים / שהוסרו, מחירים, פרטי לקוחות, אשראי) ומאיפה: מהפורטל, אוטומטי, או לא מהפורטל — שינוי שמישהו עשה באתר של C-Data',
    review: 'מסמן שבדקתם את השינוי: הוא יורד מהפעמון ומהסקירה ונשאר בהיסטוריה עם השם שלכם וההערה. לא משנה דבר ב-C-Data',
    unused: 'רישיונות שנקנו דרך C-Data ולא מוקצים לאף משתמש ב-Microsoft 365, אצל חברות ששויכו ללקוח C-Data ושיש להן חיבור Microsoft 365. «בחודש» — המחיר ללקוח × מה שאפשר להוריד',
    reduce: 'מתי אפשר להקטין את הכמות ב-C-Data: בחלון הביטול (7 ימים מהרכישה / ההגדלה) — מיד ועם החזר; אחרי זה — רק בחידוש, דרך «הגדרות חידוש» במנוי',
};

export const OP_HELP: Record<string, string> = {
    quantity: HELP.quantity, end_action: HELP.endAction, update_fields: HELP.updateFields, renew_config: HELP.renewConfig, renew_reset: HELP.renewReset,
    custom_action: HELP.customAction, upgrade: HELP.upgrade, terminate: HELP.terminate, retry: HELP.retry, purchase: HELP.purchase,
    customer_create: HELP.customerCreate, customer_update: HELP.customerUpdate, department_create: HELP.departmentCreate, department_update: HELP.departmentCreate,
    user_create: HELP.userCreate, user_update: HELP.userCreate, account_terminate: HELP.accountTerminate, credit_limit: HELP.creditLimit,
    credit_approve: HELP.creditApprove, credit_decline: HELP.creditDecline, special_deal_set: HELP.specialDeal, special_deal_delete: HELP.specialDealDelete,
    marketplace_create: HELP.marketplaceCreate, marketplace_delete: HELP.marketplaceDelete, marketplace_add: HELP.marketplaceAdd,
    marketplace_remove: HELP.marketplaceRemove, marketplace_prices: HELP.marketplacePrices, marketplace_terms: HELP.marketplaceTerms,
    roles_users: HELP.roles, reseller_update: HELP.resellerUpdate, reseller_create: HELP.resellerCreate,
};

/** what the signed-in user may do in C-Data (the backend checks the same again on every call) */
export const useCdPerms = () => {
    const { user } = useAuth();
    return {
        view: checkPermission(user, 'cdata.view', 'read'),
        orders: checkPermission(user, 'cdata.orders', 'write'),
        customers: checkPermission(user, 'cdata.customers', 'write'),
        admin: checkPermission(user, 'cdata.admin', 'write'),
        settings: checkPermission(user, 'cdata.settings', 'read'),
        settingsWrite: checkPermission(user, 'cdata.settings', 'write'),
    };
};
export type CdPerms = ReturnType<typeof useCdPerms>;

/** a value of a C-Data object as text (numbers, booleans, dates, lists) */
export const show = (v: unknown): string => {
    if (v === null || v === undefined || v === '') return '—';
    if (typeof v === 'boolean') return v ? 'כן' : 'לא';
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v)) return new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' });
    if (Array.isArray(v)) return v.map(show).join(', ');
    if (typeof v === 'object') return JSON.stringify(v);
    return String(v);
};

/** the name of a custom-action field without its prefix: «_CA_CHANGESTATUS_Setstatusto» → «Setstatusto» */
export const fieldKey = (name: string) => name.replace(/^_CA_[A-Z0-9]+_/, '');

/* ---------- C-Data form fields (DisplayType: Mandatory / Optional / ReadOnly / Hidden) ---------- */

export const fieldOptions = (f: CdField) => f.EnumMembers?.length ? f.EnumMembers : f.AllowedValues || [];
export const isHidden = (f: CdField) => f.DisplayType === 'Hidden';
export const isReadOnly = (f: CdField) => f.DisplayType === 'ReadOnly';
export const isRequired = (f: CdField) => f.DisplayType === 'Mandatory';
/** the starting value of a field (its value / default; checkboxes are booleans) */
export const initialValue = (f: CdField): unknown => {
    const v = f.Value !== undefined && f.Value !== null ? f.Value : f.DefaultValue;
    if (f.DisplayTemplate === 'Checkbox' || f.Type === 'boolean') return String(v).toLowerCase() === 'true';
    if (f.IsList) return Array.isArray(v) ? v : [];
    return v ?? '';
};
/** C-Data validators look like «/…/i» or a bare pattern */
export const fieldError = (f: CdField, v: unknown): string | null => {
    if (isHidden(f) || isReadOnly(f)) return null;
    const empty = v === '' || v === null || v === undefined || (Array.isArray(v) && !v.length);
    if (isRequired(f) && empty && f.DisplayTemplate !== 'Checkbox') return 'שדה חובה';
    if (!empty && f.Validator && typeof v === 'string') {
        try {
            const m = /^\/(.*)\/([a-z]*)$/s.exec(f.Validator);
            const re = m ? new RegExp(m[1], m[2]) : new RegExp(`^(?:${f.Validator})$`);
            if (!re.test(v)) return 'הערך לא בפורמט ש-C-Data מקבלת';
        } catch { /* a validator our browser cannot read — C-Data checks it anyway */ }
    }
    if (!empty && (f.MinValue !== undefined || f.MaxValue !== undefined)) {
        const n = Number(v);
        if (Number.isNaN(n) || (f.MinValue !== undefined && n < f.MinValue) || (f.MaxValue !== undefined && n > f.MaxValue)) return `בין ${f.MinValue ?? ''} ל-${f.MaxValue ?? ''}`;
    }
    return null;
};

export const startValues = (fields: CdField[]) => Object.fromEntries(fields.filter(f => !isHidden(f)).map(f => [f.Name, initialValue(f)]));
/** what is sent: the editable fields only (read-only texts never go back to C-Data) */
export const sendValues = (fields: CdField[], values: Record<string, unknown>) =>
    Object.fromEntries(fields.filter(f => !isHidden(f) && !isReadOnly(f) && values[f.Name] !== undefined && values[f.Name] !== '').map(f => [f.Name, values[f.Name]]));
export const formErrors = (fields: CdField[], values: Record<string, unknown>) => fields.map(f => fieldError(f, values[f.Name])).filter(Boolean).length;

/* ---------- our own forms (cards of a customer / reseller / department / user — keys as C-Data names them) ---------- */

export interface SimpleField { key: string; label: string; help?: string; required?: boolean; type?: 'text' | 'email' | 'number' | 'bool'; ltr?: boolean; wide?: boolean }

export const COMPANY_FIELDS: SimpleField[] = [
    { key: 'CompanyName', label: 'שם החברה', required: true, wide: true },
    { key: 'VATID', label: 'ח.פ / מספר עוסק', ltr: true, help: 'מופיע בחשבוניות של C-Data' },
    { key: 'CustomerId', label: 'מספר לקוח אצלנו', ltr: true, help: 'מספר פנימי שלנו (למשל מספר הלקוח ב-Priority) — לזיהוי בחשבוניות ובדוחות' },
    { key: 'Email', label: 'אימייל', type: 'email', ltr: true },
    { key: 'TechnicalEmail', label: 'אימייל טכני', type: 'email', ltr: true, help: 'לאן C-Data שולחת הודעות טכניות על המנויים' },
    { key: 'ContactPerson', label: 'איש קשר' },
    { key: 'ContactPhone', label: 'טלפון', ltr: true },
    { key: 'TechnicalContact', label: 'איש קשר טכני' },
    { key: 'Address', label: 'כתובת', wide: true },
    { key: 'City', label: 'עיר' },
    { key: 'Zip', label: 'מיקוד', ltr: true },
    { key: 'Country', label: 'מדינה' },
    { key: 'Domain', label: 'דומיינים', ltr: true, help: 'מופרדים בפסיקים' },
    { key: 'ReferenceNumber', label: 'מספר הפניה', ltr: true },
    { key: 'PurchaseOrderNumber', label: 'מספר הזמנה (PO)', ltr: true },
    { key: 'ContractId', label: 'מספר חוזה', ltr: true },
    { key: 'Industry', label: 'תחום' },
    { key: 'Language', label: 'שפה', ltr: true },
];
export const DEPARTMENT_FIELDS: SimpleField[] = [
    { key: 'DepartmentName', label: 'שם המחלקה', required: true, wide: true },
    { key: 'VATID', label: 'ח.פ', ltr: true }, { key: 'Email', label: 'אימייל', type: 'email', ltr: true }, { key: 'Phone', label: 'טלפון', ltr: true },
    { key: 'Address', label: 'כתובת', wide: true }, { key: 'City', label: 'עיר' }, { key: 'Zip', label: 'מיקוד', ltr: true }, { key: 'Country', label: 'מדינה' },
    { key: 'PurchaseOrderNumber', label: 'מספר הזמנה (PO)', ltr: true }, { key: 'ContractId', label: 'מספר חוזה', ltr: true },
];
export const USER_FIELDS: SimpleField[] = [
    { key: 'FirstName', label: 'שם פרטי', required: true }, { key: 'LastName', label: 'שם משפחה', required: true },
    { key: 'Email', label: 'אימייל', type: 'email', required: true, ltr: true },
    { key: 'Username', label: 'שם משתמש', ltr: true, help: 'ריק = האימייל' },
];
