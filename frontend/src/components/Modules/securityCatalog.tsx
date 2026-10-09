/**
 * «ניהול» → «אבטחה וגישה» (docs/MODULES_HUB.md § אבטחה וגישה, owner's request 2026-10-09): the portal SSL, the login
 * (two-factor with Duo) and the remote access through Cloudflare, as cards / pages / wizards of the modules hub.
 * Creator only. State: GET /system/security/status (backend services/security_status.py).
 */
import React from 'react';
import { Table, TableBody, TableCell, TableHead, TableRow } from '@mui/material';
import { Lock as SslIcon, Public as RemoteIcon, VerifiedUser as LoginIcon } from '@mui/icons-material';
import SslPage from '../../pages/SslPage';
import DuoSettingsDialog from '../Mfa/DuoSettingsDialog';
import { RemoteAccessSection } from '../Admin/RemoteAccessSection';
import type { ModuleDef } from './catalog';
import { CopyValue, Lead, Steps, Tip } from './guide';

const origin = () => window.location.origin.replace(/^http:/, 'https:');
const noop = () => undefined;

const ssl: ModuleDef = {
    key: 'ssl', title: 'תעודת SSL', group: 'work', fixed: true, icon: <SslIcon />, color: '#2e7d32', settings: 'system.modules',
    short: 'HTTPS לפורטל — תעודה, חידוש אוטומטי והפניה מ-HTTP',
    about: ['תעודה לפורטל: Let\'s Encrypt (חינם, מתחדשת לבד), תעודה קיימת של הארגון, או זמנית לבדיקה', 'הפעלה בטוחה: אם הדפדפן לא מאשר את השינוי תוך כמה דקות — חוזר אוטומטית למצב הקודם', 'התראה לפני תפוגה'],
    prepare: ['שם דומיין לפורטל (למשל portal.cloudapps.co.il) שמצביע לשרת', 'ל-Let\'s Encrypt: פורט 80 פתוח מהאינטרנט, או אינטגרציית Cloudflare (DNS) לשרת פנימי', 'או קובץ תעודה קיים (PFX / PEM)'],
    minutes: 10, offEffects: [],
    wizard: [
        { title: 'איזו תעודה', render: () => <>
            <Lead>יש כמה דרכים לקבל תעודה — בחרו לפי המצב של השרת:</Lead>
            <Table size="small" sx={{ mb: 2 }}>
                <TableHead><TableRow><TableCell>דרך</TableCell><TableCell>מתי מתאים</TableCell><TableCell>מה צריך</TableCell></TableRow></TableHead>
                <TableBody>
                    <TableRow><TableCell>Let's Encrypt — HTTP</TableCell><TableCell>שרת שנגיש מהאינטרנט</TableCell><TableCell>פורט 80 פתוח, הדומיין מצביע לשרת</TableCell></TableRow>
                    <TableRow><TableCell>Let's Encrypt — DNS (Cloudflare)</TableCell><TableCell>שרת פנימי, או תעודת Wildcard</TableCell><TableCell>אינטגרציית Cloudflare במעקב דומיינים עם הרשאת DNS:Edit</TableCell></TableRow>
                    <TableRow><TableCell>העלאת תעודה קיימת</TableCell><TableCell>לארגון יש תעודה קנויה</TableCell><TableCell>PFX עם סיסמה, או PEM + מפתח</TableCell></TableRow>
                    <TableRow><TableCell>זמנית (Self-signed)</TableCell><TableCell>בדיקה בלבד</TableCell><TableCell>הדפדפן יציג אזהרה</TableCell></TableRow>
                </TableBody>
            </Table>
            <Tip>Let's Encrypt מתחדשת לבד כל 60 יום. תעודה שהועלתה — צריך להחליף לפני התפוגה (הפורטל יתריע).</Tip>
        </> },
        { title: 'הנפקה והפעלה', render: () => <>
            <Tip>הנפיקו או העלו תעודה, ואז «החל על האתר». אחרי ההחלה פתחו את הפורטל בכתובת https:// ואשרו — בלי אישור הוא חוזר למצב הקודם, כך שאי אפשר «לנעול» את הפורטל בטעות.</Tip>
            <SslPage embedded />
        </> },
    ],
    tabs: [{ key: 'ssl', label: 'תעודות והגדרות', render: () => <SslPage embedded /> }],
};

