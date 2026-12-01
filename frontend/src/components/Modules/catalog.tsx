/**
 * Every module of «ניהול» → «מודולים ואינטגרציות» (docs/MODULES_HUB.md): what it is, what it needs, its setup wizard
 * (explanations + the real settings forms) and the tabs of its settings page. The state comes from the backend
 * (GET /system/modules/status, services/module_status.py); the switch is PATCH /system/modules/{key}.
 * A new module = an entry here + its key in routers/system.py (ModuleSettings / TOGGLE_KEYS) + COMPUTE in module_status.py.
 */
/* eslint-disable react-refresh/only-export-components -- a data module: module definitions whose texts are JSX */
import React from 'react';
import { Link } from 'react-router-dom';
import {
    Button, Paper, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from '@mui/material';
import {
    AccountTree as AdIcon, Email as SmtpIcon, Hub as PriorityIcon, ConfirmationNumber as TicketIcon, FolderShared as PortfolioIcon, ForwardToInbox as MailIcon, Language as DomainIcon,
    MenuBook as KmsIcon, Folder as DocsIcon, Microsoft as MsIcon, Shield as AcronisIcon, Sync as SyncIcon, WhatsApp as WaIcon, Engineering as TechIcon, Security as FwIcon, Computer as PcIcon,
    CardMembership as LicenceIcon, Phone as PhoneIcon, SupportAgent as VoiceIcon,
} from '@mui/icons-material';
import M2pSettingsTab from '../Mail2Priority/M2pSettingsTab';
import { WaSettingsTab } from '../WhatsApp/WaSettingsTab';
import { WrSettingsTab } from '../WaRelay/WrSettingsTab';
import { FwSettingsPanel } from '../Firewall/FwSettingsPanel';
import { ScSettingsPanel } from '../ScreenConnect/ScSettings';
import { ScGroups } from '../ScreenConnect/ScGroups';
import { TpSettingsPanel } from '../Telephony/TpSettings';
import { TpMonitorPanel } from '../Telephony/TpMonitor';
import { TpCertCard } from '../Telephony/TpCert';
import { VaSettingsPanel } from '../VoiceAi/VaSettings';
import { SvcSlaPanel } from '../ServiceCalls/SvcSla';
import { SvcHealthPanel } from '../ServiceCalls/SvcHealth';
import { SvcCalendarPanel, SvcDutyPanel, SvcRulesPanel, SvcStatusMapPanel, SvcSyncPanel, SvcTechniciansPanel, SvcTemplatesPanel, SvcTasksPanel, SvcChecklistsPanel, SvcActionsPanel, SvcAutoRulesPanel, SvcOptionsPanel, SvcUrgencyPanel, SvcWaitPanel } from '../ServiceCalls/SvcSettings';
import { CdRequestsLog, CdSettingsPanel, CdWritesSwitch } from '../Cdata/CdSettings';
import { M365SettingsTab } from '../M365/M365Settings';
import { ConnectionTab, SyncPanel } from '../Acronis/AcrSettings';
import DomainSettingsDialog from '../Domains/DomainSettingsDialog';
import RecipientsDialog from '../Domains/RecipientsDialog';
import IntegrationsDialog from '../Domains/IntegrationsDialog';
import { PrioritySyncSection } from '../Admin/PrioritySyncSection';
import { Lead, Steps, Tip } from './guide';
import { HostingIpNotice } from './HostingIpNotice';
import { AdCompanies, Info, M365Redirect, PortfolioParts, WaWebhook } from './ModuleParts';
import { PriorityConnectionForm } from './PriorityConnection';

export type ModuleGroup = 'shared' | 'priority' | 'cloud' | 'work';
export const GROUPS: { key: ModuleGroup; title: string; hint: string }[] = [
    { key: 'shared', title: 'חיבורים משותפים', hint: 'הגדרות שכמה מודולים משתמשים בהן — מגדירים פעם אחת, במקום אחד' },
    { key: 'priority', title: 'Priority — קריאות ואנשי קשר', hint: 'פתיחת קריאות שירות וסנכרון נתונים עם Priority' },
    { key: 'cloud', title: 'ענן, גיבוי ותשתית', hint: 'חיבור לשירותי הענן של הלקוחות ושלנו — קריאה, ושינויים רק באישור ידני' },
    { key: 'work', title: 'כלי עבודה בפורטל', hint: 'חלקים של הפורטל עצמו' },
];

export interface Ctx { canWrite: boolean; noop: () => void }
export interface WizardStep { title: string; render: (ctx: Ctx) => React.ReactNode }
export interface ModuleTab { key: string; label: string; render: (ctx: Ctx) => React.ReactNode }

export interface ModuleDef {
    key: string;                     // = the switch in module_settings (and /admin/modules/<key>)
    title: string;
    group: ModuleGroup;
    short: string;                   // one line on the card
    about: string[];                 // what it does (the wizard's first step and the page)
    prepare: string[];               // what to have ready
    minutes?: number;                // about how long the setup takes
    offEffects: string[];            // what turning it off does
    icon: React.ReactElement;
    color: string;
    open?: string;                   // the module's own page
    settings: string;                // permission key to read / write its settings
    wizard?: WizardStep[];           // undefined: switching on is immediate
    tabs: ModuleTab[];
    shared?: boolean;                // a shared connection: no switch, used by several modules
    fixed?: boolean;                 // always there (security settings): no switch, no chip
    page?: string;                   // its settings live on another «ניהול» page (the system mail server)
}

/* ---------------- the modules ---------------- */

const m2p: ModuleDef = {
    key: 'mail2priority', title: 'Mail2Priority', group: 'priority', icon: <MailIcon />, color: '#1976d2', open: '/mail2priority', settings: 'mail2priority.settings',
    short: 'מיילים לתיבת התמיכה הופכים לקריאות שירות ב-Priority',
    about: ['קורא את תיבת הדואר של התמיכה (IMAP) כל כמה שניות', 'מזהה את הלקוח לפי כתובת השולח ופותח קריאת שירות ב-Priority, או מוסיף תגובה לקריאה קיימת',
        'שולח מענה אוטומטי ללקוח (אופציונלי)', 'משתמש בחיבור המשותף ל-Priority'],
    prepare: ['חיבור ל-Priority — משותף; אם עוד לא הוגדר, מגדירים אותו באשף', 'תיבת דואר של התמיכה: שרת IMAP, כתובת וסיסמה (ב-Microsoft 365 / Gmail — סיסמת אפליקציה)'],
    minutes: 10,
    offEffects: ['הסריקה של תיבת הדואר נעצרת — מיילים חדשים לא יהפכו לקריאות', 'המודול נעלם מהתפריט של כולם', 'החיבור המשותף ל-Priority נשאר — WhatsApp וסנכרון העובדים ממשיכים לעבוד', 'ההגדרות והיומן נשמרים'],
    wizard: [
        { title: 'חיבור ל-Priority (משותף)', render: () => <>
            <Tip>החיבור ל-Priority משותף ל-Mail2Priority, WhatsApp וסנכרון העובדים. אם כבר הוגדר — רק בודקים ועוברים לשלב הבא.</Tip>
            <PriorityConnectionForm />
        </> },
        { title: 'תיבת הדואר', render: () => <>
            <Lead>המיילים נקראים מתיבת התמיכה ב-IMAP. אחרי טיפול המייל מועבר לתיקייה, כך שלא יטופל פעמיים.</Lead>
            <Steps items={[
                { t: 'שרת IMAP ופורט: Microsoft 365 — outlook.office365.com ‏993; Gmail — imap.gmail.com ‏993.' },
                { t: 'הכתובת של תיבת התמיכה והסיסמה.', d: 'עם אימות דו-שלבי צריך «סיסמת אפליקציה» (App password) במקום הסיסמה הרגילה.' },
                { t: 'תיקייה: בדרך כלל INBOX. «סרוק החל מ» — כדי לא לפתוח קריאות על מיילים ישנים.' },
            ]} />
        </> },
        { title: 'הזנת הפרטים ובדיקה', render: ({ canWrite, noop }) => <>
            <Tip>מלאו את פרטי תיבת הדואר, «בדוק תיבת דואר» ושמרו. אפשר להשאיר את המענה האוטומטי לאחר כך.</Tip>
            <M2pSettingsTab canWrite={canWrite} onModeChange={noop} />
        </> },
        { title: 'מצב MOCK', render: () => <>
            <Lead>מודול חדש מתחיל במצב MOCK: הוא קורא מיילים ומראה ביומן מה היה עושה, אבל לא פותח קריאות אמיתיות ב-Priority.</Lead>
            <Steps items={['השאירו MOCK יום אחד ובדקו ביומן של Mail2Priority שהלקוחות מזוהים נכון.', 'כשהכול תקין — עברו ל-LIVE ב«חיבורים משותפים» ← «חיבור ל-Priority».']} />
            <Tip severity="warning">ב-LIVE כל מייל שמזוהה פותח קריאה אמיתית ב-Priority.</Tip>
        </> },
    ],
    tabs: [{ key: 'settings', label: 'הגדרות', render: ({ canWrite, noop }) => <M2pSettingsTab canWrite={canWrite} onModeChange={noop} /> }],
};

const wa: ModuleDef = {
    key: 'whatsapp', title: 'WhatsApp', group: 'priority', icon: <WaIcon />, color: '#25d366', open: '/whatsapp', settings: 'whatsapp.settings',
    short: 'בוט שפותח קריאות שירות ב-Priority מהודעות WhatsApp',
    about: ['לקוח שולח הודעה למספר של התמיכה, הבוט מזהה אותו לפי הטלפון ואוסף את פרטי התקלה', 'פותח קריאת שירות ב-Priority עם הטקסט והקבצים', 'תסריט, הודעות ומגבלות — הכול ניתן לעריכה', 'סימולטור לבדיקה בלי מספר אמיתי'],
    prepare: ['ספק: Meta (WhatsApp Business Cloud API — רשמי) או Green-API (חיבור מהיר עם QR)', 'ב-Meta: אפליקציה ב-Meta for Developers, טוקן קבוע, Phone number ID ו-App secret', 'חיבור ל-Priority — המשותף (חיבורים משותפים) או נפרד'],
    minutes: 20,
    offEffects: ['הבוט מפסיק לענות ולא נפתחות קריאות מ-WhatsApp', 'המודול נעלם מהתפריט', 'השיחות, היומן וההגדרות נשמרים'],
    wizard: [
        { title: 'בחירת ספק', render: () => <>
            <Lead>יש שתי דרכים לחבר מספר WhatsApp:</Lead>
            <Table size="small" sx={{ mb: 2 }}>
                <TableHead><TableRow><TableCell /><TableCell>Meta Cloud API</TableCell><TableCell>Green-API</TableCell></TableRow></TableHead>
                <TableBody>
                    <TableRow><TableCell>מה זה</TableCell><TableCell>הדרך הרשמית של WhatsApp Business</TableCell><TableCell>שירות צד שלישי שמחבר מספר קיים</TableCell></TableRow>
                    <TableRow><TableCell>הקמה</TableCell><TableCell>אפליקציה ב-Meta, אימות עסק</TableCell><TableCell>סריקת QR מהטלפון — כמה דקות</TableCell></TableRow>
                    <TableRow><TableCell>כתובת ציבורית</TableCell><TableCell>נדרשת (Webhook ב-HTTPS)</TableCell><TableCell>לא חובה (Polling)</TableCell></TableRow>
                    <TableRow><TableCell>מתאים ל</TableCell><TableCell>שימוש קבוע בייצור</TableCell><TableCell>התחלה מהירה / בדיקה</TableCell></TableRow>
                </TableBody>
            </Table>
            <Tip>אפשר להתחיל ב«סימולטור» בלי ספק בכלל ולבדוק את התסריט — אבל אז הבוט לא עונה ללקוחות אמיתיים.</Tip>
        </> },
        { title: 'Meta — שלב אחר שלב', render: () => <>
            <Steps items={[
                { t: 'ב-developers.facebook.com צרו אפליקציה מסוג Business והוסיפו את המוצר WhatsApp.' },
                { t: 'ב-Business Settings צרו System User, תנו לו את האפליקציה וצרו טוקן קבוע עם whatsapp_business_messaging.' },
                { t: 'מ-WhatsApp ← API Setup העתיקו את Phone number ID ואת WhatsApp Business Account ID.' },
                { t: 'מ-App settings ← Basic העתיקו את App secret.' },
                { t: 'ב-WhatsApp ← Configuration ← Webhook הדביקו את הכתובת וה-Verify token מלמטה והירשמו לשדה messages.', d: 'הכתובת וה-token מופיעים אחרי בחירת Meta ושמירה בשלב הבא; אפשר לחזור לכאן.' },
            ]} />
            <WaWebhook />
            <Tip severity="warning">Meta דורשת HTTPS עם תעודה תקפה; פורט שאינו 443 עלול להידחות. אם יש חומת אש — אפשרו את הרשת של Meta (AS32934).</Tip>
            <Typography variant="body2" color="text.secondary">עם Green-API מדלגים על השלב הזה.</Typography>
        </> },
        { title: 'Green-API — שלב אחר שלב', render: () => <>
            <Steps items={[
                { t: 'ב-green-api.com צרו Instance.' },
                { t: 'בסריקת QR מהטלפון של המספר העסקי חברו את ה-Instance (WhatsApp ← מכשירים מקושרים).' },
                { t: 'העתיקו apiUrl, idInstance ו-apiTokenInstance.' },
                { t: 'אופן קבלה: Polling — לא צריך כתובת ציבורית. Webhook — מהיר יותר, צריך כתובת ציבורית.' },
            ]} />
            <Typography variant="body2" color="text.secondary">עם Meta מדלגים על השלב הזה.</Typography>
        </> },
        { title: 'הזנת הפרטים ובדיקה', render: ({ canWrite }) => <>
            <Tip>בחרו ספק, מלאו את הפרטים, «בדיקת חיבור» ושמרו. בסוף הפעילו את המתג «פעיל» בראש ההגדרות. מומלץ להשאיר את Priority במצב MOCK עד שבדקתם שיחה אחת.</Tip>
            <WaSettingsTab canWrite={canWrite} />
        </> },
    ],
    tabs: [{ key: 'settings', label: 'הגדרות', render: ({ canWrite }) => <WaSettingsTab canWrite={canWrite} /> }],
};

const waRelay: ModuleDef = {
    key: 'wa_relay', title: 'בוט טכנאים', group: 'work', icon: <TechIcon />, color: '#1565c0', open: '/wa-relay', settings: 'wa_relay.settings',
    short: 'לקוחות שולחים תמונות לטכנאי דרך WhatsApp — המספר של הטכנאי נשאר מוסתר',
    about: ['הלקוח כותב למספר של הבוט, בוחר שירות וטכנאי (כפתורים)', 'הטכנאי מקבל בקשה «לפתוח ערוץ?» — רק אחרי «כן» הלקוח שולח תמונות', 'הבוט מעביר תמונות והודעות בשני הכיוונים; הטכנאי והלקוח לא רואים את המספרים האישיים', 'אין פעילות — הטכנאי נשאל אם לסגור; כל ההודעות, הזמנים והמילים ניתנים לעריכה'],
    prepare: ['מספר WhatsApp נוסף ב-Meta (נפרד מבוט הקריאות) — אפשר באותו חשבון ובאותה אפליקציה', 'לכל טכנאי — משתמש בפורטל ומספר WhatsApp אישי', 'תבנית מאושרת ב-Meta לבקשה הראשונה לטכנאי (אם לא כתב לבוט 24 שעות)'],
    minutes: 30,
    offEffects: ['הבוט מפסיק לענות ולהעביר הודעות', 'המודול נעלם מהתפריט', 'הפניות, היומן, הטכנאים וההגדרות נשמרים'],
    wizard: [
        { title: 'מספר נפרד ב-Meta', render: () => <>
            <Lead>לבוט הטכנאים צריך מספר WhatsApp משלו. הכי פשוט — להוסיף אותו לאותו חשבון WhatsApp Business ולאותה אפליקציה של בוט הקריאות:</Lead>
            <Steps items={[
                { t: 'ב-WhatsApp Manager ← Phone numbers הוסיפו מספר ואמתו אותו (SMS / שיחה).' },
                { t: 'ב-Meta for Developers ← WhatsApp ← API Setup בחרו את המספר החדש והעתיקו את ה-Phone number ID שלו.' },
                { t: 'אם האפליקציה שונה מזו של בוט הקריאות — צרו לה webhook עם הכתובת מההגדרות (שלב 4) והירשמו לשדה messages.' },
            ]} />
            <Tip>אותה אפליקציה: ל-Meta יש webhook אחד לכל אפליקציה — הפורטל מזהה את המספר ומעביר כל הודעה לבוט הנכון.</Tip>
        </> },
        { title: 'תבנית לבקשה לטכנאי', render: () => <>
            <Lead>WhatsApp לא מאפשר לבוט לכתוב ראשון למי שלא כתב לו ב-24 השעות האחרונות — אלא בתבנית מאושרת.</Lead>
            <Steps items={[
                { t: 'WhatsApp Manager ← Message templates ← Create: קטגוריה Utility, שפה עברית.' },
                { t: 'גוף לדוגמה: «לקוח/ה {{1}} מבקש/ת לשלוח לך תמונות. לפתוח ערוץ?»' },
                { t: 'הוסיפו שני כפתורי Quick reply: «כן» ו«לא» — בדיוק כמו המילים של הטכנאי בהגדרות.' },
                { t: 'אחרי האישור (בדרך כלל דקות) — הזינו את שם התבנית בהגדרות ← «תבנית Meta».' },
            ]} />
            <Tip severity="warning">בלי תבנית: טכנאי שלא כתב לבוט יממה לא יקבל את הבקשה. טיפ — כל טכנאי שולח לבוט «זמין» בתחילת יום העבודה.</Tip>
        </> },
        { title: 'טכנאים', render: ({ canWrite }) => <>
            <Lead>בחרו משתמשי פורטל, השם שהלקוח יראה על הכפתור והמספר האישי של כל טכנאי. המספר לא נשלח ללקוחות אף פעם.</Lead>
            <WrSettingsTab canWrite={canWrite} />
        </> },
        { title: 'חיבור ובדיקה', render: () => <>
            <Steps items={[
                { t: 'בהגדרות ← «חיבור»: Meta, ה-Phone number ID, ו«אותה אפליקציה» אם זה המקרה; «בדיקת חיבור» ושמירה.' },
                { t: 'בדקו את כל התהליך בלשונית «סימולטור» של בוט הטכנאים — לקוח וטכנאי זה לצד זה, בלי לשלוח לוואטסאפ.' },
                { t: 'שלחו «שליחת בדיקה ← התבנית» לטלפון שלכם, ואז הפעילו את המתג «הבוט עונה ללקוחות».' },
            ]} />
        </> },
    ],
    tabs: [{ key: 'settings', label: 'הגדרות וטכנאים', render: ({ canWrite }) => <WrSettingsTab canWrite={canWrite} /> }],
};

const firewall: ModuleDef = {
    key: 'firewall', title: 'פיירוולים (FortiGate)', group: 'cloud', icon: <FwIcon />, color: '#da291c', open: '/firewall', settings: 'firewall.settings',
    short: 'FortiGate של כל לקוח: דגם, קושחה, רישיונות, VPN, בדיקות אבטחה וגיבויי תצורה — ה-FortiGate מדווח בעצמו',
    about: ['ה-FortiGate שולח לפורטל בעצמו (Automation Stitch + Webhook, HTTPS יוצא בלבד) — הפורטל לא מתחבר לפיירוול ולא שומר אצלו סיסמה',
        'פעם ביום: דגם, קושחה, HA, עומס, רישיונות FortiGuard, מנהרות VPN, ממשקים, וגיבוי של התצורה',
        'בכל שינוי תצורה — גיבוי מיד; נשמרת גרסה רק כשמשהו השתנה, עם השוואה בין גרסאות',
        'בדיקות אבטחה של התצורה: ניהול פתוח מהאינטרנט, מנהלים בלי 2FA / Trusted hosts, מדיניות "הכול מותר", פורטים פתוחים'],
    prepare: ['גישת מנהל (super_admin) ל-CLI של ה-FortiGate — פעם אחת, להדבקת ההגדרות', 'FortiOS 7.0 ומעלה', 'ה-FortiGate צריך לצאת ב-HTTPS לכתובת הפורטל'],
    minutes: 5,
    offEffects: ['דיווחים מה-FortiGate נדחים', 'המודול נעלם מהתפריט ומ«תיק לקוח»', 'הנתונים והגיבויים נשמרים'],
    wizard: [
        { title: 'איך זה עובד', render: () => <>
            <Lead>בכל FortiGate מוסיפים אוטומציה מובנית של FortiOS: פעם ביום ובכל שינוי היא מריצה פקודות קריאה בלבד ושולחת את הפלט לפורטל.</Lead>
            <HostingIpNotice what="ה-FortiGate" sx={{ mb: 1.5 }} />
            <Steps items={[
                { t: 'בחברה (מודול «פיירוולים» ← «חברות», או «תיק לקוח» ← «פיירוול») לוחצים «חיבור FortiGate».', d: 'נוצר טוקן לחברה ובלוק הגדרות — מוצג פעם אחת.' },
                { t: 'מדביקים את הבלוק ב-CLI של ה-FortiGate (Dashboard ← CLI Console או SSH).' },
                { t: 'מריצים את פקודת הבדיקה מהחלון — ה-FortiGate מופיע בפורטל תוך שניות.' },
            ]} />
            <Tip>לבדיקה של מה שבאמת הגיע: «מה הגיע» בדף החברה מציג כל דיווח, גודלו והתוצאה.</Tip>
        </> },
        { title: 'גיבוי מלא (SFTP)', render: ({ canWrite }) => <>
            <Lead>גוף ה-webhook של FortiGate מוגבל לכ-16KB, לכן גיבוי מלא של התצורה עובר ב-SFTP למקלט בפורטל — בפורט שתאשרו.</Lead>
            <FwSettingsPanel canWrite={canWrite} />
        </> },
        { title: 'אבטחה', render: () => <>
            <HostingIpNotice what="ה-FortiGate" sx={{ mb: 1.5 }} />
            <Steps items={[
                { t: 'הפורטל לא פונה לפיירוול: ממשק הניהול נשאר סגור לאינטרנט.' },
                { t: 'הטוקן נשמר בפורטל רק כ-SHA-256; טוקן חדש מבטל את הקודם; אפשר לבטל בכל רגע.' },
                { t: 'גיבויי התצורה מכילים סודות — הם נשמרים מוצפנים, והורדה / השוואה רק בהרשאה «הורדת גיבויי תצורה» ונרשמות ביומן.' },
                { t: 'FortiGate של חברה אחת לא יכול להירשם בטוקן של חברה אחרת (מזוהה במספר הסידורי).' },
            ]} />
        </> },
    ],
    tabs: [
        { key: 'settings', label: 'הגדרות, גיבוי והסבר', render: ({ canWrite }) => <FwSettingsPanel canWrite={canWrite} /> },
        { key: 'companies', label: 'חיבור לקוחות', render: () => <>
            <Lead>החיבור נעשה לכל חברה בנפרד, מדף החברה.</Lead>
            <Button component={Link} to="/firewall/companies" variant="contained">לרשימת החברות</Button>
        </> },
    ],
};

const screenconnect: ModuleDef = {
    key: 'screenconnect', title: 'ScreenConnect — מחשבי הלקוחות', group: 'cloud', icon: <PcIcon />, color: '#ef6c00', open: '/screenconnect', settings: 'screenconnect.settings',
    short: 'כל המחשבים של הלקוחות מ-ScreenConnect: מערכת, חומרה, רשת, משתמשים ומצב חיבור — קריאה בלבד',
    about: ['הפורטל קורא מהשרת של ScreenConnect (on-premise) את כל המחשבים — גם אלה שלא מחוברים עכשיו',
        'לכל מחשב: שם, משתמש מחובר, מערכת הפעלה, מעבד, זיכרון, יצרן ודגם, מספר סידורי, IP פנימי וחיצוני, MAC, גרסת סוכן, חיבור אחרון',
        'קבוצה ב-ScreenConnect (CustomProperty1) משויכת לחברה — והמחשבים שלה מופיעים ב«תיק לקוח» ← «מחשבים»',
        'קריאה בלבד: הפורטל לא מריץ פקודות, לא פותח סשנים ולא משנה דבר ב-ScreenConnect. «התחברות» פותחת את ScreenConnect עצמו'],
    prepare: ['גישת מנהל ל-ScreenConnect — פעם אחת, להתקנת ההרחבה RESTful API Manager', 'הפורטל צריך להגיע לשרת ScreenConnect ב-HTTPS (ברשת הפנימית)'],
    minutes: 15,
    offEffects: ['הסנכרון נעצר', 'המודול נעלם מהתפריט ומ«תיק לקוח»', 'המחשבים, השיוכים וההגדרות נשמרים'],
    wizard: [
        { title: 'הרחבה ב-ScreenConnect', render: () => <>
            <Lead>הפורטל קורא מ-ScreenConnect דרך ההרחבה הרשמית RESTful API Manager (ConnectWise Labs). מתקינים אותה פעם אחת בשרת:</Lead>
            <Steps items={[
                { t: 'ב-ScreenConnect: Administration ← Extensions ← Browse Extension Marketplace ← RESTful API Manager ← Install.', d: 'מומלץ מחוץ לשעות העבודה ואחרי גיבוי.' },
                { t: 'מייצרים סוד אקראי ארוך — ב-PowerShell על השרת:', d: <code dir="ltr" style={{ display: 'block', textAlign: 'left', wordBreak: 'break-all' }}>{'$b = New-Object byte[] 48; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b)'}</code> },
                { t: 'Extensions ← RESTful API Manager ← Options ← Edit Settings: מדביקים את הסוד ב-RESTfulAuthenticationSecret, משאירים את RESTfulAllowedOrigin ריק, Save.' },
            ]} />
            <Tip severity="warning">הסוד של ההרחבה פותח ב-ScreenConnect גם פעולות כתיבה (פקודות על המחשבים). הפורטל משתמש רק בארבע שיטות קריאה וחוסם כל שיטה אחרת עוד לפני השליחה; הסוד נשמר מוצפן ולא מוצג. לא לשלוח אותו בצ׳אט או בדוא״ל.</Tip>
        </> },
        { title: 'חיבור ובדיקה', render: ({ canWrite }) => <>
            <Lead>כתובת השרת (השם שהתעודה שלו תקפה), הסוד, ובמידת הצורך הכתובת הפנימית. «בדיקת חיבור» שולחת קריאה אחת שלא מחזירה אף מחשב.</Lead>
            <ScSettingsPanel canWrite={canWrite} />
        </> },
        { title: 'שיוך קבוצות לחברות', render: ({ canWrite }) => <>
            <Lead>אחרי הסנכרון הראשון: לכל קבוצה ב-ScreenConnect בוחרים את החברה שלה בפורטל. אפשר גם מ«תיק לקוח» ← «מחשבים» של החברה.</Lead>
            <ScGroups canWrite={canWrite} />
        </> },
    ],
    tabs: [
        { key: 'settings', label: 'חיבור וסנכרון', render: ({ canWrite }) => <ScSettingsPanel canWrite={canWrite} /> },
        { key: 'groups', label: 'קבוצות וחברות', render: ({ canWrite }) => <ScGroups canWrite={canWrite} /> },
    ],
};

const telephony: ModuleDef = {
    key: 'telephony', title: 'טלפוניה — מרכזיית החברה', group: 'cloud', icon: <PhoneIcon />, color: '#6a1b9a', open: '/telephony', settings: 'telephony.settings',
    short: 'מרכזיית החברה (Asterisk / FreePBX): מספרים ומכשירים, יומן שיחות, תבנית הטלפונים וחיפוש עובד לפי טלפון',
    about: ['הפורטל מתחבר למרכזייה דרך helper צר בשרת המרכזייה (SSH עם מפתח של הפורטל ומפתח שרת מקובע)',
        'שלב ראשון: קריאה בלבד — מצב המרכזייה, מכשירים רשומים, תעודת SSL, ושיוך מספר פנימי לכל משתמש בפורטל',
        'בהמשך: רשימת טלפונים «MAC ← מספר», תבנית ההגדרות של הטלפונים, QR ל-Linphone וחידוש התעודה',
        'הפורטל לא נוגע בניתובים, בקווים ובתוכנית החיוג של המרכזייה'],
    prepare: ['מנהל המרכזייה יוצר משתמש וה-helper בשרת המרכזייה (docs/asterisc/HELPER_REQUEST.md)', 'הפורטל צריך להגיע לשרת המרכזייה בפורט 22'],
    minutes: 15,
    offEffects: ['הקריאות למרכזייה נעצרות', 'המודול נעלם מהתפריט', 'המפתח, ההגדרות ושיוך המספרים נשמרים'],
    wizard: [
        { title: 'מפתח וחיבור', render: ({ canWrite }) => <>
            <Lead>יוצרים מפתח לפורטל, מעבירים את השורה למנהל המרכזייה, ומזינים את הכתובת ואת מפתח השרת שהוא שולח.</Lead>
            <TpSettingsPanel canWrite={canWrite} />
        </> },
    ],
    tabs: [
        { key: 'settings', label: 'חיבור', render: ({ canWrite }) => <TpSettingsPanel canWrite={canWrite} /> },
        { key: 'monitor', label: 'ניטור טלפונים שולחניים', render: ({ canWrite }) => <TpMonitorPanel canWrite={canWrite} /> },       // was in «מצב המרכזייה» (owner 2026-11-19)
        { key: 'cert', label: 'תעודת SSL', render: ({ canWrite }) => <TpCertCard canWrite={canWrite} /> },
    ],
};

const voiceAi: ModuleDef = {
    key: 'voice_ai', title: 'עוזר קולי (AI) — במקום שידורית', group: 'priority', icon: <VoiceIcon />, color: '#c2185b', open: '/telephony?tab=voice', settings: 'voice_ai.settings',
    short: 'שיחה שאף אחד לא ענה עליה מגיעה לבינה מלאכותית (Claude) במקום לשידורית — והיא פותחת קריאה ב-Priority',
    about: ['מזכירה 15 שניות ← כולם 15 שניות ← במקום שידורית: העוזרת הקולית עונה',
        'מצב D — המתקשר משאיר הודעה אחרי הצליל; Claude קורא אותה ופותח קריאה. מצב C — שיחה חיה: שם, חברה, הבעיה, מספר לחזרה, סיכום ופתיחת קריאה',
        'מזהה את המתקשר לפי המספר (עובדים / מספרים מקושרים) ואת הלקוח ב-Priority',
        'כיבוי במתג בדף «עוזר קולי» מחזיר מיד את המצב הקודם — כל שיחה לשידורית',
        'בהתחלה — מצב בדיקה: הכול נרשם ביומן, קריאות לא נפתחות באמת'],
    prepare: ['מפתח API של Anthropic (Claude)', 'מפתח לספק תמלול והקראה בעברית (Google Cloud / Azure / OpenAI / ElevenLabs)',
        'שירות הקול בשרת הפורטל (sudo bash scripts/install_voice_service.sh) והרשאת חומת האש מהמרכזייה לפורטים 9092–9093',
        'סוכן המרכזייה מחבר את העוזר במקום «Shidurit» (המשימה בלשונית «חיבור למרכזייה»)'],
    minutes: 30,
    offEffects: ['המרכזייה מקבלת «לא» על כל שיחה ושולחת לשידורית — בדיוק כמו לפני העוזר', 'המודול נעלם מהתפריט', 'ההגדרות, המפתחות ויומן השיחות נשמרים'],
    wizard: [
        { title: 'מפתחות וקול', render: ({ canWrite }) => <>
            <Lead>מזינים מפתח של Claude ומפתח של ספק הקול, ובוחרים ספק תמלול, ספק הקראה וקול. «השמעת הפתיח» — לשמוע איך זה נשמע בטלפון.</Lead>
            <VaSettingsPanel canWrite={canWrite} section="voice" />
        </> },
        { title: 'אופן המענה', render: ({ canWrite }) => <>
            <Lead>D — הודעה קולית (פשוט ואמין) או C — שיחה חיה. אפשר להחליף בכל רגע.</Lead>
            <VaSettingsPanel canWrite={canWrite} section="mode" />
        </> },
        { title: 'קריאות והתראות', render: ({ canWrite }) => <>
            <Lead>מצב בדיקה דלוק בהתחלה: הכול נרשם, שום קריאה לא נפתחת. מכבים אחרי כמה שיחות בדיקה.</Lead>
            <VaSettingsPanel canWrite={canWrite} section="tickets" />
        </> },
        { title: 'חיבור למרכזייה', render: ({ canWrite }) => <>
            <Lead>יוצרים טוקן, ומעבירים לסוכן המרכזייה את הטוקן ואת המשימה. ההפעלה עצמה — במתג בדף «עוזר קולי».</Lead>
            <VaSettingsPanel canWrite={canWrite} section="pbx" />
        </> },
    ],
    tabs: [
        { key: 'mode', label: 'אופן ושעות', render: ({ canWrite }) => <VaSettingsPanel canWrite={canWrite} section="mode" /> },
        { key: 'voice', label: 'קול ובינה מלאכותית', render: ({ canWrite }) => <VaSettingsPanel canWrite={canWrite} section="voice" /> },
        { key: 'script', label: 'תסריט וטקסטים', render: ({ canWrite }) => <VaSettingsPanel canWrite={canWrite} section="script" /> },
        { key: 'tickets', label: 'קריאות והתראות', render: ({ canWrite }) => <VaSettingsPanel canWrite={canWrite} section="tickets" /> },
        { key: 'pbx', label: 'חיבור למרכזייה', render: ({ canWrite }) => <VaSettingsPanel canWrite={canWrite} section="pbx" /> },
    ],
};

const cdata: ModuleDef = {
    key: 'cdata', title: 'C-Data — רישיונות Microsoft', group: 'cloud', icon: <LicenceIcon />, color: '#00897b', open: '/cdata', settings: 'cdata.settings',
    short: 'חשבון הרכש שלנו ב-C-Data: לקוחות, מנויי Microsoft, חשבוניות, מחירים, רכישות ושינויים',
    about: ['קורא מ-C-Data את כל הלקוחות שלנו, המנויים (כמויות, תקופות התחייבות, מחירים), החשבוניות, המחירונים והדוחות',
        'לקוח ב-C-Data משויך לחברה בפורטל — ב«תיק לקוח» ← «רישיונות» רואים מה נקנה ומה מוקצה בפועל ב-Microsoft 365',
        'התראות: חידושים קרובים, חלון ביטול, אספקה שנכשלה, אשראי, הגנת מחיר — בפעמון ובמייל',
        'רכישה, שינוי כמות, חידוש / סיום, שדרוג, ביטול, מחירים ואשראי — רק בלחיצה של אדם עם הרשאה, סיבה ואישור, אחרי שמתג הבטיחות הופעל'],
    prepare: ['משתמש API ב-C-Data (Marketplace ← Users) — עדיף משתמש נפרד, לא אישי', 'אחרי ההגדרה: להגביל את המשתמש לכתובת ה-IP של שרת הפורטל ולהחליף לו סיסמה'],
    minutes: 10,
    offEffects: ['הסנכרון וההתראות נעצרים', 'המודול, הלשונית «רישיונות» בתיק הלקוח והפריטים בפעמון נעלמים', 'אי אפשר לבצע פעולות ב-C-Data מהפורטל', 'הנתונים, השיוכים והיומנים נשמרים'],
    wizard: [
        { title: 'חשבון חי — איך הפורטל שומר עליו', render: () => <>
            <Lead>C-Data הוא חשבון הרכש האמיתי שלנו: רכישה, הגדלה או ביטול עולים כסף ומחייבים את הלקוח לשנה (NCE). לכן:</Lead>
            <Steps items={[
                { t: 'בהתחלה הפורטל רק קורא. כל שינוי חסום עד ש-Creator מפעיל את «מתג הבטיחות» (בלשונית «מתג בטיחות»).' },
                { t: 'גם אז — כל פעולה רק בלחיצה של אדם עם ההרשאה המתאימה, עם סיבה ותצוגה מקדימה של מה שיקרה ושל העלות.', d: 'פעולות שאי אפשר לבטל (ביטול מנוי, סגירת לקוח) דורשות הקלדה של השם המדויק.' },
                { t: 'כל פעולה נרשמת ב«יומן פעולות» וביומן הביקורת, ונשלחת במייל. לכל היותר 30 שינויים בשעה למשתמש.' },
                { t: 'סיסמאות, קודי אימות ופרטי בנק שמגיעים מ-C-Data לא נשמרים בפורטל.' },
            ]} />
        </> },
        { title: 'חיבור ובדיקה', render: ({ canWrite }) => <>
            <Lead>משתמש וסיסמה של ה-API. «בדיקת חיבור» נכנסת וקוראת את כרטיס המשווק בלבד. אחרי הבדיקה — «סנכרון עכשיו» לקריאה הראשונה.</Lead>
            <CdSettingsPanel canWrite={canWrite} />
        </> },
        { title: 'שיוך לקוחות לחברות', render: () => <>
            <Lead>אחרי הסנכרון הראשון: בדף C-Data ← «לקוחות» משייכים כל לקוח לחברה שלו בפורטל. הפורטל מציע לפי ה-tenant של Microsoft 365, דומיין ושם — ומשייך רק אדם.</Lead>
            <Button component={Link} to="/cdata/customers" variant="outlined">לשיוך הלקוחות</Button>
        </> },
    ],
    tabs: [
        { key: 'settings', label: 'חיבור, סנכרון והתראות', render: ({ canWrite }) => <CdSettingsPanel canWrite={canWrite} /> },
        { key: 'writes', label: 'מתג בטיחות', render: () => <CdWritesSwitch /> },
        { key: 'log', label: 'יומן קריאות', render: () => <CdRequestsLog /> },
    ],
};

const prioritySync: ModuleDef = {
    key: 'priority_sync', title: 'סנכרון עובדים ↔ Priority', group: 'priority', icon: <SyncIcon />, color: '#7b1fa2', settings: 'priority_sync.settings',
    short: 'עובדי החברות ↔ אנשי קשר ב-Priority, וחברות ↔ לקוחות Priority',
    about: ['עובדים של כל חברה מסונכרנים עם אנשי הקשר של הלקוח ב-Priority — בשני הכיוונים', 'נתוני החברה מסונכרנים עם כרטיס הלקוח ב-Priority', 'מחיקה עוברת תקופת המתנה עם מייל ל-Creator ואפשרות ביטול', 'שינויים מ-Microsoft 365 ו-Active Directory מגיעים ל-Priority רק אחרי אישור'],
    prepare: ['חיבור ל-Priority (חיבורים משותפים — מוגדר פעם אחת)', 'לכל חברה — «מספר לקוח ב-Priority» בדף הבית (או שיוך באשף «חברות ↔ לקוחות Priority»)'],
    minutes: 10,
    offEffects: ['כל הסנכרונים נעצרים, גם מחיקות שממתינות (ימשיכו אחרי הפעלה מחדש)', 'שינויים מ-Microsoft 365 / AD לא נשלחים ל-Priority', 'פס הסנכרון בדף העובדים נעלם', 'ההגדרות והיומן נשמרים'],
    wizard: [
        { title: 'חיבור ל-Priority (משותף)', render: () => <>
            <Lead>הסנכרון משתמש בחיבור המשותף ל-Priority. אם הוא כבר מוגדר (למשל בשביל Mail2Priority) — רק בודקים וממשיכים.</Lead>
            <PriorityConnectionForm />
        </> },
        { title: 'שיוך חברות ללקוחות', render: () => <>
            <Lead>כל חברה צריכה להיות משויכת ללקוח שלה ב-Priority. שתי דרכים:</Lead>
            <Steps items={[
                { t: 'אשף «חברות ↔ לקוחות Priority» ב«ניהול» ← «חברות»: מתאים אוטומטית לפי שם ומספר, מייבא חברות חסרות ומגדיר חברות אם.' },
                { t: 'או ידנית: בדף הבית של החברה, בשדה «מספר לקוח ב-Priority».' },
            ]} />
            <Button component={Link} to="/admin/companies" variant="outlined">ל«חברות»</Button>
        </> },
        { title: 'הגדרות הסנכרון', render: () => <>
            <Tip>הכי בטוח להתחיל ב«בדיקה» של חברה אחת (בלשונית «חברות») — היא מראה מה ישתנה בלי לשנות דבר. אחר כך הפעילו «סנכרון פעיל».</Tip>
            <PrioritySyncSection />
        </> },
    ],
    tabs: [{ key: 'settings', label: 'הגדרות, חברות ויומן', render: () => <PrioritySyncSection /> }],
};

const m365: ModuleDef = {
    key: 'm365', title: 'Microsoft 365', group: 'cloud', icon: <MsIcon />, color: '#0078d4', open: '/m365', settings: 'm365.settings',
    short: 'משתמשים, רישיונות, 2FA ואבטחה של הלקוחות — קריאה בלבד',
    about: ['מתחבר ל-Microsoft 365 של כל לקוח באישור מנהל (Admin consent) — קריאה בלבד', 'משתמשים, רישיונות ומועדי חידוש, מצב 2FA, מנהלים, מדיניות אבטחה ודוחות שימוש', 'ממלא את «עובדים» ואת «דף הבית» של החברה; ל-Priority רק אחרי אישור', 'סנכרון לילי אוטומטי'],
    prepare: ['גישת מנהל ל-Microsoft Entra של CloudApps (לרישום אפליקציה)', 'כתובת HTTPS ציבורית של הפורטל (לחזרה מ-Microsoft)'],
    minutes: 15,
    offEffects: ['הסנכרון הלילי נעצר', 'המודול והלשונית בתיק הלקוח נעלמים', 'הלקוחות נשארים מחוברים והנתונים נשמרים'],
    wizard: [
        { title: 'רישום אפליקציה ב-Entra', render: () => <>
            <Lead>אפליקציה אחת של CloudApps משמשת את כל הלקוחות. כל לקוח רק מאשר אותה.</Lead>
            <Steps items={[
                { t: 'ב-entra.microsoft.com ← App registrations ← New registration.' },
                { t: 'שם: למשל «CloudApps Portal». Supported account types: «Accounts in any organizational directory (Multitenant)».' },
                { t: 'Redirect URI: סוג Web, הכתובת מלמטה.' },
                { t: 'אחרי היצירה העתיקו את Application (client) ID.' },
            ]} />
            <M365Redirect show="uri" />
        </> },
        { title: 'הרשאות', render: () => <>
            <Lead>ב-API permissions ← Add a permission ← Microsoft Graph ← Application permissions הוסיפו את ההרשאות בטבלה (כולן קריאה בלבד), ואז «Grant admin consent».</Lead>
            <M365Redirect show="perms" />
            <Tip>הפורטל אף פעם לא מבקש הרשאת כתיבה ולא משנה דבר ב-Microsoft 365 של הלקוח.</Tip>
        </> },
        { title: 'Client secret', render: () => <>
            <Steps items={[
                { t: 'Certificates & secrets ← New client secret. תוקף: עד 24 חודשים.' },
                { t: 'העתיקו את ה-Value מיד — הוא מוצג פעם אחת בלבד.' },
                { t: 'רשמו את תאריך התפוגה — הפורטל יתריע 30 יום לפני.' },
            ]} />
        </> },
        { title: 'הזנת הפרטים', render: ({ canWrite }) => <>
            <Tip>הדביקו Client ID ו-Secret, תאריך תפוגה, ושמרו עם «פעיל». אחר כך מחברים לקוחות ב«Microsoft 365» ← «חברות» ← «חיבור».</Tip>
            <M365SettingsTab canWrite={canWrite} />
        </> },
    ],
    tabs: [{ key: 'settings', label: 'חיבור והגדרות', render: ({ canWrite }) => <M365SettingsTab canWrite={canWrite} /> }],
};

const acronis: ModuleDef = {
    key: 'acronis', title: 'Acronis', group: 'cloud', icon: <AcronisIcon />, color: '#c62828', open: '/acronis', settings: 'acronis.settings',
    short: 'ניטור גיבויים והגנה של כל הלקוחות, דוחות וחיוב — קריאה בלבד',
    about: ['קורא מ-Acronis Cyber Protect Cloud את כל הלקוחות, המכשירים, הגיבויים וההתראות — קריאה בלבד', 'מגמות, דוחות עם שליחה במייל, חיוב ושימוש', 'לשונית Acronis בתיק הלקוח', 'כמה חשבונות / מרכזי נתונים במקביל'],
    prepare: ['גישה ל-Acronis Management Portal עם משתמש Read-only administrator', 'API client: Client ID, Secret וכתובת מרכז הנתונים'],
    minutes: 10,
    offEffects: ['הסנכרון והדוחות המתוזמנים נעצרים', 'המודול והלשונית בתיק הלקוח נעלמים', 'החיבורים והנתונים נשמרים'],
    wizard: [
        { title: 'יצירת API client', render: () => <>
            <Steps items={[
                { t: 'היכנסו ל-Acronis Management Portal עם משתמש בעל תפקיד Read-only administrator.', d: 'הפורטל לא משנה דבר ב-Acronis — מספיקה הרשאת קריאה.' },
                { t: 'Settings ← API clients ← Create API client. שם: «CloudApps Portal».' },
                { t: 'העתיקו Client ID, Secret (מוצג פעם אחת) וכתובת מרכז הנתונים (למשל https://il01-cloud.acronis.com).' },
            ]} />
            <Tip>יש כמה חשבונות או מרכזי נתונים? צרו API client בכל אחד והוסיפו חיבור לכל אחד.</Tip>
        </> },
        { title: 'החיבור', render: ({ canWrite, noop }) => <>
            <Tip>הוסיפו חיבור, מלאו את הפרטים ולחצו «בדיקת חיבור» — רק חיבור שנבדק בהצלחה מסונכרן. אחרי הבדיקה הפעילו ושמרו.</Tip>
            <ConnectionTab canWrite={canWrite} onSaved={noop} />
        </> },
        { title: 'תדירות סנכרון', render: ({ canWrite }) => <>
            <Lead>כל כמה זמן לקרוא נתונים ומתי מכשיר נחשב «לא מגובה». ברירות המחדל מתאימות לרוב המקרים.</Lead>
            <SyncPanel canWrite={canWrite} />
        </> },
    ],
    tabs: [
        { key: 'connections', label: 'חיבורים', render: ({ canWrite, noop }) => <ConnectionTab canWrite={canWrite} onSaved={noop} /> },
        { key: 'sync', label: 'סנכרון', render: ({ canWrite }) => <SyncPanel canWrite={canWrite} /> },
    ],
};

const ad: ModuleDef = {
    key: 'ad', title: 'Active Directory מקומי', group: 'cloud', icon: <AdIcon />, color: '#455a64', settings: 'portfolio.ad',
    short: 'משתמשים וסביבת ה-AD של הלקוח — סקריפט בשרת שולח לפורטל',
    about: ['סקריפט PowerShell בשרת של הלקוח קורא את ה-AD (קריאה בלבד, בלי להתקין תוכנה) ושולח ב-HTTPS יוצא', 'משתמשים נכנסים ל«עובדים»; ל-Priority רק אחרי אישור', 'פרטי הסביבה (דומיין, שרתים, רשת) ממלאים את «דף הבית»', 'מתחברים מתיק הלקוח, לכל חברה בנפרד'],
    prepare: ['שרת Windows בדומיין של הלקוח עם PowerShell 5.1', 'גישה יוצאת ב-HTTPS מהשרת לפורטל'],
    offEffects: ['הפורטל דוחה את הנתונים מכל השרתים (הסקריפטים ממשיכים לרוץ — אפשר להסיר אותם מתיק הלקוח)', 'הלשונית בתיק הלקוח נעלמת', 'הנתונים נשמרים'],
    tabs: [
        { key: 'companies', label: 'חברות מחוברות', render: () => <AdCompanies /> },
        { key: 'how', label: 'איך מחברים', render: () => (
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                <HostingIpNotice what="השרת של הלקוח" sx={{ mb: 1.5 }} />
                <Steps items={[
                    { t: '«תיק לקוח» ← החברה ← לשונית «Active Directory» ← «חיבור — יצירת טוקן».' },
                    { t: '«הורדת הסקריפט» והעתקה לשרת בדומיין של הלקוח.' },
                    { t: 'בשרת, PowerShell כמנהל: הפקודה שמוצגת עם הטוקן (‎-Install -Token …).' },
                    { t: 'הלשונית מחכה לדחיפה הראשונה ומודיעה כשהגיעה.' },
                ]} />
                <Tip>אם ה-AD של הלקוח כבר מסונכרן ל-Microsoft 365 (Entra Connect) — לרוב מספיק לחבר Microsoft 365.</Tip>
            </Paper>
        ) },
    ],
};

const domains: ModuleDef = {
    key: 'domain_tracking', title: 'מעקב דומיינים', group: 'cloud', icon: <DomainIcon />, color: '#00897b', open: '/domains', settings: 'domains',
    short: 'תוקף דומיינים ותעודות SSL, DNS ודואר, התראות במייל',
    about: ['בודק כל יום תוקף רישום דומיין ותעודת SSL, DNS, דואר (SPF / DMARC) ושינויים', 'שולח התראות לנמענים לפני תפוגה', 'שירותים חיצוניים (Cloudflare, VirusTotal…) — אופציונליים'],
    prepare: ['כתובות מייל לקבלת התראות', 'אופציונלי: מפתחות API של Cloudflare ושירותים נוספים'],
    minutes: 5,
    offEffects: ['הבדיקות וההתראות היומיות נעצרות', 'המודול נעלם מהתפריט', 'הדומיינים וההיסטוריה נשמרים'],
    wizard: [
        { title: 'נמעני התראות', render: ({ canWrite, noop }) => <>
            <Lead>מי יקבל מייל לפני שדומיין או תעודה פגים?</Lead>
            <RecipientsDialog open inline canWrite={canWrite} onClose={noop} />
        </> },
        { title: 'שליחת דואר והתראות', render: ({ canWrite, noop }) => <>
            <Tip>הכי פשוט: «שרת הדואר של המערכת» (מוגדר ב«ניהול» ← «דואר יוצא»). כאן גם בוחרים כמה ימים מראש להתריע.</Tip>
            <DomainSettingsDialog open inline canWrite={canWrite} onClose={noop} />
        </> },
        { title: 'שירותים חיצוניים (אופציונלי)', render: ({ canWrite, noop }) => <>
            <Lead>הבדיקה עובדת גם בלי אף מפתח. Cloudflare מאפשר לייבא את כל הדומיינים בלחיצה; השאר מוסיפים מידע על מוניטין ואבטחה.</Lead>
            <IntegrationsDialog open inline canWrite={canWrite} onClose={noop} onImported={noop} />
        </> },
    ],
    tabs: [
        { key: 'recipients', label: 'נמענים', render: ({ canWrite, noop }) => <RecipientsDialog open inline canWrite={canWrite} onClose={noop} /> },
        { key: 'settings', label: 'דואר והתראות', render: ({ canWrite, noop }) => <DomainSettingsDialog open inline canWrite={canWrite} onClose={noop} /> },
        { key: 'integrations', label: 'שירותים חיצוניים', render: ({ canWrite, noop }) => <IntegrationsDialog open inline canWrite={canWrite} onClose={noop} onImported={noop} /> },
    ],
};

const serviceCalls: ModuleDef = {
    key: 'service_calls', title: 'קריאות שירות', group: 'priority', icon: <TicketIcon />, color: '#f57c00', open: '/service-calls', settings: 'service_calls.settings',
    short: 'עמדת העבודה של הטכנאים לקריאות השירות שב-Priority',
    about: ['הפורטל קורא מ-Priority את קריאות השירות הפתוחות (DOCUMENTS_Q): לקוח, איש קשר, נושא, סטטוס, טכנאי',
        'כל קריאה מקבלת מצב עבודה בפורטל (ממתינה להקצאה, משויכת, בטיפול, ממתינה, נסגרה…) לפי מיפוי הסטטוסים',
        'בשלב הזה — קריאה בלבד: התור, כרטיס הקריאה וציר הזמן. העבודה על הקריאה (לקיחה, טיימר, תשובה ללקוח, סטטוס ב-Priority) — בשלבים הבאים',
        'הפורטל לא פותח קריאות: Mail2Priority, WhatsApp, העוזר הקולי והתוכנה של הלקוחות פותחים אותן ב-Priority',
        'Priority מחויב לפי קריאת API: בשעות העבודה בדיקה פעם בדקה, מחוץ להן פעם ברבע שעה; אפשר לקבוע מגבלה יומית'],
    prepare: ['חיבור משותף ל-Priority (אם עוד לא הוגדר)', 'מאיזה תאריך לעקוב אחרי קריאות', 'ימים ושעות עבודה'],
    minutes: 5,
    offEffects: ['הקריאה מ-Priority נעצרת', 'המודול נעלם מהתפריט', 'הקריאות, ציר הזמן וההגדרות נשמרים'],
    tabs: [
        { key: 'sync', label: 'מעקב וסנכרון', render: ({ canWrite }) => <SvcSyncPanel canWrite={canWrite} /> },
        { key: 'health', label: 'בריאות הסנכרון', render: ({ canWrite }) => <SvcHealthPanel canWrite={canWrite} /> },
        { key: 'calendar', label: 'שעות עבודה', render: ({ canWrite }) => <SvcCalendarPanel canWrite={canWrite} /> },
        { key: 'sla', label: 'SLA', render: ({ canWrite }) => <SvcSlaPanel canWrite={canWrite} /> },
        { key: 'statuses', label: 'סטטוסים', render: ({ canWrite }) => <><SvcStatusMapPanel canWrite={canWrite} /><SvcRulesPanel canWrite={canWrite} /></> },
        { key: 'technicians', label: 'טכנאים', render: ({ canWrite }) => <SvcTechniciansPanel canWrite={canWrite} /> },
        { key: 'duty', label: 'מנהל תורן', render: ({ canWrite }) => <SvcDutyPanel canWrite={canWrite} /> },
        { key: 'templates', label: 'תבניות', render: ({ canWrite }) => <SvcTemplatesPanel canWrite={canWrite} /> },
        { key: 'wait', label: 'המתנה', render: ({ canWrite }) => <SvcWaitPanel canWrite={canWrite} /> },
        { key: 'tasks', label: 'משימות', render: ({ canWrite }) => <SvcTasksPanel canWrite={canWrite} /> },
        { key: 'checklists', label: "צ'ק-ליסטים", render: ({ canWrite }) => <SvcChecklistsPanel canWrite={canWrite} /> },
        { key: 'actions', label: 'פעולות מוכנות', render: ({ canWrite }) => <SvcActionsPanel canWrite={canWrite} /> },
        { key: 'auto_rules', label: 'כללים אוטומטיים', render: ({ canWrite }) => <SvcAutoRulesPanel canWrite={canWrite} /> },
        { key: 'urgency', label: 'דחיפות', render: ({ canWrite }) => <SvcUrgencyPanel canWrite={canWrite} /> },
        { key: 'options', label: 'אפשרויות', render: ({ canWrite }) => <SvcOptionsPanel canWrite={canWrite} /> },
    ],
};

const kms: ModuleDef = {
    key: 'internal_kms', title: 'מאגר מידע פנימי', group: 'work', icon: <KmsIcon />, color: '#5d4037', open: '/internal-kms', settings: 'system.modules',
    short: 'ידע כללי של הארגון וידע אישי של כל משתמש — הוראות, סקריפטים וקוד',
    about: ['«כללי»: מאמרים של כל הארגון, לא קשורים ללקוח — נהלים, הדרכות, פתרונות (הרשאה «האזור הכללי»)',
        '«אישי»: לכל משתמש — הוראות, סקריפטים וקטעי קוד שלו בלבד, עם סל מחזור וגרסאות',
        'מאמר אישי עובר לכללי רק באישור של בעל ההרשאה «אישור העברה לאזור הכללי» (מקבל מייל)',
        'אישורי קריאה, מועדפים, היסטוריית גרסאות, קבצים מצורפים'],
    prepare: [], offEffects: ['המאגר הפנימי נעלם מהתפריט', 'ניקוי סל המחזור האוטומטי נעצר', 'המאמרים נשמרים'],
    tabs: [],
};

const documents: ModuleDef = {
    key: 'documents', title: 'ספריית מסמכים', group: 'work', icon: <DocsIcon />, color: '#00796b', open: '/documents', settings: 'system.modules',
    short: 'מסמכים להעלאה, עריכה וצירוף למיילים',
    about: ['מעלים קבצים (Word, PDF, Excel, טקסט, תמונות) לתיקיות — כמו במאגר המידע',
        'הטקסט של כל מסמך ניתן לעריכה בפורטל; הקובץ המקורי נשמר',
        'מסמך מצורף למיילים שנשלחים מהפורטל (למשל מייל לעובדים): הקובץ המקורי, או PDF מהטקסט הערוך',
        'הרשאה «ספריית מסמכים»: צפייה והורדה / עריכה'],
    prepare: [], offEffects: ['«מסמכים» נעלם מהתפריט ולא ניתן לצרף מסמכים למיילים', 'המסמכים והקבצים נשמרים'],
    tabs: [],
};

const portfolio: ModuleDef = {
    key: 'portfolio', title: 'תיק לקוח', group: 'work', icon: <PortfolioIcon />, color: '#3949ab', open: '/portfolio', settings: 'system.modules',
    short: 'כל המידע על כל חברה במקום אחד',
    about: ['דף הבית של החברה עם השדות שלה, עובדים, מאגר מידע, מפת רשת ודיאגרמות', 'לשוניות Acronis, Microsoft 365 ו-Active Directory כשהמודולים שלהן פעילים'],
    prepare: [], offEffects: ['«תיק לקוח» נעלם מהתפריט של כולם', 'הנתונים נשמרים'],
    tabs: [{ key: 'parts', label: 'לשוניות', render: ({ canWrite }) => <PortfolioParts canWrite={canWrite} /> }],
};

const priority: ModuleDef = {
    key: 'priority', title: 'חיבור ל-Priority', group: 'shared', shared: true, icon: <PriorityIcon />, color: '#6a1b9a', settings: 'system.priority',
    short: 'כתובת ה-API, משתמש ומצב MOCK / LIVE — אחד לכל המודולים',
    about: ['חיבור אחד ל-REST API (OData) של Priority', 'משמש את Mail2Priority, WhatsApp (החיבור המשותף) וסנכרון העובדים', 'מצב MOCK: הכול נרשם ביומן ושום דבר לא נכתב ב-Priority', 'ה-API בתשלום לפי קריאה — מספר הקריאות היום מוצג בכרטיס'],
    prepare: ['כתובת ה-API (OData) של Priority', 'משתמש API עם רישיון API וסיסמה'],
    minutes: 5, offEffects: [],
    wizard: [
        { title: 'איפה מוצאים את הפרטים', render: () => <>
            <Lead>הפורטל עובד מול ה-REST API (OData) של Priority. צריך כתובת ומשתמש API.</Lead>
            <Steps items={[
                { t: 'כתובת ה-API נראית כך:', d: <span dir="ltr">https://&lt;שרת&gt;/odata/Priority/tabula.ini/&lt;חברה&gt;/</span> },
                { t: 'ב-Priority פתחו משתמש ייעודי ל-API (עם רישיון API) והרשאות ללקוחות, אנשי קשר וקריאות שירות.' },
                { t: 'הסיסמה נשמרת מוצפנת ולא מוצגת שוב.' },
            ]} />
        </> },
        { title: 'הזנה ובדיקה', render: () => <>
            <Tip>הזינו את הפרטים, «בדיקת חיבור» ושמרו. החיבור מתחיל במצב MOCK — עוברים ל-LIVE כשכל המודולים נבדקו.</Tip>
            <PriorityConnectionForm />
        </> },
    ],
    tabs: [{ key: 'connection', label: 'החיבור', render: () => <PriorityConnectionForm /> }],
};

const smtp: ModuleDef = {
    key: 'smtp', title: 'דואר יוצא (SMTP)', group: 'shared', shared: true, icon: <SmtpIcon />, color: '#546e7a', settings: 'system.smtp', page: '/admin/mail',
    short: 'שרת הדואר של המערכת — כל המיילים של הפורטל',
    about: ['מיילים למשתמשים, התראות, דוחות של Acronis, התראות דומיינים, קודי כניסה'], prepare: [], offEffects: [], tabs: [],
};

export const MODULES: ModuleDef[] = [priority, smtp, m2p, wa, waRelay, prioritySync, serviceCalls, m365, cdata, acronis, firewall, screenconnect, telephony, voiceAi, ad, domains, kms, documents, portfolio];
// modules without own settings get the «what it does» card
for (const m of MODULES) if (!m.tabs.length) m.tabs.push({ key: 'about', label: 'על המודול', render: () => <Info def={m} /> });

export const moduleByKey = (key?: string) => MODULES.find(m => m.key === key);

/** a placeholder used by the forms that want an onSave / onClose callback */
export const NOOP = () => undefined;

