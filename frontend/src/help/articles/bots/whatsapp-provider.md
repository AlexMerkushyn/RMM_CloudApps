---
title: WhatsApp — חיבור לספק (Meta / Green-API), מיתוג והתראות
summary: חיבור הבוט ל-WhatsApp — Meta Cloud API (Phone number ID, Access token, App secret, webhook, רישום האפליקציה לאירועים) או Green-API (webhook או משיכה), בדיקות חיבור והודעת בדיקה, מיתוג, החיבור ל-Priority, התראות לצוות, אבטחת ה-webhook וחומת אש
order: 60
tags: Meta, Cloud API, Green-API, webhook, Phone number ID, Access token, App secret, Verify token, WABA, רישום האפליקציה לאירועים, משיכה, מיתוג, לוגו, חתימה, התראות לצוות, חומת אש, AS32934, 24 שעות
routes: /admin/modules/whatsapp
permissions: whatsapp.settings
modules: whatsapp
link: /admin/modules/whatsapp
---

## איפה

«ניהול» ← «מודולים ואינטגרציות» ← **WhatsApp** ← «הגדרות» ← «חיבור ל-WhatsApp». סודות (Access token, App secret, apiTokenInstance, סיסמת API) **נשמרים מוצפנים ולעולם לא מוצגים**; לידם סמל למחיקת הערך השמור.

## חיבור ל-WhatsApp

בוחרים ספק: **Meta Cloud API** (המומלץ לייצור) או **Green-API**. «סימולטור» אינו ספק אמיתי ([סימולטור](/help/bots/whatsapp-conversations#סימולטור)).

### Meta Cloud API

1. ב-Meta for Developers יוצרים אפליקציה ומוסיפים את המוצר WhatsApp. נדרש **Access token קבוע** של System User עם ההרשאה `whatsapp_business_messaging`.
2. בפורטל ממלאים: «Phone number ID», «WhatsApp Business Account ID» (נדרש לבדיקה ולרישום האפליקציה לאירועים), «Access token (System User, קבוע)», «App secret (לבדיקת חתימת ה-webhook)», «Verify token», «גרסת Graph API».
3. ב-Meta ← Webhooks מזינים את **כתובת ה-webhook** שמוצגת בפורטל (יש כפתור «העתקה») ואת ה-Verify token, ומנויים על השדה `messages`.
4. **«רישום האפליקציה לאירועים»** — חובה: האפליקציה חייבת להיות רשומה לאירועי חשבון ה-WhatsApp Business (`subscribed_apps`). בלי זה Meta מאשרת את ה-webhook אך לא שולחת הודעות נכנסות. «בדיקת חיבור (לפי הערכים בטופס)» מראה אם האפליקציה רשומה.
5. הכתובת חייבת להיות **HTTPS ציבורי עם תעודה תקפה**. פורט שאינו 443 עלול לא להתקבל אצל Meta — אם כך, צריך להעביר פורט 443 בחומת האש או לעבור ל-Green-API במשיכה.

> [!WARNING]
> **חלון 24 שעות:** טקסט חופשי מותר רק עד 24 שעות מההודעה האחרונה של הלקוח. הבוט תמיד עונה בתוך החלון; הודעה ידנית מאוחרת תחזיר שגיאת Meta ביומן.

### Green-API

1. ב-green-api.com יוצרים instance ומקשרים את המספר בסריקת QR.
2. ממלאים «apiUrl», «idInstance», «apiTokenInstance».
3. «קבלת הודעות»: **משיכה** (כל 5 שניות; לא דורשת כתובת ציבורית — מתאים לשרת מאחורי NAT) או **webhook** (מזינים את כתובת ה-webhook בהגדרות Green-API).
4. קבוצות מתעלמים מהן. כפתורים אצל Green-API — עד 3 (תכונת בטא).

### בדיקות

| בדיקה | מה היא עושה |
|---|---|
| **«בדיקת חיבור (לפי הערכים בטופס)»** | מתחברת לספק עם הערכי הטופס גם לפני שמירה |
| «רישום האפליקציה לאירועים» | Meta בלבד (דורש WABA ID) |
| **«שליחת הודעת בדיקה אל»** + «שליחה» | שולחת הודעה **אמיתית** — רק למספר שהוזן (טלפון ישראלי, 9 ספרות לפחות) |

## מיתוג

- «שם הבוט» (לדוגמה `CloudApps — …`), «מספר הטלפון של הבוט (לתצוגה)».
- **לוגו** — «לשלוח את הלוגו עם הודעת הפתיחה».
- **«להוסיף חתימה בסוף כל הודעה»** + «חתימה».

## Priority

«החיבור המשותף ל-Priority» (ברירת מחדל) או «חיבור נפרד ל-WhatsApp» (כתובת ODATA, משתמש וסיסמת API). מצב **MOCK** מוצג כתג — Priority לא נקראת וקריאות מדומות. «בדיקת חיבור ל-Priority». **«בדיקת מספר לקוח»** — מזינים טלפון ורואים אילו אנשי קשר נמצאו, כמה קריאות פתוחות יש היום והאם יש סיסמה (בלי להציג אותה).

## התראות לצוות

«כתובות לקבלת התראות» — מייל (דרך [שרת הדואר של המערכת](/help/admin/mail)) כשפנייה דורשת טיפול: Priority נכשל, קריאה נמצאה אחרי שגיאה וכד'.

## אבטחה

- **ה-webhook ציבורי, אבל מוגן:** טוקן אקראי בנתיב (אפשר להחליף) ובנוסף, ב-Meta, אימות חתימה `X-Hub-Signature-256` (App secret) ו-`hub.verify_token` בהרשמה. אלה הנתיבים היחידים של המודול שפתוחים בלי התחברות.
- הסימולטור לעולם לא שולח לספק אמיתי.
- סיסמת הפורטל של הלקוח ([סקירה](/help/bots/whatsapp#מה-נכנס-לקריאה-ב-priority)) נקראת רק בשליחה.

### חומת אש ו-Cloudflare

אם הגישה לפורטל מוגבלת לפי IP, יש לאפשר את כתובות Meta (AS32934; הרשימה משתנה ומומלץ לעדכן מדי פעם, למשל `whois -h whois.radb.net -- '-i origin AS32934' | grep ^route`). גם בלי הגבלה — בקשות זרות נחסמות על ידי הטוקן והחתימה. הכתובת שהספק צריך היא **הכתובת הישירה** של הפורטל ולא של Cloudflare — ראו [גישה מרחוק](/help/admin/remote-access) (וכפתור העברת ה-webhook של Meta, שמחליף רק את הכתובת).

## ראו גם

- [סקירה](/help/bots/whatsapp)
- [תהליך והודעות](/help/bots/whatsapp-flow)
- [בוט טכנאים](/help/bots/wa-relay) (יכול לחלוק אפליקציית Meta)