const login: ModuleDef = {
    key: 'login', title: 'כניסה ואימות דו-שלבי', group: 'work', fixed: true, icon: <LoginIcon />, color: '#1565c0', settings: 'system.modules',
    short: 'Duo: אישור בטלפון בכל כניסה לפורטל',
    about: ['אחרי הסיסמה — אישור באפליקציית Duo בטלפון', 'כל משתמש מפעיל לעצמו 2FA מתפריט הפרופיל; רק Creator מכבה', 'אם Duo לא זמין — Creator יכול להיכנס עם קוד במייל'],
    prepare: ['חשבון Duo (Duo Admin Panel)', 'כתובת HTTPS לפורטל (Duo מחזיר אליה את הדפדפן)'],
    minutes: 10, offEffects: [],
    wizard: [
        { title: 'אפליקציה ב-Duo', render: () => <>
            <Steps items={[
                { t: 'Duo Admin Panel ← Applications ← Protect an Application ← «Web SDK».' },
                { t: 'העתיקו Client ID, Client secret ו-API hostname.' },
                { t: 'ב-Duo אין צורך לרשום כתובת חזרה — הפורטל שולח אותה. היא חייבת להיות HTTPS:' },
            ]} />
            <CopyValue label="כתובת החזרה מ-Duo" value={`${origin()}/login/duo-callback`} testid="wiz-duo-callback" />
            <Tip>«כתובת הפורטל» בטופס בשלב הבא קובעת את כתובת החזרה. ריק = הכתובת של הדפדפן עכשיו.</Tip>
        </> },
        { title: 'הזנת הפרטים', render: () => <>
            <Tip>הזינו את הפרטים, «בדיקה», ואז הפעילו ושמרו.</Tip>
            <DuoSettingsDialog open onClose={noop} inline />
        </> },
        { title: 'רישום המשתמשים', render: () => <>
            <Steps items={[
                { t: 'כל משתמש: תפריט הפרופיל ← «אימות דו-שלבי» ← הפעלה, ואז רישום הטלפון ב-Duo בכניסה הבאה.' },
                { t: 'התחילו מקבוצת Creator — משתמש עם הרשאות מלאות בלי 2FA הוא הסיכון הגדול ביותר.' },
                { t: 'רק Creator יכול לכבות 2FA למשתמש (למשל כשהחליף טלפון).' },
            ]} />
            <Tip severity="warning">שמרו גישה: לפחות שני משתמשי Creator עם 2FA, כדי שאיבוד טלפון אחד לא ינעל את הניהול.</Tip>
        </> },
    ],
    tabs: [{ key: 'duo', label: 'Duo', render: () => <DuoSettingsDialog open onClose={noop} inline /> }],
};

const remote: ModuleDef = {
    key: 'remote', title: 'גישה מרחוק', group: 'work', fixed: true, icon: <RemoteIcon />, color: '#ef6c00', settings: 'system.modules',
    short: 'גישה לפורטל מבחוץ דרך Cloudflare — בלי לפתוח פורטים',
    about: ['כתובת נוספת לפורטל דרך Cloudflare Tunnel — השרת רק יוצא החוצה, שום פורט לא נפתח', 'לפני הפורטל — כניסה ב-Cloudflare Access (למשל עם Duo)', 'אופציונלי: כניסה לפורטל בלי טופס אחרי Cloudflare', 'כבוי כברירת מחדל — הכתובת הישירה ממשיכה לעבוד כרגיל'],
    prepare: ['חשבון Cloudflare Zero Trust והדומיין ב-Cloudflare', 'גישת sudo לשרת (התקנת cloudflared פעם אחת)'],
    minutes: 30, offEffects: [],
    wizard: [
        { title: 'איך זה עובד', render: () => <>
            <Lead>משתמש מבחוץ ← Cloudflare Access (כניסה) ← Tunnel ← cloudflared בשרת ← הפורטל. השרת מתחבר ל-Cloudflare מבפנים — אין פורט פתוח לאינטרנט.</Lead>
            <Tip>לפני הכול, פעם אחת בשרת: <span dir="ltr">sudo bash scripts/install_tls_helper.sh</span> ואז «החל על האתר» בתעודת SSL.</Tip>
        </> },
        { title: 'Cloudflare: כניסה ו-Tunnel', render: () => <Steps items={[
            { t: 'Zero Trust ← Settings ← Authentication ← Add new: חיבור ל-Duo (SAML או OIDC), ואז Test.' },
            { t: 'Networks ← Tunnels ← Create a tunnel (Cloudflared). העתיקו את הטוקן.' },
            { t: 'בשרת:', d: <span dir="ltr">sudo bash scripts/install_cloudflared.sh &lt;token&gt;</span> },
            { t: 'Public Hostname בטאנל: למשל portal2.cloudapps.co.il ← Service: HTTP ← 127.0.0.1:8088 (הפורט שבהגדרות כאן).' },
        ]} /> },
        { title: 'Cloudflare: Access', render: () => <>
            <Steps items={[
                { t: 'Access ← Applications ← Add ← Self-hosted על הכתובת של הטאנל.' },
                { t: 'מדיניות Allow: שיטת כניסה Duo, ורשימת מיילים או קבוצה.' },
                { t: 'העתיקו את Application Audience (AUD) Tag ואת שם הצוות (<team>.cloudflareaccess.com).' },
            ]} />
            <Tip severity="warning">המייל של המשתמש בפורטל חייב להיות זהה למייל שאיתו הוא נכנס ב-Cloudflare — אחרת הכניסה דרך הטאנל תידחה.</Tip>
        </> },
        { title: 'הזנת הפרטים ובדיקה', render: () => <>
            <Tip>מלאו Team domain, AUD, הכתובת הישירה וכתובת הטאנל, הפעילו ושמרו. בדקו «מצב cloudflared» ו«מפתחות Cloudflare», ואז היכנסו מהכתובת של הטאנל ולחצו «בדיקת הכניסה שלי».</Tip>
            <RemoteAccessSection />
        </> },
    ],
    tabs: [{ key: 'remote', label: 'הגדרות', render: () => <RemoteAccessSection /> }],
};

export const SECURITY: ModuleDef[] = [ssl, login, remote];
