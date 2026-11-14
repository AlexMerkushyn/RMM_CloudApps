/** Money formatting and the Hebrew explanation of every Acronis metric — shared by «חיוב ושימוש» (components in acrFinUi.tsx). */
import type { AcrMetricSku } from '../../types/acronis';

export const usd = (v?: number | null) => (v == null ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
export const price = (v?: number | null) => (v == null ? '—' : `${v < 0 ? '-' : ''}$${Math.abs(v).toLocaleString('en-US', { maximumFractionDigits: 4 })}`);
export const qty = (v?: number | null) => (v == null ? '—' : v.toLocaleString('en-US', { maximumFractionDigits: 2 }));
export const pct = (v?: number | null) => (v == null ? '—' : `${v.toLocaleString('en-US', { maximumFractionDigits: 1 })}%`);

/** How the money is computed — the same words wherever an amount is shown (docs/acronis/FINANCE.md) */
export const COST_RULE = 'כמו בחשבונית של Acronis: שורה לכל לקוח קצה ולכל SKU — הכמות (2 ספרות אחרי הנקודה) × המחיר, מעוגל לסנט. אצל שותף זה סכום השורות של הלקוחות שלו.';
export const SALE_RULE = 'כמו בדוח ה-Billing של Acronis: שורה לכל SKU — הכמות × המחיר ללקוח, מעוגל לסנט. שותף מחויב כשורה אחת, על הכמות הכוללת שלו.';

/** What an Acronis metric is, in Hebrew. The billing state itself comes from the server (the metric's SKUs and prices). */
export const metricText = (metric: string): string => {
    const cloud = metric.match(/^Cloud Storage(?: \(.+\))? used - (.+)$/);
    if (cloud) {
        const part = cloud[1];
        if (part === 'Class 2') return 'אחסון הגיבויים בענן שעליו Acronis מחייב: כל האחסון במיקום פחות Class 1. המחיר ל-GB תלוי במודל — Per workload, Per gigabyte או Solution-based.';
        if (part === 'Class 1') return 'נתוני Microsoft 365 / Google Workspace של ה-seats המוגנים. כלול במחיר ה-seat — לא מחויב בנפרד.';
        if (part === 'Total') return 'כל האחסון בענן במיקום הזה (Class 1 + Class 2). מספר לתצוגה: החיוב נעשה לפי Class 2.';
        if (part.startsWith('Total (Controlled')) return 'האחסון שנספר מול המכסה (Quota) של הלקוח. מידע בלבד.';
        if (part === 'Immutable') return 'החלק של האחסון שנשמר כ-Immutable (גיבויים שנמחקו ונשמרים עד סוף תקופת השמירה). כבר כלול ב-Total וב-Class 2 — לא מחויב בנפרד.';
        return `פילוח של האחסון בענן: ${part}. כבר כלול ב-Total — מידע בלבד.`;
    }
    if (/^Local Storage Per gigabyte$/i.test(metric)) return 'האחסון המקומי של לקוחות במודל Per gigabyte — מחויב לפי GB.';
    if (/^Local Storage Per (workload|gigabyte)( edition)?$/i.test(metric)) return 'האחסון המקומי לפי המודל של הלקוח. מידע בלבד: במודל Per workload האחסון המקומי בחינם, ובמודל Per gigabyte החיוב הוא דרך «Local Storage Per gigabyte».';
    if (/^Local Storage/.test(metric)) return 'אחסון מקומי — אצל הלקוח או אצלנו, לא בענן של Acronis. במודל Per workload אין עליו חיוב; במודל Per gigabyte הוא מחויב דרך המדד «Local Storage Per gigabyte».';
    if (/^(Servers|VMs|Workstations|NAS|Mobile devices|Hosting servers) protected$/.test(metric)) return 'מספר המכונות שיש להן תוכנית הגנה. במודל Per workload כל מכונה מחויבת; במודל Per gigabyte המכונות לא מחויבות — משלמים על האחסון.';
    if (/^Microsoft 365 Seats protected \(/.test(metric)) return 'Seats של Microsoft 365 מוגנים, עם אחסון ללא הגבלה בענן של Acronis — מחויב לפי seat.';
    if (/^Microsoft 365 Seats protected$/.test(metric)) return 'מספר ה-seats המוגנים בסך הכול. מידע בלבד: החיוב הוא דרך המדד שכולל את סוג האחסון, «Microsoft 365 Seats protected (Acronis Storage …)».';
    if (/^Microsoft 365 Shared seats/.test(metric)) return 'תיבות משותפות של Microsoft 365. יש להן SKU אבל Acronis לא גובה עליהן.';
    if (/^Microsoft 365 Teams/.test(metric)) return 'Teams מוגנים. יש להם SKU אבל Acronis לא גובה עליהם.';
    if (/^Email and Collaboration Security/.test(metric)) return 'תיבות דואר מוגנות ב-Email Security — מחויב לפי תיבה.';
    if (/^Users$|File Sync & Share users/.test(metric)) return 'משתמשי File Sync & Share — מחויב לפי משתמש.';
    if (/^Disaster Recovery storage/.test(metric)) return 'אחסון Disaster Recovery — מחויב לפי GB.';
    if (/^Disaster Recovery compute points|^Assigned compute points/.test(metric)) return 'נקודות חישוב (compute points) של שרתי ה-Disaster Recovery — מחויב לפי נקודה (המדד «Disaster Recovery compute points»).';
    if (/^Disaster Recovery cloud servers/.test(metric)) return 'מספר שרתי הענן של Disaster Recovery. יש לו SKU אבל Acronis לא גובה עליו — החיוב לפי compute points ואחסון.';
    if (/^Backup and Disaster Recovery - .+\(/.test(metric)) return 'חבילת BDR (Solution-based): מחיר קבוע למכונה, כולל מכסת אחסון בענן.';
    if (/^Backup and Disaster Recovery/.test(metric)) return 'מספר המכונות בחבילת BDR בסך הכול. מידע בלבד: החיוב דרך המדד שכולל את סוג האחסון.';
    if (/^Endpoints protected with EDR/.test(metric)) return 'תחנות עם EDR (Advanced Security + EDR) — מחויב לפי תחנה.';
    if (/^RMM/.test(metric)) return 'תחנות עם RMM (ניהול מרחוק) — מחויב לפי תחנה.';
    if (/^Security Awareness Training/.test(metric)) return 'משתמשים רשומים להדרכת אבטחה — מחויב לפי משתמש.';
    if (/^Advanced Security/.test(metric)) return 'ספירה של חבילת Advanced Security. מידע בלבד בדוח הזה.';
    if (/^Number of /.test(metric)) return 'ספירה של לקוחות / שותפים. מידע בלבד.';
    return 'מדד מדוח השימוש של Acronis.';
};

export type BillState = 'billed' | 'free' | 'info';
/** billed = a SKU with a price; free = a SKU Acronis does not charge for; info = no SKU at all */
export const billState = (skus?: AcrMetricSku[] | null): BillState => (!skus?.length ? 'info' : skus.some(s => s.price != null) ? 'billed' : 'free');

export const MODEL: Record<string, string> = { WL: 'Per workload', GB: 'Per gigabyte', mixed: 'מעורב', solution: 'Solution-based', bundle: 'חבילה', other: '—' };
