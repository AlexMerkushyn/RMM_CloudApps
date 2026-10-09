/** Shared helpers of «בוט טכנאים» (docs/WA_RELAY.md). */
import type { WrStatus } from '../../types/waRelay';

export const WR_STATUS_COLOR: Record<WrStatus, 'default' | 'primary' | 'secondary' | 'success' | 'warning' | 'error' | 'info'> = {
    menu: 'info', choosing: 'info', waiting_tech: 'warning', collecting: 'primary', open: 'success', closed: 'default',
    cancelled: 'default', declined: 'secondary', no_answer: 'secondary', expired: 'default', error: 'error',
};
export const WR_ACTIVE: WrStatus[] = ['menu', 'choosing', 'waiting_tech', 'collecting', 'open'];

export const WR_KIND: Record<string, string> = {
    session: 'פנייה חדשה', service: 'בחירת שירות', tech_chosen: 'בחירת טכנאי', tech_busy: 'הטכנאי עסוק', consent: 'הטכנאי אישר',
    declined: 'הטכנאי סירב', status: 'שינוי סטטוס', photos_sent: 'העברת התמונות', 'relay:text': 'הועבר', 'relay:photo': 'תמונה הועברה',
    'relay:image': 'תמונה הועברה', 'relay:document': 'מסמך הועבר', download: 'הורדת קובץ', internal: 'תקלה פנימית', delivery: 'מסירה',
    no_channel: 'אין ערוץ פתוח', tech_unavailable: 'טכנאי: לא זמין', tech_available: 'טכנאי: זמין', portal_close: 'נסגר מהפורטל',
    test_send: 'הודעת בדיקה', test_template: 'בדיקת תבנית',
};
export const wrKindLabel = (kind: string, labels: Record<string, string> = {}) => {
    if (kind.startsWith('message:')) return labels[kind.slice(8)] || kind.slice(8);
    if (kind.startsWith('template:')) return `תבנית Meta: ${labels[kind.slice(9)] || kind.slice(9)}`;
    if (kind.startsWith('skip:')) return `לא נשלח: ${labels[kind.slice(5)] || kind.slice(5)}`;
    return WR_KIND[kind] || kind;
};
export const CLOSE_REASON: Record<string, string> = {
    client: 'הלקוח סגר', tech: 'הטכנאי סגר', tech_inactive: 'הטכנאי סגר אחרי שאלת חוסר פעילות', auto: 'נסגר אוטומטית', portal: 'נסגר מהפורטל',
    tech_declined: 'הטכנאי סירב', no_answer: 'הטכנאי לא ענה', no_choice: 'לא נבחר שירות / טכנאי', no_techs: 'אין טכנאים זמינים',
    tech_unreachable: 'לא ניתן לפנות לטכנאי', simulator_reset: 'איפוס סימולטור', test: 'בדיקה',
};
