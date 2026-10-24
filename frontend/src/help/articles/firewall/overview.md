---
title: פיירוולים: מבט כללי
summary: מודול «פיירוולים» — ה-FortiGate של הלקוחות מדווחים לפורטל בעצמם: מה מתקבל, איך זה עובד (Automation Stitch), המסכים, ההרשאות, ומה הפורטל לא עושה (לא מתחבר לפיירוול)
order: 10
tags: פיירוולים, FortiGate, פורטינט, Fortinet, firewall, FortiOS, Automation Stitch, webhook, קושחה, VPN, רישיונות, גיבוי תצורה, firewall.view
routes: /firewall
permissions: firewall.view, portfolio.firewall
modules: firewall
link: /firewall
---

## מה זה

מודול **«פיירוולים (FortiGate)»** מרכז את המצב של ה-FortiGate של כל לקוח: דגם, גרסת קושחה, עומס, מנהרות VPN, רישיונות FortiGuard, בדיקות אבטחה בתצורה, גיבויי תצורה ופגיעויות בקושחה.

> [!IMPORTANT]
> **ה-FortiGate מדווח לפורטל — הפורטל לא מתחבר אליו.** הפורטל לא שומר סיסמאות של פיירוולים ולא נכנס לרשת של הלקוח. ה-FortiGate מריץ אצלו פקודות **קריאה בלבד** (`get` / `show` / `diagnose`) ושולח את הפלט בחיבור HTTPS יוצא.

## איך זה עובד

1. בפורטל יוצרים לחברה **טוקן** ומקבלים **בלוק פקודות** ל-FortiOS ([חיבור FortiGate](/help/firewall/connect)).
2. מדביקים את הבלוק פעם אחת ב-CLI של ה-FortiGate. הוא יוצר **Automation Stitch** ו-Webhook.
3. כל יום ה-FortiGate שולח סטטוס (ולפי ההגדרה — גם גיבוי תצורה); בכל שינוי תצורה ובאירועים (אתחול, HA, רישיון) — שולח מיד.
4. הפורטל מנתח, שומר ומתריע.

## מי יכול

| הרשאה | מה היא נותנת |
|---|---|
| «צפייה בפיירוולים» (`firewall.view`) | המסך `/firewall` — כל המכשירים וכל החברות |
| «הורדת גיבויי תצורה» (`firewall.backups`) | **הורדה והשוואה** של גיבויי תצורה (יש בהם סודות; כל פעולה נרשמת ביומן הביקורת) |
| «הגדרות וחיבור» (`firewall.settings`) | טוקנים והגדרות חיבור, מחיקת מכשיר, התראות, SFTP |
| «פיירוול של החברה» (`portfolio.firewall`) | רק הלשונית «פיירוול» בתיק לקוח; עריכה — הטוקן וההגדרות של החברה הזו |

## המסכים

- **`/firewall`** — כל ה-FortiGate: דגם, גרסה, פגיעויות הקושחה, האם מדווח, מנהרות VPN שנפלו, בדיקות חמורות, הרישיון הקרוב; אירועי 7 הימים; לשונית «פגיעויות FortiOS». ראו [הפיירוולים והדיווחים](/help/firewall/devices).
- **חברה** — «תיק לקוח» ← «פיירוול»: כרטיס לכל FortiGate, החיבורים והטוקנים.
- **FortiGate בודד** — «סקירה», «בדיקות אבטחה», «VPN וממשקים», «גיבויי תצורה», «נתונים גולמיים», «עדכוני קושחה».

## הנושאים

- [חיבור FortiGate](/help/firewall/connect)
- [הפיירוולים והדיווחים](/help/firewall/devices)
- [גיבויי תצורה ו-SFTP](/help/firewall/backups)
- [קושחה ופגיעויות](/help/firewall/firmware)
- [התראות](/help/firewall/alerts)
- [«לא מדווח» ודיווחים שנדחו](/help/firewall/troubleshooting)
