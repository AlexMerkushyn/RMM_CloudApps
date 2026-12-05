# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

## [2.58.0] - 2026-12-05

- **Deploy:** backend first (migrations `b3d5f7h9j1l4` — data only, gives `portfolio.work_procedures_add` / `_delete` to every group with `portfolio.work_procedures: write`; `c4e6g8i0k2m5` — `svc_tasks.co_assignees`; `d5f7h9j1l3n6` — `svc_tickets.closed_by_id`, filled from the timeline, and `closed_at` of tickets closed only in Priority; then restart api / worker / beat / voice), then the frontend. New permission `service_calls.presence` — nobody has it until given (today's «מנהל תורן» keeps fixing presence for his day). «מייל למי שקיבל משימה» is off by default. After the deploy choose «מנהל תורן קבוע» and «מחליף» once in Settings → «קריאות שירות» → «מנהל תורן» (until then nothing changes: the manager is the one set for the day). `scripts/tls/` unchanged.

### Added
- «קריאה כפולה» (owner 2026-12-04): the close code `duplicate` is now called «קריאה כפולה» («כפילות» before); with it the close window offers «מספר הקריאה המקורית (לא חובה)» — checked (a ticket of the portal, not this one), the closed ticket's event says «כפולה של …» and the original gets the event «קריאה כפולה נסגרה». Priority still gets «מבוטלת» (setting).
- «שינוי נוכחות של אחרים» (owner 2026-12-04): new permission `service_calls.presence` — «התחלת יום», the availability, where today and «סיום יום» of another user with a reason (`manager.can_fix_presence`; today's «מנהל תורן» has it for his day, as before through `is_manager`); «לוח המנהל» → «הצוות»: «שינוי נוכחות…» on every row (also without a presence yet) and «שינוי נוכחות של עובד…» for anybody; the window got «התחלת יום». The dashboard returns `can_fix_presence`.
- Next to «רענון מ-Priority» (owner 2026-12-04): «העתקת קישור לקריאה» and «תזכורת ביומן Outlook» — a title, when, duration, alarm; the description is the link + customer / contact / phone / subject / state / the ticket's text; «Outlook באינטרנט» (the compose form filled in) or «Outlook במחשב (.ics)» with the alarm. The portal never writes to a calendar (`SvcTicketShare.tsx`, `svcTicketShareUtil.ts` + vitest).
- The queue (owner 2026-12-04): the envelope «הלקוח השיב» has its own column «הודעה» before «דחיפות»; an open ticket with a new customer message is always first (whatever the sort, `_new_message_first`) and its row is lit in a soft peach — until a technician does something in it.

- «בעבודה עכשיו» (owner 2026-12-04, 2nd round — «I am the manager of the day and do not see where to start someone's day»): who may fix someone else's presence (`can_fix_presence`, also returned by `GET /presence`) gets ⋮ «שינוי נוכחות» on every row there and «שינוי נוכחות של עובד…» — not only on «לוח המנהל».
- A ticket's draft (owner 2026-12-04): the reply / note text, the mentions, the files picked for the reply, «שליחה כמייל ללקוח» and the open tab move with the ticket between the side panel and «דף מלא» and back (per ticket in the browser tab; the text parts also survive a reload — `svcTicketDraft.ts` + vitest).
- «גם במייל» on a reply in the conversation that also went to the customer by e-mail («המייל נכשל» with the reason when SMTP failed): the `reply_mail` event now carries `message_id`; older events are tied to the same person's reply ≤ 5 minutes before (`notices.mail_marks`).
- The queue's «מטפל» filter (owner 2026-12-04): one or several people and / or «ללא מטפל» (`GET /tickets?owners=<ids|none>`, `queue.owner_list`; kept in saved views); choosing a person shows every state.
- The queue's search finds a ticket by its customer as «תיק לקוח» does (owner 2026-12-04): the company's «דף הבית» data — tags, fields, contacts, texts — and the domains linked to it in «מעקב דומיינים» (`services/service_calls/company_search.py`, the twin of `homeUtil.portfolioText`, cached a minute).
- «משימות» (owner 2026-12-04): «עוד אחראים» — more people on one task (≤ 10; the task is «שלי» and may be acted on by each; the main one gone → the first of them is the main one; migration `c4e6g8i0k2m5` `svc_tasks.co_assignees`); a new task can carry its sub-tasks with their people at once (one save, all or nothing; `subtasks` in `POST /tasks`); «מייל למי שקיבל משימה» — an e-mail to every person a task was given to by someone else (a new task / sub-task, «למי», «עוד אחראים»; never to who gave it), Settings → «משימות», off by default, «גם משימות שנוצרות ממשימה חוזרת» optional (`task_mail.py`, system SMTP).
- «נהלי עבודה» (owner 2026-12-04): adding and deleting a procedure have their own permissions — `portfolio.work_procedures_add` «הוספת נהלי עבודה» and `portfolio.work_procedures_delete` «מחיקת נהלי עבודה» (none / write, each on top of read of the tab). `POST /companies/{cid}/work-procedures` needs add, `DELETE …/{pid}` needs delete; editing / ordering / reminders / answers stay on `portfolio.work_procedures:write`; `GET /work-procedures/assignable-users` is open to write OR add. Frontend: «הוספת נוהל» and the column «+» by `canAdd`, «מחיקה» by `canDelete`. Migration `b3d5f7h9j1l4` (data only) gives both to every group with `portfolio.work_procedures: write` — nobody loses anything on deploy.
- «קבוצות והרשאות» (owner 2026-12-04): what a group is given stands out — a category with something above «אין» gets an inline-start primary border, a light header and «N מתוך M ניתנו» (+ «עריכה X · צפייה Y»); empty categories stay grey; a given row is lit and bold; «ניתנו N מתוך M הרשאות» above the list; the switch «הצג רק הרשאות שניתנו». Computed from the edited, not yet saved levels.

- «דיווחים והצעות» → «עדכן את המדווח במייל» (owner 2026-12-04): «צירוף קובץ» — up to 5 files (10MB each, 20MB together; PDF, pictures, Word, Excel, ZIP, text, e-mail — checked by extension and first bytes like a reply's files), sent only in the e-mail, never stored; their names are kept with the message (`POST /feedback/{number}/notify-reporter-files`).

- «מנהל תורן קבוע» (owner 2026-12-05): module settings → «מנהל תורן» — a standing manager of the day and «מחליף כשהקבוע לא במשמרת» (`options.duty`); today's manager = the one set for the day in «לוח המנהל», else the standing one, and his «מחליף» while the standing one has not started the day / ended it (`manager.duty_info`; everything of the manager — assigning, the bell, «חזרה לתור», manager tasks — follows it). «לוח המנהל» and «מסך טלוויזיה» say «קבוע» / «מחליף». `GET /duty` → `now`, `standing`.
- «סגורות» (owner 2026-12-05): columns «נסגרה» (date and time) and «נסגרה ע״י» (who closed in the portal, «Priority» when it closed there); the last closed first, sortable by «נסגרה». Migration `d5f7h9j1l3n6` — `svc_tickets.closed_by_id`, filled from the timeline for tickets closed already; a close from Priority keeps the sync moment as `closed_at`.

### Changed
- «מסך טלוויזיה» redesigned (owner 2026-12-05): light and modern for the big screen in the technicians' room, scales from a laptop to 4K without scrolling — tiles «בלי מטפל», «חריגה מ-SLA», «בסיכון SLA», «הלקוח השיב», «פתוחות», «היום» (opened / closed); «קריאות פתוחות» — every open ticket, what needs someone first, ten a page turning every 15 s, the open ones by state; «במשמרת»; «יציאות היום»; «7 הימים האחרונים»; the manager of the day with «קבוע» / «מחליף»; «מסך מלא», the screen kept awake. Still no contact data and no actions (`manager.tv`: `tickets`, `states`, `today`, `week`, `visits`, `duty_source`).
- E-mail: a picture attached without a `cid:` reference is now a normal attachment, not an inline part — attached images of «מייל לעובדים» and of a reply to a customer show as attachments in every mail client (`domain_email_service._build_message`).
- «תזכורת ביומן Outlook»: the .ics button is «Outlook במחשב (‎.ics)» with a hint how to make Chrome / Edge open such files in Outlook at once («תמיד לפתוח קבצים מסוג זה») — a web page cannot add an event to Outlook classic without a file.

### Fixed
- Mail2Priority (owner 2026-12-04): a NEW ticket opened from an e-mail that answers a technician's e-mail sent from Outlook, or a customer's second e-mail after the first was not recognised, carried only the last message — the quoted earlier correspondence was cut. Now it goes under the new text («——— ההתכתבות הקודמת (מתוך המייל) ———», ≤ 20,000 characters, `body_extractor.extract_thread_text`); a reply to an existing ticket still adds only the new text.

## [2.57.0] - 2026-12-01

- **Deploy:** backend first (migration `a2c4e6g8i0k3` — `svc_tickets.wait_returned`, the template «אין מענה מהלקוח» made the default of the «המתנה» e-mail; then restart api / worker / beat), then the frontend; no new permissions; `scripts/tls/` unchanged. The auto-return is on by default (24 h): the first ticks return every ticket waiting more than a day, ≤ 20 a minute, each a Priority write while «כתיבה ל-Priority» is on — to hold it back, switch «להחזיר לתור…» off in Settings → «קריאות שירות» → «המתנה» right after the deploy (the tab appears only with this version).

### Added
- «שליחת מייל ללקוח» in the «המתנה» window (owner 2026-12-01): for «אין מענה מהלקוח» (the reasons are a setting) a box — the contact's e-mail from «עובדים» is filled in and marked, may be replaced or typed for this one send (never saved to «עובדים»); «תיאור» is the e-mail's text (a ready template fills it — «תבנית», the default chosen in settings); «שמירה ושליחה» moves the ticket to «ממתינה», writes the text as a reply to the customer (the conversation + Priority) and e-mails it with the sender's signature (subject `[SC…]`, Reply-To Mail2Priority). Everything is checked before the move.
- «ממתינה» more than a day → back to «ממתינה להקצאה» by itself (owner 2026-12-01): `wait_return.run` every minute in the tick (counted from the wait's own date when it is later; ≤ 20 a run), the same path as «שחרור» («לשיבוץ» + «מעבדה» in Priority through the outbox, timer / hand-over / reminder ended), the mark «הייתה בהמתנה» in the queue and the card (the reason, since when, who had it), the event «חזרה לתור מ«ממתינה»», and a pop-up «חזרה לתור מ«ממתינה»» at the manager of the day (everyone with «שיבוץ וניהול» while nobody is on duty; several at once = one pop-up).
- Settings → «קריאות שירות» → new tab «המתנה»: «להחזיר לתור קריאות שממתינות יותר מדי» + «אחרי (שעות)» (default on, 24), the e-mail switch, «בסיבות», «מסומנת מראש», «תבנית ברירת מחדל»; «תבניות» marks the default. Migration `a2c4e6g8i0k3`: `svc_tickets.wait_returned` and a ready template «אין מענה מהלקוח» made the default.

## [2.56.2] - 2026-12-01

- **Deploy:** backend (no migrations; restart api / worker / beat), then the frontend; no new permissions; `scripts/tls/` unchanged. After the deploy: «שוב» on the failed cancel rows of SC26000822 (#274) and SC26001313 (#167); «ביטול» on #283 (SC26000828) and #479 (SC26001362) — already cancelled in Priority by hand.

### Fixed
- Cancel in Priority still refused after 2.56.1 (owner 2026-12-01, addendum to `svc-cancel-2026-12-01`: SC26001362 «לקריאה זו שובצו טכנאים…» with «לטיפול» already «מעבדה»): Priority also counts «שיבוץ» → «עד תאריך» (EDATE) as assigned. The unassign PATCH now empties it with Priority's empty date 1988-01-01 (null is ignored, "" is a 400 — checked live on SC26000828); a call with EDATE set is unassigned before the cancel, not after a refusal. No migrations.

## [2.56.1] - 2026-12-01

- **Deploy:** backend (no migrations; restart api / worker / beat), then the frontend; no new permissions; `scripts/tls/` unchanged. After the deploy press «שוב» on the failed cancel rows (SC26000822 #274, SC26000828 #283, SC26001362 #479, SC26001313 #167).

### Fixed
- Cancel in Priority still failed on production (owner 2026-12-01, AI report `svc-cancel-2026-12-01`: SC26000822 / 828 / 1362 — «HTTP 400: שורה 1- - חסר לטיפול»): «לטיפול» (TECHNICIANLOGIN) is required in Priority, so taking the technician off puts the first «nobody yet» login (`rules.unassigned_logins`, «מעבדה» — what the calls cancelled by hand carry) instead of "", TECHNICIANLOGIN2 / 3 are cleared; the cancel write never carries a technician; a call that already has «מעבדה» and no helpers gets only the cancel; without a «nobody yet» login nothing is sent and the row fails with the reason. The stuck rows go on «שוב».

## [2.56.0] - 2026-11-29

- **Deploy:** backend first (migration `z1d3f5h7j9l2` — `svc_tickets.helpers`; then restart api / worker / beat), then the frontend; no new permissions; `scripts/tls/` unchanged. New rules setting `unassign_call_types` (default «מבוטלת», «מבוטלת לקוח»).

### Added
- «טכנאים נוספים» (owner 2026-11-29): besides the owner a ticket may have up to two more technicians — «טכנאי נוסף» on the ticket (the owner or a manager), «טכנאים נוספים (לא חובה)» in «שיבוץ ל…»; they see the ticket in «הקריאות שלי» / «היום שלי», get the «צורפת כטכנאי נוסף לקריאה» pop-up, the queue shows «+N». In Priority they are TECHNICIANLOGIN2 / 3 (by «שם ב-Priority»; written through the outbox, a change in Priority is followed). Migration `z1d3f5h7j9l2` (`svc_tickets.helpers`).

### Fixed
- Cancelling a ticket that has technicians in Priority (owner 2026-11-29, SC26001313: «HTTP 400: לקריאה זו שובצו טכנאים ולכן יש לבטל את השיבוץ לפני ביטול הקריאה»): before writing a cancel call type (setting «סוגי קריאה שלפניהם מבטלים את השיבוץ ב-Priority», default «מבוטלת» / «מבוטלת לקוח») the outbox clears TECHNICIANLOGIN / 2 / 3 in Priority (one PATCH, op `svc_unassign`), then cancels; on that refusal for another call type it clears and sends once more; a write that failed this way goes on «שוב». The portal keeps its owner / helpers.

## [2.55.0] - 2026-11-28

- **Deploy:** backend first (migration `y3c5e7g9i1k4` — `svc_tasks.due_mode`, `svc_reminders.auto`; then restart api / worker / beat), then the frontend; no new permissions; `scripts/tls/` unchanged.

### Changed
- «משימות» follows the owner's «Service Calls Tasks» handoff (design_handoff_service_calls/README.md §14, `Service Calls Tasks.dc.html`): «סוג:» / «של:» as compact dropdown buttons (blue while set), sticky group headers, the whole row opens the task window, a sub-task's «טופל» is a small ✓ (40px indent), a footer line; the task window 1040px — crumbs with the title, the state pill with its dot, title 22/700, the module link under it, a result banner when closed, the description as text, files with a type badge, «הכול / רק תגובות» and the composer with the avatar; the side on #F8FAFC — «טופל» full width, «עריכה» / «ביטול המשימה», «עמודה» and «עדיפות» as segments, the reminder as a dashed purple card; the new-task form — templates as chips, «למי» as the chip + «אליי», «עדיפות» as a segment; «טופל» — «איך נסגרה» as chips; the reminder pop-up — a purple header, one at a time, «אישור» / «לקחת אליי» / «אישור ופתיחה»; the reminder dialog's quick times as purple pills; «משימות קבועות» as one list card (a 44px tile «יומי / שבועי / חודשי» + time, «הבאה», whose, «פעילה», the row opens the edit); «דוחות» — the period as a segmented control, six tiles in a row, the titles inside the tables' cards.

### Added
- Tasks, «עד תאריך» / «מועד קבוע מראש» (owner 2026-11-28: «не до определённого числа, а в конкретное число и время — например перезагрузить терминальный сервер 10.12.26 в 18:30»): every date of a task (the new / edit form, the task's window, the ticket card's «עוד פרטים», the bulk «מועד…», a ticket's «המתנה») is either «until» or a fixed moment. A fixed moment shows in purple «📌 ב-…» («עבר המועד» after it) and pops up at that moment for whose the task is, like «תזכורת» (an `auto` reminder kept equal to the due; a person's own «תזכורת» stays beside it; «עד תאריך» / closing the task cancels it, reopening brings it back). A ticket's «המתנה» with «מועד קבוע מראש» always sets the pop-up; with «עד תאריך» the «חלון תזכורת» switch is off by default. Migration `y3c5e7g9i1k4` (`svc_tasks.due_mode`, `svc_reminders.auto`).

## [2.54.0] - 2026-11-28

- **Deploy:** backend first (migrations `u8x0z2b4d6f8` — `user_mail_signatures`, `v9y1a3c5e7g9` — tasks never deleted / `svc_tasks` columns, `w1a3c5e7g9i2` — task notes / recurrences / templates / prefs, `x2b4d6f8h0j3` — `svc_reminders` / `svc_reminder_acks`; then restart api / worker / beat), then the frontend; no new permissions; `scripts/tls/` unchanged. Off by default: tasks from other modules, the morning e-mail, escalation.

### Added
- «משימות» — the tasks module of «קריאות שירות» (owner 2026-11-28): a tab next to «תור הקריאות» with every task of the portal — «שלי» / «כל הפתוחות» / «בלי אחראי» / «שיצרתי» / «באיחור» / «ארכיון», kind / whose / search. «משימה חדשה» for any active user of the portal (one without «קריאות שירות» sees only his tasks — on the tasks page and in the bell), optional ticket, due, priority. «טופל» moves a task to the archive and, for a ticket, can close the ticket too (the normal close — owner only, «איך נסגרה»). Tasks are never deleted (the database refuses it); «ביטול» / «פתיחה מחדש». The portal turns by itself (every minute, once per reason, closed automatically when the reason is gone): «ממתינה» with the new «תיאור / סיבה» of «המתנה», late visits / quotes / lab jobs, the customer answered and nobody replied for 30 minutes, «מועד יעד» passed, SLA breach, a failed write to Priority, a question asked in an internal note, a hand-over waiting, a VIP ticket nobody took, a low survey rating — each a switch in the settings (tab «משימות»). A ticket's task follows whoever has the ticket (none → the manager of the day). «היום שלי» → «המשימות שלי» shows the same with «טופל». Migration `v9y1a3c5e7g9` (svc_tasks columns + no-delete trigger, svc_tickets.wait_note); API `/service-calls/tasks…`.
- «הפרופיל שלי» → «חתימה למיילים» (owner 2026-11-28): text lines and an optional picture (logo / photo, resized to ≤ 320×160, «לצד הטקסט» / «מעל הטקסט» / «מתחת לטקסט»), added automatically to the e-mails a user sends through the portal — «שליחה כמייל ללקוח» and «עדכון ללקוח» in a ticket (instead of «בברכה, <name>» / «צוות התמיכה»), «מייל לעובדים» («לצרף את החתימה שלי», on by default). The picture goes inline (`cid:`). Migration `u8x0z2b4d6f8` (`user_mail_signatures`); API `GET/PUT /users/me/signature`, `POST/DELETE /users/me/signature/image` (own only).
- Service calls (owner 2026-11-28): «תבנית» (the module's reply templates) is always in «תשובה ללקוח» — also when it goes by e-mail — and in «עדכון ללקוח»; the e-mail confirm and «עדכון ללקוח» show the signature that will close the e-mail.
- Ticket page: every phone of the contact (the employee's mobile, the ticket's, work, the company's own «טלפון» fields — each number once, labelled); «התקשרות» offers them all.
- Ticket page: «המחשב של …» — the contact's ScreenConnect computers with the details of our copy (user, system, maker / model, serial, CPU / RAM, IPs / MAC, times).
- «נהלי החברה» in a ticket: on the page a link «נהלי החברה (n)» — hover opens the company's «נהלי עבודה» one under the other (critical red, important orange, others green), hovering one shows its text, «פתיחת נהלי החברה»; in the side panel the tab «נהלי חברה» after «זמנים».

### Added (2026-11-28, «משימות» 2nd round — every proposal, everything configurable; migration `w1a3c5e7g9i2`)
- Tasks: «לוח» (columns «חדשה / בעבודה / ממתינה», names configurable, drag a card), the task's window (checklist, sub-tasks, files, «תגובות והיסטוריה» — who changed what), «פעולה על כמה משימות» (למי / מועד / עדיפות / עמודה / טופל / ביטול — each task through its own checks), «תבניות משימה» (module settings), «משימות קבועות» (every day / week / month at a time), «דוחות» (per person / kind: done, on time, average time, open, late), the morning e-mail «המשימות שלך» (off by default; each user's «המייל היומי שלי»), escalation of overdue tasks (once, to the manager of the day or a chosen user; bell / reassign / e-mail).
- Tasks from the other modules (off by default, from local copies only): Acronis failed / missing backup, FortiGate not reporting / FortiOS update / vulnerable FortiOS, domain / SSL expiring, Microsoft 365 security alerts, a missed call no ticket took — each source with its assignee, priority and limits; closed by itself when the problem is gone.
- Ticket card: «משימה» gives a task right away to anyone of the portal with a description and priority; «למי» reassigns an open task in place; a task's title opens its window. «תיק לקוח» → «קריאות שירות»: the company's tasks and «משימה חדשה לחברה».
- Settings → «משימות»: panels for the automatic tasks of tickets and of the other modules, «חלקי המודול» (11 switches — a part switched off is refused by the API too), the board's column names, the morning e-mail («שליחה לדוגמה אליי»), escalation, templates.

### Added (2026-11-28, «משימות» 3rd round — the design, two-click assign, «תזכורת»; migration `x2b4d6f8h0j3`)
- Tasks redesigned like the module's other screens: the views as the boards' segmented control, the tabs with dots and counts, the open tasks grouped «באיחור» / «להיום» / «בהמשך» / «בלי מועד»; each row — the column's dot, the title, what it is about under it (kind only for what the portal made, ticket, company, checklist bar, reminder, until when), whose as an avatar, «טופל», ⋮.
- Sub-tasks under their main task: indented and joined by a line, folded / unfolded with «↲ N/M», a quick «תת-משימה» (title + Enter) at the end; a sub-task shown alone says «חלק מ«…»». The board's cards (now the boards' columns / cards) show the sub-tasks' progress and a sub-task's main task. The ticket card and «תיק לקוח» nest them too.
- «למי» in two clicks everywhere (list, board, window, ticket card): the avatar opens the people — search, «אליי» first, «בלי אחראי»; nobody — a dashed amber «שיוך». The form has «אליי»; the ticket card adds a task in one line (title, avatar, Enter; «עוד פרטים» for due / description / priority / «חובה»).
- The task's window in two parts: the content (description, checklist, sub-tasks under a line with an inline add, files, a timeline of comments + history) and a side of properties changed in place («למי», «עמודה», «עד מתי», «תזכורת (חלון קופץ)», «עדיפות», ticket, company, kind, who made it). A sub-task opens in the same window with «תת-משימה של «…»» back to its main task.
- «תזכורת בתאריך ובשעה» (owner: «не до определённого числа а именно в определённое число и время»): a task's reminder at an exact moment (quick times, a note; «ממתינה» until then and back to its column when the time comes — the tick), and a ticket's «המתנה» with «חוזרים לטיפול ב… — תאריך ושעה» + «חלון תזכורת בדיוק בזמן הזה». At the time a modal pop-up opens in every open tab of the portal — of whose the task / ticket is, or everyone who works on tickets when nobody is (setting: or the manager of the day) — and closes only with «אישור» («אישור ופתיחה», «לקחת אליי» for a task with nobody); confirmed in one tab, it closes in the others (BroadcastChannel); the browser's timers bring it at the minute (the answer lists the next hours). New tables `svc_reminders` / `svc_reminder_acks` (never deleted), settings `features.reminders` (on) and `reminders.nobody` / `reminders.days`.

### Fixed
- Ticket page (owner 2026-11-28, «I don't see it»): «המחשב של …» and «נהלי החברה» were shown only when there was something to show (on DEV: no ScreenConnect copy, no procedures for the tickets' companies) — now both are always on the full page: «המחשב של …» says why it is empty (no right / ScreenConnect not synced / no company / no group linked / no employee / no computer linked), offers the company's computers whose logged-in user is the contact («לקשר לעובד» — the portal's own link) and shows the ScreenConnect computers tied to the ticket; «נהלי החברה (0)» opens «עדיין אין נהלים…» with «פתיחת נהלי החברה» (card `procedures_access`, `devices.computers` — `assets.computers_state`).

## [2.53.0] - 2026-11-28

- **Deploy:** backend first (migration `t7w9y1a3c5e7` — `m2p_settings.ignored_senders`, then restart), then the frontend; no new permissions; `scripts/tls/` unchanged.

### Added
- Service calls, «תשובה ללקוח» (owner 2026-11-28): «שליחה כמייל ללקוח» — the reply also goes by e-mail to the contact's address in «עובדים», after a confirm with the address («האם את/ה בטוח/ה שברצונך לשלוח מייל לכתובת …?»). Sent through the system mail with the reply's files; the subject carries `[SC…]` and Reply-To is the Mail2Priority mailbox, so the customer's answer comes back into the ticket in Priority and into the portal's conversation. Only the ticket's owner; checked before the reply is saved; a failed e-mail is recorded and the reply stays.
- Mail2Priority (owner 2026-11-28): «שולחים שהמערכת מתעלמת מהם» — addresses / `@domain`s whose e-mails never open a ticket and stay in the folder untouched (log: «התעלמות (שולח ברשימה)»); their reply to an existing ticket (the number in the subject, or the thread of a logged e-mail) still goes into it. Migration `t7w9y1a3c5e7`.
- Mail2Priority marks a ticket it appended a reply to, so «קריאות שירות» reads it on the next runs — the customer's answer shows in the portal conversation within minutes.
- Service calls (owner 2026-11-28): the contact's ScreenConnect computers (from «עובדים» → «מחשבים») show at once — icons next to the phone and «המחשבים של …» in «קשור» → «ציוד», with «קישור לקריאה».
- Employees, «מחשבים» (owner 2026-11-28): one click on a computer's icon opens «התחברות» (ScreenConnect Join) / «פתיחה בדף «מחשבים»» (the company's «מחשבים» tab with that computer open, `?machine=`) / «המחשבים של …»; the same window in tickets.

### Changed
- Service calls, lab board: the column «מוכן להחזרה» is now «מוכן להחזרה / הספקה».

### Fixed
- «עדכון ללקוח»: a failed SMTP send was recorded as sent (`send_html` returns the error instead of raising) — now «נכשל» with the error.

## [2.52.3] - 2026-11-27

- **Deploy:** backend first (restart), then the frontend; no migrations; no new permissions; `scripts/tls/` unchanged.

### Changed
- Employees, «השוואה ובחירה» (owner 2026-11-27, 3rd round: «part has the empty option and part doesn't»): every «(ריק)» now has a radio. Where the empty value is not allowed — «שם מלא», a required field, a column only Priority sets for a linked employee («מזהה הלקוח (FIRM)», «מזהה איש הקשר ב-Priority», «סטטוס ב-Priority») — the radio is disabled, with the reason in a tooltip and in «הסבר» (backend `empty_why`). Those columns stay non-emptiable: emptying them would change nothing, and the customer / contact ids would cut the Priority link.

## [2.52.2] - 2026-11-27

- **Deploy:** backend first (restart), then the frontend; no migrations; no new permissions; `scripts/tls/` unchanged.

### Changed
- Employees import, «השוואה ובחירה» (owner 2026-11-27, 2nd round): no separate «ריק» column — the empty value is chosen with the radio next to «(ריק)» on the side that has none (e.g. «שורה 81 בקובץ»). It is now allowed for a writable Priority column of a linked employee too: Priority keeps its value and the empty one waits for «שליחה ל-Priority» (sent as an empty value); a column only Priority sets still cannot be emptied. «לאחד ולהחיל על כל השורות» repeats the chosen column: another row gets that column's value, and an empty one becomes «ריק» only if «(ריק)» was chosen.

### Added
- Employees import, check step: «להציג רק שורות עם התאמה — לעובד קיים או ל-Microsoft 365» hides the new rows (decisions and the import are unchanged).

### Fixed
- The red panda (feedback) could not be pressed while a dialog was open — it was under the backdrop. It now stays above open dialogs (not above its own form), and its screenshot includes the dialog.

## [2.52.1] - 2026-11-27

- **Deploy:** backend first (restart), then the frontend; no migrations; no new permissions; `scripts/tls/` unchanged.
- **Импорт работников из Excel — окно «השוואה ובחירה»** (владелец, 2026-11-27):
  - Сторона существующего работника теперь подписана «העובד הקיים», а под именем — «מקור: …». Раньше колонка называлась по источнику работника, «Microsoft 365», и выглядело, будто импорт сверяет с M365 при снятой галочке. На деле сравнение всегда шло с работниками портала, а галочка M365 касается только новых строк. Подсказки — «יושלם מהעובד הקיים».
  - Колонка «ריק»: в поле с разными значениями и в поле, которое иначе заполнилось бы с другой стороны, можно оставить пусто (например, «מספר עובד»). Нельзя для «שם מלא», для обязательного поля и для колонки Priority у связанного с Priority работника. Бэкенд: `employee_links.EMPTY_SIDE`, `can_empty` в сравнении; `merge` принимает выбор и для полей «יושלם». Невыбранное значение из M365 / AD записывается в `decisions` и не возвращается синхронизацией.
  - «לאחד ולהחיל על כל השורות (N)»: выбор одной строки становится правилом для остальных похожих строк — по каждому полю «из файла», «у существующего» или «пусто» (`bulkChoices.ts`: `patternOf` / `choicesFrom` / `applyPattern`). Статус не переносится; строки, решённые вручную, не трогаются.
  - **Главная причина «сравнения с M365»:** импорт считал «существующими» всех работников компании в базе, включая пользователей M365 / AD, которые ждут «אישור לעובדים» и на странице «עובדים» не видны. Теперь существующие — только те, кто на странице (`employee_identity.is_core`). Строка, похожая на ожидающего, становится новой с пометкой «ממתין ב«אישור לעובדים»» (подсказка поставить галочку M365). С галочкой M365 и правом `portfolio.employee_approve` такой пользователь подбирается для строки, и импорт одобряет его ожидающую строку с выбранными значениями, а не создаёт вторую (`entry.m365.waiting`; в истории — «אושר לעובדים וקושר…»). Без этого права ожидающий пользователь не подбирается.
  - Тесты: `test_employee_import_m365_devices.py::test_users_waiting_for_approval_are_not_existing`, `test_employees.py::test_import_compare_existing_label_and_empty_choice`, vitest `bulkChoices.test.ts` (+4), новый e2e `employees-import-empty-all.e2e.cjs` (11/11), `employees-import-bulk.e2e.cjs` 7/7.
  - Справка: «ייבוא עובדים מ-Excel», «הוספה ועריכה של עובד».

## [2.52.0] - 2026-11-26

- **Deploy:** backend first (migrations + restart), then the frontend; no new permissions; `scripts/tls/` unchanged. Две миграции — `r5u7w9y1a3c5` (триггеры на `svc_tickets`) и `s6v8x0z2b4d6` (таблицы `employee_devices`, `device_pairs`; в настройках работников всех компаний — поля «שם פרטי» / «שם משפחה»; имя работников, не связанных с Priority, у которых заполнены оба поля, пересобирается «имя фамилия» с записью в истории — на DEV это 24 работника). Новых прав нет.
- **«קריאות שירות»** (владелец, 2026-11-26):
  - Очередь обновляется сама каждые 20 с (и сразу при возврате на вкладку браузера). Новые тикеты попадают в таблицу без перезагрузки и на один цикл подсвечиваются (`svc-row-new`). Пока курсор над таблицей, они ждут (полоска «N קריאות חדשות נכנסו · הצגה») и входят, как только курсор уходит — строки не прыгают под мышью (правило 2026-11-24). Маленькая кнопка ↻ «רענון הרשימה» (`svc-refresh`) в строке фильтров, в подсказке — время последнего обновления. Читается только наша БД, без обращений к Priority.
  - Тикеты хранятся вечно: в коде удаления тикетов не было и нет, а теперь база отказывает в `DELETE` / `TRUNCATE` для `svc_tickets` (триггеры `svc_tickets_no_delete` / `svc_tickets_no_truncate`, функция `svc_tickets_keep`). Сообщения, события, файлы и время держатся на тикете через `ON DELETE CASCADE` и тоже сохраняются. Обойти может только сессия с `svc.allow_ticket_delete = on` — это делает лишь очистка тестов (свои тикеты «SVT…»).
  - Тикет, отменённый в Priority, показывает статус Priority — «ביטול מהלקוח» (или «מבוטלת»), а не общее «בוטלה»: очередь, карточка, «היום שלי», инциденты, «תיק לקוח», отчёты, событие «state_from_priority». Состояние остаётся `cancelled` (вкладка «בוטלה», фильтры и отчёты не меняются). Только `settings.state_label` / `label_of`.
  - Справка: «קריאות שירות: מבט כללי».
- **«עובדים» — импорт, имя, компьютеры** (владелец, 2026-11-26):
  - «שם מלא» = «שם פרטי» + «שם משפחה», как в Priority, во всех компаниях. Оба поля есть у каждой компании (где не было — добавлены, ключи `first_name` / `last_name`), их нельзя удалить или скрыть. Когда оба заполнены, «שם מלא» собирается из них и в форме не редактируется; когда одно пустое — остаётся введённое / импортированное. У связанного с Priority работника имя — из Priority. Синхронизация M365 / AD тоже собирает имя из этих полей, а не из Display Name. Настройка «שם העובד מורכב מ…» убрана из «שדות».
  - Импорт из Excel: сверка с Microsoft 365 только по галочке «לבדוק התאמה מול Microsoft 365» (по умолчанию выключена). Новая строка сравнивается с пользователями M365 компании (мейл → телефон → имя, один свободный пользователь на строку). Для каждого поля — откуда брать значение: шаблон для всех строк («Excel, ואם ריק — Microsoft 365», «רק Excel», «רק Microsoft 365», «להשאיר ריק»…) с кнопкой «להחיל על כל העובדים» (запоминается для компании, `employee_settings.import_m365`) и «בחירת מקור» в строке — Excel / Microsoft 365 / пусто, даже если в одном из источников пусто; «לא אותו אדם». Новый работник связывается с пользователем M365 (одобрен, сразу на «עובדים»), невыбранные значения M365 не возвращаются при синхронизации.
  - Новый шаг импорта «מחשבים»: каждому новому работнику — компьютер ScreenConnect (только компьютеры компании, по умолчанию только свободные, поиск по вводу; «הצגת כל מחשבי החברה» — и занятые, тогда вопрос «מחשב משותף» или перенести), «הצעה לפי המשתמש המחובר», и компьютер Acronis.
  - Страница «עובדים»: колонка «מחשבים» (значки ScreenConnect по статусу и значок Acronis) и окно «המחשבים של …» — привязать / отвязать / общий компьютер / перенос, связь ScreenConnect ↔ Acronis (предложение по серийному номеру, MAC или имени). Всё это — только связи в портале; в ScreenConnect и Acronis ничего не пишется. При объединении работников компьютеры переходят к оставшемуся. Новый API `/companies/{id}/employees/devices` (`routers/employee_devices.py`).
  - Тесты: `tests/test_employee_import_m365_devices.py` (4), обновлены `test_employees.py`, `test_ad_sync.py`; vitest `importSources.test.ts`; e2e `employees-import-m365-devices.e2e.cjs` (19/19).
  - Справка: новая статья «המחשבים של העובד — ScreenConnect ו-Acronis»; обновлены «ייבוא עובדים מ-Excel», «שדות, עמודות ותצוגות», «הוספה ועריכה», «רשימת העובדים».
- **Пять просьб владельца** (2026-11-26):
  - Тикет в боковой панели: щелчок по компании открывал белую страницу — ссылка вела на `/portfolio/<id>`, а такого маршрута не было. Добавлен маршрут `/portfolio/:id`, он переходит на первую доступную вкладку компании; так же исправлена ссылка на компанию в звонках «עוזר קולי».
  - Щелчок по контакту тикета открывает «עובדים» с `?emp=<id>`: строка этого работника выделена жёлтым с оранжевой полосой, таблица переходит на её страницу и прокручивает к ней. Поиск и фильтр сбрасываются, если они её прячут.
  - «דחיפות» тикета: «רגילה» (зелёный), «גבוהה» (коричневый), «בהול» (красный) вместо «נמוכה / בינונית / גבוהה» (зелёный / жёлтый / красный). Тексты настроек и ошибки проверки — под новые названия. Ключи настроек `yellow_hours` / `red_hours` не менялись.
  - «נהלי עבודה»: в дочерней компании видны все процедуры главной компании (и её главной, по цепочке `parent_id`, `services/company_tree.py`). Они стоят в конце колонки с пометкой «מהחברה הראשית «…»». В дочерней компании их можно читать и подтверждать, но не править, перетаскивать или удалять (404); в процедуре есть ссылка на главную компанию. В тикете дочерней компании тоже предлагаются процедуры главной.
  - Microsoft 365 → «משתמשים» (и вкладка M365 в «תיק לקוח»): кнопка «ייצוא ל-Excel» — Excel или CSV ровно тех строк, что видны после поиска и фильтров. Новый маршрут `POST /m365/users/export`: строится из нашей копии, ячейки через `safe_row`, запись в журнал аудита `M365_USERS_EXPORT`.
  - Тесты: `test_work_procedures.py::test_main_company_procedures_shown_in_children`; `test_m365.py` (экспорт); `test_service_calls.py` (названия срочности, процедуры главной компании в тикете). Проверка в браузере на временных серверах: 5/5.
  - Справка: «קריאות שירות: מבט כללי», «הגדרות קריאות שירות», «רשימת העובדים», «נהלי עבודה», «משתמשים, רישיונות וקבוצות», «חברות».
- **Телефония — план на потом:** Linphone на мобильном интернете (`docs/asterisc/PLAN_LINPHONE_MOBILE_DATA.md`), ничего не менялось.
- **Mail2Priority** (владелец, 2026-11-26): клиент, запросивший уведомление о прочтении, получал от support@ «Not read: … was deleted without being read» — Exchange отправлял его, потому что мы удаляли оригинал письма непрочитанным (через несколько секунд после прихода). Теперь оригинал сначала помечается прочитанным (`\Seen`, отдельный STORE), а затем `\Deleted` (`imap_rewriter.rewrite_subject`). Папки, темы и копии — как раньше. Тест `test_new_ticket_created_and_moved` проверяет порядок.

## [2.51.1] - 2026-11-25

- **Deploy:** frontend only — no migration, no new permissions.
- **«קריאות שירות» — очередь** (владелец, 2026-11-25):
  - «הלקוח השיב» (новое сообщение клиента) теперь маленький красный конверт (`MailOutline`, `svc-row-replied`) вместо красной точки: в очереди и в «הקריאות שלי» на «היום שלי».
  - В «פתוחות» вкладки «בטיפול», «ממתינה», «הגעה ללקוח» (выезды), «הצעת מחיר» и «מעבדה» видны всегда, даже пустые (`ServiceCallsPage.ALWAYS_TABS`). Остальные состояния — только при ненулевом счётчике, как раньше.
  - Справка: «קריאות שירות: מבט כללי».

## [2.51.0] - 2026-11-25

- **Deploy:** two migrations — `p3s5u7w9y1a3` (data only: open lab jobs «בתיקון» `repair` → «הכנה / תיקון» `diagnosis`) and `q4t6v8x0z2b4` (`svc_tickets.urgency` / `urgency_by` / `urgency_at`, `svc_files.message_id`); `update.sh` runs them. One new permission — «קביעת דחיפות» `service_calls.urgency` (no group has it by default; Creator always). «כתיבה ל-Priority» is not changed. New: files attached to a reply go to the ticket's attachments in Priority (one POST each, only while «כתיבה ל-Priority» is on).
- **«קריאות שירות» — 7 пунктов владельца** (2026-11-25):
  - **«פתוחות» / «סגורות» и закрытие, не дошедшее до Priority** (пункты 2 и 7). Скриншоты владельца: тикеты «נסגרה» стояли в «פתוחות», а массовое «נסגרה» их пропускало («סגורה»). Причина: переключатель смотрел только на `prio_active` Priority, а закрытие в портале в Priority не дошло: «כתיבה ל-Priority» выключена, или старая запись статуса отменена как `LEGACY`, а портал предлагал «מעבירים את הקריאה שוב», хотя тикет уже закрыт. Теперь:
    - «סגורות» = закрыт в портале ИЛИ в Priority (`routers/service_calls._open_cond`, по тому же правилу, что и «לוח המנהל»). Строка такого тикета несёт `prio_open`, в столбце «מצב» оранжевым «עוד פתוחה ב-Priority» (`svc-row-prio-open`).
    - В карточке оранжевая плашка с причиной (`PrioOpenNote`, `svc-prio-open`) и кнопка «שליחת הסגירה שוב ל-Priority» (`svc-resend-close`, `POST /tickets/{docno}/resend-close`). Кнопку видят владелец, менеджер дня и «שינוי מצב לכמה קריאות».
    - Массовое «נסגרה» для такого тикета делает то же самое: предпросмотр «הסגירה תישלח שוב ל-Priority», после выполнения «הסגירה נשלחה שוב».
    - Повторная постановка `actions.resend_close` ставит в очередь только «סוג קריאה» закрытия и не меняет ни тикет, ни владельца, ни техника; событие `close_resent`.
    - Отказы `actions.close_resend_refusal` с текстом причины: закрытие уже ждёт в очереди; есть неудачная запись («שוב» / «ביטול» на ней); в настройках нет «סוג קריאה» для закрытия; в Priority тип уже «סגורה», а статус не закрылся — это закрывают в самом Priority.
  - **«דחיפות»** (пункт 3; `services/service_calls/urgency.py`). Новый первый столбец очереди и точка в шапке карточки (`SvcUrgency.UrgencyChip`, `svc-urgency`): зелёная «נמוכה», жёлтая «בינונית», красная «גבוהה», цвета как у SLA.
    - Автоматически берётся старший из двух уровней. SLA: риск → жёлтый, нарушение → красный. Время с открытия: пороги `options.urgency.yellow_hours` / `red_hours`, по умолчанию 4 / 24 ч. Затем VIP поднимает на один уровень. SLA и VIP отключаются переключателями.
    - Вручную уровень ставит только новое право «קביעת דחיפות» `service_calls.urgency` (`POST /tickets/{docno}/urgency`, `level` 1–3 или `null` = «אוטומטית»; событие `urgency`). Хранится только в портале (`svc_tickets.urgency`), в Priority не пишется.
    - Сортировка по столбцу использует то же правило в SQL (`urgency.sql_level`, ключ `urgency` в `QUEUE_SORTS`).
    - Настройки: «ניהול» → «קריאות שירות» → новая вкладка «דחיפות» (`SvcUrgencyPanel`). У закрытого тикета уровня нет.
  - **«חזרה» на странице тикета** (пункт 4): возвращает туда, откуда пришли. «דף מלא» в боковой панели передаёт `state.from` (страница вместе с `?t=`); иначе используется история браузера; для ссылки извне — очередь. Подпись по странице: «להיום שלי», «ליציאות, מעבדה והצעות», «ללוח המנהל», «לתור».
  - **Мобильный контакта** (пункт 5): в тикете, на досках и в «היציאה שלי» («חיוג») показывается `contact_mobile`, то есть мобильный связанного сотрудника из «עובדים». Если его нет, показывается PHONENUM тикета, обычно офисный. В «התקשרות» мобильный идёт первым.
  - **Календарь в «היציאה שלי»** (пункт 1): ‹ / › по дням, поле даты, «היום» (`svc-my-prev` / `svc-my-next` / `svc-my-day-pick` / `svc-my-today`). За выбранный день показываются все выезды техника, в том числе давние: выезды не удаляются. Отменённые показываются пунктиром с «בוטלה» и только «פרטים…». Дата своя, отдельная от даты планирования (`useBoards(…, myDay)`), `GET /field/my?day=` отдаёт и `cancelled`.
  - **Файлы в ответе клиенту → вложения тикета в Priority** (пункт 6). Это изменение правила «файлы портала никогда не уходят в Priority»; исключение — только вид `reply`.
    - В «תשובה ללקוח» добавлена кнопка «קובץ» (`svc-reply-attach`): до 5 файлов (`files.REPLY_MAX_FILES`), до 10MB каждый (`files.PRIORITY_MAX_BYTES`). Типы как у внутренних файлов, кроме спецформатов. Можно отправить файлы без текста.
    - `POST /tickets/{docno}/reply-files` → `actions.reply_with_files`. Только владелец тикета. Сначала проверяются все файлы, и сохраняются либо все, либо ни один. Текст идёт обычным APPEND, каждый файл — `svc_files` вида `reply` с `message_id` и отдельной строкой outbox `file`.
    - `outbox._file` делает один POST в `EXTFILES_SUBFORM` (`EXTFILENAME` = data: URI base64, `EXTFILEDES` = имя, `retries=1`, операция `svc_file_put`). После неудачной попытки сначала читается список имён (`svc_files_get`, без `EXTFILENAME`), чтобы не прикрепить файл дважды.
    - В переписке файлы показываются под текстом ответа со своим состоянием (`svc-msg-files`). Файл ответа нельзя удалить: 409, до отправки есть «ביטול» строки в outbox.
  - Тесты: новый `test_owner_2026_11_25_queue_urgency_files`; `test_bulk_state_change` (повтор закрытия, которое уже ждёт в очереди) и сортировка в `test_take_move_and_push` обновлены под новые «פתוחות».
  - Справка: «קריאות שירות: מבט כללי» (переключатель, «עוד פתוחה ב-Priority», «דחיפות», мобильный, файлы в ответе, «חזרה»), «הגעה ללקוח, מעבדה והצעות מחיר» (календарь «היציאה שלי»), «הגדרות» (вкладка «דחיפות»), «מפת ההרשאות» (новое право).
- **«קריאות שירות» — правила הצעות מחיר и מעבדה** (владелец, 2026-11-25):
  - Перевод тикета в «הצעת מחיר» (форма из тикета и «העברה ל…» с досок) спрашивает только «מה מציעים» и «הערות»: это передача в отдел предложений. «סכום לפני מע״מ (לדוחות)» и «לשלוח עד» остаются в «עריכה» на доске «הצעות מחיר»; сумма есть и в окне «סימון כנשלחה» (`QuoteStepIn.amount`, тест-ид `svc-step-amount`).
  - «סימון כנשלחה»: «בתוקף עד» уже заполнено (сегодня + 7 дней, `svc-step-valid_until`). Если оставить пустым, сервер тоже ставит неделю (`settings.QUOTE_VALID_DAYS`).
  - «נדחתה» больше не возвращает тикет в очередь или лабораторию. Отклонённое предложение сохраняется как «נדחתה», и в том же тикете открывается новое «להכנה»: то же «מה מציעים», в «הערות» — «ההצעה הקודמת (номер) נדחתה: причина». Событие `quote_again`. Тикет остаётся на доске предложений, устройство в лаборатории остаётся там.
  - Этапы лаборатории: «התקבל» → «הכנה / תיקון» (было «באבחון»; основной этап работы) → по необходимости «ממתין לחלקים / ספק» или новая «מעבדה חיצונית» (`external`) → «מוכן להחזרה». «בתיקון» (`repair`) убран: открытые работы переведены миграцией в «הכנה / תיקון». «← השלב הבא» на карточке: received → «הכנה / תיקון» → «מוכן להחזרה»; из необязательных этапов — обратно в «הכנה / תיקון». В шагах боковой панели необязательный этап виден, только пока устройство в нём.
  - Кто переводит устройство в «הכנה / תיקון», забирает тикет себе («הקריאה עברה אליך (בטיפול)»). Ожидающая передача отменяется, таймер прежнего владельца на этом тикете останавливается, в «ציר זמן» — «נלקחה לטיפול». В Priority через outbox уходит «סוג קריאה» «בטיפול» и его логин (только при включённой «כתיבה ל-Priority»). Состояние портала остаётся «מעבדה», и запись остаётся на доске (`routes.lab_step` + общий `routes._give`, им же пользуется `plan_trip`).
  - SLA: дни «ממתין לחלקים / ספק» считаются по ключу `step` в событии и по старой метке «ממתין לחלקים» для старых событий (`sla.lab_held`, `settings.LAB_WAITING_OLD`).
  - «פרטים…» на досках: в боковой панели записи (рядом с «פתיחת הקריאה») и в «עוד» визита в «היציאה שלי» (`RouteDetailsDialog`, тест-иды `svc-route-details-open`, `svc-board-details`, `svc-route-details-dialog`) открываются те же записи маршрута, что в тикете. Под ними новый блок «קודם בקריאה הזאת» (`route_history` в карточке тикета, `svc-route-history`): прежние визиты, предложения (в том числе отклонённые) и работы лаборатории, по строке на каждую.
  - Тесты: `test_quote_declined_again_and_lab_take` (новый); обновлены шаги лаборатории в `test_routes_one_at_a_time_back_edit_and_quote_pdf`, «בתוקף עד» в `test_routes_onsite_quote_lab`, старая метка в SLA-тесте; e2e — колонки лаборатории, сумма и неделя в «סימון כנשלחה». Справка «הגעה ללקוח, מעבדה והצעות מחיר» обновлена.

## [2.50.0] - 2026-11-25

- **Deploy:** one migration — `n2q4s6u8w0y2` (`notes` in `svc_visits`, `svc_quotes`, `svc_lab_jobs`); `update.sh` runs it. No new permissions; «כתיבה ל-Priority» is not changed.
- **«קריאות שירות» — «הערות» при переходе в «יציאות לשטח» / «מעבדה» / «הצעת מחיר» и после** (владелец, 2026-11-25):
  - Новое необязательное поле «הערות» у визита, предложения и работы лаборатории (`notes`, миграция `n2q4s6u8w0y2`): в формах перехода (`RouteDialog` из тикета, `MoveDialog` «העברה ל…» с досок; `OnsiteIn` / `QuoteIn` / `LabIn`), в «עריכה» и отдельно — «הוספת הערה…» / «הערות…» в «עוד» (⋮) карточки / строки на всех досках и в «היציאה שלי», блок «הערות» с «הוספת הערה» / «עריכת ההערות» в боковой панели записи (`RouteEditDialog notesOnly`, тест-иды `svc-board-notes-open`, `svc-route-notes-open`, `svc-notes-dialog`, `svc-notes-save`). Добавлять можно и после выбора техника (техник визита, владелец тикета, права доски в записи — те же проверки, что у «עריכה»).
  - `routes.edit_visit` / `edit_quote` / `edit_lab` меняют только присланные поля (`routes._sent`; роутер — `model_dump(exclude_unset=True)`): «הערות…» шлёт только `notes`, правка без `notes` их не стирает; обязательные поля проверяются, только если присланы. Изменение — в «ציר זמן» («הערות»).
  - Заметки видны в строке / карточке доски («הערות: …», `SvcBoardUi.NoteLine`), в карточке «היציאה שלי», в боковой панели и в «פרטים…» тикета. Только портал: не в Priority, не клиенту, не в «קבלה להדפסה», не на ТВ.
- **«הצעות מחיר» — PDF прямо в окне «סימון כנשלחה»** (владелец, 2026-11-25): в окне «ההצעה נשלחה ללקוח» рядом с «מספר ההצעה ב-Priority» и «בתוקף עד» — «PDF ההצעה» / «צירוף PDF» (только PDF, до 25 МБ, необязательно; `QuotePdfPick`, тест-иды `svc-step-pdf*`). При «שמירה» сначала шаг (`POST /quotes/{id}`), затем файл (`POST /quotes/{id}/files`, kind `quote`); сбой загрузки не отменяет «נשלחה» и сообщается отдельно. Если PDF уже есть — «כבר מצורף: …» и «צירוף PDF נוסף».
- Тесты: `test_service_calls.py` (заметки при переходе, после выбора техника, правка без `notes`, очистка) — 48 passed; e2e `service-calls.e2e.cjs` получил проверки заметок и окна «סימון כנשלחה» (на подставном предложении, без сохранения).
- Справка: «הגעה ללקוח, מעבדה והצעות מחיר» (блок «הערות», формы, «נשלחה» с PDF).
- **«קריאות שירות» — доски «יציאות, מעבדה והצעות» по макету владельца «Service Calls Boards»** (2026-11-24, `design_handoff_service_calls/README.md` §12, `Service Calls Boards.dc.html`; пакет дизайна теперь целиком в `design_handoff_service_calls/`):
  - **Панель инструментов**: сегментированный переключатель четырёх досок со счётчиками (все доски грузятся сразу — `svcBoards.useBoards`), поиск (кроме «היציאה שלי»), строка-подсказка; доски на всю высоту, каждая колонка прокручивается сама.
  - **Общая боковая панель записи** (`SvcBoardPanel.RouteSidePanel`, `?r=visit|lab|quote:<id>`, 440 px, пристыкована с 1200 px): тип, номер, VIP, тема / устройство, «הגיעה מ:», горизонтальный степпер шагов маршрута, красная строка при опоздании, действия текущего шага, поля, «מסמכים»; внизу «פתיחת הקריאה» (панель тикета `?t=`, Esc — назад к записи), «עריכה», «עוד», «החזרה לתור».
  - **«יציאות לשטח» — диспетчерская** (`SvcBoardField`): ожидающие визиты с полем выбора, которое становится номером в порядке выбора, и плашками (длительность, окно, «לקחת», «ממעבדה» / «מהצעת מחיר», «החזרת מכשיר»); справа «תכנון יציאה» — дата, техники-фишки с точкой присутствия («אחר…» для остальных), дорожка на техника с визитами дня и черновиками выбранных («טיוטה», пунктир), низ «תכנון (N)» и «החזרה לתור (N)».
  - **«היציאה שלי»** (`SvcBoardMy`): колонка 560 px, прогресс дня, карточка визита с одной большой кнопкой по состоянию («הגעתי» → «באתר מ-…» + «סיכום הביקור» + «יצאתי» → «סיכום הביקור» → зелёная строка ✓), текущий визит выделен, завершённые приглушены; «סיכום הביקור» — пять вариантов-радио с тем, что будет дальше, обязательная заметка подсвечена. Сохранены «נמסר — סגירת הקריאה…», «תעודת משלוח חתומה», «עריכה…».
  - **«מעבדה» и «הצעות מחיר» — канбан** (`SvcBoardKanban`): у лаборатории точка цвета шага, «N ימים» (после недели — красный и красная рамка), плашки (деталь + срок, одобренное предложение, «אחרי: …»), кнопка «← следующий шаг» (`LabSteps next`); у предложений сумма в шапке колонки, сумма на карточке, метка PDF и действия колонки — «סימון כנשלחה» / «אושרה» + «נדחתה» / «שליחה מחדש» (`QuoteSteps inline`, сообщение «אושרה · הקריאה עברה למעבדה»). Выбранные карточки — полоса «N נבחרו · החזרה לתור · ביטול בחירה».
  - **Доделано в логике**: визиты, добавленные технику, у которого уже есть выезды в этот день, продолжают его нумерацию (`routes.plan_trip`, раньше снова с 1).
  - Справка: «הגעה ללקוח, מעבדה והצעות מחיר».

## [2.49.0] - 2026-11-24

- **Deploy:** two migrations — `k7n9p1r3t5v7` (`svc_visits.lab_job_id`) and `m1p3r5t7v9x1` (`svc_files.visit_id`); `update.sh` runs them. No new permissions; «כתיבה ל-Priority» is not changed.
- **«קריאות שירות» — выбор техника выезда = назначение, תעודת משלוח, доски в стиле v3** (владелец 2026-11-24):
  - **Кого выбрали в «תכנון יציאה» — тикет назначен ему**, как при «שיבוץ ל…»: событие «שובצה לטכנאי היוצא» (`trip_assigned`) в ленте, всплывающее окно и колокольчик «שובצה אליך קריאה» (`manager.ASSIGN_EVENTS`), ожидающая передача отменяется, таймер прежнего владельца на тикете останавливается, для SLA считается взятием (`sla.TAKE_EVENTS`). Тикет остаётся в «הגעה ללקוח». Повторное планирование того же техника — не новое назначение.
  - **«תעודת משלוח חתומה»** — техник выезда (а также владелец тикета или «יציאות לשטח» на запись) загружает подписанную накладную: скан или фото (PDF / PNG / JPG / GIF / WEBP), только после выбора техника. `svc_files` — тип `delivery`, новая колонка `visit_id` (миграция `m1p3r5t7v9x1`), `POST /service-calls/visits/{id}/files`; у выезда в API — `files` и `can_upload`. Хранится только в портале, видна в «היציאה שלי», в диалоге итога визита, в карточке маршрута в панели (скрепка), в «פרטים…» и в «מתוכננות ל-…»; событие в ленте; удаляет загрузивший или менеджер.
  - **Доски «יציאות לשטח» / «היציאה שלי» / «מעבדה» / «הצעות מחיר» в стиле страницы тикета v3**: тикет открывается в панели рядом с доской (`PeekLayout`, с 1200 px), клик по строке / карточке; карточки модуля, счётчики, пустые блоки — пунктирная строка; «תכנון יציאה» — закреплённая полоса с количеством и часами; запланированные — по техникам; действия записи — меню «עוד» (⋮: «עריכה…», «ביטול תכנון», «העברה ל…»); «היציאה שלי» — карточка на визит (ניווט, кнопка звонка, «הגעתי» / «יצאתי», «סיכום הביקור…» — диалог); шаги הצעת מחיר, «ממתין לחלקים», «נאסף / נשלח…» — диалоги; в מעבדה «החזרה ללקוח…» на карточке только на «מוכן להחזרה» (иначе — в «עוד»), «קבלה להדפסה» — иконка; подсказки при наведении убраны. «פרטים…» маршрута в панели — блоки с таблицей «поле: значение».
  - Исправлено: номер тикета-ссылка (`<Link component="button">`) в журнале «לוח המנהל», в «היום שלי» и «שוב» у записей в Priority рисовался большой заливной кнопкой (глобальное правило `button` в `index.css`) — теперь `SvcDocLink` (ButtonBase).
  - Справка: «הגעה ללקוח, מעבדה והצעות מחיר», «קריאות שירות: מבט כללי».

- **«קריאות שירות» — дизайн v3** (макет владельца «Service Calls v3», `design_handoff_service_calls/README.md`; только интерфейс: API, права, логика и test id не менялись):
  - **Подсказки при наведении сокращены**: остались у VIP, «הלקוח השיב», SLA, состояния (одна строка) и кнопок-иконок; объяснения перенесены в справку.
  - **Боковая панель**: шапка — номер, VIP, состояние и три иконки («רענון מ-Priority», «דף מלא», закрыть); строка «Priority: …» переехала в «פרטי הקריאה» («סטטוס ב-Priority», «סוג קריאה»). Телефон — круглая зелёная кнопка звонка. Ширина 500 / 540.
  - **Рабочая зона**: карточка передачи (входящая — «קבלה» / «דחייה…», исходящая — «ביטול ההעברה»), карточка текущего маршрута («ניווט», «פרטים…»), кнопки высотой 36, «עוד» — меню с группами (передача, «שחרור…», «פעולה מוכנה…», «שמירה למאגר הידע», «הגעה ללקוח…» / «מעבדה…» / «הצעת מחיר…», в панели — «עדכון ללקוח…», «Claude…»). Неудачная запись в Priority — красная строка с «שוב».
  - **Диалоги вместо форм и окон браузера**: «המתנה», «סגירת הקריאה», «העברה לעמית» (список людей с присутствием), «שיבוץ ל…» / «שיבוץ מחדש», «שחרור הקריאה», «דחיית ההעברה». Ответ клиенту отправляется без окна подтверждения — под полем написано, что будет.
  - **Одно поле письма** внизу панели (на странице — под вкладками): «תשובה ללקוח» / «הערה פנימית», переключается вместе с вкладками; ответ — только владелец (иначе серая строка с «קח אליי»), заметка — все.
  - **Вкладка «קשור»** — устройства и звонки (пятая вкладка).
  - **Очередь**: рядом с панелью компактная (без «איש קשר» / «נפתחה», SLA — точка и оставшееся время); фильтры из ссылки и снимаемые чипы; новые тикеты — полоса «N קריאות חדשות נכנסו · הצגה» вместо тихой вставки; метки — фиолетовым текстом, клик по метке в карточке фильтрует очередь.
  - **«לוח המנהל»**: плитки открывают отфильтрованную очередь («לתור, מסונן ←»); «דורש החלטה» и журнал открывают тикет сбоку (кнопки «פתיחה» нет); «נוכחות היום» слита с «הצוות», меню менеджера в строке; клиенты — отдельная карточка; открытая «תקלה כללית» — красная полоса. «מועד מעקב הגיע» открывает «ממתינה», «עדכונים שלא עברו» — «דורש החלטה» (таких фильтров на сервере нет, бэкенд не меняли).
  - **«היום שלי»**: тикет открывается в панели рядом со страницей, «דחייה…» — диалог, цифры кликабельны, пустые блоки — одна пунктирная строка.
  - Справка: «קריאות שירות: מבט כללי», «הגעה ללקוח, מעבדה והצעות מחיר», «מנהל תורן ולוח המנהל», «נוכחות ומסך טלוויזיה», «הגדרות קריאות שירות».

- **«קריאות שירות» — החזרה ללקוח, любой этап → любой этап, подсказки** (владелец 2026-11-24):
  - **Подсказки при наведении** появляются через 1 с (было 0,1 с, следующая — сразу): `MuiTooltip.defaultProps` в теме (`enterDelay` / `enterNextDelay` = 1000), локальные `enterDelay` в C-Data / דומיינים убраны. Нативные `title` браузер показывает сам.
  - **«החזרה ללקוח…» в מעבדה → «יציאות לשטח».** Кнопка открывает форму выезда («מה לעשות במקום» заполнено, пустая «כתובת» — из «דף הבית»). Тикет переходит в «הגעה ללקוח» и ждёт планирования, работа в מעבדה — «יצא מהמעבדה» (`return_how` «בביקור»), у визита `svc_visits.lab_job_id` (миграция `k7n9p1r3t5v7`), «מה לקחת» — устройство и что пришло с ним (`routes.device_text`). На досках и в карточке — чип «החזרת מכשיר». То же при «נדרשת הגעה…» из карточки тикета в מעבדה.
  - **Техник закрывает при доставке:** в «היציאה שלי» — «נמסר — סגירת הקריאה…» с готовым текстом «המכשיר נמסר ללקוח.», его можно изменить и дополнить; «סגירת הקריאה» → тикет «נסגרה», работа — «הוחזר ללקוח» (`routes.deliver_device`, событие «המכשיר נמסר ללקוח»). Закрытие из карточки на «הגעה ללקוח» делает то же: запланированный визит — «נפתר במקום», устройство — доставлено (`routes.finish_visits` из `actions.move`).
  - «הוחזר ללקוח» без техника — «נאסף / נשלח…» («איסוף ע״י הלקוח» / «משלוח»), как раньше.
  - **С любого этапа на любой:** в каждой карточке досок — «העברה ל…» (другие маршруты со своими формами или «תור הקריאות»). Переносить может и тот, у кого запись на доске, где сейчас тикет (`can_route` + `routes.BOARD_PERM`), даже если тикет не его. В строке доски есть `version` тикета. Работа в מעבדה переходит на любой шаг, и назад тоже (список «שלב»). הצעת מחיר из «נשלחה» / «פג תוקף» можно вернуть в «להכנה». Запланированный визит можно вернуть в ожидающие: «ביטול תכנון», `POST /visits/{id}/unplan`, право «יציאות לשטח» на запись.

## [2.48.0] - 2026-11-24

- **«קריאות שירות» — ответственный по технику Priority, массовая «ממתינה» без ответственного** (владелец 2026-11-23):
  - **Смена техника в Priority не меняла ответственного в портале.** Портал брал из Priority только состояние, поэтому тикет, назначенный в Priority, в портале оставался «без ответственного». Теперь `sync._follow_owner`: ответственный = пользователь портала с этим «שם ב-Priority» (вкладка «טכנאים»). «מעבדה» / «ODATA» или логин без пользователя — без ответственного. Применяется, когда техник сменился, когда у тикета нет ответственного, а техник — пользователь портала, и когда у ответственного свой логин и он не совпадает с техником. «ממתינה להקצאה» с ответственным → «משויכת», «משויכת» без него → «ממתינה להקצאה». Таймер прежнего ответственного на этом тикете останавливается, ожидающая передача отменяется, в «ציר זמן» — «המטפל בפורטל השתנה לפי הטכנאי ב-Priority». Пока запись портала в этот тикет ждёт или не прошла — ответственный не меняется. Закрытые не трогаются.
  - **Массовая «שינוי מצב» → «ממתינה» больше не требует ответственного** (и разрешена из «ממתינה להקצאה»). «דילוג — אין לה מטפל» убран.
  - При первом чтении после обновления тикеты без ответственного, у которых техник Priority — пользователь портала, получат его (на DEV: 106 тикетов «אלכס»).
  - **Перечитывание текста тикетов:** раньше каждые 5 минут перечитывался любой тикет с ответственным. Теперь так только «בטיפול»; открытые в браузере карточки всегда первые. После «ответственный по технику» на DEV у 108 тикетов появился ответственный. Они вытесняли открытые карточки из лимита `BODY_MAX` и добавляли ~2 платных вызова в минуту. Остальные тикеты с ответственным перечитываются по обычному `body_minutes`.
- **«קריאות שירות» — יציאות לשטח / מעבדה / הצעות מחיר** (владелец 2026-11-23):
  - **Маршрут без «קח אליי»:** «נדרשת הגעה…», «הצעת מחיר…», «קבלה למעבדה…» доступны с самого начала, в том числе для «ממתינה להקצאה». Ответственный не меняется, а может и отсутствовать. Чужой тикет — только его ответственный или менеджер (`routes.can_route`).
  - **Обязательные поля помечены `*`** и проверяются до отправки: поле подсвечивается, а сообщение называет поле. Сервер отвечает на иврите «חסר שדה חובה: «…»» вместо «Field required». `apiErrorText` переводит любые ошибки валидации на иврит.
  - **Тикет на одном маршруте:** переходы из любого в любой. Вход в маршрут закрывает остальные (`routes.end_routes`): открытый выезд — «בוטלה», открытая הצעת מחיר — «בוטלה». Работа в מעבדה — «יצא מהמעבדה», когда устройство уходит с выездом или тикет возвращается в очередь; при переходе в הצעת מחיר устройство остаётся. Уход в «בטיפול» / «נסגרה» тоже закрывает выезд или הצעת מחיר. Доски показывают запись, только пока тикет в этом состоянии.
  - **«החזרה לתור»** (`POST /routes/back`): отметить несколько записей на любой доске, или одну в карточке. Тикет возвращается в «משויכת» к своему ответственному или в «ממתינה להקצאה».
  - **Правка введённого** (`PUT /visits|quotes|lab/{id}`): у выезда, включая адрес, у הצעת מחיר и у работы в מעבדה. Пока запись открыта; изменение пишется в «ציר זמן».
  - **Права «יציאות לשטח»** (`service_calls.field`): просмотр — доска; изменение — планирование и назначение техника (любому), правка, «החזרה לתור». Менеджер дня и «שיבוץ וניהול» — как изменение. «היציאה שלי» права не требует.
  - **Тикет открывается в боковой панели** на «יציאות לשטח», «היציאה שלי», «מעבדה», «הצעות מחיר» и «היום שלי» (`PeekDrawer`, `?t=`).
  - **Одобренная הצעת מחיר сама уходит в מעבדה:** создаётся работа «לפי הצעת מחיר», `svc_lab_jobs.quote_id`. В מעבדה видно, по какой הצעת מחיר готовить, с PDF для скачивания. Отказ — обратно в очередь, или в מעבדה, если устройство там.
  - **PDF הצעת מחיר из Priority** (`prio_files.fetch_quote_pdfs`): по номеру — один платный GET `CPROF` с вложениями (op `svc_quote_pdf`) в worker. Запускается кнопкой «PDF מ-Priority» и сам при одобрении, если PDF ещё нет. Работает, только если PDF приложен к הצעת מחיר в Priority; иначе сообщение и ручная загрузка «PDF ההצעה». С реальным Priority не проверено.
  - **Путь тикета** одной строкой («הצעת מחיר ← מעבדה ← יציאה») на досках и в карточке (`routes.path_of`).
  - Справка: `service-calls/routes` (новые разделы «בכל הלוחות», права, «לפי הצעת מחיר», PDF из Priority), `users/permissions-reference`, `service-calls/overview`.
  - **Deploy:** миграция `j6m8o0q2s4u6` (`svc_quotes.pdf_*`, `svc_lab_jobs.quote_id`). На production «יציאות לשטח» после обновления видит только Creator: группам нужно выдать «יציאות לשטח».

- **«קריאות שירות» — права «מעבדה» и «הצעות מחיר», PDF הצעת מחיר** (владелец 2026-11-24):
  - **Свои права у досок «מעבדה» (`service_calls.lab`) и «הצעות מחיר» (`service_calls.quotes`)**, как у «יציאות לשטח»:
    - просмотр — доска; изменение — шаги, правка, PDF, «החזרה לתור»;
    - без права вкладка скрыта, с просмотром — доска без кнопок;
    - менеджер дня и «שיבוץ וניהול» видят все три доски;
    - ответственный тикета действует из карточки на свою הצעת מחיר / работу в מעבדה и без права (`_ticket_route_can`);
    - отправка в маршрут из карточки — по-прежнему «עבודה על קריאות».
  - **«PDF מ-Priority» → `HTTP 400 «לא ניתן להפעיל API למסך זה»`** (проверка владельца на PQ260001): экран `CPROF` закрыт для API-пользователя.
    - Теперь портал показывает понятный текст на иврите с подсказкой «הדפסה ← שמירה כ-PDF» и загрузкой вручную.
    - Сутки после такого отказа портал не обращается к Priority: «אושרה» не ставит запрос, кнопка скрыта, без платных вызовов (`prio_files.cprof_blocked`).
    - Подробности и варианты — `docs/service_calls/PRIORITY_FIELDS.md` §9.
  - Справка: `service-calls/routes` («מי יכול», «PDF ההצעה»), `users/permissions-reference`.
  - **Deploy:** без миграций. На production доски «מעבדה» и «הצעות מחיר» после обновления видит только Creator: группам нужно выдать права (менеджер дня видит их и так).

## [2.47.0] - 2026-11-23

- **Deploy:** one migration `i5l7n9p1r3t5` — the technicians' entries already read from Priority («תאריך …» … «בברכה,» + name), kept as the customer's with the author «תאריך», become the technicians' replies (on DEV 1436 rows). `update.sh` runs it.
- **«קריאות שירות» — ещё правки владельца** (2026-11-23):
  - **Переписка:** сообщения клиента слева, техника справа (как в Priority); в «פנימי» мои заметки справа, коллег — слева.
  - **Ответ клиенту в Priority пишется как запись техника** (`body.tech_entry`): синим и по правому краю, шапка Priority «תאריך ЧЧ:ММ ДД/ММ/ГГ», текст, **автоматическая подпись** «בברכה,» + полное имя, разделительная линия. Сообщения клиента (боты) остаются красными слева. Повтор после потерянного ответа ищет весь текст записи (`payload.find`), а не только шапку.
  - **Записи техников, набранные прямо в Priority** (та же шапка «תאריך …» с подписью), раньше показывались как сообщения клиента с автором «תאריך». Теперь это «טכנאי» с именем из подписи (`body.split` → kind `tech`); уже прочитанные исправляет миграция.
  - **«התחלת יום»:** после «סיום יום» чип показывал «סיים/ה יום». Теперь вне смены чип — сама кнопка «התחלת יום» (одно нажатие, без меню); меню — только во время смены.
  - **Подсказки при наведении** на кнопки, колонки, ячейки и данные в экранах «קריאות שירות».
  - Справка: `service-calls/overview` (стороны переписки, формат ответа в Priority, подпись), `service-calls/presence` (кнопка «התחלת יום»).

- **«קריאות שירות» — после проверки 2.46.0 на production** (владелец 2026-11-23):
  - **«הקריאה עודכנה בינתיים — היא אצל …» появлялась почти на каждом втором нажатии.** Причина: каждое чтение из Priority, в котором что-то менялось (в том числе ответ на нашу же запись — статус, тип, техник), увеличивало версию тикета, а открытая карточка оставалась со старой. Теперь версия растёт только при смене состояния портала или «активна в Priority». Текст 409 называет текущее состояние и полное имя, а карточка перечитывается сама.
  - **Ручная смена «סוג קריאה» в Priority не меняла состояние в портале.** Теперь состояние следует сначала за типом, потом за статусом (`settings.follow_priority`). Например, «ממתין ללקוח» → «ממתינה» с этой причиной, «בטיפול» → «בטיפול». Если тип в Priority — тот, что пишет состояние портала, статус Priority состояние не меняет. В «ציר זמן» новые события: ««סוג קריאה» ב-Priority השתנה» и «המצב בפורטל השתנה לפי Priority».
  - **Изменения видны без перезагрузки страницы.** Карточка (панель и страница) перечитывается раз в 15 с, а раз в 3 с — пока запись или ответ ждут отправки. Очередь перечитывается раз в 30 с.
  - **«רענון מ-Priority»** в панели и на странице тикета: прочитать этот тикет из Priority сейчас. Это 2 платных вызова, раз в минуту на тикет, через Celery (`service_calls_refresh_ticket`).
  - **«ממתינה» без даты** — в карточке, «פעולה מוכנה» и массовой «שינוי מצב». Если в массовом «מה יקרה» ни один тикет не подходит (например, все без ответственного), появляется пояснение.
  - **Полные имена вместо имени пользователя** в очереди, карточке, сообщениях и отчётах.
  - Справка: в `service-calls/overview` новая таблица «מה כל מצב אומר», разделы «מתעדכן לבד» / «רענון מ-Priority», правило «סוג קריאה» в `service-calls/settings`.

## [2.46.0] - 2026-11-23

- **Deploy:** one migration `h4k6m8o0q2s4` (`svc_outbox.expect_call_type`); `update.sh` runs it. Nothing else to do by hand. «כתיבה ל-Priority» stays as it is; status writes still waiting in the queue are cancelled (not sent) when writes are on.
- **«קריאות שירות»: портал меняет в Priority «סוג קריאה», а не статус** (владелец 2026-11-23). Статус Priority меняет сам по правилам, которые в нём настроены; портал статус только читает, как раньше.
  - Каждое действие — одна запись `CALLTYPECODE` + `TECHNICIANLOGIN`: «קח אליי» / «שיבוץ ל…» — «בטיפול» и техник, «שחרור» — «לשיבוץ» и «מעבדה», «המתנה» — «ממתין ללקוח» или «אין מענה» (новая причина «אין מענה מהלקוח»), «נסגרה» — «סגורה», «בוטל ע״י הלקוח» — «מבוטלת לקוח», «כפילות» — «מבוטלת». Всё это — настройки «מה נכתב ל-Priority כשמעבירים קריאה בפורטל» (по состоянию, по причине ожидания, по виду закрытия).
  - Убраны записи статуса, пары «техник, потом статус» и «שחרור» через «תחילת טיפול» (настройки «הסטטוס ש-Priority קובע לבד…» и ««שחרור» עובר דרך הסטטוס»). Запись статуса, стоявшая в очереди, не отправляется: «בוטל: הפורטל כותב עכשיו את «סוג קריאה»…».
  - «התנגשות» теперь — когда «סוג קריאה» в Priority изменился или тикет там уже закрыт.
  - В карточке рядом со статусом Priority видно «סוג קריאה».
  - Скрипт `scripts/priority_audit.py` проверяет значения «סוג קריאה» в `CALLTYPES` (один GET).
  - Проверка владельца на тестовой компании (SC26000058): «קח אליי» отклонён Priority — «לא ניתן להעביר את התעודה לסטטוס תחילת טיפול, עקב מגבלות שהוגדרו בתהליך העבודה». Это процесс работы тестовой компании: назначение техника переводит тикет в «תחילת טיפול», а из «שיבוץ לטכנאי» туда нельзя (`PRIORITY_FIELDS.md` §6, §8). Портал ничего не обходит; проверка — на production.
  - Перезапись «סוג קריאה» убирает в Priority пометку «VIP» / «דחוף» / «תקלה משביתה» этого поля; в портале VIP остаётся.

## [2.45.0] - 2026-11-23

- **Deploy:** one migration `g3j5l7n9p1r3` (`svc_prio_files` — the list of a ticket's Priority attachments); `update.sh` runs it. Nothing else to do by hand.
- **Имя контакта не менялось в Priority, а портал писал «נשלח ל-Priority»** (баг владельца 2026-11-23, проверка на тестовой компании 11599: «אלכס בודק» → «אלכס בודק 2»).
  - **Причина.** В подформе контактов клиента `CUSTOMERS('…')/CUSTPERSONNEL_SUBFORM` поле NAME входит в ключ (NAME, FIRM). PATCH нового NAME Priority принимает с ответом «200 OK» и оставляет старое имя. Портал ответ не читал и записывал имя как отправленное, менял у себя ключ и историю. Так было и при правке «שם מלא», и при импорте сотрудников из Excel, и в импорте контактов Mail2Priority («ייבוא אנשי קשר»).
  - **Исправление.** Новое имя уходит отдельным PATCH в `PHONEBOOK(FIRMA, NAMEA)`. Это та же таблица контактов, но со своим ключом (по `$metadata`), и NAME там обычное поле (`PriorityAPIClient.rename_contact`, `Port.rename`). Остальные поля уходят, как раньше, одним PATCH подформы. Ответ Priority теперь сверяется: если какое-то поле Priority не сохранила, оно не считается отправленным — изменение остаётся ждать с пометкой «Priority החזירה … — הערך לא נשמר שם», а в истории пишется «לא נשמר: …». Ключ контакта в портале берётся из того, что Priority сохранила на самом деле.
  - **Сотрудники, переименованные раньше.** Если последняя запись истории об имени — отправка, а в Priority другое имя, синхронизация не забирает имя Priority молча. Она оставляет противоречие («השם … נשלח בעבר ל-Priority, אבל Priority לא שמרה אותו»): человек выбирает, и имя портала уходит заново.
  - Импорт контактов Mail2Priority: при смене имени строка получает статус «נשמר חלקית» и текст «השם לא שונה ב-Priority (נשאר «…»)», если Priority имя не сохранила.

- **«קריאות שירות» — семь пожеланий владельца по работе с тикетами** (2026-11-22).
  - **Сортировка по любому столбцу** очереди, на сервере (`GET /service-calls/tickets?sort=<столбец>&dir=asc|desc`, белый список; «מצב» — по порядку вкладок, «SLA» — ближайший срок, пустые в конце). Без выбора — прежний порядок.
  - **«בעבודה עכשיו»** в шапке модуля для всех: кто на смене, статус и место (как каждый выбрал в «הנוכחות שלי»). В «שיבוץ ל…» у каждого имени — его статус, работающие первыми.
  - **«פנימי» как переписка с клиентом**: старые сверху, мои слева, коллег справа, поле заметки под списком.
  - **«התקשרות» в тикете спрашивает, с какого устройства** (и на какой номер тикета) — то же окно, что на «שיחות» (`TpDevicePick.tsx`, общее). Раньше это была ссылка `tel:`; она осталась внизу окна («חיוג ישיר») и для тех, у кого нет внутреннего номера.
  - **Всплывающее окно «שובצה אליך קריאה»** тому, кому менеджер назначил тикет: номер, клиент, тема, примечание, кто назначил, «פתיחת הקריאה» (`SvcAssignWatcher`, `GET /service-calls/assigned/mine`, раз в 30 с; при скрытой вкладке — системное уведомление, если браузер уже разрешил). В колокольчике — на сутки.
  - **Примечание при назначении теперь видно**: сохраняется внутренней заметкой тикета («שיבוץ ל-…: …»); раньше было только мелким шрифтом в «ציר זמן».
  - **«הקריאות שלי»** с вкладки «ממתינה להקצאה» сразу переключает на «משויכת» (и обратно при выключении); счётчики вкладок при этом — только мои тикеты.
  - Тесты: `test_take_move_and_push` (сортировка), `test_duty_assign_and_dashboard` (заметка, окно, колокольчик, счётчики) — проверены мутациями; e2e `service-calls` (команда, сортировка, «הקריאות שלי», вид «פנימי»). Статьи `service-calls/overview`, `presence`, `manager`.
- **«קריאות שירות» — вложения тикета из Priority** (владелец 2026-11-22: «не нашёл, где показаны прикреплённые файлы, например SC26000043»).
  - Блок «קבצים מ-Priority» в «התכתבות» под сообщениями: файлы из `EXTFILES_SUBFORM` (вложения писем через Mail2Priority, файлы, которые приложил офис). Одинаковые файлы (имя и размер) показаны одной строкой «N פעמים».
  - Список приходит в том же вызове, что и текст тикета: `sync.FILE_SELECT` в `$expand`, без `EXTFILENAME`, без лишних платных вызовов. Сохраняется в новой таблице `svc_prio_files` (миграция `g3j5l7n9p1r3`), удалённые помечаются `gone_at`. Новый файл после первого чтения попадает в ленту событий как «נוסף קובץ לקריאה ב-Priority».
  - Сам файл читается только по клику. `POST /service-calls/tickets/{docno}/prio-files/{id}/fetch` ставит «pending», и Celery `service_calls_fetch_files` делает один GET `…/EXTFILES_SUBFORM(<num>)` (op `svc_file`, свой лок `svc:files`, ожидающие запросы подбирает и tick). Priority отдаёт файл как `data:`-URI. Файл сохраняется в `files.STORE` (0600). `GET /service-calls/prio-files/{id}` отдаёт его как `attachment`, тип проверяется по расширению и первым байтам, иначе `application/octet-stream`. Право — `service_calls.work` (чтение). Файл, который Priority держит у себя на сервере (не `data:`), помечается «unavailable». В Priority ничего не пишется.
  - Проверено вживую на тестовой компании (SC26000043: 5 вложений, PDF и 4× `image001.png`). Кейс `test_priority_attachments_list_and_open` (проверен мутацией). Статья `service-calls/overview`.
- **«קריאות שירות» — переписка и панель как в макете** (скриншот владельца из «Service Calls v2», 2026-11-22).
  - «התכתבות» показана как переписка: заголовок «היסטוריית התכתבות» с числом сообщений, старые сообщения сверху, клиент справа, наши ответы слева, рамка, ширина до 86%. Шапка сообщения в одну строку, источник обрезается «…». Поле «תשובה ללקוח» перенесено под сообщения.
  - На экране от 1200px панель тикета стоит справа рядом с таблицей, и таблица сужается, а не закрывается. Esc закрывает панель. На узком экране панель по-прежнему выдвижная.
  - Только frontend: `SvcTicketParts.MessageList` (`chat`), `SvcTicketView.TicketTabs`, `SvcTicketPeek` (`docked`), `ServiceCallsPage`. В e2e `service-calls` добавлены проверки: панель справа и таблица рядом, Esc, порядок и стороны сообщений, поле ответа внизу.
  - Статья `service-calls/overview`.
- **«קריאות שירות» — меньше платных вызовов Priority** (проверка production 2026-11-22: ~2 вызова в минуту в рабочие часы). Тексты тикетов, которые у кого-то в работе, перечитываются раз в 5 минут (`sync.WORK_BODY_MINUTES`, `sync.body_due`), а не в каждом проходе. Карточка, открытая в браузере, по-прежнему читается каждый проход. Вызовов `svc_text` станет примерно в 5 раз меньше. Кейс `test_body_due_owned_tickets_not_every_run` (проверен мутацией). Статьи `service-calls/overview` и `service-calls/settings`.
- **Docs:** результаты проверки Priority production от 2026-11-22 в `docs/service_calls/PRIORITY_FIELDS.md` §7 (статусы, лишние значения тестовой компании, расход вызовов, открытые вопросы о процессе работы) и в PROJECT_STATE §5.6.

## [2.44.0] - 2026-11-22

- **Priority — a read-only audit for production** (owner 2026-11-22: status names may differ between companies).
  - `backend/scripts/priority_audit.py`: the portal's DB / Redis (the connection mode, «קריאות שירות» settings and status map, the statuses and technicians copied, failed writes, the WhatsApp limit, API calls per day) and, only on LIVE, at most `--budget` (12) counted GETs: every field the portal selects, the statuses of 90 days. It never writes; the report has no customer / contact data, password or API user. It marks unmapped statuses and statuses the portal would write without having seen them.
  - The task for the production agent: `docs/service_calls/PROMPT_PROD_PRIORITY_AUDIT.md` (run once as the app user, then a report with proposals and the owner's manual workflow checks). Tried on the test company: 6 GETs, every field present.
  - Case `test_priority_audit_script_read_only_and_marks`.
- **Tests:** the telephony fixture now clears the AMI fields while it runs (and puts them back) — the dev server has a real AMI connection, so `test_ami_settings_secret_never_returned_key_and_conditions` failed on the environment, not the code.
- **«קריאות שירות» — mass «שינוי מצב» with its own permission** (owner 2026-11-22).
  - Mark tickets in the queue → «שינוי מצב» → «נסגרה» (with «איך נסגרו») or «ממתינה» (reason and until when). «מה יקרה» shows each ticket first; «ביצוע» changes each one as from its own card and writes the status to Priority (while «כתיבה ל-Priority» is on).
  - New permission `service_calls.bulk_state` «שינוי מצב לכמה קריאות» (none / write; not part of «שיבוץ וניהול», not given to the manager of the day). It allows others' tickets and closing tickets nobody took; «ממתינה» only for a ticket someone works on. The owner and the Priority technician stay; the required-task, lab and version checks stay. It does not allow changing someone else's ticket from its card.
  - Backend: `queue.bulk(action="state")`, `queue.state_refusal` (the preview), `actions.move(bulk=True)`. Case `test_bulk_state_change`, mutation-checked.
- **«קריאות שירות» — the queue opens on «ממתינה להקצאה»** (owner 2026-11-22): it is the first tab and the default; «הכול» is the last tab. A search started on the default tab moves to «הכול»; «סגורות» shows every state; a dashboard link with its own filter opens on «הכול».
- **«קריאות שירות» — no «200» rows per page**: the free DataGrid refuses more than 100 per page, so the option did nothing. Now 25 / 50 / 100 (no other grid in the portal offered more).
- **Priority — every paid call is counted, per module** (gaps found 2026-11-22).
  - The shared client counts each HTTP request it sends (`PriorityAPIClient.on_call`, a portal addition; retries too): Mail2Priority, WhatsApp, «עוזר קולי» and the connection test now count like service calls and the employees sync.
  - «חיבור ל-Priority» → «מי משתמש בחיבור»: «קריאות שירות» and «עוזר קולי» are listed (both use the connection and its MOCK), each module shows «היום / 14 ימים», plus the total of the day (`GET /priority-connection/usage`). The MOCK hint names all of them.
  - The employees-sync card «קריאות ל-Priority (המודול הזה)» now sums only its own calls.
- **WhatsApp — «מגבלת קריאות פתוחות» counts production's initial status**: the default statuses are «שיבוץ טכנאי», «שיבוץ לטכנאי», «קריאה חדשה» (it was the test company's only, so on production the limit counted nothing). The old default is upgraded by itself; a changed list stays.
- Help: `service-calls/overview` (tabs, page size, «שינוי מצב»), `admin/priority-connection`, `admin/priority-api`, `bots/whatsapp-flow`, `users/permissions-reference`. The e2e `modules` expected 18 cards — now 19 (stale since «קריאות שירות» was added).

- **«מרכז הידע»: a guide to Priority in the portal** — new article `admin/priority-api` («Priority בפורטל — שדות, API ואיפה הם משמשים», owner 2026-11-22). It covers:
  - who uses Priority (service calls, Mail2Priority, WhatsApp, voice assistant, employees and customers sync);
  - the connection, MOCK and call counting;
  - one table per form — `DOCUMENTS_Q`, `DOCTEXT_Q_2_SUBFORM`, `PHONEBOOK`, `CUSTOMERS`, `CUSTPERSONNEL_SUBFORM`, `EXTFILES_SUBFORM`. Columns: field, meaning in Priority, the portal's name, read / write, where used;
  - how status and technician are written, with the workflow map of the test company;
  - «סיסמה לאתר», opening a ticket from the bots, and what the portal never does in Priority.
  - The inventory was taken from the code. Linked from the articles on the connection, employees sync, service calls, Mail2Priority, WhatsApp and the voice assistant.

- **«קריאות שירות» — writes to Priority follow its own rule «a technician → «תחילת טיפול»»** (owner 2026-11-22, without changing Priority).
  - «קח אליי» / «שיבוץ ל…» write only «לביצוע». The technician is written with «תחילת טיפול» in one write.
  - For any other status: two writes, the technician first and then the status. The second one (`status_next`) goes right after the first was sent, with no expectation and no GET; it waits if the first failed and is cancelled with it.
  - «שחרור» goes through «תחילת טיפול» (the workflow refuses «הקפאה» → «החזרה לשיבוץ»). It writes no status when Priority already waits for assignment («שיבוץ לטכנאי» → «החזרה לשיבוץ» is refused too).
  - New settings in «VIP ו«עוד לא שובץ»»: «הסטטוס ש-Priority קובע לבד כשמשבצים טכנאי» and ««שחרור» עובר דרך הסטטוס» (both «תחילת טיפול»; empty = no such rule).
  - Checked live on the test company with the owner's permission (SC26000068): «קח אליי» → «תחילת טיפול» → «המתנה» → «שחרור» all written. The workflow map is in `docs/service_calls/PRIORITY_FIELDS.md` §6.
  - `FakeClient` now plays the rule and the refused moves. Cases `test_plan_writes_with_priority_technician_rule` and `test_technician_rule_pairs_live_cases`, mutation-checked.

- **«קריאות שירות» — a write built on a refused one no longer goes to Priority** (SC26000068, dev, 2026-11-22).
  - What happened: «קח אליי» queued «לביצוע» + the technician, and «תחילת טיפול» right after it (expecting «לביצוע»). Priority refused the first (its workflow). The second then went, found «שיבוץ לטכנאי», and showed a false «מישהו שינה אותו בינתיים».
  - Now (`outbox.push`): such a write waits, without a paid GET, with «ממתין: עדכון קודם של הקריאה לא עבר ב-Priority — «שוב» או «ביטול» עליו, ואז זה יישלח». «שוב» on the refused one sends both in order.
  - A write made after the failure, which expects Priority's real status, goes as usual.
  - The conflict text no longer blames «someone»: «… כפי שהפורטל ציפה — השתנה ב-Priority בינתיים, או שעדכון קודם בוטל».
  - The refusal itself comes from the Priority workflow of the test company (see PROJECT_STATE §10 P1 #7). Case in `test_take_move_and_push`, mutation-checked.

- **«קריאות שירות» — the queue's side panel works like the design's card** (owner 2026-11-22; it was a summary only).
  - Width 560, from the right. Fixed header: number, VIP, state, Priority, subject, meta line, **«דף מלא»** to the full ticket page, close.
  - Body:
    - the work zone: compact SLA bars (`SlaBars`), the main buttons with «עוד», the writes to Priority;
    - «פרטי הקריאה» folded: details, labels / followers, routes, devices, calls, «עדכון ללקוח», Claude;
    - the tabs «התכתבות» / «פנימי» / «זמנים» / «ציר זמן», with the tab row sticky.
  - Every action refreshes the queue row.
  - The page and the panel share `components/ServiceCalls/SvcTicketView.tsx` (`TicketBadges`, `TicketMeta`, `TicketWork`, `TicketDetailsGrid`, `TicketTabs`). Same API and server checks.
  - «הצגת הטקסט המלא מ-Priority» and «ניקוי המסננים» are MUI text buttons: the portal's global `button` style painted them blue.
  - Help `service-calls/overview` («החלון בצד ודף הקריאה»). e2e: the panel has the four tabs and the timeline, and «פרטי הקריאה» unfolds (70/70).

- **«קריאות שירות» — redesign after the owner's Claude Design handoff «Service Calls v2»** (frontend only; no API, permission or business-logic change).
  - **Module header.** One shared header on every page (`SvcModuleNav`): the name, «עודכן מ-Priority…» as a dot, «מסך טלוויזיה», the settings gear, and tabs «תור הקריאות» / «היום שלי» / «לוח המנהל» / «יציאות, מעבדה והצעות» / «הסכמי שירות» / «דוחות». The per-page buttons and «לתור הקריאות» are gone.
  - **State colours.** Every state has its own chip colour (`svcStyle.STATE_STYLE`, `SvcStateChip`); «משויכת» and «בטיפול» no longer look the same. SLA is a dot with text (green / amber «בסיכון» / red «חריגה»).
  - **Queue.**
    - States are tabs with a dot and a count.
    - Visible filters: «הקריאות שלי», «הלקוח השיב», «חריגה מ-SLA». «★ VIP בלבד», «ללא טכנאי ב-Priority» and «בסיכון SLA» moved to «+ מסננים». «ניקוי» clears all.
    - Fewer columns: «לקוח · נושא» (labels under it), «מצב» with «Priority: …» under it, «מטפל» with «קח אליי» right in the row, «SLA» with «יעד …», «נפתחה».
    - The open row is highlighted. The empty state offers «ניקוי המסננים».
  - **Side summary** (`SvcTicketPeek.tsx`). It opens on the RIGHT (owner 2026-11-22). The RTL theme flips horizontal anchors, so the code says `anchor="left"`.
    - A fixed header: number, VIP, state, Priority, close; the subject and a meta line.
    - The buttons, the details in two columns, and the last messages.
  - **Ticket page.**
    - Header: number, VIP, state, Priority, SLA, subject, and a meta line with a link to the customer's file.
    - Work zone: only the main buttons of the moment. «עוד» opens «פעולה מוכנה…», «שחרור», «העברה…», «מאמר למאגר» and the special routes.
    - The writes to Priority are one status line that opens on a click and opens by itself on a failure.
    - Tabs «התכתבות» (the full text moved under it as «הצגת הטקסט המלא מ-Priority»), «פנימי», «זמנים», «ציר זמן» (a vertical timeline).
    - Side column «פרטי הקריאה» in two columns. Framed reply box with the template in its bar; amber internal-note box.
  - **«היום שלי».**
    - Hand-overs waiting for me on top, with «קבלה» / «דחייה» right there (the same transfer API).
    - Four numbers, and the day as an hours bar: work, the running timer, gaps.
    - My tickets (open the ticket page) beside my tasks and visits.
  - **«לוח המנהל».**
    - A one-line duty strip; «שינוי תורנות» opens the form.
    - «דורש תשומת לב עכשיו»: four tiles, red when not zero. A flow strip.
    - «דורש החלטה» with «פתיחה». «הצוות» with a presence dot and a load bar per technician.
    - «יומן כללים» is folded, with today's count; «בלי תנועה» opens it.
  - Help: `service-calls/overview`, `manager`, `routes`, `settings`, `sla`, `presence`. e2e `service-calls.e2e.cjs`:
    - filters through «+ מסננים»; filter totals from the grid footer (56px rows are virtualised);
    - the summary must open on the right; «עוד» before the routes / KMS; the outbox line opened before reading it.

- **«קריאות שירות» — stage 5c-3: «עדכון ללקוח» and the satisfaction survey, options** (migration `f2i4k6m8o0q2`: `svc_notices`, `svc_surveys`; both OFF by default).
  - **Owner decisions (2026-11-22).** By hand only; e-mail only; the technician edits and confirms; the survey is a link after closing.
  - **«עדכון ללקוח».** On the ticket page, «עדכון ללקוח…» opens a ready text that the technician edits and sends.
    - Sent through the system outgoing mail, only to the contact's e-mail in «עובדים» (never a typed address).
    - Only the owner or the manager of the day can send.
    - Every e-mail is kept («נשלח» / «נכשל» with the reason), shown in the timeline and audited as `SERVICE_CALLS_NOTICE`. Nothing goes to Priority.
  - **Survey.** For a closed ticket the e-mail may carry a link to the public page `/survey/<token>`: 1–5 and a comment, answered once, valid «תוקף (ימים)» (14).
    - Only the SHA-256 of the token is stored; a new link replaces an unanswered one.
    - A rating of 1–3 rings the owner's bell for a week.
    - It needs «הכתובת הציבורית (https)».
    - Behind Cloudflare Access, `/survey/` and `/api/public/survey/` need a Bypass. This is the owner's setting; the portal does not change it.
  - **Backend.**
    - New module `services/service_calls/notices.py` and new router `routers/service_calls_public.py` (no sign-in, 404 / 410).
    - Settings `options.notify` / `options.survey`.
    - New endpoints: `GET` / `POST /tickets/{docno}/notice`.
    - The card gets `notify`.
  - **Frontend.** `SvcNotice.tsx` (`NoticePanel`), `pages/SurveyPage.tsx` (a page of its own, without the portal menus), and the «אפשרויות» panel.
  - **Tests.** New `test_notice_and_survey_options` (mail replaced by a fake), mutation-checked. The token-format check cannot be told apart, because an unknown token is 404 anyway.

- **«קריאות שירות» — stage 5c-2: Claude for a ticket, an option** (migration `e1h3j5l7n9p1`: `svc_settings.options`; OFF by default).
  - **Setting.** New settings tab «אפשרויות» → «Claude בקריאות» (on / off and «מודל»).
  - **On the ticket page:**
    - «סיכום» — four parts: הבעיה / מה נבדק / מה מעכב / מה עכשיו.
    - «פתרונות דומים» — the portal finds closed tickets by full-text over its copy, and Claude says which are relevant and how each was solved.
    - «טיוטה עם Claude» — only for the owner; it fills the reply box and the technician edits and sends it.
  - **Nothing is stored or sent.** Only suggestions; every request is audited as `SERVICE_CALLS_AI` (without the text).
  - **Privacy.** Before anything goes to Anthropic it passes `knowledge.scrub`, which removes names, the ticket number, phones, e-mails, IPs, links, passwords and tokens.
  - **Fix in `knowledge.scrub`.** A name with Hebrew prefix letters glued on («שדנה», «לדנה», «וכשדנה») was not removed; this affected the «מאמר למאגר» drafts too. A case was added to `test_scrub_customer_data_and_secrets`.
  - **Account and costs.** The Anthropic key and account are the ones of «עוזר קולי». The spend is counted there with the new source «svc». The SDK calls mirror `voice_ai/brain.py`.
  - **Backend.**
    - New module `services/service_calls/assist.py`.
    - New endpoint `POST /tickets/{docno}/assist/{summary|draft|similar}`.
    - The card gets `ai_on`.
  - **Tests.** New `test_ai_assist_option` (fake Anthropic client; the credit counters are never touched); every new guard was mutation-checked.
  - **Help.** `service-calls/settings` and `service-calls/overview`.

- **«קריאות שירות» — stage 5c-1: the ticket page** (owner 2026-11-21; frontend only).
  - **Ticket page.** New page `/service-calls/ticket/:docno`, where the work on a ticket is done.
    - Header: state, Priority status, VIP, owner, SLA, subject.
    - Main column: the actions, the special routes and the tabs (correspondence, internal work, times, timeline, full text).
    - Side column: «פרטים», «תוויות ומעקב», SLA, calls, devices, «מאמר למאגר», «עדכונים ל-Priority». «לתור» and «רענון» in the header.
  - **Side summary.** Clicking a row in the queue now opens a summary on the side with «פתיחת דף הקריאה» at the top. The summary shows the state, SLA, subject, labels and «מועד יעד», customer, contact and phone, owner, technician, open tasks and the last three messages, plus «קח אליי» for a ticket nobody took. `?t=<docno>` (the bell links) still opens the summary.
  - **Code.** The shared parts moved to `components/ServiceCalls/SvcTicketParts.tsx` and `svcTicketUtil.ts`.
  - **E2E.** Covers row → summary → page; the action steps now run on the page.

- **«קריאות שירות» — stage 5b-1: files kept by the portal** (migration `d0g2i4k6m8o0`: `svc_files`). Nothing is sent to Priority or the customer.
  - **«קובץ פנימי»** on the «עבודה פנימית» tab: a screenshot, log or document (PDF, images, Word / Excel, ZIP, text, e-mail; up to 25MB).
    - Anyone who sees tickets can download it.
    - Only the uploader or the manager of the day can remove it.
  - **Quote files.** «PDF ההצעה» after «נשלחה» (PDF only) and «אישור הלקוח» after «אושרה».
  - **«ההסכם החתום».** The signed agreement on «הסכמי שירות». Download needs `service_calls.agreements` read; attach and remove need write.
  - **Safety.**
    - The type is checked by extension AND by the first bytes; HTML / SVG / scripts / programs are never accepted.
    - Files are stored under `backend/data/service_calls_files/`, outside `data/uploads`, which nginx serves as `/static` without a sign-in. Names are random and permissions 0600.
    - Files are served only through `GET /service-calls/files/{id}` as an attachment, with the type from our list and after the permission of the object the file belongs to.
    - «הסרה» hides a file; the bytes stay. Uploads and removals are audited (`SERVICE_CALLS_FILE` / `SERVICE_CALLS_FILE_REMOVE`), and a ticket's files appear in its timeline.
    - The portal backup covers the database only: back up the files folder at the server level.
  - **Backend.**
    - New module `services/service_calls/files.py`.
    - New endpoints: `POST /tickets/{docno}/files`, `POST /quotes/{id}/files`, `POST /agreements/{id}/files`, `GET /files/{id}`, `DELETE /files/{id}`.
    - The card gets `files`, the quote gets `files`, and agreements get `files`.
  - **Tests.** New `test_files_internal_quote_agreement`; every new guard was mutation-checked. The `nosniff` header is also set globally, so removing it from this endpoint changes nothing.
  - **Help.** `service-calls/overview`, `service-calls/routes` and `service-calls/sla`.

- **«קריאות שירות» — stage 5a-5: labels and «מועד יעד»** (migration `c9f1h3j5l7n9`: `svc_tickets.tags`, `svc_tickets.due_at`). The portal's own; nothing goes to Priority.
  - **Labels.** Anyone who works on tickets adds and removes them in the card («+ תווית», up to 10 per ticket, 30 characters each; suggestions from the labels in use). The queue gets a «תוויות» column: clicking a label filters the queue by it («תווית: …» chip), and saved views keep the label.
  - **«מועד יעד».** An internal target date, separate from SLA. Only the ticket's owner or the manager of the day sets, changes or removes it. Once it passes while the ticket is open, the chip turns red and the owner's bell shows «עבר מועד היעד: …». The queue gets a «מועד יעד» column.
  - **Mass actions.** «הוספת תווית», «הסרת תווית» and «קביעת מועד יעד» / «ניקוי מועד יעד» in the bar over marked tickets. Each shows a preview first and runs every ticket through the card's own function; a target date applies only to your own tickets unless you are the manager.
  - **Backend.**
    - New module `services/service_calls/labels.py`.
    - New endpoints: `PUT /tickets/{docno}/tags`, `PUT /tickets/{docno}/due`, `GET /tags`.
    - The queue takes the `tag` filter.
    - New events: `tags`, `due`.
  - **Tests.** New `test_tags_due_and_bulk`; every new guard was mutation-checked.
  - **Help.** `service-calls/overview` and `service-calls/manager`.

- **«קריאות שירות» — stage 5a-4: reports — channels, repeated problems, Excel** (no migration).
  - **«ערוצים».** Where each ticket opened in the period came from, using the portal's own records (`reports.channels_of`):
    - WhatsApp, «מייל» and «עוזר קולי» — the WhatsApp bot, Mail2Priority and the voice assistant keep the ticket number they opened;
    - «טלפון» — a call tied to the ticket that began up to 30 minutes before it opened;
    - «בוט אחר» — SUSERLOGIN ODATA;
    - else «Priority (משרד / תוכנה)».
  - **«תקלה חוזרת במכשיר»** (Т40, `reports.repeats_of`). Tickets whose tied device had another ticket within the 30 days before.
  - Both have a drill-down (metrics `channel` / `repeat`).
  - **Excel.** `GET /reports/export?format=xlsx` (RTL sheet, cells through `safe_row`, audited with the format). Buttons «קריאות (Excel)» / «זמן עבודה (Excel)», and «Excel» in the drill-down.
  - **Tests.** `test_reports` extended. Its fixture removes its `svt-%` Mail2Priority rows.
  - **E2E fix.** The service-calls e2e waits for the grid's filtered row count instead of a fixed pause. The «VIP» and «חריגה מ-SLA» checks were flaky on the busy dev server; 3 runs in a row now pass.

- **«קריאות שירות» — stage 5a-3: followers and mentions (Т16)** (migration `b8e0g2i4k6m8`: `svc_followers`, `svc_mentions`). Inside the portal only.
  - **Mentions.** An internal note may mention colleagues («@ אזכור»).
    - «לידיעה» is done by «ראיתי».
    - «נדרשת תשובה עד» has a due time and is done by the answer, which is saved as an internal note «↩ תשובה ל-…».
    - The mentioned person sees it in the bell (red once late). A late answer also reaches the asker («לא נענית בזמן»).
  - **«מעקב».** Follow a ticket (yourself, or a colleague adds you; only the follower stops). The bell shows «עדכון בקריאה שבמעקב» for changes made by others since the follower last opened the card.
  - **Backend.**
    - New module `services/service_calls/mentions.py`.
    - `POST /tickets/{docno}/notes` takes `mentions`.
    - New endpoints: `POST /tickets/{docno}/follow`, `POST /mentions/{id}/answer`, `POST /mentions/{id}/seen`.
    - The card adds `team` (followers, following, mentions); opening the card marks it seen for a follower.
    - New events: `mention`, `mention_answered`.
  - **Frontend.** `components/ServiceCalls/SvcTeam.tsx` (`FollowBar`, `NoteComposer`, `MentionList`).
  - **Tests.** `test_followers_and_mentions`, with a mutation check on «his own change is not news».

- **«קריאות שירות» — stage 5a-2: «קבלה להדפסה» of the lab** (§6.3, no migration). A print-ready intake receipt from the ticket card and the lab board.
  - **Content:** the ticket number, the customer, the device and what came with it, its condition, the problem, when and who received it, and a QR code that opens the ticket in the portal for the team.
  - **Never** a contact's name / phone or an internal note: the server does not return them.
  - **«הדפסה»** prints only the receipt (`GlobalStyles @media print`).
  - **Backend.** `GET /service-calls/lab/{job_id}/receipt` (work read). The link is built from the portal's address (`portal_address.browser_base`), never from the browser; the QR PNG comes from the `qrcode` library already in use.
  - **Frontend.** `components/ServiceCalls/SvcReceipt.tsx` (`ReceiptButton`).

- **«קריאות שירות» — stage 5a-1: leftovers of the plan** (no migration).
  - **VIP factor of the automatic rules** (§5.3, `auto_rules.vip_factor_pct`, default 50 %, setting «מקדם VIP»). For a VIP ticket, «קריאה בלי מטפל זמן רב» and «קריאה בלי תנועה» fire at that share of the threshold. This applies to the rules journal, the bell and the dashboard tile (`rules.unassigned_cond`, `stale_query(…, vip_factor_pct)`, `settings.vip_threshold`).
  - **The lab's SLA without «ממתין לחלקים»** (§11, terms field `lab_stop_parts`, default on, checkbox «מעבדה: בלי ימי «ממתין לחלקים»»).
    - The working days a device waited for a part move the lab due date. They are rebuilt from the lab's step events (`sla.lab_held`, `paused_work_days`).
    - Older terms (taken before this change) keep counting them.
  - **Closing with an open required task** (§9). The manager of the day (or «שיבוץ וניהול») may close with a reason, also a ticket of someone else: «סגירה למרות משימת חובה…».
    - The timeline records the reason and the task.
    - Priority's technician stays the owner's.
    - Anyone else is refused (403).
    - API: `override_reason` on `POST /tickets/{docno}/state`.
  - **`rules.evaluate(only=…)`.** The tests no longer record rule hits on the server's real tickets.
  - **Tests.** `test_vip_factor_manager_close_and_lab_parts`, with mutation checks on the VIP factor and the lab pause.

- **«קריאות שירות»: «התקשרות דרך המרכזייה» from a ticket** (owner's decision 2026-11-21, no migration).
  - **What it does.** Next to the contact's phone in the card, the PBX rings my phone (all my devices, or one I choose) and dials the ticket's number when I answer. It uses helper ≥ 9, `call.originate`, exactly like «התקשרות» in the call journal.
  - **Which numbers.** Only the ticket's own: the contact's phone in the ticket, or its employee's work / mobile phone on «עובדים». A typed number is never accepted. Emergency, hidden and abroad numbers are refused.
  - **Who.** Only users with «יומן השיחות שלי» / «יומן כל השיחות» and an internal number, while the telephony module is on.
  - **Records.** Audited as `PBX_CALL_DIAL` (target = the ticket number), plus the event «התקשרות ללקוח דרך המרכזייה» on the ticket.
  - **Backend.**
    - `routers/telephony_dial.originate` is now the one function that asks the PBX to dial; the journal's `dial` uses it too.
    - New endpoints `GET/POST /service-calls/tickets/{docno}/dial`.
  - **Tests.** `test_dial_from_ticket` (a fake PBX).

- **Migrations (5, up to `f2i4k6m8o0q2`):** `b8e0g2i4k6m8` (followers / mentions), `c9f1h3j5l7n9` (labels / «מועד יעד»), `d0g2i4k6m8o0` (`svc_files`), `e1h3j5l7n9p1` (`svc_settings.options`), `f2i4k6m8o0q2` (notices / surveys).
- **After the deploy:**
  - check `alembic current` = `f2i4k6m8o0q2`, the services' start times and the version in the footer;
  - give «שינוי מצב לכמה קריאות» (`service_calls.bulk_state`) only to the groups that need it;
  - add `backend/data/service_calls_files/` to the server's backup (the portal's backup is the DB only);
  - before «כתיבה ל-Priority» on production: the audit `docs/service_calls/PROMPT_PROD_PRIORITY_AUDIT.md`, then fix the status map from its report; check the WhatsApp «סטטוסים שנספרים» there;
  - the release mail goes out by itself once.

## [2.43.0] - 2026-11-21

**«קריאות שירות» — the new module (stages 0–4), and the old «פתיחת קריאה» module removed.** The module is off by default (ניהול → מודולים ואינטגרציות), and «כתיבה ל-Priority» is off by default.

- **Migrations (19, up to `a7d9f1h3j5l7`):**
  - `h7j9l1n3p5r7` drops the old «פתיחת קריאה» tables (`tickets`, `form_schemas`, per-company SMTP rows) — the owner's decision of 2026-11-20;
  - `i8k0m2o4q6s8` … `a7d9f1h3j5l7` add the `svc_*` tables and columns.
- **After the deploy:**
  - check `alembic current` = `a7d9f1h3j5l7`, the services' start times and the version in the footer;
  - give the new permissions to groups as needed: «עבודה על קריאות», «שיבוץ וניהול», «מסך טלוויזיה», «הגדרות קריאות שירות», «הסכמי שירות ו-SLA», «דוחות קריאות שירות», «קריאות שירות של החברה»;
  - to start: switch the module on, then in its settings set «מעקב מתאריך», the working hours («הוספת חגים לשנה»), the status map and the technicians' Priority logins;
  - «כתיבה ל-Priority» only after the Priority admin allows «נסגרה» and fixes the workflow refusal seen on SC26000050;
  - the release mail goes out by itself once.
- **Release review fixes:**
  - the outbox's PATCHes to Priority (the APPEND of a reply, the status + technician) now go with `retries=1`. Before, the shared Priority client repeated a PATCH by itself after a 5xx / network error, which could append a reply twice when the first answer was lost. A lost answer is still checked by the header on the outbox's next attempt. `FakeClient` refuses a PATCH without `retries=1`;
  - the model `SvcTimeEntry` declares the partial unique index `uq_svc_time_running` that the migration already creates;
  - PROJECT_STATE's migrations head and the e2e header are brought up to date.

- **«קריאות שירות» — stage 4d: «תקלה כללית»** — one problem behind tickets of several customers (migration `a7d9f1h3j5l7`: `svc_incidents`, `svc_incident_tickets`, `svc_incident_updates`).
  - **Managing.** Only a manager (`manager.is_manager`) opens one, from «לוח המנהל» or the queue's mass action «תקלה כללית…». A manager adds / removes tickets, sends updates and closes it. A ticket is in at most one open incident.
  - **«עדכון ללקוחות».** One base text goes to each open ticket separately, as a reply through the outbox, rendered with that ticket's own fields ({customer}, {contact}…).
    - A text that names one of the incident's customers (portal company / Priority name) is refused.
    - Always a preview first: how many get it, which are skipped (closed) and what a few of them will read.
    - Sending is audited as `SERVICE_CALLS_INCIDENT`. Internal notes are never sent.
  - **Closing the incident does not close the tickets.** The card of a ticket in an open incident shows «חלק מתקלה כללית» with the last update.
  - **Backend.**
    - `actions.reply` is split: `append_reply` is now the one writer of replies (the owner check stays in `reply`; incidents check the manager).
    - New module `services/service_calls/incidents.py`.
    - Endpoints: `/incidents` (GET / POST), `/incidents/{id}` (GET), `/incidents/{id}/tickets` (POST / DELETE), `/incidents/{id}/update`, `/incidents/{id}/close`.
  - **Tests.** `test_incidents`, with a mutation check on the leak guard. E2E: 45 checks; nothing is created.
  - **Stage 4 is closed.**

- **«קריאות שירות» — stage 4c: «מאמר למאגר»** — a «מאגר מידע פנימי» article from a ticket, checked by a person (no migration).
  - **The draft** (`POST /tickets/{docno}/kms/draft`, work write) builds the problem / what was done / the solution from the ticket. Its sources are the details, the customer's first message, the technicians' replies and internal notes (the last 15), and the close code.
    - It is scrubbed first (`knowledge.scrub`). Removed: the company's / customer's names, the contact (also the first name alone), the company's employees, the ticket number, phones, e-mails, IPs, URLs, passwords after «סיסמה / password / pass / pwd / pin / קוד», and token-like strings (24+ characters).
    - The person sees what was removed, by type.
  - **Saving** (`POST /tickets/{docno}/kms`) needs «בדקתי שאין במאמר פרטי לקוח, סיסמאות או מידע רגיש».
    - The server scrubs the edited text again.
    - It creates a **personal** KMS article of that person (tag «קריאות שירות»). The article reaches the general zone only through the KMS approval request.
    - It adds the event «נוצר מאמר ב«מאגר מידע פנימי»».
  - Shown only while the «מאגר מידע פנימי» module is on (`kms_on` in the card).
  - **Tests.** `test_scrub_customer_data_and_secrets`, `test_kms_article_from_ticket`. E2E: 44 checks; the draft is opened and never saved.

- **«קריאות שירות» — stage 4b: customer devices in tickets** (migration `z6c8e0g2i4k6`: `svc_ticket_assets`).
  - **«ציוד» in the card.** Devices tied to the ticket, with a snapshot of name / model / serial.
    - «הוספת מכשיר» searches the company's devices from the portal's local copies only:
      - «ציוד לקוח» (`svc_assets`);
      - ScreenConnect (machines of the groups linked to the company);
      - Acronis (devices of the linked customers);
      - FortiGate;
      - Microsoft 365 (devices of all the company's tenants).
    - Each source is shown only with its own «תיק לקוח» / module view permission and module switch.
    - A device with the ticket's Priority serial (SERNUM) is suggested.
    - «קריאות קודמות» lists the device's other tickets, matched by device or by serial.
    - «חוזרת» marks another ticket on the device within 30 days (Т40).
  - **Lab intake.** The device received into the lab is tied to the ticket by itself.
  - **Backend.**
    - New module `services/service_calls/assets.py`.
    - Endpoints: `GET /tickets/{docno}/devices/search`, `POST /tickets/{docno}/devices`, `DELETE /tickets/{docno}/devices/{id}`, `GET /tickets/{docno}/devices/{id}/tickets`.
    - New events: `device_linked`, `device_unlinked`.
  - **Tests.** `test_devices_in_tickets`, with mutation checks on the source permission and the company scope of ScreenConnect groups. The fixture removes its `svt-*` machines and groups. E2E: 43 checks.

- **«קריאות שירות» — stage 4a: calls of the company PBX in tickets** (migration `y5b7d9f1h3j5`: `svc_call_links`, `svc_time_entries.call_id`, `svc_tasks.call_id`). It reads only the portal's own journal `pbx_calls`: nothing is sent to the PBX and there is no click-to-call from a ticket.
  - **Who sees what.** Who sees a call is exactly «טלפוניה»'s rule (`calls.visible_cond`): `telephony.calls_all`, or `telephony.calls_own` and the call is on my internal number. A caller's number alone never shows tickets (Т31).
  - **«שיחות» in the card.**
    - Tied calls, plus suggestions: calls of the contact's number (the ticket's phone, the employee's work / mobile phones) since a day before the ticket opened, offered for «קישור».
    - «רישום כזמן» turns a tied answered call into a «טלפון» time entry. Only who talked can do it, once per call, and never over time already counted: overlapping timer / entries are refused (Т31).
    - «ביטול קישור» works while no time was taken from the call.
    - The phone field gets a plain `tel:` link «התקשרות».
  - **From a call** (journal row «קריאות», incoming-call card «קריאות פתוחות» → `/service-calls?call=<id>`): the open tickets of the call's company and of tickets whose contact has that number, with «קישור».
  - **Missed call → task.** A missed call (`pbx.calls.missed_cond`, not called back) from the contact of exactly one open ticket adds the task «לחזור ל…» for the ticket's owner, once per call. The task is done by itself when «חזרנו ללקוח» is marked in «טלפוניה». This runs in `service_calls_tick` while the telephony module is on.
  - **Backend.**
    - New module `services/service_calls/calls.py`.
    - Endpoints: `POST/DELETE /tickets/{docno}/calls/{call_id}`, `POST /tickets/{docno}/calls/{call_id}/time`, `GET /calls/{call_id}/tickets`.
    - New events: `call_linked`, `call_unlinked`, `time_call`, `call_missed_task`.
  - **Tests.** `test_calls_in_tickets`, with mutation checks on the no-double-count rule, the visibility of calls and the number → tickets match. The fixture deletes its `svt-*` calls.

- **«קריאות שירות» — stage 3d: «בריאות הסנכרון» and the history import** (migration `x4a6c8e0g2i4`: `svc_settings.history`, `svc_tickets.imported`).
  - **Settings tab «בריאות הסנכרון»** (`services/service_calls/health.py`, `GET /service-calls/health`, `service_calls.settings`). It is computed from our own state only, with no Priority call. Each check is green / blue / orange / red.
    - Checks: the connection, «מעקב מתאריך», automatic sync, the last read (its time and error, and whether it is late for the interval), the full list, open tickets not refreshed in three full lists, bodies never read, the write queue (pending / oldest / failed / conflicts, «כתיבה ל-Priority» off), API calls today against the limit, and the history import.
    - Also shows API calls per day for 7 days (the Redis counters).
  - **«ייבוא היסטוריה»** (`services/service_calls/history.py`).
    - Imports Priority's closed tickets (`ACTIVEFLAG eq 'N'`) from N months (12 by default, at most 36) before «מעקב מתאריך» up to it.
    - A person only queues it (`POST /history/start`, `/history/cancel`, audited `SERVICE_CALLS_HISTORY`). The tick reads `PAGES_PER_TICK` = 3 pages of 1000 a minute through `sync.Reader` (GET only, counted as `svc_history`, under `svc:sync`). It waits while the daily limit is reached or «סנכרון אוטומטי» is off.
    - An existing ticket is never touched. A new one gets `imported = true`: Priority fields and the state by the status map since STATUSDATE, VIP by the rules, the event «נקלטה מההיסטוריה של Priority». It gets no body, no time and no SLA.
    - Reports count imported tickets in «נפתחו» / «נסגרו».
  - **Tests.** `test_history_import_and_health`: the cursor across ticks, the border dates, closed only, existing tickets untouched, the daily limit, cancel, GET only. `FakeClient` understands the import's filter. E2E: 42 checks; the import is never pressed.

- **«קריאות שירות» — stage 3c: reports** (no migration).
  - **Page «דוחות»** (`/service-calls/reports`, new permission «דוחות קריאות שירות» `service_calls.reports`).
    - Filters: period (Israel's dates, up to a year), customer, technician, VIP only.
    - Numbers: «נפתחו» / «נסגרו» (by the closing moment) / «בוטלו», by day; open now by age and state.
    - Response and resolve times in working hours (median and P90; resolve uses the SLA clock when the ticket has one), and time spent waiting, by reason.
    - SLA compliance per target, for tickets opened in the period.
    - Worked time by technician (open / closed / time — load, not a rating), by kind and by customer.
    - Visits, lab, quotes (amounts), hand-overs.
  - **Drill-down.** Every number opens the tickets behind it, by the same definition (`reports.tickets`, at most 500).
  - **Export.** CSV of tickets and of worked time, every cell through `utils/spreadsheet.safe_row`. A contact's name only for who may see contacts. Audited as `SERVICE_CALLS_EXPORT`.
  - **«נתונים חלקיים»** shows when the period starts before «מעקב מתאריך» or the last sync failed.
  - **Backend.**
    - New module `services/service_calls/reports.py`, which also holds the definitions.
    - Endpoints: `GET /service-calls/reports/summary`, `/reports/tickets`, `/reports/export`.
  - **Tests.**
    - New `test_reports`, with mutation checks on hiding contacts and on «נסגרו» counting by the closing moment.
    - The fixture now sets today's real «מנהל תורן» aside and puts it back afterwards. The owner had set one on dev, and the bell tests expect none.
    - E2E: 41 checks; nothing is exported.

- **«קריאות שירות» — stage 3b: tabs in «תיק לקוח»** (no migration).
  - **«קריאות שירות»** (tab `/portfolio/:id/service-calls`).
    - Tiles: «פתוחות», «VIP פתוחות», «בחריגה מ-SLA», «נסגרו ב-30 יום».
    - «עמידה ביעדים — 90 יום»: per target, on time vs late.
    - «זמן עבודה» for the current month / quarter, set by the active agreement's bank period, measured against the bank of hours. Over the bank shows in red.
    - A summary of the agreement and the company's tickets (open / closed / all) with their SLA.
  - **«הסכם שירות»** (tab `/portfolio/:id/agreement`). With `service_calls.agreements` this is the agreement editor with the company already chosen; for everyone else, a read-only summary and the list of agreements.
  - **New permission «קריאות שירות של החברה»** (`portfolio.service_calls`, read only) opens just these tabs, not the queue.
    - A contact's name is shown only with `service_calls.work` or `portfolio.employees`.
    - A ticket number opens the card only with `service_calls.work`.
  - **Backend.**
    - `GET /service-calls/company/{company_id}` (`portfolio.service_calls` or `service_calls.work`) serves one company only, from our copy.
    - New helper `agreements.period_start`.
  - **Tests.** `test_company_tab`, with mutation checks on counting only this company's time and on hiding contacts. E2E: 40 checks.

- **«קריאות שירות» — stage 3a: SLA and service agreements** (migration `w3z5b7d9f1h3`; everything in the portal, nothing written to Priority).
  - **Terms of a ticket.** Taken once when the ticket arrives (`svc_tickets.sla`), with the agreement's version, and never rewritten. They come from the company's agreement valid on the opening day; without one, from the default policy («מדיניות VIP» for a VIP ticket, «מדיניות ברירת מחדל» otherwise). A ticket closed before it got terms is not measured.
  - **Targets.** «תגובה ראשונה» and «פתרון» per urgency level (Priority PRIORITY → «קריטי / גבוה / רגיל / נמוך», a setting), counted in working minutes of the portal calendar or 24/7. «הגעה ללקוח» and «מעבדה» are counted in working days. An empty target means «אין יעד».
  - **What counts as a first response.** A technician's message that reached Priority (an automatic reply does not count, and neither does a portal reply that was never sent), or, as a setting, the first move out of «ממתינה להקצאה».
  - **Clock stops.** The wait reasons chosen in the terms and «הצעת מחיר» stop the clock. The tick rebuilds the stretches from the ticket's state (`svc_sla_pauses`), so a wait started by a person, a route or Priority counts the same way. A hand-over never resets the clock.
  - **Warnings and breaches** (`svc_sla_marks`, once each, never deleted).
    - Warnings at 50 / 80 % (VIP 30 / 60 %, settings) go to the owner's bell.
    - A breach is red in the owner's bell; the manager of the day sees «N קריאות בחריגה מ-SLA».
    - A breach adds the event «חריגה מיעד SLA» with the ticket's state at that moment.
    - «הסבר חריגה» is open to the owner, the manager or whoever manages agreements; the breach itself stays.
  - **Agreements** (new permission «הסכמי שירות ו-SLA» `service_calls.agreements`, page `/service-calls/agreements`; `svc_agreements` + `svc_agreement_versions`).
    - Fields: company, plan, valid from / to, «החברה VIP» (marks the company's open tickets VIP), targets, clock stops, bank of hours, included services, escalation contacts from «עובדים», notes.
    - Every save needs a reason and is kept as a version. An agreement is never deleted; it ends with «בתוקף עד».
    - Plans (`svc_plans`) are ready-made terms that fill in a new agreement.
  - **Settings tab «SLA»** (`svc_settings.sla`, `settings.normalize_sla` / `normalize_terms`): the urgency map, the first-response formula, the warning thresholds and the two default policies. The button «החלת היעדים על קריאות פתוחות בלי יעד» gives terms only to open tickets that had no target at all.
  - **«הוספת חגים לשנה»** (tab «שעות עבודה») adds Israel's holidays from the Hebrew calendar, computed in code (`services/service_calls/holidays.py`) with no outside call.
  - **Queue, card, dashboard.**
    - The queue gets an «SLA» column and the filters «חריגה מ-SLA» / «בסיכון SLA», which can be saved in «תצוגות» and opened by URL `?sla=`.
    - The card gets an SLA panel: where the terms came from, the urgency, a bar per target and the breaches.
    - «לוח המנהל» gets the tiles «חריגה מ-SLA» / «בסיכון SLA».
  - **Backend.**
    - New modules `services/service_calls/sla.py` (the calendar arithmetic and the tick `evaluate`) and `agreements.py`.
    - The tick `service_calls_tick` now also runs `_sla` every minute, even when no Priority read is due.
    - New endpoints:
      - `/agreements*`, `/plans*` (audited `SERVICE_CALLS_AGREEMENT` / `SERVICE_CALLS_PLAN`);
      - `POST /settings/holidays`;
      - `POST /settings/sla/reapply` (audited);
      - `POST /tickets/{docno}/sla/{mark_id}/explain`.
    - The card's key is `sla_card`; the row's key is `sla` (a brief).
  - **Tests.**
    - New: `test_sla_calendar_math_and_holidays` and `test_sla_agreements`, with mutation checks on the clock stops, the frozen terms and the sent-only first response.
    - `sla.evaluate(only=…)` limits a test to its own tickets. A first version of the test stamped the dev server's real tickets; those rows were removed the same hour.
    - Fixed a time bomb in `test_body_reply_and_notes`: the customer's message was hard-coded at 10:05 today.
    - E2E: 38 checks; the agreement form is opened and never saved.

- **«קריאות שירות» — stage 2g: automatic rules with a journal** (migration `v2y4a6c8e0g2`).
  - **Rules** (settings tab «כללים אוטומטיים», `svc_settings.auto_rules`; each has a switch and a threshold). They run every tick in Celery, over our copy only:
    - «קריאה בלי מטפל זמן רב»;
    - «קריאת VIP שאף אחד לא לקח» (the threshold is now a setting; it was hard-coded at 15 minutes);
    - «מועד המעקב הגיע»;
    - **«קריאה בלי תנועה»** (new): «משויכת» / «בטיפול» with an owner, no state change or technician action for `stale_hours` (24), no timer running;
    - «ממתינה להגעה ימים רבים».
  - **Journal** (`svc_rule_hits`, never deleted): one row per occurrence, plus the event «כלל אוטומטי» in the ticket's timeline. «לוח המנהל» shows «יומן כללים» and the tile «בלי תנועה»; there is also `GET /service-calls/rules/journal`.
    - A rule only records and notifies. It never changes a ticket, never assigns it and never writes to Priority.
    - A switched-off rule neither records nor notifies.
  - Bell: «קריאה בלי תנועה X+ שעות: …» to the owner, «N קריאות בלי תנועה» to the manager of the day.
  - **Test safety fix:** the fixture now deletes the test rows before it puts the owner's «כתיבה ל-Priority» back. Before, a dev worker tick in that window could see a test outbox row: one tick hit `StaleDataError` on an already-deleted row and made no Priority call.
  - Help: `settings` (rules) and `manager` (journal, bell) updated. Tests: `test_auto_rules_journal` (20/20). E2E: 32/32.

- **«קריאות שירות» — stage 2f: checklists, «נהלי עבודה» in the ticket, «פעולות מוכנות»** (migration `u1x3z5b7d9f1`).
  - **Checklists** (settings tab «צ'ק-ליסטים», `svc_checklists`): one item per line, «!» marks a required one. In the card («עבודה פנימית» → «צ'ק-ליסט») the person picks which items to add and which are required. The items become tasks, so a required one blocks «נסגרה».
  - **Procedures of the customer:** the same menu lists the ticket's company's «נהלי עבודה». Their list items (`<li>`) become the items; a procedure without a list gives one task «לעבור על הנוהל». Shown only to holders of «נהלי עבודה» read, and only for the ticket's own company.
  - **«פעולות מוכנות»** (settings tab, `svc_action_templates`): a reply (with the template placeholders), a wait (reason + hours), a task (+ hours) and a checklist. «פעולה מוכנה…» on my ticket opens the form filled in, every part editable. Only «ביצוע» runs it, in this order:
    - the wait first (the version check — nothing at all runs if it fails);
    - then the reply (outbox);
    - then the task and the items.
  - Help: `overview` and `settings` updated. Tests: `test_checklists_procedures_actions` (19/19). E2E: 30/30.

- **«קריאות שירות» — stage 2e: hand-over with acceptance, saved views, mass actions** (migration `t0w2y4a6c8e0`).
  - **«העברה…» now waits for acceptance** (`svc_transfers`): «למה מעבירים» is required; «מה כבר נבדק», «הצעד הבא» and «מה הובטח ללקוח» are optional.
    - The ticket stays with the sender (still responsible) until the receiver presses «קבלה». The sender's timer stops at once. Priority gets the receiver's login only on acceptance.
    - «דחייה» needs an answer, which reaches the sender in the bell. «ביטול ההעברה» is for the sender or a manager.
    - One waiting hand-over per ticket. «שחרור», the manager's «שיבוץ ל…» (the forced one) and «נסגרה» cancel it. An offer for a ticket that changed meanwhile (for example, closed in Priority) can't be accepted.
    - Bell: «הועברה אליך קריאה — לקבל?» to the receiver, «ההעברה נדחתה» to the sender, «העברה לא התקבלה X+ דקות» to the manager of the day (setting `transfer_accept_min`, 30). «היום שלי» lists the waiting ones.
  - **Saved views** («תצוגות», `svc_views`): the queue's filters under a name. Only known filters are kept. Shared views can be made only with «שיבוץ וניהול» or «הגדרות קריאות שירות».
  - **Mass actions** (marked rows, up to 100): «שיבוץ ל…» (manager) and «שחרור» (own tickets). A preview shows a reason per ticket, then the result per ticket. Each ticket goes through the same single action (version check, outbox). Audited as `SERVICE_CALLS_BULK`.
  - **Test safety:** the test fixture now turns «כתיבה ל-Priority» and «סנכרון אוטומטי» off while it runs and puts the owner's values back. The owner turned both on on dev, and the real worker must not touch the test rows.
  - Help: `overview` (views, «פעולה על כמה קריאות», hand-over) and `manager` updated. Tests: `test_transfers_views_bulk` plus the updated 1B2b test (18/18). E2E: 29/29.

- **«קריאות שירות» — stage 2d: presence and the TV screen** (migration `s9v1x3z5b7d9`).
  - **Presence** (`svc_presence`, journal `svc_presence_events`): «התחלת יום» / «סיום יום», where today («משרד», «שטח», «מעבדה», «מהבית») and the availability («זמין למענה», «בטיפול», «אצל לקוח», «בהפסקה», «לא זמין»).
    - One shift per technician: a reload, a second browser or a phone never open a second one. A shift of an earlier day that nobody ended is closed by the next «התחלת יום».
    - The chip sits in the portal header (and on «היום שלי» for phones). A heartbeat every minute gives the connection mark («מחובר/ת לפורטל» and the like); it is technical only.
    - «הגעתי» on a visit sets «אצל לקוח» (and starts the day). Back to «זמין למענה» only by the person («חזרתי למענה»).
    - A forgotten «אצל לקוח» (setting «אצל לקוח» שנשכח, default 180 minutes) reminds the technician and the manager of the day (no manager — the holders of «שיבוץ וניהול»).
    - «נוכחות היום» on «לוח המנהל». The manager's «תיקון» needs a reason, shows the day's changes and is audited (`SERVICE_CALLS_PRESENCE_FIX`).
  - **«מסך טלוויזיה»** (`/service-calls/tv`): a full screen without the portal's menus that refreshes every 30 s. It shows the numbers, «מחכות למטפל» (number, customer, subject, age) and the team. It never shows a contact's name, phone or e-mail, a note or an action.
    - New permission «מסך טלוויזיה» (`service_calls.tv`, none / read) for the office TV's own user, who lands straight on the screen.
  - Help: new article `service-calls/presence`; `manager`, `overview`, `settings` and the permissions reference updated. Tests: `test_presence_and_tv` (17/17 in the module). E2E: 26/26.
    - The owner turned «כתיבה ל-Priority» on on dev on 2026-11-21, so the e2e action steps are skipped.

- **«קריאות שירות» — stage 2c: templates, tasks, «היום שלי»** (migration `r8u0w2y4a6c8`).
  - **Reply templates** (settings tab «תבניות»). Placeholders: {customer}, {contact}, {docno}, {details}, {technician}; unknown ones are refused. The «תבנית» picker in «תשובה ללקוח» fills the text, and the technician edits it before sending.
  - **Tasks inside a ticket** (on «עבודה פנימית»): «מה לעשות», «למי», «עד», «חובה לפני סגירה».
    - An open required task blocks «נסגרה» and «נפתר במקום».
    - The assignee gets «משימה: …» in the bell once the time has passed.
    - A task can be deleted by its creator, its assignee or a manager.
  - **«היום שלי»** (`/service-calls/my-day`): my time today, with gaps of 30 minutes or more, plus my open tickets, my tasks and my visits.
  - Help updated (`overview`, `settings`). Tests: `test_templates_tasks_my_day`. E2E: 35/35. Backend: 1508 passed; the one failure is the known AMI-secret test on dev.
- **«קריאות שירות» — stage 2b: «מנהל תורן» and «לוח המנהל».**
  - **The manager of the day** (`svc_duty`, migration `q7t9v1x3z5b7`): one per day, and any portal user can be it (owner).
    - «אני מנהל/ת תורן/ית היום» sets yourself, for today only, while the setting allows it. «שיבוץ וניהול» (`service_calls.assign`) sets anyone for any day.
    - On their day the server lets them use «שיבוץ ל…» (give any ticket to anyone, also as a forced transfer, with the version check; Priority gets «לביצוע» and the receiver's login) and plan trips for others, without the permission being granted to their group.
  - **«לוח המנהל»** (`/service-calls/dashboard`): tiles, «דורש החלטה» (untaken tickets of the last month with VIP first, follow-ups due, failed writes), the team (open tickets by state, today's time, a running timer) and the busiest customers. Our copy only.
  - **Bell:** the manager of the day gets «N קריאות בלי מטפל יותר מ-X דקות» (X is a setting, default 60). With no manager, everyone with «שיבוץ וניהול» gets it, plus «לא הוגדר מנהל תורן להיום» during working hours.
  - New settings tab «מנהל תורן». Help: new article `service-calls/manager`; the `service_calls.assign` description is updated in the catalog and the help.
  - Tests: `test_duty_assign_and_dashboard`; it puts back any real duty rows of today and tomorrow. E2E: 33/33; the duty step runs only when nobody is set today, and is undone. Backend: 1498 passed; the AMI-secret test failed as usual on dev, and `test_telephony.py::test_monitor_api_tick_and_bell` failed once — it expects an empty phone-monitor list while dev's live worker runs. Telephony was not touched, and two reruns of that file passed 34/34.
- **«קריאות שירות» — stage 2a: the special routes** (migration `p6s8u0w2y4a6`). «נדרשת הגעה…», «הצעת מחיר…» and «קבלה למעבדה…» are entered from the card by the owner, with a form. Nothing is written to Priority for them. New board page `/service-calls/boards`.
  - **«הגעה ללקוח»:**
    - a pool of visits, VIP first, searchable by address, with no regions (owner);
    - «תכנון יציאה» takes a date and the technician; the visit order is the order you tick them. The tickets go to that technician, and their Priority login goes through the outbox. Planning for someone else needs the new permission «שיבוץ וניהול» (`service_calls.assign`).
    - «היציאה שלי» shows Waze, phone, «הגעתי» / «יצאתי» (the «באתר» timer) and «סיכום הביקור…»;
    - a past day's visits without an outcome go back to the pool.
  - **«מעבדה»:**
    - intake records the device in «ציוד לקוח» (the same serial number = the same device); no device password is stored;
    - steps: «התקבל», «באבחון», «ממתין לחלקים» (part and ETA), «בתיקון», «מוכן להחזרה», «הוחזר ללקוח»;
    - the ticket closes only after the device is returned.
  - **«הצעת מחיר»:**
    - the quote itself is made in Priority and sent as a PDF, as today; the portal tracks it;
    - steps: «להכנה» → «נשלחה» (the Priority number is required) → «אושרה» / «נדחתה» / «פג תוקף»;
    - the answer returns the ticket to its owner, or to the lab if the device is there.
  - **Bell:** a quote not sent in time, no answer for 3 days, a part's ETA, a device stuck for 3 days.
  - Fixed before commit: the trip date defaulted to the browser's day. Near midnight that is a day behind Israel, and the server refused the plan. The default now comes from the server.
  - Help: new article `service-calls/routes`, plus `permissions-reference`. Tests: `test_routes_onsite_quote_lab`, mutation-checked on the lab-close guard. E2E: 30/30. Backend: 1493 passed; the one failure is the known AMI-secret test on dev.
- **«קריאות שירות» — stage 1B2b: time, «שחרור» / «העברה…», the bell, contacts.**
  - **Time** (`svc_time_entries`, migration `n4q6s8u0w2y4`):
    - one running timer per technician, enforced by a partial unique index;
    - «תחילת טיפול» starts it and leaving «בטיפול» stops it;
    - starting on another ticket asks «השהה ועבור»;
    - stopping takes a work kind and «מה נעשה»;
    - «רישום ידני» needs a reason; you can only fix or delete your own entries, with a reason;
    - overlaps and segments over 10 h are warnings;
    - «השעון שלי: hh:mm:ss · DOCNO» shows in the header. Time stays in the portal.
  - **«שחרור»** returns the ticket to the pool. In Priority it writes «החזרה לשיבוץ» and the bots' «מעבדה» (configurable).
  - **«העברה…»** hands the ticket over at once. Priority gets the receiver's login. Acceptance comes with the manager tools.
  - **Bell** items on my tickets: «הלקוח השיב», «מועד המעקב הגיע», «עדכון ל-Priority לא עבר». For everyone who works tickets: «קריאת VIP בלי מטפל» after 15 minutes.
  - **Contacts:** a ticket's contact is linked to one employee of its company on «עובדים», by phone, else by name in any word order. Several matches are not linked (migration `o5r7t9v1x3z5`). A VIP employee makes the ticket VIP.
  - Help updated. Tests: `test_timer_release_transfer_and_bell` and `test_contacts_and_vip_contact`, mutation-checked on the no-guess rule. E2E: 26/26. Backend: 1479 passed; the one failure is the known AMI-secret test on dev.
- **«קריאות שירות» — stage 1B2a: the correspondence.**
  - **Reading the body.** The Priority ticket body (`DOCTEXT_Q_2_SUBFORM`) is read in the sync: tickets being worked on or open in a card every run, unread tickets newest first, the rest every `body_minutes` (default 60). That is up to 80 tickets per run, 40 per call.
  - **Splitting into messages.** The body is split by the headers found on production: ours, written by every bot and by portal replies, and the Priority web line. Anything without a known header stays one «לא מזוהה» block, with no guessing. Only plain text is kept.
    - If the existing text was edited in Priority, an event is recorded and the full text is kept («טקסט מלא»).
    - A new customer message raises «הלקוח השיב»: a queue filter, plus a red dot on the row.
  - **«תשובה ללקוח».** Owner only, with a confirmation. It is APPENDed through `svc_outbox` with the technician's name and time, as `format_ticket_entry`.
    - After a lost answer the body is read first, so the text is never appended twice.
    - The next read recognizes our own reply by its header.
  - **«הערה פנימית».** Kept only in the portal and never sent.
  - **Card tabs:** «התכתבות עם הלקוח», «עבודה פנימית», «ציר זמן», «טקסט מלא». The setting «קריאת הטקסט של קריאה (דקות)» controls `body_minutes`.
  - Migration `m3p5r7t9v1x3` (its first id collided with an existing work-procedures migration and was renamed before it was committed). Unread bodies are read newest first; the first version would have read the oldest 80 of the dev test company's 1655 tickets first.
  - Help updated. Tests: `test_body_parsing`, and `test_body_reply_and_notes`, mutation-checked on own-reply recognition. E2E: 24/24. Backend: 1468 passed; the one failure is the known AMI-secret test on dev.
- **«קריאות שירות» — stage 1B1: working on a ticket.** The card now has «קח אליי», «תחילת טיפול», «המתנה…» (a reason and «חוזרים לטיפול עד») and «נסגרה…» (how it was closed, «סגירת הקריאה»). There is no overwrite: a stale version gets 409 «הקריאה עודכנה בינתיים…», and only the owner moves a ticket.
  - The portal changes at once. Priority gets the status and the technician (the user's Priority login) in one PATCH through `svc_outbox` (migration `k0m2o4q6s8u0`), sent by Celery `service_calls_push`.
  - Before each PATCH one GET checks the current status. If someone changed it meanwhile → «התנגשות» and nothing is sent.
  - A 4xx → «נכשל» with Priority's own Hebrew text. For example, «נסגרה» fails until the Priority admin allows it.
  - A 5xx → retried. The card offers «שוב» / «ביטול».
  - The new switch **«כתיבה ל-Priority» is off by default**; while it is off, the writes wait.
  - The state → Priority status map is a setting (`rules.write_status`). In the lab nothing is written (owner).
  - The queue gets «הקריאות שלי» and an «אצל» column.
  - Help updated. Tests: `test_take_move_and_push` with a fake Priority covering the conflict, refusal, retry, cancel and ordering cases; mutation-checked on the version guard and the conflict check. E2E: 22/22, with the actions on a temporary portal-only ticket and only while writing to Priority is off. Backend: 1464 passed; the one failure is the known AMI-secret test on dev.
- «קריאות שירות»: **production survey (stage 0.3).** The agent's report was checked (sha256 OK, 10 calls, no personal data). A copy is in `docs/service_calls/survey/` and the results are in `PRIORITY_FIELDS.md` §5. Changes:
  - The default status map now also has production's codes: «שיבוץ טכנאי» → «ממתינה להקצאה», and «אין מענה» / «ממתין ללקוח» → «ממתינה».
  - New setting `svc_settings.rules` (migration `j9l1n3p5r7t9`, edited in the «סטטוסים» tab):
    - VIP is marked by the call type `CALLTYPECODE = VIP` (production has no «שירות VIP» status) or by a status;
    - the technician logins «מעבדה» / «ODATA» mean «nobody assigned yet», because our bots open every ticket with «מעבדה». The queue shows them as «לא שובץ» and has a «ללא טכנאי» filter.
  - When the last full list had fewer than 1000 active tickets (production has 87), every scheduled read is a full one. It costs the same single call and also catches technician and call-type changes, which do not move `STATUSDATE` and are the most frequent changes in the production change log.
  - `priority_tickets_survey.py` now counts closed tickets by the codes of the inactive statuses, because their `ACTIVEFLAG` is null rather than 'N'.
  - Help articles updated. Tests: `test_production_codes_and_rules`, plus additions to `test_due`, `test_sync_full_and_delta` and `test_api`.
- **«קריאות שירות» — stage 1, part A** (`docs/service_calls/CONCEPT.md` §17). New module `service_calls`, off by default, with a hub card in the Priority group, the permissions `service_calls.work` / `service_calls.settings` and the menu item «קריאות שירות».
  - Tables `svc_settings`, `svc_tickets`, `svc_events` and `svc_technicians` (migration `i8k0m2o4q6s8`).
  - Settings: «מעקב מתאריך», the automatic sync switch, intervals inside and outside working hours, the full-refresh interval and an optional daily Priority call limit (none by default).
  - Working days, hours and holidays are configurable (owner 2026-11-20), as are the Priority status → portal state map and each portal user's Priority login.
  - Priority is read in Celery (`service_calls_tick`, every minute through `sync.due`), GET only, and every call is counted.
    - A full read takes the active tickets changed or opened since «מעקב מתאריך»; tickets missing from it are re-read by number, but only those still inside the date, so moving «מעקב מתאריך» later does not cost calls every hour (`test_full_rereads_only_inside_the_border`).
    - A delta read takes the tickets changed since the last read: every minute inside working hours, every 15 minutes outside.
    - Each change adds a timeline event: new, status, technician, closed, reopened or VIP. Customers are mapped to companies through «מספר לקוח ב-Priority».
  - Queue `/service-calls`: state chips with counts, VIP, open / closed, search, and a side card with the timeline. It is read-only for now: nothing is written to Priority yet.
  - Help: `service-calls/overview` and `service-calls/settings`, plus updates to `admin/modules` and `users/permissions-reference`. Tests: `tests/test_service_calls.py` (fake Priority, 7 tests). Backend total: 1457 passed; the one failure is the known AMI-secret test on dev. E2E: `e2e/service-calls.e2e.cjs` (16/16, read-only).
  - On dev, «מעקב מתאריך» is 2019-01-01, so the test company's 1655 tickets are there for testing (owner's choice). The automatic sync is off there to save calls.
- Concept v4: the owner's answers. Nothing changes in Priority when a device enters the lab. Production gets its start date from the «מעקב מתאריך» setting. `CONTNUM` is shown as a hint. Closing as «נסגרה» through the API waits for the Priority admin.
- «קריאות שירות», stage 0.2 (owner's go-ahead 2026-11-20). I probed the Priority **test** company: about 30 calls (op `svc_probe` / `svc_survey`), and wrote only to my own test tickets SC26000040 / SC26000041. Results are in `docs/service_calls/PRIORITY_FIELDS.md`.
  - `DOCUMENTS_Q` has no modified-date field, and an `APPEND` changes neither `STATUSDATE` nor the change log. Sync will therefore read the list by `STATUSDATE` / `STARTDATE` (an `and (… or …)` filter works) plus a «hot set» of bodies in batches (`DOCNO eq … or …` with `$expand=DOCTEXT_Q_2_SUBFORM`).
  - Status and technician go in one `PATCH`. «נסגרה» is still refused by the workflow.
  - `TECHNICIANS` and `SERVCONT` are closed to the API, but `CONTNUM` is on most tickets.
  - On test, 96 % of the «active» tickets are from 2019–2021, and there is a technician login «מעבדה». Three new questions for the owner are in concept §16.3.
- Stage 0.3: `scripts/ops/priority_tickets_survey.py` is a read-only survey of the production Priority tickets. It sends GET only and refuses any other method. It prints aggregates only: ticket text is masked to א / a / 9, and no customer data is printed. It was tried on test: 11 calls, 23 s. Test: `tests/test_priority_survey.py`. Instructions for the production agent: `docs/service_calls/PROMPT_PROD_AGENT_SURVEY.md`.
- **Removed: the old «פתיחת קריאה» module (`open_ticket`)** — owner's decision 2026-11-20, stage 0.1 of `docs/service_calls/CONCEPT.md`. It made way for the new «קריאות שירות» module.
  - Backend: removed the per-company ticket forms (`routers/forms.py`, `form_schemas`) and ticket submission with its e-mail and Excel export (`routers/tickets.py`, `tickets`, `notification_service`, `excel_service`, `schema_service`). Also removed: the `tickets.submit` / `tickets.forms` permissions, the module switch and hub card, the per-company recipients / own SMTP for those e-mails (`/companies/{id}/smtp`, company rows of `smtp_configs`, the «התראות על קריאות לפי חברה» section of «דואר יוצא») and `jsonschema`.
  - Frontend: removed `/new-ticket` and `/companies/:id/form` with their pages, the menu item, and the companies list's «קריאות» column and «טופס קריאה» / «התראות במייל» actions. Removed the npm packages `@rjsf/*`, `@ginkgo-bioworks/react-json-schema-form-builder` and `react-select`.
  - The system recipients stay. They are renamed «נמעני התראות», because «עוזר קולי» still sends a call by e-mail to them when its own address list is empty.
  - Migration `h7j9l1n3p5r7` drops the tables, the company SMTP rows, the groups' `tickets.*` keys and the `open_ticket` switch. Before that, if any of these rows exist, it writes them to `backend/data/archive/open_ticket-<time>.json` (0600, no SMTP passwords) and stops if it cannot. The dev tables were empty.
  - Help: removed the articles `tickets/new-ticket`, `tickets/form-builder` and their category; updated `admin/mail`, `admin/companies`, `admin/overview`, `admin/modules`, `start/welcome`, `start/interface`, `faq/general`, `users/permissions-reference`, `telephony/voice-ai` and `bots/mail2priority`.
  - Tests: `test_admin.py::test_open_ticket_module_removed`.
  - E2E: `modules.e2e.cjs` now flips «ספריית מסמכים». It also puts the switch back when it started on (before, only the `finally` did), and expects 18 cards (it still expected 15). `admin.e2e.cjs` checks that the per-company mail section is gone and that the field is «נמעני התראות». Results: modules 23/23, admin 32/32, help 13/13. Backend: 1441 passed; the one failure is the known AMI-secret test on dev.
- Docs: «קריאות שירות» concept v3 with the owner's answers to О1–О4. A quote is made in Priority and its PDF is e-mailed; the portal tracks the steps and keeps the number and the PDF. No device passwords. No new Priority statuses. No regions for on-site visits. Working days and hours are a module setting.
- Docs (owner 2026-11-20): **«קריאות שירות» concept v2** (`docs/service_calls/CONCEPT.md`) with the owner's answers. The old `open_ticket` module («פתיחת קריאה») will be removed completely in stage 0.1, which lists what to remove; the system «דואר יוצא» recipients stay because «עוזר קולי» uses them. Suppliers are out of the module: there is only customer and internal correspondence. VIP is a mark (company, contact, ticket). New portal states with their own records and boards: «הגעה ללקוח» (on-site pool by region, trip planning, «היציאה שלי»), «הצעת מחיר» and «מעבדה» (workshop steps, light «ציוד לקוח» register). The closed state is «נסגרה» and is written to Priority together with `TECHNICIANLOGIN`. Replies are appended immediately. Sync runs every minute in working hours and every 15 minutes outside them; the call limit is a setting, off by default. Technicians are all portal users, plus a manager of the day. SLA and service agreements are built fully in the portal, and data is kept forever. Tables are renamed `svc_*` because `sc_*` is ScreenConnect's prefix. Open questions are О1–О4. No code yet.
- Ops (production agent's report 2026-11-20, copy `docs/ops/PROD_UPDATES_DONE_2026-11-20.md`): **TimescaleDB is removed on production and the update policy is set** (sections 3–4). Follow-ups are in `docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md`. Section 4 is corrected: keep `"${distro_id}:${distro_codename}"` in the unattended-upgrades origins. The release pocket never changes and only supplies dependencies of security updates; the first version of the instruction wrongly removed it. New section 6: `servicedesk-api` took 90 s to stop and was SIGKILLed, because uvicorn waits forever for the open telephony SSE stream. A systemd drop-in sets `UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=10` and `TimeoutStopSec=30`. It is done on dev and is a step for the production agent. Checked with a test app: without the limit, an open stream keeps uvicorn alive for more than 20 s; with 3 s it stops in 4 s.

## [2.42.0] - 2026-11-20

Deploy notes: no migrations, no new dependencies. The ordinary auto-deploy restarts api / worker / beat / pbx / voice; beat picks up the new `portal_heartbeat` task, and `/api/health` answers 200 about a minute after the restart. On the server, after the deploy: the production agent runs sections 3 (remove TimescaleDB) and 4 (update policy) of `docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md`, then `sudo bash /opt/servicedesk/scripts/ops/post-update-check.sh`. Until TimescaleDB is removed, «אבחון מערכת» shows a warning about it, as it should.

- Reliability (owner 2026-11-20, after the production incident): **`GET /api/health`** (`routers/health.py`, `services/health.py`, no sign-in, 30/min). It checks the database (`SELECT 1`), Redis and the new **`portal_heartbeat`** task (beat schedules it every minute, the worker writes the time to Redis), and answers `200 {"status":"ok"}` or `503 {"status":"fail","failed":[db|redis|worker]}`, with nothing else told and `no-store`. **An error no endpoint handled** now answers in Hebrew: `503` «השרת אינו זמין כרגע: אין חיבור למסד הנתונים…» when the database is unreachable (one test connection, cached 10 s), else `500` «שגיאת שרת…». The error is still logged and never sent to the client. Frontend `apiErrorText`: no answer → «אין תקשורת עם שרת הפורטל…», a 5xx without detail → «שגיאת שרת…» instead of the action's own text. The login screen says «שם משתמש או סיסמה שגויים» only on 401. Before, a 500 said exactly that and a 401 showed the API's English text. «אבחון מערכת»: a «תוספים» row for the database and a warning for any extension outside `diagnostics.USED_EXTENSIONS` (`plpgsql`). New `scripts/ops/post-update-check.sh` is a read-only server check after an update or reboot: clusters, preload, extensions, PostgreSQL errors in the last 30 min, services, `/api/health`, reboot-required, held packages. Help: «אבחון מערכת» and troubleshooting. Tests: `tests/test_health.py`, `src/utils/apiErrorText.test.ts`, e2e `e2e/login-errors.e2e.cjs` (401 / 500 / 502 / 503 / no answer at the login screen).
- Ops: **TimescaleDB removed on dev** as a rehearsal of the production instruction: extension dropped, preload removed from the clusters 16 and 19, packages, the repository and its keyring. `docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md` now holds the owner's decision (everything except an external monitor), the rehearsal notes, and section 4, the update policy as steps for the production agent (unattended-upgrades for Ubuntu security only, no GUI updater, a monthly manual window ending with `post-update-check.sh`).
- Docs (production incident 2026-11-20): `docs/ops/INCIDENT_2026-11-20_TIMESCALEDB.md` is a copy of the production agent's report. The portal was down for ~19 h: a GUI «Software Updater» run upgraded `postgresql-17-timescaledb` 2.29.1 → 2.32.0, the package removed the old library, and the database still recorded 2.29.1. The fix on production was `ALTER EXTENSION timescaledb UPDATE`. `docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md` holds the analysis (the extension has been unused since 2.0.0; there was no monitoring; a 500 at login showed «שם משתמש או סיסמה שגויים»), a step-by-step instruction for the production agent to remove TimescaleDB, a proposed server update policy, and proposed portal changes (`/api/health`, 503 on database failure, an external monitor). It waits for the owner's decision. No code changes.
- Docs (owner 2026-11-20): **concept of the «קריאות שירות» module** — `docs/service_calls/CONCEPT.md`: Priority tickets (`DOCUMENTS_Q`) read into a technicians' workplace; only status changes and customer messages (`DOCTEXT_Q_2_SUBFORM`, `APPEND`) go back to Priority; two-layer statuses, body-as-chat parsing, write outbox, sync budget, time, SLA, presence, statistics, permissions, data model, 11 questions for the owner, a plan in stages 0–5 and acceptance scenarios. The owner's source document (Hebrew text + 6 mock-ups) is in `docs/service_calls/source/`. No code yet.

## [2.41.0] - 2026-11-19

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts api / worker / beat / pbx / voice. Nothing to do on the PBX: helper v9 and CallerID Lookup are already installed (PBX agent, 2026-11-19).

- Telephony (owner 2026-11-19): **the tab «מצב המרכזייה» is gone** — it showed nearly the same as «מספרים ומכשירים» (the numbers, registered devices, unknown phones); `?tab=status` opens «מספרים ומכשירים», which `telephony.view` alone now opens too. Its two cards are tabs of the module settings («ניהול» → «מודולים ואינטגרציות» → «טלפוניה»): **«ניטור טלפונים שולחניים»** (`TpMonitorPanel`) and **«תעודת SSL»** (`TpCertCard`, which now says why when the certificate cannot be read instead of an empty tab). `GET /telephony/monitor` and `/telephony/cert` accept `telephony.view` or `telephony.settings` read (the settings page is `telephony.settings`). Bell links: a desk phone offline → `/telephony?tab=numbers`, certificate alerts → `/admin/modules/telephony?tab=cert`, «אין חיבור לשרת הטלפוניה» → `/admin/modules/telephony`. Help: the monitor and certificate sections moved to «חיבור הפורטל למרכזייה». Tests: `test_telephony.py` (a settings-only user, the bell links); e2e opens the old link and checks both settings tabs.

- Telephony (PBX agent's report 2026-11-19, `docs/asterisc/PBX_REPORT_2026-11-19_DIAL_CID.md`): **the dialog «קישור המספר» in the call journal** (`components/Telephony/TpNumberDialog.tsx`, `GET /telephony/numbers/info`, `telephony.calls_all` write). A binding can now name an employee of the company (optional; then the journal shows the name and the phone screen «name - company»), and a bound number has a link button that opens the binding to change the company / employee or remove it («הסרת הקישור», `DELETE /telephony/numbers/{key}` already existed). The dialog shows what the number shows without a binding — the people of «עובדים» who have it. Before, «קישור לחברה» chose only a company and disappeared once the number was bound: the owner's mobile, bound to CloudApps without a person, showed only «CloudApps» on the phone. Tests: `test_number_dialog_info_bind_employee_and_unbind`; e2e checks the dialog and the removal.
- «עוזר קולי» service: `/cid` also answers `//cid` (FreePBX cidlookup builds a double slash from a path typed with «/»), and any refusal on a cid-like path is empty, never «off» (it would become the caller's name on the phones). The request target is split by hand — `urlsplit` reads `//cid` as a host name.
- Docs: the PBX agent's report on helper v9 (`call.originate` through an Asterisk call file, `Account: portal-dial`) and FreePBX CallerID Lookup; `docs/asterisc/pbx-portal-helper.py` is now v9, with `helper-v8-to-v9.diff`.

## [2.40.0] - 2026-11-19

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts api / worker / beat / pbx / voice. «התקשרות» needs helper v9 on the PBX and the caller's name needs FreePBX «CallerID Lookup» — both are the PBX agent's task `docs/asterisc/PROMPT_PBX_AGENT_2026-11-19_DIAL_CID.md` (after this release); until then the button explains that it is not available yet and nothing changes on the phones.

- Telephony (owner 2026-11-19): **«התקשרות» in the call journal.** A button on every call with an external number: the PBX rings MY phone and, when I answer, dials that number — exactly as if dialled on that phone (routes, PINs, outbound CID). Several devices on my number → «מאיזה מכשיר להתקשר» (one device or «כל המכשירים שלי»). `routers/telephony_dial.py`: `GET /telephony/me/devices`, `POST /telephony/calls/{id}/dial` — only a number of a call I may see (no typed number), never hidden / emergency / abroad (`dial_number`: +972 → 0…), only my own extension, a device must be registered now; every dial audited (`PBX_CALL_DIAL`). The PBX side is helper v9 `call.originate` (contract op added, `FakeHelper` supports it; new error codes `no_device`, `not_dialable`); until then the button explains it. Task for the PBX agent: `docs/asterisc/PROMPT_PBX_AGENT_2026-11-19_DIAL_CID.md` (part A).
- Telephony (owner 2026-11-19): **the caller's name on the phone screen.** `servicedesk-voice` answers `GET /cid?number=` (port 9093, only from the PBX, the voice token also as the HTTP Basic password) with «<name> - <company>» of «עובדים», the company alone for several people of one company, or nothing (the phone keeps the number); every refusal is an empty body. For FreePBX «CallerID Lookup Sources» (HTTP) on the inbound routes — part B of the same PBX agent task.
- Docs: Linphone and alternatives for the softphone question (owner 2026-11-19) — in PROJECT_STATE.
- Telephony (owner 2026-11-19): **«טלפונים», «שלוחות», «אפליקציה» and «שיוך מספרים» are one tab — «מספרים ומכשירים»** (`components/Telephony/TpNumbers.tsx`; `TpPhones`, `TpLines`, `TpApp` and the page's `ExtensionsTab` removed). Every internal number is one row: its portal user (picked in the row; the previous owner of the number is released first), the devices connected now, its desk phone, registered / since when, and the actions — QR / link for Linphone (an icon; `TpQrButton compact`) and a new SIP password (as in the module settings). A click opens each device, the desk phones of the number with edit / delete and «טלפון שולחני למספר הזה», and where it registered from in 90 days. Above: «המספר שלי», new phones that asked for a settings file, the portal / PBX list difference; below: desk phones of a number the PBX no longer has and portal users without a number of the PBX (a number not yet on the PBX can be typed there). Each part loads on its own, so the PBX not answering does not hide the users or the phone list. Same APIs and permissions; the old `?tab=phones|lines|ext|app` links open the new tab. e2e `telephony.e2e.cjs` updated (46 checks passed).
- Telephony (owner 2026-11-19): **a phone number finds only the people shown on «עובדים».** M365 / AD users still waiting on «אישור לעובדים» are no longer counted by the caller identification (call card, journal, the voice assistant's greeting) nor by «חיפוש לפי טלפון» (`employee_identity.on_employees_page`, `is_core`). Found on the owner's test call: a waiting M365 account «testadmin» of another company had his mobile, so his number was «several people» and the assistant did not ask «האם אני מדברת עם…». Past calls in the journal keep their match.

## [2.39.0] - 2026-11-19

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts api / worker / beat / pbx / voice. Settings already saved get the new text «D — הנחיה לפני הצליל, כשהמתקשר המזוהה אמר «כן»» with its default. The «עוזר קולי» module on production was switched off by the owner (2026-11-19 15:23) — switch it on for the test calls.

- Telephony — docs only (2026-11-19): **M7 call history — fixed on the PBX.** The PBX agent applied `OUTBOUND_CID_UPDATE 0` on 2026-11-18 23:23 (only `CONNECTEDLINE(num)=<dialled number>` remains in `macro-dialout-trunk`; no `CID:` in the log since). The Bezeq trunk trace (26 calls) shows no PAI / RPID in Bezeq's answers, so the second step (`trust_connected_line=no`) is not needed and was not done. The owner confirmed on the phone. Numbers dialled before the fix can still show the name `CID:+97226772300` in the M7 history: the phone remembers the name from old entries — clear the history (or those entries) on the phone; nothing to change on the PBX. Trace switched off 2026-11-19 15:11. Copied from production: `docs/asterisc/PBX_REPORT_2026-11-18.md` (with the «п.1 — применено» section) and the agent's own task `docs/asterisc/PROMPT_PBX_AGENT_2026-11-19_M7.md` (it replaces the portal's draft). Owner's decisions recorded: the portal's address 172.18.100.53 is in fail2ban `ignoreip`; the PBX firewall stays off for now (the daily «חומת האש כבויה» mail is expected).
- Voice assistant (D), owner's request 2026-11-19: **a known caller is asked who they are.** When the number belongs to a contact with a company, the greeting ends with «האם אני מדברת עם {name} מ{company}?» (`ask_known`, now said in C and D). One short answer goes to the live STT: «כן» → the new text «D — הנחיה לפני הצליל, כשהמתקשר המזוהה אמר «כן»» (`d_prompt_known`, default «אחרי הצליל תארו את הבעיה. כשתסיימו, אפשר לנתק.», editable and recordable), and Claude takes the name and the company from the portal; «לא», an unclear answer, silence or an STT error → the usual `d_prompt`. An unknown number (or only the company known) — as before. The answer is kept in the transcript and in `metrics.identity`; the D message is always transcribed from the recording.
- Voice assistant (D): **only the message after the beep goes to speech-to-text**, not the whole call. The recording starts at the answer, so ~20 s of the greeting time were silence, and on it local Whisper dropped or invented text (owner's test calls 2026-11-19: of 6 s of speech only two words came back; an invented sentence at the start, the name lost). The session marks the message in the recording (`metrics.message`), `actions.message_audio` cuts it and its quiet edges; calls without the mark — the whole recording, edges cut. Whisper also runs with `vad_filter=True`. On the two test recordings (dev, same models): CER 0.86 → 0.35 and 0.44 → 0.27, the name and the company came back. A hint with the company name (`hotwords` / `initial_prompt`) changed nothing and was not added. Data: report of the agent on the portal server `docs/asterisc/STT_D_REPORT_2026-11-19.md` (task `docs/asterisc/PROMPT_PROD_AGENT_2026-11-19_STT_D.md`); sound and the PBX path are fine (G.711, SNR ~40 dB, no clipping, no echo); no external STT keys on production.

## [2.38.2] - 2026-11-19

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts the services. On the first minute after the deploy the portal marks the open «new port» events of RTP / ephemeral UDP ports as checked by itself; from then on a mail about ports goes at most once a day.

- Telephony — «אבטחה»: open ports no longer flood mail and the tab (owner 2026-11-19: an e-mail every 6-7 minutes «new open port» and a huge port list). Cause: the helper lists ports with `ss -ltnup`, which shows UDP sockets too — Asterisk opens a new RTP port (UDP 10000–20000) for every call, so every call was a «new port» (high) mailed within a minute. Now: the RTP range and the ephemeral UDP range (32768–60999) are not listening ports (`security.noise_port`, also for the baseline); open old events of such ports are marked checked by the portal itself («הפורטל (פורט שמע / זמני)», `settle_noise`, every minute); «new port» events are never mailed one by one (`DIGEST_KINDS`, skipped by `mail_new`) — instead **one short e-mail a day** from the start of the working day (`security.ports_digest`, sent by `pbx_bans_tick`, the day kept in `security_state.ports_mail`), no port list, a link to «טלפוניה» → «אבטחה». While the PBX firewall is off (INPUT ACCEPT and no FreePBX firewall — `security.firewall_off`, like today) the daily mail only says that the firewall is off and how many ports are open. On the tab: all «new port» events are one row («N פורטים חדשים נפתחו במרכזייה», «הצגת הפורטים», «סימון הפורטים כנבדקו» = `POST /telephony/security/ack-all?kind=new_port`), and a warning «חומת האש של המרכזייה כבויה» instead of a list; `GET /telephony/security` returns `firewall_off`, `ports`, `ports_mail`. No migration.

## [2.38.1] - 2026-11-18

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts the services (beat keeps `pbx_bans_tick`). After the deploy: «טלפוניה» → «אבטחה» must show «בדיקת ההגנה האחרונה» with a time of the last minutes; if it shows a reason instead, that reason is why the check does not run.

- Feedback — the red-panda button can be dragged anywhere on the screen (owner 2026-11-18): a press that moves more than 5 px drags it (pointer events, kept inside the window), the click that ends a drag does not open the form, a plain click still does; the place lives only in memory — a reload puts the panda back in its corner (`FeedbackButton.tsx`, inline `left` / `top` so the RTL flip of `sx` does not mirror it).
- Telephony — the PBX agent's report of 2026-11-18 (`docs/asterisc/PBX_REPORT_2026-11-18.md`, helper v8 installed, its source `docs/asterisc/pbx-portal-helper.py`):
  - **The minute check of bans did not run on production** (the helper's journal: no `security.status` from the portal since 2026-11-12). It hung on the desk-phone monitor switch (`monitor.enabled` — switching off the «unregistered phone» alerts silently stopped every protection check, already in the old 5-minute monitor) and on a stored `status` answer. `pbx_bans_tick` now depends only on the module, the connection, demo mode and the security switch; the helper version comes from the `security.status` answer itself. A refused `restrictions.get` (rate limit 5 s — someone has «הגבלות» open) no longer rolls back the events and the baseline (they are committed first). Every run leaves `security_state.check` {at, ok, reason, last_ok}: the «אבטחה» tab shows «בדיקת ההגנה האחרונה» / why it did not run, and the bell warns «בדיקת ההגנה של המרכזייה לא רצה» after 15 minutes without a successful check (not for a person's own choice — `security.CHECK_CHOSEN`).
  - The PBX firewall (helper v8 `security.status.firewall`) is kept in the baseline and shown on «אבטחה» («חומת האש של FreePBX לא פועלת (המרכזייה פתוחה — רק fail2ban מגן)» — today: INPUT ACCEPT, the module off); its blocked list counts as bans of our addresses. The contacts now carry `port`, `status`, `rtt_ms` («שלוחות»); `registered_at` does not exist in Asterisk.
  - M7 call history: the agent found it is FreePBX's `OUTBOUND_CID_UPDATE` (the phone gets «CID:<our number>» as the other side's name); the one-setting fix waits for the owner's «начинай». The office is in fail2ban `ignoreip` since 2026-11-16. Incident 23:00–23:11: the agent's own SSH attempts banned the portal's address in `ssh-iptables` (AMI and the helper were cut; calls of those minutes are missing from the journal) — proposal: the portal's address in `ignoreip` too (owner's decision).
## [2.38.0] - 2026-11-18

Deploy notes: no migrations, no new dependencies. The ordinary auto-deploy restarts api / worker / beat / pbx / voice; beat gets the new task `pbx_bans_tick` (every minute). After the deploy: «טלפוניה» → «אבטחה» → «הכתובות שלנו» — add the office address. The PBX side (M7 call history, `security.status.firewall`, full contact data — helper v8) is the PBX agent's task `docs/asterisc/PROMPT_PBX_AGENT_2026-11-18.md`.

- Telephony — owner's list of 2026-11-18:
  - **«שלוחות»** — a new tab of «טלפוניה» (`telephony.phones` read, `GET /telephony/lines`, `routers/telephony_lines.py`): every internal number; a click opens each registered device (kind, brand / model / app, version, MAC, the computer's or phone's name, OS — parsed from the User-Agent by `services/pbx/devices.parse_agent`; IP with «ours / internal / internet»; expiry), the desk phones of our MAC list with their last settings fetch, and where the number registered from in 90 days (`pbx_reg_seen`). Port / registration time / qualify RTT are shown once the helper gives them (asked as helper v8). When the PBX does not answer, the last saved state is shown.
  - **A ban of OUR address** (fail2ban banned the office on 11.11 and nobody knew for 30 minutes): the protection state (`security.status`) is now read **every minute** by a new Celery task `pbx_bans_tick` (moved out of the 5-minute monitor). «Ours» = the owner's list «הכתובות שלנו» (security settings `known_ips`, address or CIDR + label) plus every address our numbers registered from in 14 days (`devices.our_addresses`). Such a ban is a critical event `our_ban` (e-mail at once) and a bell item «המרכזייה חוסמת כתובת שלנו» while it lasts (`security_state.our_bans`); the «אבטחה» tab shows it on top. The PBX firewall's own blocked list is read the same way once the helper reports it (`firewall.blocked`, asked as helper v8).
  - **Linphone on a computer**: «יצירת QR» also shows the provisioning link with «העתקה» (`POST /telephony/provision/qr` with `format: json` → the picture and the link in one no-store answer; never stored / logged / audited, gone from the screen with the QR after 5 minutes).
  - **M7 call history shows our CID instead of the dialled number**: decided by the PBX (the connected line the trunk / extensions pass to the phone), not by the portal or the M7 template — task for the PBX agent with the diagnosis and the narrow fix: `docs/asterisc/PROMPT_PBX_AGENT_2026-11-18.md` (also: `security.status.firewall`, full contact data — helper v8).
- Telephony — «עוזר קולי» on our own server (owner's test calls 2026-11-18: the company was not said, English words came out badly, the name was misheard): our Hebrew voice dropped every Latin word (the G2P passes it through, the voice has no sounds for it — checked: «CloudApps», «Outlook» vanished). Now `local_speech.tts_text` writes Latin in Hebrew letters — acronyms spelled (also one letter), IT words from a dictionary (`IT_WORDS`), the rest phonetically (`latin_word`; «CloudApps» → «קלאודאפס», «Alex» → «אלקס»; spellings checked against the G2P), a prefix glued to it («מ-CloudApps» → «מקלאודאפס»). New «מילון הגייה» in «תסריט וטקסטים» (`cfg.pronounce`, `speech.Pronounce`, every voice of our pipeline, part of the TTS cache key). Names: when the number belongs to a company, the dialog model gets its people's names (`store.names_of`, ≤ 60, only for the call, never stored) to spell a misheard name, with the rule never to say a name the caller did not say; and it repeats an odd-sounding name to confirm. The production calls themselves could not be read from here (they are on production) — tested on audio of our own voice: Zipformer heard it right; hot-word biasing of Zipformer gave nothing and Whisper takes ~10 s per phrase, so neither was used.
## [2.37.0] - 2026-11-16

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts `servicedesk-voice`. Saved settings without `steps` get the default steps (the dialog reads as before).

- Telephony — «עוזר קולי» → «תסריט וטקסטים» (owner 2026-11-15): **«שלבי השיחה החיה (C)»** — the dialog's steps are a setting (`config.steps`, read only through `normalize_steps`): order (↑ ↓), a switch per step («תיאור הבעיה» always on; the e-mail step = «לשאול כתובת מייל», «לא לשאול» switches it off; a hidden number is asked for a callback even with that step off), «הנחיה נוספת לשלב», and up to 10 own questions (`c_<id>`: «שם השדה בקריאה» + «מה לשאול»). The assistant's instructions are built from the list (`config.dialog_steps`; «פתיחת הקריאה וסיום» always last; the defaults read as before); the answers to own questions go into the ticket details as «label: answer» — through the dialog's open_ticket, our Claude's extraction and Vapi's structured output (`config.extract_rules`). With «שם וחברה» off the greeting asks the new text «C — שאלה ראשונה כששלב «שם וחברה» כבוי» (`ask_problem`). **«מה העוזרת אומרת»** — every text carries where it is said (`config.TEXT_MODES`: C / D / both), with a filter «הכול / שיחה חיה (C) / הודעה קולית (D)» and «חיפוש בטקסטים».
## [2.36.3] - 2026-11-15

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts `servicedesk-voice`. After the deploy: a test call with an ElevenLabs voice — the callback number in Hebrew words.

- Telephony — «עוזר קולי» with an ElevenLabs voice: the owner's test call after 2.36.2 (2026-11-15 20:41, read from Vapi) confirmed the company name («מ-CloudApps» was spoken), the clean ending (the closing played to the end, no noise in Vapi's recording) and a turn latency of 2.0 s (Deepgram + GPT-4.1 mini + Sarah), but Eleven v3 read the phone number in English («3334ZeroS9», then «056»). With ElevenLabs (Vapi or our own pipeline, `config.digits_as_words`) the caller's number and the dialog rules now use Hebrew words («אפס חמש שלוש …»); Azure / Google / our own voice keep digits.
## [2.36.2] - 2026-11-15

Deploy notes: no migrations, no new dependencies; the ordinary auto-deploy restarts `servicedesk-voice`. After the deploy: a test call through Vapi — the company name with «מ-», the closing without noise; the new «קול וקצב השיחה» settings default to Vapi's own values (nothing changes until the owner moves them).

- Telephony — «עוזר קולי» with Vapi, after the owner's test calls (2026-11-15; the 5 calls were read from Vapi with GET only): **other AI models** besides Claude — OpenAI GPT-4.1 mini / GPT-4.1 / GPT-4o mini / GPT-4o, Google Gemini 3.1 Flash-Lite, xAI Grok 4.20 (ids from Vapi's OpenAPI schema, prices checked 2026-11-15 in `costs.LLM`; the ticket fields are extracted by the same model, Grok → GPT-4.1 mini; our Claude key goes only with a Claude model); **ElevenLabs without a Voice ID** — Vapi's preset voices (Sarah, Matilda, …) or «מזהה אחר מהספרייה שלכם…»; **«קול וקצב השיחה»** — speed, the pause before answering, how long to wait when the caller stops mid-sentence, how many words interrupt the assistant (Hebrew «כן / אוקיי» never, «רגע / חכי / לא» always), wording variety, ElevenLabs stability / similarity, Krisp noise filtering, letting the caller interrupt the greeting. Fixes: a Latin company name glued to a Hebrew prefix («מCloudApps») was skipped by the voice — now «מ-CloudApps» in the greeting and in the model's rules; **the loud noise at the end** — Vapi said its own «להתראות» over our closing (the two voices clipped, seen in Vapi's recording), the hang-up tool is now silent, and the bridge keeps a steady stream (silence) to the PBX until the line is released.
## [2.36.1] - 2026-11-15

Deploy notes: no migrations, no new dependencies. The ordinary auto-deploy is enough — `update.sh` and the deploy sudoers on production already restart `servicedesk-voice` (owner 2026-11-15: done by the production agent after 2.36.0). After the deploy: «טלפוניה» → «עוזר קולי» → turn the switch on (keep «מצב בדיקה»), then a test call; the first Vapi calls are checked in the call log (structured output verified only against Vapi's docs).

- Production — `update.sh` restarts `servicedesk-voice` together with api / worker / beat / pbx, and the deploy sudoers allows it (step A of `docs/asterisc/ROLLOUT_2.36.0.md`; confirmed by the owner 2026-11-15, the agent's report itself was not received).
- Telephony — **«עוזר קולי»: Vapi works without credit at Anthropic** (owner 2026-11-15: «нет токенов в Claude — Vapi не работает, а ему они не нужны»; the PBX agent's check: the portal answered `off` because the Anthropic credit was empty). Vapi now fills the ticket fields itself — a transient structured output (`artifactPlan.structuredOutputs`, the same fields and rules as our extraction, the chosen Claude at Vapi, billed by Vapi) read after the call (`vapi.ticket_fields`); `actions.finalize` uses them without our Claude. In Vapi mode C the readiness / `/route` need only the Vapi key — no Claude key, no credit (`store.readiness`, `credit.stops_calls`: the credit e-mail and bell say Vapi keeps working). No fields from Vapi → our Claude from the transcript; without a Claude key → «לטיפול ידני» with the whole transcript. Tests `test_vapi_bridge_audio_both_ways_transcript_cost_and_fallback`, `test_vapi_engine_readiness_and_costs`; help `telephony/voice-ai.md`.
- Telephony — «עוזר קולי» fix (found while doing the above, never seen live): after a Vapi dialog the service waited for Vapi's report (up to 15 s of silence on the line) before saving the call «done», while the PBX asks `/result` as soon as the audio ends — a finished dialog could get «fallback» and go on to Shidurit. Now the call is saved «done» first, the line is released, and Vapi's transcript / cost / fields are written afterwards (`vapi.run_call(on_done=…)`, `store.complete`). Test `test_vapi_call_is_done_before_the_line_is_released`. e2e `voice-ai`: the «בדיקת קול» provider check now waits for the list (it arrives after the tab renders — the check raced).
- Telephony — the journal said «הועברה לשידורית» also when Shidurit did not answer (PBX agent 2026-11-15: Bezeq returned «busy», cause 17). The Shidurit leg's `DialEnd` is now read (`ami_calls` `shidurit_end`): busy → «תפוס», no answer / the caller gave up → «לא נענתה» — both are missed calls (bell, statistics); only an answered Shidurit leg is «הועברה לשידורית». Test in `test_telephony_ami.py`; help `telephony/overview.md`.

- Telephony — «עוזר קולי»: the PBX is connected on production (PBX agent's report 2026-11-15, `docs/asterisc/PBX_REPORT_2026-11-15_voice-ai.md`: FortiGate rule, the `[compu-voice-ai]` context with the previous targets as fallbacks, `/route` answers `off` while the module is off). The token appears in the PBX's verbose log — accepted as low risk (it works only from the PBX address); documented in `VOICE_AI.md`. Docs only.

## [2.36.0] - 2026-11-15

**Release summary:** Acronis finances and exact billing; telephony — «עוזר קולי» (AI instead of Shidurit: voice message / live dialog, our server or cloud speech, Vapi.ai, e-mail instead of a ticket, Claude credit and spend, cost of every option).

**Deploy notes (all of 2.36.0, step by step for the production agent: `docs/asterisc/ROLLOUT_2.36.0.md`):** 4 migrations through `servicedesk-migrate` — `d3f5h7j9l1n3`, `e4g6i8k0m2o4` (Acronis), `f5h7j9l1n3p5`, `g6i8k0m2o4q6` (voice assistant); new packages `anthropic==2.8.0`, `websockets==16.0` (the deploy's `pip install -r requirements.txt`); new systemd unit `servicedesk-voice` — once, as root: `sudo APP_DIR=/opt/servicedesk/app APP_USER=servicedesk PBX_IP=176.88.15.10 bash scripts/install_voice_service.sh`, then add `servicedesk-voice` to the restarts of `update.sh` and the deploy sudoers; TCP 9092–9093 only from the PBX. New permissions `acronis.finance`, `voice_ai.calls`, `voice_ai.settings`. The module `voice_ai` is off by default; the PBX side — `docs/asterisc/PROMPT_PBX_AGENT_VOICE_AI.md`.

- Test `test_vapi_engine_readiness_and_costs` no longer depends on the server having no Vapi key (it clears the key; the fixture puts the stored secrets back).
- Help «עוזר קולי»: with Vapi everything the assistant says comes from the portal (a temporary assistant is built for every call), nothing is set up on vapi.ai besides the key and the balance (`telephony/voice-ai.md`).

**Deploy notes (עוזר קולי — Vapi):** new package `websockets==16.0` (`pip install -r backend/requirements.txt`), then restart `servicedesk-voice`. No migration.

- Telephony — **«עוזר קולי»: Vapi.ai as an option, and what every option costs** (owner 2026-11-15). «מי מנהל את השיחה החיה (מצב C)»: «הפורטל» (as before) or **«Vapi.ai»** — the live dialog runs at Vapi (its transcriber, Claude Sonnet 5 / Haiku 5.5, a Hebrew voice: Azure Hila / Avri, ElevenLabs v3, OpenAI); the PBX does not change (the voice service bridges the AudioSocket audio to Vapi's websocket), Vapi never calls the portal (no inbound webhook) — after the call the portal fetches the transcript and the real cost, and our Claude opens the ticket from the transcript with the same rules (dry run, Priority / e-mail). Any Vapi failure before the dialog → Shidurit. New key «Vapi.ai (Private key)», «בדיקת Vapi»; our Claude key goes to Vapi only when «Claude ב-Vapi על המפתח שלנו» is on. New block **«כמה זה עולה»**: every option (the saved settings, our server + Haiku, Google, Azure, OpenAI, ElevenLabs, Vapi…) a call and a month, by speech-to-text / synthesis / Claude / Vapi, from the providers' list prices checked 2026-11-15, with calls a month (default: the calls that went to Shidurit in the last 30 days), minutes and mode editable, every provider's price and source, and the measured Claude / Vapi cost beside. Fix: ElevenLabs Multilingual v2 has no Hebrew — removed (Eleven v3 stays). Tests `test_vapi_bridge_audio_both_ways_transcript_cost_and_fallback`, `test_vapi_engine_readiness_and_costs`; e2e `voice-ai` (+4 checks); help `telephony/voice-ai.md`.

- Telephony — **«עוזר קולי»: Claude credit and spend** (owner 2026-11-15). Anthropic gives no balance through the API (only console.anthropic.com shows it), so the portal shows what it can know: next to the Claude key «יש קרדיט» / «אין קרדיט בחשבון» / «קרדיט: לא נבדק» — from every Claude answer and the portal's own tiny check (`voice_ai_tick`: every 30 minutes while empty, else after 3 hours without an answer). While there is no credit the PBX gets «off» (calls go to Shidurit as before), the readiness and the bell show it, and ONE e-mail per outage goes to the alert addresses; «בדיקת Claude» after topping up brings the assistant back at once. New block «קרדיט והוצאות על Claude»: the estimated spend today / this month / the last 30 days by Anthropic's list prices, split into calls / simulator / checks, tokens, the average per call (`GET /voice-ai/spend`). Code `services/voice_ai/credit.py`; test `test_credit_state_spend_check_route_and_alert`; e2e `voice-ai` (+2 checks); help `telephony/voice-ai.md`. No migration.

- Telephony — «עוזר קולי»: Claude errors say why (owner's report 2026-11-15: the Claude «בדיקה» showed only «Claude: HTTP 400»). Anthropic's own reason is now shown (`brain._api_error`): an empty credit balance → «אין יתרה בחשבון Anthropic …» (the key itself is fine), a model the account cannot use → «המודל לא זמין בחשבון הזה», a key without permission, otherwise «HTTP N — <Anthropic's message>». The owner's case was the credit balance. Test `test_brain_errors_say_why`; help `telephony/voice-ai.md`.

- Telephony — **«עוזר קולי» moved into «טלפוניה»** (owner 2026-11-15): no menu item of its own any more — it is the tab «עוזר קולי» of «טלפוניה» (the switch, the journal, the simulator, «בדיקת קול»; `/telephony?tab=voice`). The old address `/voice-ai` redirects there (with `?call=`), the bell, the alert mails and the module card open the tab; «טלפוניה» is shown also to a user who has only the `voice_ai.*` permissions. The telephony tabs now keep the open tab in the address. e2e `voice-ai` (+2 checks), help `telephony/voice-ai.md`, `telephony/overview.md`.

- Telephony — **«עוזר קולי»: e-mail instead of a Priority ticket** (owner 2026-11-15). «קריאות והתראות» → «שיחה עם בקשה»: «לפתוח קריאה ב-Priority» (as before) or «לשלוח מייל במקום קריאה (בלי Priority)» — every call with a request is mailed (status «נשלח במייל»). New choice for «מתקשר שלא נמצא ב-Priority»: «לשלוח מייל עם פרטי השיחה» (also used when Priority is not connected). The addresses are typed in the settings; empty → the ticket-notification recipients of «ניהול» → «דואר יוצא»; sent through the portal's system SMTP with the caller's details, the reason, the whole conversation, a link to the call and the recording attached (≤ 10 MB), Reply-To = the e-mail the caller said. Dry run applies; a send error is retried; no address → «לטיפול ידני». Fix: the alert addresses field dropped a comma while typing (a second address could not be typed). Test `test_finalize_by_email_instead_of_priority`, e2e `voice-ai` (+3 checks), help `telephony/voice-ai.md`. No migration.

**Deploy notes (עוזר קולי — local speech):** migration `g6i8k0m2o4q6` (`voice_ai_prompts`). Optional speech on our own server: re-run `sudo APP_DIR=… APP_USER=… PBX_IP=176.88.15.10 bash scripts/install_voice_service.sh` — it now also installs `backend/requirements-voice-local.txt` into the venv (Python ≥ 3.12; `LOCAL_SPEECH=0` skips it); the models are downloaded from the portal («הורדה») or with `MODELS="zipformer noa renikud"`.

- Telephony — **«עוזר קולי»: speech on our own server, as an option** (owner 2026-11-14). New providers «השרת שלנו»: speech-to-text Zipformer2 streaming (ivrit.ai, ~0.4 s a sentence on 4 cores) for the live dialog, Whisper large-v3-turbo (ivrit.ai) for recordings only (new setting «תמלול הקלטות», `stt.provider_long`), the Hebrew voice Piper «noa» with renikud. The audio never leaves the server (the text still goes to Claude). Models from fixed repositories / revisions, downloaded by a button (Celery) or the install script, run inside `servicedesk-voice` (API and Celery reach them on 127.0.0.1:9094); the libraries are a separate optional `requirements-voice-local.txt`. Digits and Latin acronyms are turned into Hebrew words for the voice, and Claude is told to write Hebrew letters only. «בדיקת קול» compares the local recognizers too. **The owner's own recordings** of every fixed text (microphone or file) play instead of the synthesizer while the text is unchanged (any provider). Fix: the voice service heartbeat, the page and the ticket task called a missing Redis helper (`get_redis`) — the service always looked down and a call's ticket would have failed; now `store.redis()`. Tests `tests/test_voice_ai.py` (+8), e2e `voice-ai` (+7 checks).

**Deploy notes (עוזר קולי):** migration `f5h7j9l1n3p5` (`voice_ai_settings`, `voice_ai_calls`, `voice_ai_audio`); new package `anthropic==2.8.0` (`pip install -r backend/requirements.txt`); new systemd unit — once, as root: `sudo APP_DIR=… APP_USER=… PBX_IP=176.88.15.10 bash scripts/install_voice_service.sh`, then add `servicedesk-voice` to the restarts of `update.sh` and the deploy sudoers. The module `voice_ai` is off by default; the PBX side is the PBX agent's task `docs/asterisc/PROMPT_PBX_AGENT_VOICE_AI.md`.

- Telephony — **«עוזר קולי»: the AI (Claude) answers instead of Shidurit** (owner 2026-11-14, `docs/asterisc/VOICE_AI.md`). Two modes switched in the portal: **D** — a voice message after the beep becomes a Priority ticket (speech-to-text + Claude extracts name / company / problem / callback / urgency); **C** — a live dialog (AudioSocket → speech-to-text → Claude streamed sentence by sentence → text-to-speech, barge-in): name and company (a known number is greeted by name), the problem, the callback number, the e-mail by setting, a summary, `open_ticket`, goodbye. The PBX asks the portal on every call (`/route`, token + PBX address only); «off», a missing key, the service down or any error → the branch's previous target (Shidurit / the closed announcement) — the switch on the page returns the old behaviour at once, without touching the PBX. Day (after group 601), night and holidays separately. Providers: Google / Azure / OpenAI / ElevenLabs for speech, Claude Opus 5.5 / Sonnet 5.5 / Haiku 5.5 (official SDK `anthropic`). Tickets through the shared Priority connection (contact by the number / the e-mail said, a repeat call within N minutes is added to the same ticket, an unknown caller → «לטיפול ידני» or a fixed customer), **dry run on by default**; e-mail alerts (urgent), a WhatsApp confirmation to a mobile caller. New module `voice_ai` (off by default) with permissions `voice_ai.calls` / `voice_ai.settings`, page `/voice-ai` (switch, journal with transcript and recording, simulator, voice test comparing speech-to-text providers), settings in «מודולים ואינטגרציות» (5 tabs + wizard), bell items, service `servicedesk-voice` (`scripts/install_voice_service.sh`). The PBX journal marks such calls `ai` (not missed; a statistics tile). Tests `tests/test_voice_ai.py`; help `telephony/voice-ai.md`.

**Deploy notes:** 2 migrations (`d3f5h7j9l1n3` — tables `acr_price_lists`, `acr_price_items`, `acr_finance_settings`; `e4g6i8k0m2o4` — `acr_remote_reports.remakes` / `remade_at`) via `servicedesk-migrate`; new permission `acronis.finance` «כספים ורווחיות» (Creator always; give it to a group in «משתמשים» → «קבוצות והרשאות»). After the deploy upload the Acronis price list and the Billing report on «SKU ועלויות».

- Acronis — «חיוב ושימוש» exact to the cent, explained and working as one (owner 2026-11-14). **Accuracy**: checked line by line against Acronis's invoices of 08.2026 and 10.2026 and the Billing report of 10.2026 — the cost is now computed the way Acronis invoices (a line per END customer and SKU, `round(qty to 2 places × price, 2)`; a partner = the sum of its customers' lines, `finance.leaf_cost` / `money`), the revenue the way the Billing report charges (a partner as one row; the total = one line per SKU); amounts use the Production usage; «הכול» in the usage report counts everybody once (`nested`). **Reconciliation**: «רווחיות לקוחות» compares the fetched report with the month's invoice line by line (`finance._reconcile`: not invoiced / only on the invoice / quantity / price) — on real data the only difference is one customer of a partner that Acronis does not invoice. Acronis's price file also loads the month's invoice from its first sheet. **Explanations**: every metric carries its SKU and «מחויב» / «SKU ללא חיוב» / «מידע בלבד»; hovering any metric, figure or column explains it; clicking opens what stands behind it (a value's editions / production / trial / end customers, the amount per metric, cost and revenue per SKU, profit per customer, machines without a backup, model change, commitment tiers, SKUs without a price). **One section**: a data strip above the tabs (`GET /acronis/billing/status`: last usage reports, price lists, invoice) leading to the tab that fixes what is missing. UI split: `AcrUsageReport.tsx`, `AcrFinanceDialogs.tsx`, `acrFinUi.tsx`, `acrFinText.ts`. Tests `test_exact_like_acronis_invoice_and_reconcile`, `test_report_sku_and_price`; e2e `acronis.e2e.cjs`; help `acronis/finance.md`, `acronis/usage-billing.md`; docs `docs/acronis/FINANCE.md`, `BILLING.md`. No migration.

- Acronis — «דוח שימוש לתקופה» shows SKU and price (owner 2026-11-14): new columns in step 6 «עמודות מדוח Acronis», on by default — **SKU** (the SKU Acronis's report gives the metric), **«מחיר Acronis ($)»** (our cost at the commitment tier of the period's month — the price list on «SKU ועלויות», else the last invoice) and **«סכום Acronis ($)»** (quantity in the report × price); with `acronis.finance` also **«מחיר ללקוח ($)»** / **«סכום ללקוח ($)»** (dropped by the API for everyone else). The table's total row sums the money columns per metric, the line above the table gives the whole report's amount (`money`, `price_tier`), and Excel adds the amount under the table. New button «מדדים לחיוב (עם SKU ומחיר)» picks the metrics Acronis charges for in the period (`available` marks them `billed`); Total / Local have no SKU and show «—», never $0. Test `test_report_sku_and_price`; e2e steps in `acronis.e2e.cjs`; help `acronis/usage-billing.md`.

- Acronis — fix: «טעינה מ-Acronis» with «לטעון מחדש חודשים שכבר נטענו» hung on «ממתין לדוח» for 4 hours (owner's bug 2026-11-14, August 2026): a reload reuses the month's report (a report is created in Acronis once per period), Acronis had already removed the report of 7.10 and answered 404, and the portal took that for «not ready yet» — meanwhile the month left «דוח שימוש» and «רווחיות לקוחות» (they read only loaded jobs). Now a 404 for a report made an hour or more ago means Acronis removed it (`billing.report_gone`), and — owner's decision 2026-11-14 («да сделай») — the portal makes a NEW one-time report for that period (the same allowed kind: once, saved only, no recipients) and waits for it, at most once a day per connection / period (`billing.may_remake`, columns `remakes` / `remade_at`). If the new one is removed again the same day, the wait ends: a month loaded before goes back to «נטען» with its data and a note under the status, an unloaded one is «שגיאה» with the reason. Test `test_report_removed_in_acronis_is_made_again_once_a_day`.

- Acronis — finances: what every direct customer and partner costs us and pays (owner 2026-11-13). New permission `acronis.finance`. «SKU ועלויות» shows the price list: «טעינת מחירון Acronis» (the Excel with Commitment 7 / 8 and their monthly thresholds; new SKUs are added, changed prices shown before saving), «טעינת מחירים ללקוחות» (Acronis's Billing report — «Unit cost» is our price, one per SKU, USD without VAT; a SKU not in the file keeps its price), the price typed by hand, «דרגת Commitment שלנו», price versions per month. New tab «רווחיות לקוחות»: cost / revenue / profit / margin of every customer and partner of a month (a partner's customers only inside the partner), quantities from the Acronis usage report («Production usage» — the monthly peak Acronis bills since 09.2026), else the invoice, else the API month so far; the invoice of the month is the cost when uploaded; commitment progress and the saving of the next tier, licensed machines without a backup and what they cost, profit per workload, cost per GB, Per workload ↔ Per gigabyte for the backup service (which is cheaper for us), storage growth forecast 3 / 6 / 12 months, top 10 / losing; a side panel per customer. Read-only towards Acronis (checked 2026-11-13: its API gives neither prices — Pricelist 401 — nor the Billing report — `GET /reports` 405). Code `services/acronis/finance.py`, `routers/acronis_finance.py`, `AcrFinance.tsx`; tests `tests/test_acronis_finance.py` (the price tables are set aside and put back), e2e steps in `acronis.e2e.cjs` (`E2E_PRICE_FILE` checks an upload up to its preview). Docs `docs/acronis/FINANCE.md`; help `acronis/finance.md` (new), `acronis/overview.md`, `acronis/usage-billing.md`.

## [2.35.1] - 2026-11-12

**Deploy notes:** no migrations; the new Celery beat entry `pbx-calls-close-stale` is picked up by the restart of the worker/beat services on deploy.

- Telephony — fix: a call that was in progress during a deploy (restart of `servicedesk-pbx`) stayed «בשיחה» forever (PBX agent's report 2026-11-12: call 201 → 1800800800, 13:45–13:53, the new listener dropped the `Hangup` of a call it had not seen begin). The assembler now reports the END of an unknown call (`_late_end`) and `calls.late_end` closes the open row it belongs to (nothing is invented for a call that was never recorded); a new Celery task `pbx_calls_close_stale` (every 10 minutes) closes calls open for 4+ hours, without an invented end time (a late `Hangup` still fills it). Tests on the real recorded events (`test_telephony_ami.py`). The row already stuck on production is closed by the first run of the task (no exact end time; a precise one — 13:53:40 / 480 s — is a one-off write the owner decides on). No migration.

## [2.35.0] - 2026-11-12

**Deploy notes:** no migrations; no new settings. After the deploy press «בדיקת חיבור» on the telephony tab so the portal sees helper v7; restart of `servicedesk-pbx` is still pending from 2.34.0 if not yet done.

- Telephony — stage C, steps C3 + C4 (owner 2026-11-12, «приступай к C3 C4 вместе»; the portal side is built against the helper v7 contract in `docs/asterisc/PROMPT_PBX_AGENT_HELPER_V7_C3C4.md` — helper v7 is installed on the real PBX (2026-11-12, report `docs/asterisc/PBX_REPORT_2026-11-12_helper-v7-c3c4.md`: real answers match the contract, 32 fixtures added, tested by the agent with the owner's permission — PIN on a temporary set, jail + rollback, unban of a test address, lockdown for ~1 s); the controls appear once the portal sees helper ≥ 7): a new PIN for the international route (the portal makes it and shows it once; never stored, mailed, audited or logged; «delete all PINs» with a typed confirmation), fail2ban jail settings (ban time, window, retries; rollbackable) and releasing a banned address, and the **red button** — blocks every outgoing call (emergency, incoming, internal and active calls are not touched; typed confirmation «נעילה», a red bell item while it is on, a letter to the Creators; its own helper limit of 20/hour). Same preview → reason → digest-confirmed apply flow as C2. Tests: `test_c3_c4_argument_rules`, `test_fake_helper_v7_follows_the_contract`, `test_restrictions_c3_c4_api_flow`. Help: `telephony/security.md`.

## [2.34.0] - 2026-11-12

**Deploy notes:** 2 migrations (`b1d3f5h7j9l1`, `c2e4g6i8k0m2`) via `servicedesk-migrate`; new permission `telephony.restrictions` (Creator by default); restart `servicedesk-pbx` once so the AMI listener gets the `security` class; editing the PBX limits needs helper v6 on the PBX (installed 2026-11-12). Help: `telephony/security.md` (new).

- Telephony — stage C2 confirmed against the REAL helper v6 (PBX report 2026-11-12): 19 new fixtures imported (`helper-fixtures/` 72 files; real preview / write / rollback / journal / error answers, tests `test_real_answers_of_the_write_operations`), `docs/asterisc/pbx-portal-helper.py` is v6 (sha256 2d83d2c4…), `status.json` is v6. The portal shows the helper's own explanation next to the Hebrew text of `conflict` / `unsafe_pattern` / `verify_failed` (e.g. which newer change blocks a rollback); a route without a PIN also refuses `*` patterns with `.` / `!` (`*X.`, `*22X.`; bounded codes like `*22XX` are fine); a warning when lowering the devices per number (the oldest device is evicted at the next registration). Nothing on the real PBX was changed by the tests (number 206 was set 3→2→3 and rolled back).

- Telephony — stage C, step C2 (changing the PBX limits from the portal; owner 2026-11-11 «подтверждаю, продолжай на C2»; needs helper v6 on the PBX): edit the dialling patterns of an outgoing route (a route without a PIN refuses patterns that open abroad or 1-9xx; the Emergency route cannot be changed), the channel limit of a trunk, the devices allowed per number («set two for all»), and roll a change back. Every change: the PBX is asked what WOULD change (`dry_run`), the portal shows «was → will be», asks for a reason, and writes only what was shown (the preview digest must still match, else 409); the PBX keeps a snapshot, verifies and undoes a change it cannot confirm; audit `PBX_RESTRICTION_CHANGE`, a letter to the Creators, at most 10 writes per hour. New code: `services/pbx/restrictions.py`, `routers/telephony_restrictions.py` (`/restrictions/preview`, `/apply`, `/changes/{id}`), `TpRestChange.tsx`; `FakeHelper(version=6)` follows the contract in `docs/asterisc/PROMPT_PBX_AGENT_HELPER_V6_C2.md`. Until the PBX agent installs helper v6 the editing controls stay hidden (the view says «needs helper 6»). Tests: `tests/test_telephony_restrictions.py`. Help: `telephony/security.md`.

- Telephony — stage C, step C1 (read-only, helper v5): the new permission `telephony.restrictions` (Creator by default) and the block «הגבלות המרכזייה» in the tab «אבטחה»: outgoing routes with their patterns and PIN need, trunk channel limits, the number of PINs (never the values), devices allowed per number. `GET /telephony/restrictions` (cached 8 s; an old helper is explained, not an error). Fixtures of helper v5 imported (`helper-fixtures/` 53 files); `docs/asterisc/pbx-portal-helper.py` is v5 (sha256 b41d92d9…). Nothing is written to the PBX. Tests: `test_telephony.py::test_real_answers_of_restrictions_and_changes`, `test_telephony_security.py::test_restrictions_api_read_only`. Note: every number currently allows 3 devices (the owner wants 2) — a C2 change.

- Telephony — security monitoring, part 2 (helper v4, `security.status`): the 5-minute monitor also reads the PBX's protection state — fail2ban bans / stopped, new listening ports, changes of the configuration hashes (admins, routes, trunks, PIN sets, sshd, fail2ban, extensions, SIP settings), a new FreePBX admin, SSH passwords turned on — and compares it with the last baseline (`pbx_settings.security_state`, migration `c2e4g6i8k0m2`; the first fill is silent). Four new switches in «אבטחה». Real fixtures of helper v4 and AMI `security` imported (`helper-fixtures/` 50 files, `ami-fixtures/17-security-events.jsonl`); `docs/asterisc/pbx-portal-helper.py` replaced by v4 (sha256 4d93b38a…). Tests: `test_telephony.py::test_real_answers_of_security_status`, `test_telephony_security.py::test_scan_status_…`, `test_telephony_ami.py::test_real_security_events_…`. To see AMI `security` events the listener must reconnect (restart `servicedesk-pbx`) — the portal does not use them yet.

- Docs: этап C (настройка ограничений АТС из портала) — дизайн `docs/asterisc/STAGE_C_DESIGN.md` и задание агенту АТС `PROMPT_PBX_AGENT_HELPER_V5_C1.md` (helper v5, только чтение). Отчёт агента АТС по helper v4 (`security.status`, AMI `security`) прочитан; подпапки с фикстурами и `helper-v4/` ещё не получены.

- Telephony — security monitoring (stage B of `docs/asterisc/SECURITY_PLAN.md`): the portal watches the journal of calls and the registrations of the PBX and raises signals — a call abroad or to a premium 1-9xx number (critical), a number that did not call out for 30 days, a call at night / out of hours, a burst of calls (high), a very long call, many open lines (medium), a desk phone registered from a new IP (high), a new device type, too many devices on a number (medium). Events once per key in `pbx_security_events`, shown in the bell and in the new tab «אבטחה» (thresholds, working hours, recipients, «בדקתי»); critical / high are e-mailed through the system SMTP. Read-only, nothing is written to the PBX. Migration `b1d3f5h7j9l1` (`pbx_security_events`, `pbx_reg_seen`, `pbx_settings.security`); Celery `pbx_security_tick` every minute. Help: `telephony/security.md`. Tests: `tests/test_telephony_security.py`. Still needed from the PBX agent (task `docs/asterisc/PROMPT_PBX_AGENT_SECURITY_FEED.md`): AMI class `security` for `portal_ro` and the helper op `security.status`.

- Docs: задание агенту АТС `docs/asterisc/PROMPT_PBX_AGENT_HARDEN_OUTBOUND.md` (маршрут Bezeq_Outbound только Израиль, заграница по PIN, Maximum Channels 8, откат) и решения владельца после аудита в `SECURITY_PLAN.md` §9. Кода портала не касается. Добавлено задание `PROMPT_PBX_AGENT_HARDEN_ACCESS.md` (админы FreePBX и `tzvi`, SSH, fail2ban; запускать после маршрутов). Выполнено на АТС 2026-11-11: маршруты ограничены Израилем, заграница по PIN, Maximum Channels 8 (отчёт `PBX_REPORT_2026-11-11_outbound-hardening.md`); проверка звонками владельцем ещё не подтверждена. Доступы на АТС выполнены 2026-11-11 (`PBX_REPORT_2026-11-11_access-hardening.md`): `tzvi` удалён, пароль админа сменён, SSH и fail2ban ужесточены; вход `portalprov` ещё не проверен.

### Verified
- **Телефония: helper v3 проверен агентом АТС вместе с владельцем на телефоне 201 (2026-11-11, `PBX_REPORT_2026-11-11_helper-v3.md`).** Смена пароля 201 с `protect: true`: адрес офиса защищён от fail2ban, бана нет; M7 (fw 2.14.26) понимает SIP NOTIFY `check-sync` и забирает файл через ~2 с без нажатий; защита снимается сама после перерегистрации (34 с). Исправлено чтение контактов в `status` (`user_agent`, `expires_in`). 6 новых фикстур в `helper-fixtures/` (теперь 47) и `backend/tests/fixtures/pbx_helper/`; новый тест `test_real_answers_of_the_protected_rotation`, `status.json` теперь v3 (7 телефонов). Портал (2.33.2) на `helper_version` ≥ 3 сам шлёт `protect: true`.
- **Проверка кнопкой портала на 201 прошла (2026-11-11, 14:51, по словам владельца и агента АТС).** Защита добавлена до смены (14:51:41), пароль сменён за 6 с (`protect=yes`, `protected_s=1800`, `resync_sent=1`), 201 забрал файл через ~1 с после check-sync, защита снялась сама через 34 с (`reregistered`), банов нет, 201 на связи; телефон за это время сделал 5 попыток со старым паролем (порог fail2ban). **Пароль администратора M7:** задан из портала, на 201 после «Auto Provision Now» владелец вошёл в веб-интерфейс телефона с новым паролем — настройка `DeviceSecurityAdminPwd` выбрана правильно. - **BLF проверен владельцем на 201 (2026-11-11): работает.** Шаблон теперь: кнопки 1–9 — BLF (Type 59): 200 מזכירות, 202 תומר, 201 אריה, 205 אייל, 204 אבי, 208 דודי, 203 אלכס, 206 רון, 207 דימה; кнопки 10–11 очищены (Type 0); AOM1 клавиша 1 пустая. Кнопки пока **общие для всех телефонов** (один шаблон). Запрос владельца: менять кнопки отдельно для каждого телефона (нужны помощник на АТС и портал, см. ответ).
- Не проверено: лимит 10 смен в час, SSE за nginx.

## [2.33.2] - 2026-11-11

### Fixed
- **Телефония: смена пароля номера с настольным телефоном отключена (2026-11-11).** Проверка на телефоне 201 **не удалась** (моя прежняя запись «проверено» была ошибочной). 201 не забрал новый файл и продолжил регистрироваться со старым паролем; после 5 отказов fail2ban на АТС забанил адрес офиса 84.109.44.178, телефоны офиса (200, 201) потеряли связь с 10:20 до 10:35. Агент АТС вернул старый пароль и снял бан. `POST /telephony/ext/{ext}/rotate` для номера с настольным телефоном (`pbx_phones`): при `helper_version` < 3 отвечает 409 (с объяснением); при ≥ 3 шлёт `ext.rotate_secret` с `protect: true` — helper на время смены исключает адреса регистраций номера из fail2ban (до 30 мин, снимает сам) и шлёт SIP NOTIFY check-sync; ответ портала: `protected_s`, `resync_sent` (0 → снэкбар просит «Auto Provision Now»). Решение владельца: реализовать оба способа. Задание агенту АТС: `docs/asterisc/PROMPT_PBX_AGENT_ROTATE_SAFE.md` (helper v3 ещё не сделан). `FakeHelper(version=)` эмулирует v3. Тест `test_rotate_secret_and_admin_password` расширен. Проверка пароля админа M7 на 201 не подтверждена. Решение о безопасном способе (исключение адреса офиса на время смены или SIP NOTIFY check-sync) — за владельцем, см. ответ агента АТС.

## [2.33.1] - 2026-11-10

### Changed
- **Телефония: настоящие ответы helper v2 (2026-11-09).** PBX-агент добавил в helper (`helper_version` 2) операции `ext.rotate_secret`, `admin.password.set`, `admin.password.status`. 13 новых фикстур скопированы в `docs/asterisc/helper-fixtures/` и `backend/tests/fixtures/pbx_helper/` (теперь 42); новый тест `test_real_answers_of_the_password_operations` читает их клиентом, сверяет коды ошибок (`unknown_ext`, `locked`, `gen_failed`, `bad_request`) и ключи `FakeHelper`. Предупреждение при смене пароля номера и справка теперь прямо говорят: M7 не зарегистрируется, пока не заберёт новый файл (до суток) — нужен перезапуск или «Auto Provision Now». Не проверено: лимит 10 смен в час, проверка на телефоне 201.

## [2.33.0] - 2026-11-09

Телефония: SSE вместо опроса, кнопки BLF из списка номеров, смена пароля номера и единый пароль админа M7 (сторона портала), месячный отчёт «минуты на клиента». **Две миграции** `x1z3b5d7f9h1`, `y2a4c6e8g0i2`; новых зависимостей нет; `scripts/tls/` не менялся. Смена паролей заработает после того, как агент АТС добавит операции в helper (`docs/asterisc/PROMPT_PBX_AGENT_ROTATE_ADMIN.md`); до этого портал отвечает «версия helper устарела». См. `docs/asterisc/ROLLOUT_2.33.0.md`.

### Added
- **Телефония, этап 7: SSE вместо опроса раз в 3 секунды (2026-11-09, по запросу владельца).** `GET /telephony/live/stream` (`text/event-stream`, те же права, что у `/live`; сессионный cookie): сервер шлёт `hello` и `tick` при изменении звонка, браузер в ответ спрашивает `/live` (по каналу не идут данные о звонках). Источник — Redis pub/sub `pbx:calls:changed` (`services/pbx/events.py`: `publish()` после коммита в `ami_service` и симуляторе, никогда не бросает; `frames()` склеивает всплеск в один `tick`, heartbeat 15 с, поток живёт до 10 минут и переподключается сам; соединение с БД отдаётся сразу `db.close()`; `X-Accel-Buffering: no`). `CallWatcher.tsx`: `EventSource` в вкладке-держателе блокировки; без потока — прежний опрос 3 с, с потоком — страховочный просмотр раз в 30 с; при отказе (401/409/503) повтор открытия через 20 с. Тесты: кадры, права, реальный pub/sub; e2e: поток открыт.
- **Телефония, этап 7: кнопки BLF из списка номеров (2026-11-09, по запросу владельца).** `template.program_keys` / `apply_blf` (Type 59, Label, Value для ProgramKey1…N, лишние слоты очищаются `Type=0`, всё остальное в шаблоне не трогается, Aom не затрагивается), `routers/telephony_blf.py`: `GET/PUT /telephony/blf` (список `{ext,label}` в `pbx_settings.blf_rows`, миграция `y2a4c6e8g0i2`; без сохранённого — берётся из текущего шаблона), `POST /telephony/blf/generate` возвращает XML, **ничего не сохраняя**: карточка `TpBlfEditor.tsx` кладёт его в редактор шаблона, обычное сравнение и «שמירה». Права `telephony.template`. Иврит в подписях — в нормальном порядке (телефон на иврите). Тесты (чистые и API), e2e.
- **Телефония, этап 5 (запись): «החלפת סיסמת מספר» и единый пароль админа M7 (2026-11-09, решение владельца).** Операции helper'а `ext.rotate_secret {ext}` (ответ без пароля), `admin.password.set {password}` и `admin.password.status` (контракт — `docs/asterisc/HELPER_REQUEST.md` §5, запрос агенту АТС — `PROMPT_PBX_AGENT_ROTATE_ADMIN.md`; **портал начнёт работать, когда helper их поддержит**, на старом helper'е ответ «версия helper устарела»). Роутер `telephony_admin.py`: `POST /telephony/ext/{ext}/rotate` (confirm, существующий номер, аудит без секрета), `GET/POST /telephony/admin-password` (12–32 латинских букв/цифр, пусто = генерирует портал; сохраняется зашифрованно только после успеха на АТС), `POST …/reveal` (аудит каждого просмотра, `no-store`). Все — `telephony.settings`. Миграция `x1z3b5d7f9h1` (`pbx_settings.admin_pwd_*`). Симулятор `FakeHelper` умеет обе операции; тест. Фронтенд `TpSecrets.tsx` в настройках. Help-статья `telephony/settings.md`.
- **Телефония, этап 7 (идея F): месячный отчёт «минуты на клиента» (2026-11-09).** `GET /telephony/stats/companies?month=YYYY-MM` (право `telephony.calls_all`): календарный месяц по Израилю (`stats.month_range`, зимнее/летнее время), все компании со звонками (не топ-20), входящие/исходящие/не отвеченные/минуты, отдельно звонки с неопознанных номеров; `summarize(..., top=None)`. Вкладка «סטטיסטיקה» получила блок с выбором месяца и «הורדת CSV» (BOM для Excel, файл формируется на клиенте). Поля `in`/`out` добавлены в `by_company`. Тесты: `month_range`, эндпоинт (422/403/200). Help-статья `telephony/overview.md`.

## [2.32.0] - 2026-11-09

Телефония: слушатель AMI — настоящие звонки в журнал. **Одна миграция** `w0y2a4c6e8g0`; новых зависимостей нет; `scripts/tls/` не менялся. **На сервере один раз:** `sudo bash scripts/install_pbx_service.sh` (юнит `servicedesk-pbx`), добавить его в рестарт `update.sh` и в правило `servicedesk-deploy`, ключ туннеля и пароль AMI — см. `docs/asterisc/ROLLOUT_2.32.0.md`.

### Added
- **Телефония, этап 6: слушатель AMI — настоящие звонки попадают в журнал (2026-11-09).** Построен по записанным агентом АТС реальным последовательностям (`docs/asterisc/ami-fixtures/`, копия в `backend/tests/fixtures/pbx_ami/`). **Миграция** `w0y2a4c6e8g0` (`pbx_settings.ami_*`: переключатель, SSH-пользователь туннеля, пользователь AMI, пароль AMI и ключ туннеля — зашифрованы). Сборка звонка — чистая функция `services/pbx/ami_calls.py` (`Assembler`): звонок по `Linkedid`; входящий = корневой канал-транк (`Bezeq`, `Bezeq_JLM`), исходящий/внутренний определяется первым `DialBegin`; ответил — `DialEnd ANSWER` от внутреннего номера; **уход на Шидурит** = `DialBegin` входящего звонка на транк (не пропущенный и не «ответ»); путь: группа 601 / секретарь / Smart Return (`custom-smart-return` в `DialBegin`); конец — `Hangup` корневого канала; служебные коды (`*271`) и набранное со `*` (ошибочный `*2203`, ушедший в транк) **не звонки**; консультационное плечо `AttendedTransfer` не пишется отдельно (`calls.drop`); звонок, начавшийся до подключения, не выдумывается. Клиент `services/pbx/ami.py`: SSH-туннель отдельной учёткой `portalami` (ключ портала для неё — отдельный, host key закреплён, `permitopen` на стороне АТС), логин `portal_ro` (`Events: call,cdr`, значения не могут вставить заголовок), Ping после тишины, обрыв → переподключение (5→60 с). Служба `servicedesk-pbx` (`python -m app.services.pbx.ami_service`; **юнит ставит владелец один раз: `scripts/install_pbx_service.sh`**, скрипт не трогает sudoers) читает настройки каждые 30 с, пишет статус в Redis; в карточке настроек «שיחות מהמרכזייה (AMI)»: ключ для туннеля → строка для `authorized_keys` (`from="172.18.100.53",restrict,port-forwarding,permitopen="127.0.0.1:5038",command="/bin/false"`), пароль AMI (никогда не возвращается, в аудит не попадает), переключатель, состояние и причина; колокольчик админу, если слушатель включён, а служба не отвечает или в ошибке. Тесты на **16 настоящих записях** (итог каждого звонка, порядок событий с консультационным плечом, запись в БД, экстренный не пишется), протокол AMI (разбор повторяющихся ключей, логин, инъекция заголовка, Ping и обрыв), туннель против настоящего asyncssh-сервера (host key, ключ, закрытый порт), API настроек (секрет и ключ не возвращаются), установщик службы.
- **После выпуска на сервере (один раз):** `alembic upgrade head` (автодеплой делает сам), затем `sudo bash scripts/install_pbx_service.sh` (юнит `servicedesk-pbx`), добавить `servicedesk-pbx` в рестарт-список `update.sh` и в правило перезапуска `/etc/sudoers.d/servicedesk-deploy` (вручную), затем в портале: «יצירת מפתח למנהרה» → строку агенту АТС в `~portalami/.ssh/authorized_keys` → пароль `portal_ro` → включить.

## [2.31.1] - 2026-11-09

Телефония: кнопка «תיקון עברית הפוכה» в шаблоне M7. **Миграций нет**; новых зависимостей нет; `scripts/tls/` не менялся.

### Added
- **Телефония: «תיקון עברית הפוכה» в шаблоне M7 (2026-11-09).** Раньше иврит в подписях писали зеркально (телефон был на английском). Телефон переведён на иврит — писать надо как обычно. Кнопка на вкладке «תבנית M7» (`POST /telephony/template/unmirror`, право `telephony.template`, запись) берёт текущий шаблон АТС, разворачивает порядок символов в каждом значении, где есть буква иврита (числа, URL, коды не меняются; личные и секретные ключи не включаются), кладёт XML в редактор и показывает разницу; **ничего не сохраняется до «שמירה»** (версия, откат — как обычно). Разворот обратим, повторное нажатие возвращает исходное. Миграций нет; код портала зеркально ничего не пишет (автогенерация подписей BLF остаётся «на потом»). Имена на экране телефона (`DisplayName`) берутся из описания номера в FreePBX — их правит владелец / агент АТС там, портал FreePBX не трогает. Тесты: чистая функция (обратимость, числа и URL, личные ключи) и эндпоинт (ничего не сохраняет, права).

## [2.31.0] - 2026-11-09

Телефония: журнал звонков, карточка звонка, статистика (+ `docs/asterisc/PHONE_SETUP.md` — подключение M7 пошагово, `PROMPT_PBX_AGENT_2026-11-09.md`). **Одна миграция** `v9x1z3b5d7f9` (`pbx_calls`, `pbx_numbers`, `users.pbx_popup_mode`); новых зависимостей нет; `scripts/tls/` не менялся. Слушатель AMI ещё не подключён: реальные звонки в журнал пока не попадают (демо-симулятор).

### Added
- **Телефония, этап 6 (часть без АМИ): журнал звонков, сопоставление номера с компанией, карточка и открытие вкладки (2026-11-08).** Всё, что не зависит от подключения к AMI; звонки пока попадают только через `calls.ingest` (одно место для будущего слушателя AMI и для демо-симулятора). Таблицы `pbx_calls`, `pbx_numbers`, `users.pbx_popup_mode` (**миграция** `v9x1z3b5d7f9`). Сопоставление (`services/pbx/calls.py`): ручная привязка → телефон (мобильный / рабочий) действующего сотрудника по последним 9 цифрам (`+972…` = `05…`), несколько людей → выбор (и общая компания, если она одна), нет → «קישור לחברה», скрытый номер; ручная привязка **не пишется в «עובדים»** (иначе попала бы в очередь «עדכון ב-Priority»); после привязки / снятия пересопоставляются все звонки номера. Экстренные 100 / 101 / 102 / 112 **не записываются**; журнал хранится 12 месяцев (Celery `pbx_calls_purge`, 03:10 UTC). Вкладка «שיחות» (мои / все, направление, «שלא נענו», поиск, «חזרנו ללקוח», «קישור לחברה», «הדמיית שיחה» в демо). Карточка звонка: `CallWatcher` опрашивает `/telephony/live` раз в 3 секунды (одна вкладка — Web Locks; уже обработанные звонки помнит `localStorage`) и при **ответе** моего номера открывает `/portfolio/<компания>/home` **в новой вкладке** (режим «auto»), либо показывает карточку с кнопкой (`button`), либо ничего (`off`) — «כשעונים לשיחה במרכזייה» в «הפרופיל שלי»; заблокированное окно → карточка с кнопкой «פתח» и разовый запрос разрешения на уведомления; без права на «דף הבית של החברה» — имя и номер без ссылки. Права `telephony.calls_own` / `telephony.calls_all`. Тесты: сопоставление, жизненный цикл звонка, экстренные и внутренние, видимость и фильтры журнала, «חזרנו», привязка и аудит, симулятор только в демо, хранение, `live` и режим; e2e — симулятор → карточка → привязка → открытие вкладки в настоящем браузере.
- **Телефония, этап 7 (часть без записи в Priority): пропущенные в колокольчике и статистика (2026-11-09).** Колокольчик: «N שיחות שלא נענו ב-24 השעות האחרונות» — входящие без ответа за 24 часа, где ещё не отмечено «חזרנו ללקוח» (видящему все звонки — все, иначе только те, что звонили на его номер). Единое определение «пропущенного» — `calls.missed_cond()` (журнал и колокольчик): звонок, ушедший ночью на Шидурит, пропущенным **не считается** (раньше фильтр «שלא נענו» в журнале его показывал). Вкладка «סטטיסטיקה» (`GET /telephony/stats?days=7..365`, право `telephony.calls_all`): входящие / исходящие, доля пропущенных, среднее время до ответа, нагрузка по часам и дням недели (время Израиля), разговоры по номерам и по компаниям (топ-20, идеи F и G плана); внутренние звонки не считаются; расчёт — чистая функция `services/pbx/stats.py`. Миграций нет. Тесты: расчёт на рядах (часовой пояс, Шидурит, внутренние), эндпоинт и права, колокольчик «мои / все» и исчезновение после «חזרנו». Не сделано: «заявка из звонка» (E, запись в Priority — отдельное решение), богатая карточка (N), SSE вместо опроса.
- **Ещё не сделано в этапе 6:** слушатель AMI (SSH-туннель отдельной учёткой `portalami`, пользователь `portal_ro`, склейка событий по `Linkedid`) — ждёт у агента АТС учётку, включение `portal_ro` и записи реальных последовательностей событий (дневной звонок через 601, ночь → Шидурит, исходящий, Smart Return, переводы, занято).

### Changed
- **Телефония: список внутренних номеров АТС кэшируется на 2 минуты (2026-11-08).** После подключения агент АТС увидел 31 вызов `ext.list` за полчаса (каждые 4–10 секунд — по разу на каждое действие в интерфейсе). Теперь `PbxClient.ext_list` держит список 2 минуты для каждой АТС; номер, которого в кэше нет (`has_ext`), проверяется свежим запросом один раз — только что созданный номер не отклоняется две минуты. Тест `test_extension_list_is_cached_and_a_missing_number_is_looked_up_fresh`.

## [2.30.1] - 2026-11-08

Выпуск-исправление: автодеплой на production (миграции через обёртку). **Миграций нет.** Код портала не менялся; `scripts/tls/` не менялся. Установка на сервере уже сделана агентом production (`scripts/install_deploy_helper.sh`, `update.sh` исправлен); этот выпуск кладёт скрипты в `main` и служит первой настоящей проверкой исправленного автодеплоя (в `/var/log/servicedesk/deploy.log` — «✅ Обновление завершено!»).

### Fixed
- **Автодеплой не работал с 07.11 (найдено при выкатке 2.30.0).** `update.sh` (пользователь `compu`, GitHub runner) читает `backend/.env` для `alembic upgrade head`, а с 07.11 файл 0600 только для `servicedesk` (аудит безопасности): деплои 2.29.2 и 2.30.0 скачали код, но не применили миграции, не перезапустили сервисы и не собрали фронтенд (2.30.0 довёл вручную агент production). Исправление (решение владельца 2026-11-08, вариант 1): `scripts/deploy/servicedesk-migrate.tpl` + `scripts/install_deploy_helper.sh` — `/usr/local/sbin/servicedesk-migrate` (root:root 0755, путь приложения вписывается при установке, без аргументов; грузит `.env` и выполняет только `alembic upgrade head`) и `/etc/sudoers.d/servicedesk-migrate` (свой файл — `servicedesk-deploy` на сервере уже хранит правило перезапуска сервисов; чужой sudoers-файл установщик не трогает; пользователь деплоя может запускать только его от пользователя приложения, `NOPASSWD`, без аргументов; проверка `visudo`). `.env` остаётся 0600. **На сервере:** `sudo bash scripts/install_deploy_helper.sh --deploy-user compu --app-user servicedesk --app-dir /opt/servicedesk/app`, затем в `update.sh` вместо чтения `.env` и вызова alembic — `sudo -n -u servicedesk /usr/local/sbin/servicedesk-migrate` (`update.sh` лежит вне репозитория). Тесты: `test_deploy_helper.py`.

## [2.30.0] - 2026-11-08

Выпуск: новый модуль **«טלפוניה»** — управление провижинингом корпоративной АТС (Asterisk / FreePBX, 176.88.15.10) через узкий helper `pbx-portal-helper` по SSH: список «MAC → внутренний номер» и шаблон телефонов ALE M7, QR-коды Linphone, продление SSL-сертификата АТС по CSR, монитор «телефон не на связи», поиск сотрудника по телефону. Модуль **выключен по умолчанию** и ничего не меняет на АТС, пока владелец не подключит его. **Миграции (4):** `r5t7v9x1z3b5`, `s6u8w0y2a4c6`, `t7v9x1z3b5d7`, `u8w0y2a4c6e8` (голова `u8w0y2a4c6e8`). **Новая зависимость в `requirements.txt`:** `qrcode==8.2` (на сервере — `pip install -r requirements.txt`; раньше пакет был только транзитивным). `scripts/tls/` не менялся. Статьи справки: «טלפוניה — מצב המרכזייה…» и «חיבור הפורטל למרכזייה…» (`help/articles/telephony/`, новая категория). Подключение к АТС — по `docs/asterisc/` (ключ портала в `authorized_keys` вставляет агент АТС).

### Added
- **Телефония, этап 1 (только чтение; решение владельца 2026-11-08, `docs/asterisc/INTEGRATION_PLAN.md`).** Новый модуль «טלפוניה» (**выключен по умолчанию**; `core/permissions.OFF_BY_DEFAULT`): страница `/telephony` — «מצב המרכזייה» (регистрация устройств, срок SSL-сертификата, файлы настроек, незнакомые телефоны), «שיוך מספרים» (внутренний номер ↔ пользователь портала, `users.pbx_extension`), «חיפוש לפי טלפון» (сотрудник и компания по номеру в любом формате); настройки — «ניהול» → «מודולים ואינטגרציות» → «טלפוניה»: ключ SSH портала (приватный Fernet, не показывается), закреплённый публичный ключ хоста АТС, «בדיקת חיבור», «מצב הדגמה». Связь с АТС — SSH к узкому helper `pbx-portal-helper` (`services/pbx/`, контракт — `docs/asterisc/HELPER_REQUEST.md`); портал **не** меняет ничего на АТС на этом этапе. Права `telephony.view`, `telephony.settings`. **Миграция:** `r5t7v9x1z3b5`. Тесты: `test_telephony.py` (в т.ч. настоящий SSH к фейковому helper'у), e2e `telephony.e2e.cjs`; справка `help/articles/telephony/`. До установки helper'а агентом АТС работает только «מצב הדגמה».

- **Телефония, этап 2 (2026-11-08).** Вкладки «טלפונים» и «תבנית M7». Список «MAC → внутренний номер» в портале — источник правды: каждое изменение (`POST/PUT/DELETE /telephony/phones`, `import`, `sync`) сначала уходит на АТС (`phones.put` полным списком), в портале остаётся только если АТС приняла; расхождение «портал ≠ АТС» с кнопками «to_pbx / from_pbx»; «טלפונים חדשים» (MAC, запросившие файл и не в списке) с назначением номера отдельным правом `telephony.assign`; MAC не ALE — только с явным подтверждением. Шаблон: просмотр, загрузка XML эталонного телефона, **сравнение до сохранения** (что добавится / уйдёт / изменится, личные и секретные ключи — только имена), сохранение (АТС выбрасывает личные ключи), история версий и откат. Новые права `telephony.phones`, `telephony.assign`, `telephony.template`. Таблицы `pbx_phones`, `pbx_template_versions`. **Миграция:** `s6u8w0y2a4c6`. Демо-режим теперь ведёт себя как настоящий helper (`demo.FakeHelper`: пустой список, `too_many_removed`, `bad_mac`, фильтр шаблона). Тесты: правила helper'а, откат при отказе АТС, расхождения, права, аудит без XML и секретов.

- **Телефония: проверка на настоящих ответах helper'а (2026-11-08).** Агент АТС установил helper и прислал 29 настоящих ответов (`docs/asterisc/helper-fixtures/`, копия в `backend/tests/fixtures/pbx_helper/`). Они выявили, что `template.get` отдаёт настройки **без корневого элемента** (с комментарием в начале) — прежний разбор принял бы такую шаблон-строку за неверный XML. Исправлено: разбор понимает и экспорт телефона (`<settings>`), и ответ `template.get`; предпросмотр повторяет правила helper'а полностью (`Account1Enable`, `Account1Server1Transport`, `DeviceProvision*`, `Account1Auth*`, повтор id; `DOCTYPE`/`ENTITY` отвергаются; некорректная строка → «הגדרה בקובץ בלי שם או ערך תקינים»); демо-helper отдаёт ответы в той же форме. Новые тесты: каждый код ошибки helper'а известен порталу, `template.get` → 57 настроек и «туда-обратно» без изменений, API целиком на настоящих ответах.

- **Телефония, этап 3: QR-коды Linphone (2026-11-08).** Вкладка «אפליקציה»: «המספר שלי» с зарегистрированными устройствами, выбор номера (свой — `telephony.provision_own`, любой — `telephony.provision_any`), «יצירת QR». Портал вызывает `linphone.link` на АТС, рисует PNG в памяти (`services/pbx/qr.py`, `qrcode`) и отдаёт **одним ответом** `Cache-Control: no-store`; ссылка (= пароль SIP на 24 ч) **не пишется** в журналы, аудит, БД, письма и URL: в аудит идёт только «кто / какой номер / когда»; страница прячет картинку через 5 минут или по «הסתרה עכשיו». Лимит 5 в час на пользователя (Redis, **fail-closed**: нет Redis — нет QR), общий лимит helper'а (10/ч) приходит как 429 с понятным текстом; предупреждение «до 3 устройств на номер». Каждая выдача — пункт в колокольчике у тех, кто управляет телефонией («הונפקו N קודי QR ב-24 השעות האחרונות»). Зависимость `qrcode==8.2` закреплена в `requirements.txt` (раньше была лишь транзитивной от pyHanko; проверено `pip install --dry-run` в чистом venv). Тесты: права, «ссылка нигде не остаётся» (логи и аудит), лимиты, закрытие при недоступном Redis, колокольчик; e2e — картинка, заголовки, отсутствие ссылки на странице.

- **Телефония, этап 4: продление сертификата АТС (2026-11-08).** Карточка «תעודת SSL של המרכזייה» во вкладке «מצב המרכזייה»: срок, дни, результат последнего запуска, «חידוש עכשיו» (Celery `pbx_cert_renew`), «חידוש אוטומטי» и e-mail аккаунта Let's Encrypt. Схема — **ключ не покидает АТС**: `cert.csr` (helper создаёт ключ и отдаёт CSR; портал проверяет, что в CSR имя `pbx.cloudapps.co.il`) → Let's Encrypt по CSR через DNS-01 с токеном Cloudflare портала (`certbot certonly --csr`, `services/pbx/cert.py`; токен — во временном файле 0600 в закрытой папке, удаляется всегда, в сообщения не попадает, на АТС не передаётся) → `cert.install` (helper: ключ/имя/срок/цепочка, бэкап, откат) → проверка снаружи: соединение с :8443 АТС с проверкой цепочки и имени (с портала публичный адрес недоступен). Один запуск за раз (Redis-замок). Ежедневная задача `pbx_cert_daily` (04:40 UTC): обновляет статус для колокольчика и продлевает при < 30 днях **только если** автопродление включено, а оно включается **лишь после успешного ручного продления**; неудачный автозапуск не повторяется 20 часов. Колокольчик: «תעודת ה-SSL של המרכזייה תפוג בעוד N ימים» (< 14) и «חידוש תעודת המרכזייה נכשל»; статус модуля — warn / error. **Миграция:** `t7v9x1z3b5d7` (`pbx_settings.cert_auto / cert_email / cert_last / cert_manual_ok_at`). Тесты: все шаги и сбои (`status` / `csr` / `issue` / `install` / `verify`, замок, чужое имя в CSR не уходит в Let's Encrypt), токен только в файле 0600 и удаляется, ручное продление открывает автоматическое, ежедневный запуск, колокольчик.
- **«QR לנייד» в профиле и карточке пользователя (2026-11-08).** «הפרופיל שלי» (при `telephony.provision_own`) и окно редактирования пользователя в «משתמשים» (при `telephony.provision_any`, а для себя — `provision_own`) показывают внутренний номер и кнопку «QR לנייד» — общий компонент `components/Telephony/TpQr.tsx` (тот же QR, что во вкладке «אפליקציה»: ничего не хранится, картинка уходит через 5 минут). `pbx_extension` добавлен в `/auth/me` и список пользователей.

- **Телефония, этап 5: монитор «טלפון שולחני לא מחובר» (2026-11-08).** Celery `pbx_monitor_tick` каждые 5 минут делает один `status` и пишет в `pbx_ext_state`, кто зарегистрирован (АТС говорит только «кто сейчас» — историю ведёт портал). Номер, у которого в списке «טלפונים» есть телефон, без устройства дольше `minutes` (по умолчанию 30) **в рабочие часы** (по умолчанию вс–чт 08:00–18:00, Израиль; настраиваются) попадает в колокольчик «טלפון N לא מחובר למרכזייה»; отсчёт идёт **не раньше начала рабочего дня** (телефон, выключенный с ночи, не будет сигналить в 08:00 сразу); номер, впервые увиденный без устройства, начинает отсчёт с этого момента (портал, который лежал, не поднимает тревогу о том, чего не видел); «מספרים להתעלמות»; номера только с Linphone не проверяются. 3 подряд неудачные проверки (~15 минут) — «אין חיבור לשרת הטלפוניה» (колокольчик, статус модуля). Карточка «ניטור טלפונים שולחניים» во вкладке «מצב המרכזייה», колонки «נראה רשום לאחרונה» / «נרשם לאחרונה». **Миграция:** `u8w0y2a4c6e8` (`pbx_ext_state`, `pbx_settings.monitor / check_fails`). Тесты: окна рабочего времени (границы, пятница / суббота), отсчёт от начала дня, история `record`, настройки и права, тик через фейковый helper, колокольчик, потеря связи.
- **Не сделано в этапе 5 (нет операции у helper'а, нужен отдельный запрос и решение владельца):** «החלפת סיסמה למספר» (`ext.rotate_secret`, запись во FreePBX) и единый пароль администратора M7 — `template.put` по правилу helper'а выбрасывает `SipAdminPwd` и любые `*Password*`, и генератор их не добавляет; см. `docs/asterisc/HELPER_REQUEST.md` §5.

### Changed
- **Правило о телефонии (`CLAUDE.md`, `docs/asterisc/README.md`):** портал управляет только провижинингом АТС через helper; маршруты, транки, диалплан и FreePBX не трогает; любое расширение — отдельным решением владельца.

### Documentation
- **Телефония:** `docs/asterisc/PBX_REPORT_2026-11-07.md` (новый отчёт агента АТС) и `docs/asterisc/INTEGRATION_PLAN.md` (план интеграции: провижининг через helper + звонки через AMI; **ждёт одобрения владельца**, код не менялся).

## [2.29.2] - 2026-11-08

Выпуск-исправление: пароли для сайта тикетов в Priority. **Миграций нет.** `scripts/tls/` не менялся.

### Fixed
- **«סיסמה לאתר» (пароль сайта клиентов в Priority): в сгенерированных паролях больше нет `+`, `#`, `&`** — сайт не принимал такие пароли при входе (срочная просьба владельца 2026-11-08). Набор символов по умолчанию теперь `!@$%*-_`; три знака убираются и из настроенного набора («אילו סימנים» в настройках синхронизации Priority, в том числе из старого сохранённого `!@#$%*-_+`), так что настройки не могут вернуть их; если в наборе ничего не осталось — берётся набор по умолчанию. Затрагивает кнопку «סיסמה» и «סיסמה חדשה למסומנים» в «עובדים» и автоматическое создание пароля новому контакту. **Уже выданные пароли с этими знаками не меняются** — для них нужна «סיסמה חדשה למסומנים». Тест `test_site_password_policy`; справка `employees/customer-site`.

## [2.29.1] - 2026-11-07

Выпуск: аудит безопасности (всё, кроме SPF/DKIM для Mail2Priority — отказ владельца), сессия браузера в httpOnly-cookie, лимиты автоответа Mail2Priority, интервал ручного обновления клиентов Priority. **Миграция:** `q4s6u8w0y2a4`. **Менялся `scripts/tls/`: на сервере выполнить `sudo bash scripts/install_tls_helper.sh` (помощник v4) и пересохранить настройки SSL.** Пользователям придётся один раз войти заново. Также на сервере: `chmod 600 backend/.env backend/.env.bak`, ввести «App secret» Meta для WhatsApp и «בוט טכנאים».

### Security
Аудит безопасности всего проекта (agent-skills:security-auditor, 2026-11-06; отчёт и список того, что не покрыто, — `docs/SECURITY_AUDIT_2026-11-06.md`). Исправлено в `beta` (в `main` ещё нет). Критичных и высоких находок не было.
- **M1: «בדיקת חיבור» больше не подставляет сохранённый пароль для чужого адреса.** Priority (`/priority-connection/test`, `/mail2priority/settings/test/priority`), IMAP/SMTP автоответа Mail2Priority, ScreenConnect (`/settings/check`), Acronis (`/connections/{id}/test`), SMTP портала (`/smtp/global/test`, `/smtp/{company}/test`): пустое поле пароля/секрета = сохранённое значение **только если** адрес, порт и пользователь равны сохранённым; иначе 400 «יש להזין את הסיסמה/הסוד מחדש». Общий хелпер `app/core/secret_guard.py` (`same_target`, `secret_for_test`). Раньше пользователь с правом `write` на настройки мог указать свой сервер и получить расшифрованный секрет. Тест `test_admin.py::test_system_smtp_crud_and_test` менялся: он закреплял старое поведение.
- **M2: мониторинг доменов не ходит на непубличные адреса (SSRF).** `services/domain_intel/netguard.py`: имя должно резолвиться только в публичные адреса (loopback, private, link-local/метаданные облака, ::ffff:… — отказ). Применено в проверке сайта (`web.py`: редиректы идут вручную, каждый переход проверяется), TLS (`tls._handshake`) и SMTP MX (`mail._smtp_probe`). Не покрыто: смена DNS-ответа между проверкой и подключением (DNS rebinding).
- **M3: формулы в CSV/XLSX-экспортах.** `app/utils/spreadsheet.py` (`safe_cell/safe_row/safe_rows`): текст, начинающийся с `= + - @`, табуляции или CR, получает ведущий `'` (числа и телефоны `+972…` не трогаются). Применено в экспортах «עובדים», отчётах M365, отчётах/счетах/биллинге Acronis, `excel_service`. (C-Data и домены уже были защищены.)
- **M4: ссылка в письме о фидбеке строилась из заголовка `Origin`** (фишинг от имени портала). Теперь только настроенный адрес портала (`user_mail.portal_url(db, None)`); нет адреса — письмо без ссылки.
- **M5: подпись Meta-вебхука fail-closed.** `MetaProvider.signature_ok` без «App secret» возвращает False (раньше True). **Действие владельца:** WhatsApp (Meta) и «בוט טכנאים» без «App secret» в настройках перестанут принимать сообщения (403, в статусе «חתימת webhook שגויה») — ввести App secret приложения Meta.
- **M6: автовход Cloudflare в режиме «username»** требует, чтобы домен e-mail из Cloudflare совпадал с доменом e-mail пользователя портала (раньше сверялась только часть до `@`: `admin@gmail.com` входил как `admin`). У пользователя без e-mail вход в этом режиме закрыт.
- **M7: загрузки не заполняют диск.** `app/utils/disk_guard.py`: отказ (507), когда свободно < 2 ГБ (`/kb/upload`, вложения KMS); квота 2 ГБ на пользователя для вложений личной зоны KMS.
- **M8: права файлов.** `backend/.env`, `.env.bak` → 0600; папка дампов 0700, дампы 0600; задача бэкапа создаёт дампы с umask 077 и при каждом запуске чинит права старых; `data/exports`, `feedback`, вложения — без доступа «остальным»; `scripts/install_tls_helper.sh` делает то же и больше не открывает `o+rx` на лишнее. **Действие владельца на сервере:** выполнить `chmod 600 backend/.env backend/.env.bak && chmod -R o-rwx backend/data/{backups,exports,feedback,uploads/attachments,uploads/kms_attachments}` (или перезапустить `install_tls_helper.sh`).
- **L1/L2: заголовки nginx** (`scripts/tls/servicedesk-nginx`): SPA — `X-Frame-Options: SAMEORIGIN`, `frame-ancestors 'self'`, `nosniff`, `Referrer-Policy`; `/static` — `nosniff` и CSP `default-src 'none'; sandbox`; HSTS повторяется в локациях с собственными `add_header`. Применится, когда владелец переустановит helper (`install_tls_helper.sh`) и сохранит настройки SSL.
- **L4:** неизвестное имя при входе тратит столько же времени, сколько неверный пароль (`security.DUMMY_HASH`).
- **L5:** PDF-экспорт статьи читает картинки только из `data/uploads` (`/static/../..` и внешние адреса — нет).
- **L6:** ответы 500 не содержат трассировок и внутренних сообщений (`routers/backup.py`, импорт KB, результат задачи бэкапа).
- **L7:** API не запускается (вне DEBUG), если `SECRET_KEY` — значение по умолчанию/короче 32 символов или `ENCRYPTION_KEY` — не ключ Fernet (`config.weak_secrets`); `.env.example` дополнен.
- **L9:** `python-jose` 3.3.0 → 3.5.0 (CVE-2024-33663/33664); `npm audit fix` (axios, dompurify, lodash, react-router, form-data, …) — `npm audit --omit=dev`: 0 уязвимостей. dompurify 3.4 несовместим с happy-dom в тестах: `articleHtml.test.ts` переведён на `jsdom` (новая dev-зависимость). Браузеры не затронуты (проверено в Chrome).
- **I6/I7:** временный файл в `install_tls_helper.sh --diff` через `mktemp`; мусорные файлы (`backend/error_log.txt`, `output.log`, `startup_*.txt`, `test_exports*`, `post*`) убраны из git и добавлены в `.gitignore`.
- **Второй проход аудита** (области, не покрытые первым): исправлено — формулы в CSV подтверждений KMS (экспорт доменов уже был защищён); имя файла в HTML загруженной картинки («מסמכים») экранируется; M365 «connect» не регистрирует tenant, который Microsoft не подтвердила (иначе чужой GUID блокировал настоящего владельца); импорт docx/xlsx отклоняет zip-бомбы (`kb_import._check_zip_bomb`: >250 МБ распакованного, >5000 файлов или сжатие >200×).
- Тесты: `test_secret_guard.py`, `test_spreadsheet_safety.py`, `test_domain_netguard.py`, `test_kb_pdf_paths.py`, `test_weak_secrets.py`; расширены `test_whatsapp.py`, `test_screenconnect.py`.

### Security — остаток аудита (2026-11-07, по решению владельца)
Закрыты все оставшиеся находки второго прохода (`docs/SECURITY_AUDIT_2026-11-06.md`). **Миграция:** `q4s6u8w0y2a4` (`m2p_settings.autoreply_daily_limit`). **`scripts/tls/` изменён — на сервере выполнить `sudo bash scripts/install_tls_helper.sh`** (версия helper 3 → 4; до переустановки страница SSL сообщит «רכיב ה-nginx בשרת ישן»).
- **2-M3: сессия браузера — httpOnly-cookie вместо JWT в `localStorage`.** Фронтенд шлёт заголовок `X-Portal-Client: web`; при входе (пароль, Duo, e-mail-код, автовход Cloudflare) и смене пароля сервер ставит cookie `portal_session` (`HttpOnly`, `SameSite=Lax`, `Secure` за HTTPS) и **не отдаёт токен в теле** (`token_type: "cookie"`). Скрипт на странице токен не прочитает. Запрос, изменяющий данные, с cookie обязан нести этот заголовок (защита от CSRF; иначе 403 `CSRF check failed`); `Authorization: Bearer` для API-клиентов и тестов работает как раньше и имеет приоритет. `/auth/logout` отзывает токен и стирает cookie. **После выкладки все войдут заново один раз** (старый токен из `localStorage` игнорируется и удаляется). CORS: `allow_credentials=False`. Код: `core/security.py` (`SESSION_COOKIE`, `CLIENT_HEADER`), `dependencies.get_token_payload`, `routers/auth.py` (`deliver_token`, `set_session_cookie`), frontend `AuthContext` (`login()` без токена, `renewSession`).
- **2-M3: CSP.** Ответы API — `default-src 'none'; frame-ancestors 'none'` (раньше `unsafe-inline`/`unsafe-eval` везде; Swagger `/api/docs` без `unsafe-eval`). SPA (nginx): `script-src 'self'` (инлайн-скрипты и eval не выполняются), стили inline + Google Fonts, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'self'`.
- **2-M1 (часть): автоответ Mail2Priority** идёт только на e-mail найденного в Priority контакта (не на Reply-To/From/адрес формы) и не чаще **N раз в сутки на получателя** (счётчик в Redis, по умолчанию 3, «מגבלת מענים אוטומטיים ליום לכל נמען» в настройках, 0 = без ограничения; Redis недоступен — автоответ не отправляется, заявка не страдает). Проверка SPF/DKIM — по решению владельца не делалась.
- **2-M2: импорт документов.** PDF — не больше 300 страниц; OCR — не больше 40 страниц и 10 минут на файл (остальные страницы остаются картинками, с предупреждением); не больше 2 тяжёлых импортов одновременно (остальные ждут до минуты, затем понятный отказ).
- **2-L3: публичные push-эндпоинты** (FortiGate, AD) проверяют токен до чтения тела (заголовок `Authorization` или первая строка/первые 4 КБ тела) и ограничены по IP (120 / 30 в минуту, до чтения). У AD при токене в теле (`sync_token`, для самодельных скриптов) ключ должен быть в первых 4 КБ JSON. `utils/push_body.py`.
- **2-L4: SFTP-приёмник бэкапов FortiGate:** не больше 20 соединений (4 с одного IP), 8 открытых загрузок (2 на сессию), память освобождается при обрыве; таблица `_fails` чистится (тихие адреса забываются, потолок 5000). Порт по-прежнему нужно ограничить файрволом по IP клиентов (уже сделано владельцем).
- **2-L5: почтовый воркер Mail2Priority** скачивает полные письма по 10 штук, а не всю пачку сразу.
- **2-L7: ручное обновление списка клиентов Priority** (`/priority-sync/customers/refresh`, мастер, «סנכרון» из интерфейса) — не чаще раза в N минут (по умолчанию 10, «הגבלת רענון ידני של העותק» в настройках синхронизации Priority, 0 = без ограничения); в этот интервал используется имеющаяся копия, запланированная синхронизация не ограничивается.
- Тесты: `test_session_cookie.py`, `test_push_body.py`, расширены `test_m2p_auto_reply.py`, `test_m2p_worker.py`, `test_kb_pdf_paths.py`, `test_priority_sync.py`, `test_firewall.py`, `test_tls.py`; новый e2e `frontend/e2e/session.e2e.cjs`; все e2e входят через cookie (`e2e/helpers/session.cjs`).

### Fixed
- **Тест `test_admin.py::test_company_slug_parent_and_delete` падал на сервере, где выключен модуль «открытие заявки»**: «читатель» в тесте имел только `tickets.submit`, а у переключённого модуля нет прав. Теперь читатель — `portfolio.home: read` (тест не зависит от переключателей модулей).
- **Импорт «עובדים»: массовое «להשאיר את הערכים מהקובץ» могло сделать активными ушедших сотрудников** (код-ревью 2026-11-06, ошибка 2.29.0): статус всегда непустой, и файл без колонки статуса «побеждал». Теперь статус в массовом выборе не решается никогда (остаётся значение по умолчанию; меняется только в «השוואה ובחירה» по строке). Кнопки больше не затирают решения, принятые человеком по строке (своё слияние / «דלג» / «לא אותו אדם»); повторное нажатие заменяет только прошлое массовое решение. Логика вынесена в `components/Employees/bulkChoices.ts` с юнит-тестами, новый `e2e/employees-import-bulk.e2e.cjs` (в том числе «ушедший остаётся לא פעיל»). Справка `employees/import-excel`, `docs/EMPLOYEES_MODULE.md`.
- **Acronis: неизвестное значение `auto_mode` больше не молчит** — `billing.auto_request` пишет предупреждение в лог и берёт «1 לחודש»; расписание читает режим через него. Тест `test_auto_mode_is_saved_per_connection_and_read_by_the_schedule` (PUT / GET режима, 403 для чтения, 422 для неизвестного режима).
- **Тест `test_auto_fetch_schedule_and_report_only_from_synced_reports`** (2.28.0) содержал функцию `client_call` посреди тела — вся проверка «отчёт только из загруженных Acronis» была мёртвым кодом и не выполнялась. Функция вынесена, проверка выполняется и проходит. Логика режима «סוף החודש» не менялась (так и должно быть, решение владельца).

## [2.29.0] - 2026-11-04

Выпуск: импорт «עובדים» из Excel — одно решение для всех совпадений; документация по телефонии (`docs/asterisc/`). **Миграций нет.** `scripts/tls/` не менялся. Справка: `employees/import-excel`.

### Added
- **Импорт «עובדים» из Excel: одно решение для всех совпадений.** На шаге «בדיקה», если строки файла совпали с существующими сотрудниками (в том числе пришедшими из M365 / AD / Priority), раньше приходилось выбирать значение в каждой строке. Теперь кнопки «להשאיר את הערכים מהקובץ (Excel)» и «להשאיר את הערכים הקיימים» применяют выбор ко всем строкам сразу (пустое значение выбранной стороны ничего не стирает; пропущенные и «לא אותו אדם» строки не трогаются; отдельную строку можно поменять в «השוואה ובחירה»). Только фронтенд; справка `employees/import-excel`, `docs/EMPLOYEES_MODULE.md`, e2e `employees.e2e.cjs`. Миграций нет.

### Documentation
- **Телефония (Asterisk / FreePBX)**: новая папка `docs/asterisc/` — полный отчёт агента АТС от 2026-11-02 (`PBX_REPORT_2026-11-02.md`) и анализ интеграции с порталом (`INTEGRATION_ANALYSIS.md`: AMI только чтение, карточка звонка и переход в תיק לקוח, идеи, этапы, риски). Только документация, код не менялся, версия не меняется.

## [2.28.1] - 2026-11-02

Выпуск: Acronis — подключение EU синхронизируется в последний день месяца. **Миграций нет.** `scripts/tls/` не менялся. После деплоя: у подключения EU выбрать «מועד» = «סוף החודש».

### Changed
- **Acronis: подключение EU синхронизируется в последний день месяца** (владелец 2026-11-02). Настройка «מועד» у подключения в «חיוב ושימוש» → «קבצים מ-Acronis»: «1 לחודש (החודש הקודם)» (по умолчанию, как было — второе, израильское подключение не меняется) или «סוף החודש» (`options.auto_mode = month_end`, `billing.auto_period(today, shift, mode)`): в 05:00 в последний день месяца запрашивается месяц с 1-го по вчера (последний закрытый день Acronis); если последний день — суббота, то и в пятницу (по четверг), и в субботу (по пятницу) — это разные периоды, каждый отчёт создаётся один раз. Миграций нет. **После деплоя владелец:** на production у подключения EU выбрать «סוף החודש».

## [2.28.0] - 2026-11-02

Выпуск: Acronis — автоматическая загрузка месячных отчётов, «דוח שימוש» только из отчётов Acronis, ожидание медленного отчёта EU; «ספריית מסמכים» — PDF с повреждённым текстовым слоем показывается картинками. **Миграций нет.** После деплоя на production: в «חיוב ושימוש» → «קבצים מ-Acronis» включить «סנכרון אוטומטי» у обоих подключений и «הקדמה לפני שבת» у EU, нажать «סנכרון עכשיו» для месяцев без данных. `scripts/tls/` не менялся.

### Acronis: автоматическая «טעינה מ-Acronis» раз в месяц; «דוח שימוש Acronis» только по загруженным из Acronis отчётам (просьба владельца 2026-11-02)
- **Автосинхронизация** (`acronis_auto_fetch`, Celery раз в час, действует только в 05:00 по Израилю; настройка у каждого подключения: «סנכרון אוטומטי» в «חיוב ושימוש» → «קבצים מ-Acronis», `PUT /acronis/billing/auto/{id}`, аудит `ACRONIS_AUTO_FETCH_SET`): **1-го числа — отчёт за прошлый месяц** (1.10 → 1.9–30.9); если отчёт не пришёл, повтор 2-го и 3-го (импортированный период пропускается). «הקדמה לפני שבת» (включают у EU): когда 1-е — суббота, **в пятницу** (последний день месяца) запрашивается месяц до четверга, а **1-го** — снова весь месяц (это другой период, поэтому каждый отчёт создаётся один раз, правило «один раз на период» не нарушено). **По умолчанию выключено у каждого подключения**: dev и production работают с одним аккаунтом Acronis — включить нужно только на production, иначе отчёты создадутся дважды.
- **«דוח שימוש Acronis» строится только из отчётов, полученных из Acronis синхронизацией** (`billing.synced_cond` — импорты заданий `acr_remote_reports` со статусом «imported»): снимки API и вручную загруженные CSV в отчёт не попадают (остаются в «קבצים מ-Acronis»; счета партнёрам читают все источники, но файл Acronis побеждает снимок API). **Нет данных за период** — сообщение «אין נתונים לתקופה הזו» и перечень недостающих месяцев по подключениям (`rep.missing`, `rep.no_data`) с кнопкой **«סנכרון עכשיו»** (создаёт задания только на недостающие месяцы).
- «Закрытый день» = вчера по израильской дате (`last_closed_day`). Справка: `acronis/usage-billing`. Тесты: `test_auto_fetch_schedule_and_report_only_from_synced_reports`, `test_slow_report_waits_and_acronis_file_beats_api_snapshot`; e2e `acronis` (26/26).
- **После деплоя владелец:** на production включить «סנכרון אוטומטי» у обоих подключений и «הקדמה לפני שבת» у EU; нажать «סנכרון עכשיו» (или «טעינה מ-Acronis») для месяцев, которых ещё нет — без этого отчёт покажет «אין נתונים». Ручные файлы (например, DEBUG) в отчёте больше не видны.

### Acronis «טעינה מ-Acronis»: חיבור EU לא נכשל על דוח איטי; דוח מ-Acronis גובר על צילום API (בקשת владельца 2026-11-02)
- **Что было:** «טעינה מ-Acronis» для подключения «T.A Comucenter Ltd. EU» заканчивалась ошибкой «הדוח עוד לא מוכן» (на dev и production): задача ждала отчёт максимум 15 минут и держала воркер, а дата-центр EU готовит отчёт до часа (в октябре — 70 минут). Отчёт в Acronis при этом создавался и был готов позже.
- **Исправлено:** неготовый отчёт — не ошибка: статус «ממתין לדוח», задача `acronis_fetch_reports` возвращается каждые 5 минут (воркер не держится) до 4 часов от первого запуска, затем ошибка; сбой сети при опросе (`ConnectError`) тоже не заканчивает ожидание — следующая проверка спросит снова; повторное нажатие использует уже созданный отчёт (новый не создаётся). Задание, потерянное при перезапуске (ожидает > 5 ч), можно запросить снова.
- **Свежие данные:** (1) отчёт запрашивается только за **закрытый день** Acronis (`billing.last_closed_day` = вчера по израильской дате; первоначальный лаг «6 часов после полуночи UTC» убран — он срывал запуск в 05:00) — отчёт создаётся один раз за период; текущий месяц грузится до последнего закрытого дня; (2) в отчёте портала при совпадении тенанта / метрики / дня **файл или отчёт из Acronis (`csv`) всегда побеждает снимок API**, независимо от порядка загрузки (раньше побеждал последний загруженный, а снимок API перезаписывается каждый час). Причина расхождения 7 034,56 / 7 041,09: снимок API — живой счётчик, отчёт Acronis — закрытый день (6 клиентов, итого +6,53 ГБ).
- Тест `test_slow_report_waits_and_acronis_file_beats_api_snapshot`. Справка: `acronis/usage-billing`.

### «ספריית מסמכים»: PDF עם שכבת טקסט פגומה מוצג כתמונות עמודים (באג владельца 2026-10-31)
- **Что было:** оформленное PDF-руководство (WhatsApp) с повреждённым текстовым слоем (`bad ToUnicode CMap`) после загрузки выглядело как обрывки: потерянные слова, кусочки картинок.
- **Исправлено:** если импорт сообщает о повреждённом текстовом слое, документ строится из **картинок страниц** (`kb_pdf.pdf_pages_html`, `routers/documents._import_file`, до 60 страниц); оригинал по-прежнему хранится и уходит в письмо как есть (`orig_stale=false`). Целый PDF импортируется как раньше (текст). Уже загруженный документ владельца пересобран из сохранённого оригинала.
- Тест `test_pdf_with_damaged_text_layer_is_shown_as_pages`. Справка не менялась (поведение описано в `knowledge/documents-library`).

## [2.27.0] - 2026-10-31

Выпуск: «ספריית מסמכים» и письма сотрудникам с шаблонами, несколько аккаунтов Microsoft 365 и Acronis у одной компании, своё имя FortiGate, исправление пропавших одобренных сотрудников, косметика интерфейса. Миграции (выполняются при деплое: `alembic upgrade head`): `t9v1x3z5b7d9`, `u0w2y4a6c8e0`, `v1x3z5b7d9f1`, `w1y3a5c7e9g1`, `x2z4b6d8f0h2`, `y3a5c7e9g1i3`. После деплоя: владелец выдаёт новые права группам (`documents`, `portfolio.employee_mail`, `portfolio.employee_mail_templates`), загружает руководства в «ספריית מסמכים» и прикрепляет их к шаблону приветственного письма, настраивает исходящий SMTP в «ניהול» → «דואר יוצא». Если один клиент Acronis был привязан к двум компаниям, миграция `x2z4b6d8f0h2` оставит самую новую привязку (пишет в вывод). Каталог `scripts/tls/` не менялся.

### Инструменты разработки: MCP `postgres` и `redis` только для чтения (владелец 2026-10-31)
- В локальном конфиге Claude Code (не в репозитории) подключены `postgres-mcp==0.3.0 --access-mode=restricted` (роль БД `claude_ro`: SELECT только по колонкам без секретов, таблица `users` закрыта, транзакции read-only, лимит 20 с) и `redis-mcp-server==0.5.1` (Redis ACL-пользователь `claude_ro`, только `+@read`). GitHub MCP не подключали — используется `gh`. Код портала не менялся. Подробности и обход битой зависимости `postgres-mcp` — в CLAUDE.md.

### Исправление: одобренные до подключения Priority сотрудники M365 / AD пропадали (баг владельца 2026-10-31)
- **Что было:** в компании без Priority «אישור לעובדים» лишь добавлял людей в «עובדים» (снимал отметку «ожидает»). После подключения компании к Priority такая строка не считалась ни «одобренной», ни «ожидающей»: «עובדים» её скрывал (импортированная и неодобренная), а вкладка M365 / AD не могла предложить её снова (движок не видел у неё ни `new`, ни `approved`) — человека нельзя было ни показать, ни добавить.
- **Исправлено:** локальное одобрение теперь ставит отметку `approved` (как с Priority) — после подключения Priority человек остаётся в «עובדים» и ждёт «עדכון ב-Priority»; «קבלת נתונים מ-Priority» его не трогает. Строки без отметки (старый баг) вкладка M365 / AD снова предлагает (`employee_identity.stuck_imported`), одобрение возвращает их в «עובדים». Миграция `y3a5c7e9g1i3` сама ставит `approved` таким строкам (активные импортированные M365 / AD без контакта Priority и без отметки, не скрытые) — они возвращаются в «עובדים» и ждут отправки; **в Priority миграция ничего не шлёт** (на dev затронуто 0 строк).
- Справка: `employees/sources-m365-ad`. Тест: `test_approved_before_priority_stay_on_employees`.

### Несколько аккаунтов Acronis у одной компании (просьба владельца 2026-10-30)
- В «תיק לקוח» → Acronis к компании можно привязать **несколько клиентов (аккаунтов) Acronis**: карточка на каждого (как у фаерволов и Microsoft 365), кнопка «הוספת חשבון Acronis», «ביטול השיוך» на карточке; выбранный клиент открывается со своими вкладками. Клиент Acronis по-прежнему привязан **только к одной компании** (409 с названием компании, пока привязку там не отменили).
- Миграция `x2z4b6d8f0h2`: `acr_company_links` с ключом (компания, клиент) и уникальным клиентом. Если один клиент был привязан к двум компаниям (старые данные до правила 2026-10-21), остаётся **самая новая** привязка, старая снимается — это пишется в вывод миграции; в Acronis ничего не меняется.
- API: `PUT /acronis/links` добавляет привязку (`tenant_uuid: null` — снять все привязки компании), `DELETE /acronis/links/{company}/{customer}` снимает одну, `GET /acronis/links/company/{id}` отдаёт `tenants[]`. Плитка Acronis в «בית» суммирует все привязанные клиенты («N חשבונות»).
- Справка: `acronis/company-tab`, `acronis/customers-devices`.

### Несколько аккаунтов Microsoft 365 у одной компании (просьба владельца 2026-10-30)
- В «תיק לקוח» → «Microsoft 365» (и `/m365/companies/:id`) у компании может быть несколько аккаунтов (тенантов): **карточка на каждый** (как карточки фаерволов) и кнопка «הוספת חשבון Microsoft 365»; нажатие на карточку открывает этот аккаунт **со своими вкладками** (סקירה, משתמשים, רישיונות, אבטחה, מכשירים, אישור לעובדים, דוחות, סנכרון ופרטים). Синхронизация, отключение и «עדכון הרשאות» — отдельно у каждого.
- Своё имя аккаунта в портале (карандаш на карточке, `PUT /m365/tenants/{id}/label`, аудит `M365_TENANT_RENAME`); оно показывается в отчётах, оповещениях и списках: «Компания (имя)».
- Миграция `w1y3a5c7e9g1`: `m365_tenants.company_id` больше не уникален (уникальна пара компания + тенант), колонка `label`. Подключение другого тенанта к той же компании больше не удаляет прежний. Тенант по-прежнему принадлежит одной компании.
- API: `/m365/tenants` и `/tenants/by-company/{id}` добавляют `tenants[]` (все аккаунты), `tenant` остаётся первым. Автозаполнение «בית», плитка Microsoft 365 в «בית» и сверка лицензий с C-Data берут данные **со всех** настоящих аккаунтов компании (домены, администраторы и пользователи объединяются, лицензии SKU суммируются, строки по аккаунтам помечены именем, продление — ближайшее); слияние с AD учитывает пользователей всех аккаунтов.
- Справка: `microsoft/m365-connect`, `microsoft/m365-company-tab`.

### Косметика интерфейса по результатам проверки Hallmark (2026-10-30)
- Эмодзи в тексте и иконках заменены: «➕», «⚠️», «🔑», «📋», «🏢» убраны из подписей; «💡» (отчёт по доменам), «📎» (шаблоны писем), «🔒» (Acronis) — иконки MUI; «🧪» в таблицах WhatsApp — «(סימולציה)». Эмодзи в логе Mail2Priority не тронуты: по ним раскрашивается лог.
- `transition: all` заменён списком свойств (`index.css`, `styles/animations.css`); у обычных `<button>` фон тёмнее (контраст 4.5:1+), токен `--color-primary-darker`.
- У `<canvas>` редактора скриншота — `aria-label`.

### «ספריית מסמכים» и письма сотрудникам с шаблонами (просьба владельца 2026-10-27, пункты 3–5)
- **«ספריית מסמכים» — в меню пользователя**, а не в верхней полосе; пункт виден только тем, у кого есть право `documents` (и включён модуль).
- **Новый модуль «ספריית מסמכים»** (`/documents`, право `documents`, переключатель в «מודולים ואינטגרציות», `docs/DOCUMENTS.md`): справа дерево папок и документов (тот же сайдбар, что в «מאגר מידע»), слева содержимое с редактированием. Загрузка файлов (кнопка, «ייבוא» в меню, перетаскивание): Word / PDF / Excel / txt / html → редактируемый текст (как импорт статей), оригинал сохраняется; картинки → документ с картинкой; прочее — только файл. По решению владельца **всё редактируется в портале**; в письмо уходит оригинал (пока текст не правили) или **PDF из текущего текста**; оригинал всегда можно скачать, «החלפת קובץ». Миграция `u0w2y4a6c8e0`, аудит `DOC_*`.
- **«שליחת מייל» на странице «עובדים»**: отмеченным сотрудникам — тема и текст с полями `{name}`, `{mail}`, `{password}`, `{phone}`… (+ собственные поля компании), подставляются из данных каждого; вложения из библиотеки и с компьютера; предпросмотр по получателям (пароль замаскирован), пропуск без e-mail / дублей / без пароля, результат по каждому. Только через системный SMTP (`system_mail.USAGE`), запись в историю сотрудника (без пароля) и аудит `EMPLOYEE_MAIL_SEND`. `{password}` — только при `portfolio.employee_passwords` (чтение). Права `portfolio.employee_mail`, `portfolio.employee_mail_templates`; `docs/EMPLOYEE_MAIL.md`.
- **Шаблоны писем**: создание, сохранение (с файлами), обновление, удаление прямо в окне. Создан шаблон «מייל קבלת פנים — פרטי כניסה לאתר השירות» с текстом владельца (миграция `v1x3z5b7d9f1`); руководства для вложения нужно загрузить в библиотеку и прикрепить к шаблону.
- Тесты: `test_documents.py`, `test_employee_mail.py`; e2e `documents` (10/10), `employee-mail` (13/13, без реальной отправки). Справка: статьи `knowledge/documents-library`, `employees/send-mail`, права и модули обновлены.

### Фаерволы: своё имя FortiGate и команды в окне «טוקן» (просьба владельца 2026-10-27, пункты 1–2)
- **Своё имя FortiGate.** Карандаш «שינוי שם» на карточке устройства (`PUT /firewall/devices/{id}/alias`, право `firewall.settings` / `portfolio.firewall` запись, аудит `FW_DEVICE_RENAME`). Имя показывается везде (список, карточки, письма-оповещения, колокольчик, имя файла копии, поиск); сообщённый устройством hostname сохраняется («מדווח כ-…») и продолжает обновляться; пустое имя = вернуться к нему. `fw_devices.alias`, миграция `t9v1x3z5b7d9`, `FwDevice.name`.
- **Команды в окне «טוקן»** (`GET /firewall/commands`): `diagnose automation test cloudapps-daily`, `…-change` и блок удаления — по одной в окне с кнопкой копирования, доступны всегда (токен не нужен); для VDOM в `config global`.
- Тест `test_device_alias_and_token_window_commands`; статьи `firewall/devices` и `firewall/connect` обновлены.

## [2.26.0] - 2026-10-24

Выпуск: «מרכז הידע» (108 статей), модуль C-Data (лицензии Microsoft), несколько групп у пользователя, профиль, «שכחתי סיסמה». Миграции: `p5r7t9v1x3z5`, `q6s8u0w2y4a6`, `r7t9v1x3z5b7`, `s8u0w2y4a6c8` (выполняются при деплое: `alembic upgrade head`). Новый модуль C-Data на production выключен, пока владелец не включит его в «ניהול» → «מודולים ואינטגרציות»; предохранитель записи по умолчанию выключен.

### «מרכז הידע» — база знаний по работе портала (просьба владельца 2026-10-23)
- **Отдельный портал помощи** `/help`: открывается из портала в новом окне кнопкой «?» в верхней полосе — сразу на статье экрана, на котором находится человек. Своя верхняя полоса с поиском, дерево разделов, главная с карточками разделов и «מתחילים כאן», страницы разделов и статей. В статье: оглавление, блок «מי יכול להשתמש» (права и модуль, с отметкой, есть ли они у читателя), «פתיחה בפורטל», печать / PDF, ссылка, предыдущая / следующая и похожие статьи. Фильтр «רק מה שזמין לי» скрывает статьи о выключенных модулях и о том, на что нет прав. Только для вошедших.
- **Поиск с учётом иврита** — по мере ввода и на отдельной странице: приставки ו/ה/ב/ל/מ/ש/כ, конечные буквы, синонимы и английские названия, переход прямо к разделу статьи с подсветкой, «אולי התכוונתם». <kbd>Ctrl</kbd>+<kbd>K</kbd> или <kbd>/</kbd> — к поиску.
- Статьи — Markdown в `frontend/src/help/articles/` (формат и стиль — `frontend/src/help/README.md`, проверка — `node scripts/help-check.mjs`). Новая зависимость `marked` 14.1.4.
- Статьи пишутся по разделам. Готово: «תחילת עבודה» (9: ברוכים הבאים, כניסה ו-Duo, המסך הראשי, הפעמון, החיפוש, הפרופיל, משוב, איך משתמשים במרכז הידע, מילון מונחים), «משתמשים, קבוצות והרשאות» (5, полный справочник прав — из каталога), «קריאות שירות וטפסים» (2), «ניהול המערכת» (13: סקירה, חברות, ייבוא חברות, דואר יוצא, תבניות מיילים ודוח גרסה, מודולים ואינטגרציות, חיבור Priority, גיבוי ושחזור, SSL, Duo, גישה מרחוק, אבחון מערכת, דיווחי המשוב), «Acronis» (6), «Microsoft 365 ו-AD» (6), «ScreenConnect» (4), «פיירוולים» (7), «מעקב דומיינים» (7, полный справочник находок — из кода), «מאגרי מידע» (7: מאגר החברה, עץ התיקיות, העורך, קבצים ודיאגרמות, ייבוא מסמכים, המאגר הפנימי, העברה לכללי / אישורי קריאה / סל מחזור), «תיק לקוח» (8: מבט כללי והלשוניות, דף הבית, תבניות, מילוי אוטומטי, פתקים, מפת רשת, דיאגרמה, נהלי עבודה), «עובדים וסנכרון עם Priority» (10: רשימה, שדות ותצוגות, הוספה ועריכה, ייבוא Excel, מקורות M365 / AD, סנכרון, שליחה ל-Priority, אתר הלקוחות, הסתרה ומחיקה, חברה ↔ לקוח), «בוטים» (9: Mail2Priority — סקירה, הגדרות, לוח בקרה ויומן וייבוא אנשי קשר; WhatsApp — סקירה, תהליך והודעות, חיבור לספק, פניות ויומן; בוט טכנאים — סקירה והגדרות), «שאלות נפוצות ופתרון בעיות» (2), «C-Data — רישיונות Microsoft» (13: обзор, предохранитель и права, клиенты, подписки, все 31 операция, покупка, счета / прайс / отчёты, администрирование, история изменений, журнал действий, уведомления и свободные лицензии, вкладка «רישיונות», настройки). E2E `frontend/e2e/help.e2e.cjs` (13 проверок: главная, поиск, контекст `?from=`, все 108 статей открываются). Сверка текстов: все названия прав и надписи «…» в статьях сверены с каталогом прав и исходниками интерфейса (исправлены названия прав C-Data / פיירוולים, подписи настроек синхронизации Priority, удаления и пароля сайта клиентов).
- Исправлено: в окне «יומן ביקורת» после очистки в слове «רשומות» была кириллическая буква.
- Исправлено: в окне резервного копирования в слове «נתיב» была кириллическая буква; на странице «דיווחים והצעות» было написано, что без системного SMTP письма уйдут через SMTP модуля доменов (этот запасной путь давно убран); в окнах «אימות דו-שלבי» и настроек Duo — что выключить 2FA может только Creator (может и обладатель `users.mfa`).

### C-Data — состав лицензий, полный журнал действий, понятный «קריאה בלבד» (просьбы владельца 2026-10-23)
- **Состав лицензии при наведении.** При наведении на название продукта показывается, что в него входит. Работает везде, где выводится продукт: «מנויים», окна подписки и клиента, «סקירה», «רישיונות» в «תיק לקוח», «מחירון», «רכישה», «שינויים».
  - Сначала — главные части на иврите (Office, Exchange 50GB, Teams, OneDrive 1TB, Intune, Entra ID P1, Defender…), затем — остальные сервисы под названиями Microsoft.
  - Источник — публичный список Microsoft «Product names and service plan identifiers for licensing» (`services/cdata/plans.py`): C-Data отдаёт по продукту только одну строку описания. Список скачивается с download.microsoft.com вместе с синхронизацией прайса (раз в неделю, только https и хосты Microsoft, до 10 МБ; сломанный список не заменяет прежний).
  - Найдены все 25 продуктов наших подписок: по имени без «(NCE)», без хвостов «(Non-Profit Pricing)» / «Legacy», плюс соответствия для Copilot, Intune Plan 1 и Teams Premium. У Azure Plan и tenant'а — пояснение вместо списка.
  - `GET /cdata/plans`.
- **«יומן פעולות» → «כל הפעולות במודול»** (`cdata_activity`, `services/cdata/activity.py`, миграция `s8u0w2y4a6c8`). Пишется всё, что сделано в модуле, и кем:
  - каждый запрос к модулю (общая зависимость роутера): кто, когда, с какого IP, что (подпись на иврите для каждого маршрута), над чем (подписка / клиент / компания по имени), подробности (сводка операции, причина, имя отчёта, «включено / выключено»…), результат (в том числе отказ из-за прав, выключенного предохранителя или лимита) и длительность;
  - что система сделала сама: синхронизации (кто запустил), письма с оповещениями, письмо о каждой операции; включение и выключение модуля и вкладки «רישיונות» в «מודולים ואינטגרציות»;
  - не пишется: опрос хода синхронизации и подсказки о составе продукта; один и тот же экран, открытый тем же человеком в течение минуты, пишется один раз; тела запросов и пароли — никогда;
  - фильтры по виду, человеку, тексту, периоду и «נדחו / נכשלו»;
  - видят те, у кого есть `cdata.settings`; прежний список изменений, отправленных в C-Data, остался рядом — «שינויים שנשלחו ל-C-Data»;
  - срок хранения — настройка «יומן פעולות (ימים)», по умолчанию 365; старые записи чистятся раз в день.
- **«קריאה בלבד»** — подсказка объясняет, что это значит (предохранитель выключен: всё видно, изменения в C-Data не уходят) и как включить. Creator по щелчку попадает прямо на «מתג בטיחות» (`/admin/modules/cdata?tab=writes`). Страница модуля в «מודולים ואינטגרציות» теперь открывает вкладку по `?tab=<key>`.

### C-Data — история изменений в аккаунте и неиспользуемые лицензии (просьба владельца 2026-10-23 «улучши модуль»)
- **Новая вкладка «שינויים»** (`cdata_changes`, `services/cdata/changes.py`). Каждая синхронизация и каждое обновление после операции сравнивают аккаунт с копией портала и записывают, что изменилось:
  - подписка: количество, состояние, действие в конце срока, тип оплаты, продукт, плановое окончание, настройки продления, поставка, конец срока (продление), наша цена и цена закупки (от полуцента — цена закупки C-Data «плавает» в 4-м знаке);
  - клиент: имя, ח.פ, домены, e-mail, город, состояние, кредитный лимит;
  - новые, пропавшие и вернувшиеся подписки и клиенты.
- **Источник каждого изменения:** «מהפורטל» (его объясняет выполненная операция портала), «אוטומטי» (продление, цены, поставка, окончание непродлеваемой подписки) или **«לא מהפורטל»** — решение человека, которого нет в журнале портала (сделано на сайте C-Data или другим пользователем API).
- **Изменения «לא מהפורטל»:**
  - сразу после синхронизации уходят письмом (даже при выключенном ежедневном письме), попадают в колокольчик, в «סקירה» и в счётчик на вкладке;
  - висят, пока человек не отметит «נבדק» с необязательной заметкой (`POST /cdata/changes/review`, права orders / customers / admin / settings на запись, аудит `CDATA_CHANGE_REVIEW`);
  - в письме — совет проверить, кто входил в аккаунт, и сменить пароль.
- Первое чтение пустой копии — точка отсчёта: ничего не записывается.
- **История в карточках:** у подписки и у клиента в боковых панелях есть раздел «היסטוריית שינויים».
- **Неиспользуемые лицензии** (`reconcile.unused_all`, `GET /cdata/unused`) — купленные в C-Data и не назначенные в Microsoft 365, по всем связанным компаниям с подключённым M365:
  - на «סקירה» — панель «רישיונות פנויים»: сколько можно снять, сколько это стоит клиенту в месяц и когда можно уменьшить (в окне отмены — сразу с возвратом, иначе при ежемесячном или годовом продлении через «הגדרות חידוש»);
  - в «תיק לקוח» → «רישיונות» — колонка «חיסכון אפשרי»;
  - новое оповещение «רישיונות פנויים»; повторяется, когда меняется число.
- **Настройки оповещений:** «שינויים שלא נעשו מהפורטל» и «רישיונות פנויים», оба по умолчанию включены.
- Миграция `r7t9v1x3z5b7`.
- **Проверено на dev:** одна реальная синхронизация (только чтение, 0 записей) — 0 изменений «לא מהפורטל». Шум цены закупки (17 записей по 0.0001) убран порогом, шумовые записи удалены.

### C-Data — лицензии Microsoft, новый модуль (просьба владельца 2026-10-22, `docs/cdata/README.md`)
- **Всё, что даёт API C-Data, — в портале.** Новая страница «C-Data» (`/cdata`): «סקירה», «לקוחות», «מנויים», «רכישה», «חשבוניות», «מחירון», «דוחות», «ניהול המשווק», «יומן פעולות». У каждой кнопки, поля и колонки — подсказка при наведении.
- **Чтение** в копию портала (Celery, интервалы в настройках): клиенты, подписки (количество, срок NCE, окно отмены, защита цены, цены), счета (закрытые месяцы, черновик, история), кредиты, цены маркетплейсов, отчёты, роли. Живое чтение по кнопке: действия подписки, продление, апгрейд, special deal, пользователи и отделы клиента, что можно купить, формы C-Data.
- **Изменения — 31 операция** (покупка, количество, продление / окончание, апгрейд, отмена, действия продукта, клиенты / отделы / пользователи магазина, кредит, special deal, маркетплейсы и цены, роли, реселлер) — **только** через одно окно подтверждения:
  - предохранитель «מתג בטיחות» (по умолчанию выключен, включает только Creator вводом «מאשר»);
  - отдельное право на каждую группу операций, причина, предпросмотр с ценой и предупреждениями, галочка или ввод точного имени для необратимого;
  - не больше 30 изменений в час на пользователя; журнал операций, аудит и письмо о каждой.
- **Безопасность:** клиент к C-Data пропускает только методы из списков, запись — только с разрешением от операции; пароль API хранится зашифрованным; пароли, коды проверки и банковские данные из C-Data не хранятся и не показываются; журнал вызовов без тел.
- **Клиент C-Data ↔ компания портала** — один к одному, связывает человек (портал подсказывает по tenant Microsoft 365, домену и имени).
- **«תיק לקוח» → «רישיונות»:** подписки, счета, оповещения и сверка «куплено в C-Data ↔ в tenant ↔ назначено пользователям» с Microsoft 365. Подписка C-Data находится в tenant'е по продукту и дню покупки (проверено на реальных клиентах: id подписок Microsoft и C-Data не совпадают, а дата покупки совпала во всех 11 парах), иначе по продукту и количеству; видно, по какому признаку. Синхронизация M365 теперь сохраняет и `commerceSubscriptionId`.
- **Оповещения** в колокольчике и ежедневным письмом: продление NCE (по умолчанию за 30 и 7 дней; помесячные — по настройке), окно отмены, неудачная поставка, кредит, конец защиты цены.
- Настройки — «ניהול» → «מודולים ואינטגרציות» → C-Data: подключение и проверка, интервалы синхронизации, оповещения, предохранитель, журнал вызовов.
- Права: `cdata.view`, `cdata.orders`, `cdata.customers`, `cdata.admin`, `cdata.settings`, `portfolio.licenses`. Миграция `q6s8u0w2y4a6`.
- На dev подключено только на чтение (предохранитель выключен). Первая синхронизация: 87 клиентов, 236 подписок, ни одного метода записи.
- **Исправлено по ходу:** первая версия теста C-Data при очистке стирала копию C-Data сервера (на dev — сохранённое подключение и синхронизированные данные; в самом C-Data ничего не менялось). Теперь тест откладывает таблицы `cdata_*` и возвращает их как были; копия dev пересинхронизирована.
- Проверки до отправки: закрыть можно только аккаунт того вида, который указан (пользователь / отдел проверяются чтением из C-Data), имя для подтверждения берётся из C-Data или копии портала, а не из запроса; кредитный лимит — только клиенту из копии; удаление маркетплейса — только существующего. Отчёты запускаются и выгружаются только из списка C-Data, параметры выгрузок проверяются, выгрузка отчёта пишется в аудит.
- Исправлено: состояние ScreenConnect на карточке модуля падало, если полный список ещё ни разу не читался (сравнение пустой даты).

### C-Data (Marketplace лицензий Microsoft) — анализ API (2026-10-22)
- Новый документ `docs/cdata/API_REPORT.md`:
  - все 73 метода «Marketplace Simple API» (что отправить и что получить);
  - что есть в нашем аккаунте;
  - что можно построить в портале — этап 1 только чтение, этап 2 изменения;
  - риски.
- Проверено на живом аккаунте только методами чтения; в C-Data ничего не изменено. Кода пока нет.

### Пользователи, группы и вход (просьба владельца 2026-10-22)
- **Несколько групп безопасности у пользователя.** Права — самые высокие из всех его групп; Creator — если хоть одна группа Creator. В «משתמשים» выбор нескольких групп (первая — основная), в списке видны все. Защита от повышения прав действует для каждой группы. Миграция `p5r7t9v1x3z5`.
- **Редактор групп.** Категории (חברות, תיק לקוח, קריאות שירות…) свёрнуты и раскрываются щелчком; поиск по правам.
- **Профиль пользователя.** Фото (загрузка) или один из 30 значков — смешных, серьёзных и деловых; телефон, город, адрес, пол. «הפרופיל שלי» в меню шапки, картинка в шапке и в списке пользователей.
- **«שכחתי סיסמה» на входе.** Администраторам уходит письмо, что пользователь забыл пароль, со ссылкой на «משתמשים». Получатели — в «ניהול» → «דואר יוצא»; если их нет — вся группа Creator. Ответ на экране одинаковый для любых данных, чтобы нельзя было узнать, есть ли такой пользователь; не чаще раза в 15 минут на пользователя.
- **«דיווחים והצעות» → «נמעני המייל»:** выбор нескольких пользователей портала с автоподбором (и любых адресов).
- **Тесты:** `tests/test_users_groups_profile.py`; e2e `users-profile.e2e.cjs` 12/12, admin 32/32.

### Исправления 2026-10-22 (вечер)
- **Редактор статей — выбор цвета текста и фона.** Образцы палитры показывались одинаковыми синими полосками, и выбрать цвет было нельзя: глобальный стиль кнопок из `index.css` перекрашивал их. Теперь каждый образец своего цвета, щелчок красит выделенный текст. Та же причина исправлена в ссылке на консоль Acronis (клиент на нескольких серверах).
- **Импорт PDF из PowerPoint (слайды).** Файл «תיק אתר» приходил одной сплошной рамкой без картинок. Теперь:
  - белый фон слайда не считается таблицей;
  - заголовки, абзацы, фото устройств и таблица Wi-Fi на своих местах;
  - план этажа с подписями, стрелками и метками — одной картинкой;
  - логотип и полоса шапки — один раз, колонтитул с контактами убран.
- **Тесты:** `test_kb_import.py` — синтетические слайды и файл клиента (приватный, не в git); e2e editor 45/45 (палитра), acronis 27/27.

## [2.25.0] - 2026-10-22

### Задания владельца 2026-10-22 (вторая часть)
- **«עובדים» — «גישה לאתר» для нескольких.** В панели отмеченных кнопка «גישה לאתר» → «לתת גישה» / «להסיר גישה». Запись в Priority идёт по одному сотруднику; у кого уже так или кто ещё не в Priority — без вызова Priority. Итог показывается в уведомлении.
- **«מקור» — новые значки Excel, Priority и Microsoft 365** по картинкам владельца.
- **«עובדים» — строка «הכל / פעילים / לא פעילים» и поиск одного размера**, как на странице WhatsApp (13 px, высота 32 px); та же настройка применена и на WhatsApp.
- **«נהלי החברה» в базе знаний удалены полностью.** Блок, значки, плашка, строка на «בית», право `portfolio.procedures`. Статьи остались обычными статьями (миграция `n3p5r7t9v1x3`).
- **Вкладка «נהלי עבודה» немного выделена** — мягкий красноватый фон и значок.
- **Домены со страниц «בית» сами добавляются в «מעקב דומיינים».**
  - Откуда: поля с «דומיין» в названии (вручную или из M365 / AD) и поле сайта. Добавляются как регистрируемые домены, с привязкой к компании и сканированием; раз в час и сразу после сохранения «בית».
  - Не добавляются: имена без интернет-суффикса и всё из нового списка «לא להוסיף אוטומטית» («ניהול» → «מעקב דומיינים» → «הוספה מדפי הבית»); по умолчанию там `onmicrosoft.com`, `.localhost`, `.inc`, `.local`. Удалённый из мониторинга такой домен сам попадает в список и не возвращается.
  - О добавленных сообщает колокольчик.
  - Миграция `o4q6s8u0w2y4`.
- **Тесты:**
  - `test_domains.py::test_home_page_domains_join_the_monitoring`;
  - массовая «גישה לאתר» в `test_priority_sync.py`;
  - `test_kb_procedures.py` и `e2e/kb-procedures.e2e.cjs` удалены вместе с функцией;
  - e2e: employees 26/26, work-procedures 11/11, kb-sidebar 29/29, company-home 19/19, domains 28/28, modules 23/23.

## [2.24.1] - 2026-10-22

### Редактор диаграмм через Cloudflare — исправление найти и автоматизировать (владелец 2026-10-22)
- **Почему не нашлось.** Кнопка «תיקון עורך הדיאגרמות» из 2.24.0 показывалась только при настройке Cloudflare мастером, а production (как и dev) настроен вручную.
- **Новый блок «עורך הדיאגרמות דרך Cloudflare»** вверху обеих вкладок «גישה מרחוק» — «אשף ההגדרה» и «הגדרות מתקדמות»:
  - живая проверка снаружи (зелёный «תקין» / красный «העורך נפתח לבן דרך Cloudflare»), «בדיקה»;
  - «תיקון» — с сохранённым токеном Cloudflare, или токен вставляется один раз (права `Access: Apps and Policies · Edit` и `Zone · Zone · Read`; хранится зашифрованным, не показывается), аккаунт портал находит сам;
  - работает и для ручной настройки; в Cloudflare создаётся только `<адрес>/drawio` с Bypass.
- **Автоматически.**
  - Раз в час (Celery `remote_access_editor_check`) портал проверяет `/drawio` и, если заблокировано, а токен сохранён, исправляет сам.
  - Если у кого-то редактор не загрузился за 20 секунд, проверка запускается сразу.
  - Результат последней проверки виден в блоке.
- **Тесты:** `test_remote_access.py::test_editor_path_hand_made_setup_and_auto`; e2e modules 22/22 (блок на странице «גישה מרחוק»).

## [2.24.0] - 2026-10-22

### Задания владельца 2026-10-22
- **«דיאגרמה» через Cloudflare — белый экран (баг production).**
  - Причина: редактор draw.io работает в изолированном iframe, его файлы `/drawio/…` загружались без cookie Cloudflare Access (`SameSite=Lax`), Access перенаправлял их на вход.
  - Мастер «גישה מרחוק» теперь создаёт приложение Access `<host>/drawio` с Bypass в обоих маршрутах: там только статические файлы draw.io, данные портала по-прежнему за входом.
  - Для уже настроенного Cloudflare — предупреждение с кнопкой «תיקון עורך הדיאגרמות» (добавляет только этот путь).
  - Проверка снаружи проверяет `/drawio`; сам редактор через 20 с без ответа объясняет причину вместо белого экрана.
  - При ручной настройке Cloudflare путь нужно добавить вручную (инструкция в разделе).
- **Файрвол — токен на карточке.**
  - Строки токенов над карточками убраны.
  - На карточке каждого FortiGate видно, через какое подключение он работает и начало его токена; кнопка «טוקן» открывает окно с данными токена и действиями (новый токен, отмена / удаление подключения).
  - Подключения, ещё не приславшие отчёт, — отдельные пунктирные карточки.
  - Новый токен вместо действующего — только после красного предупреждения (старый перестанет работать сразу, какие FortiGate замолчат до вставки нового блока) и галочки «הבנתי».
- **Файрвол — «לא מדווח» объясняет почему.** Щелчок открывает окно с причинами:
  - отклонённые push со старым или чужим токеном (сколько, когда, IP, начало присланного и текущего токена, кто заменил токен);
  - токен заменён после последнего отчёта;
  - нет токена, модуль выключен;
  - push пришёл, но не принят;
  - приходят только события;
  - адрес портала изменился;
  - ничего не приходило — что проверить.

  Отклонённые push теперь запоминаются в `fw_push_rejects` (миграция `m2o4q6s8u0w2`): без содержимого и токена, с ограничениями объёма; ответ FortiGate прежний. Отказы до этой версии не записывались — для них проверка опирается на время замены токена.
- **Письмо-оповещение «לא מדווח» с причиной.** В письме под пунктом — те же причины, что в окне портала (старый или чужой токен, сколько отказов и когда, кто заменил токен и т. д.), и ссылка «פתיחה בפורטל». Если причин нет — сказано, что от FortiGate вообще ничего не приходило. Тестовое письмо из настроек делает то же.
- **Тесты:**
  - `test_firewall.py::test_not_reporting_says_why`, причины в письме — `test_firewall_alerts_evaluate_and_dedupe`;
  - `test_remote_access.py` (путь `/drawio`, кнопка, проверка снаружи);
  - e2e firewall 23/23 (токен на карточке, предупреждение, отказ старого токена, «לא מדווח» → причина), diagram 21/21, modules 21/21.

## [2.23.1] - 2026-10-22

### ScreenConnect: синхронизация только вручную и кнопка на странице (просьба владельца 2026-10-22)
- **Настройки:** «רשימה מלאה כל» и «שינויים כל» принимают 0 — сам портал тогда не читает. Полная рамка: 0 или 15–1440 и 0–120.
  - Оба 0 — только «סנכרון עכשיו»; карточка модуля пишет «הסנכרון רק ידני», настройки показывают подсказку.
  - Только полный 0 — изменения идут от последнего ручного синхрона.
- **Страница «מחשבים — ScreenConnect»:** в шапке кнопка «סנכרון עכשיו» (право `screenconnect.settings:write`). Она ждёт конца синхронизации, обновляет таблицу и сообщает результат.
- **Тесты:** `test_screenconnect.py` (расписание с 0, отказ 1–14 минут), e2e screenconnect 30/30.

## [2.23.0] - 2026-10-22

### Задания владельца 2026-10-21
- **«נהלי עבודה» — новая вкладка «תיק לקוח»** между «בית» и «עובדים» (`docs/WORK_PROCEDURES.md`).
  - Три колонки справа налево: «נהלים קריטיים» (красная, справа), «נהלים חשובים» (жёлтая), «נהלים נוספים» (зелёная, слева; 2026-10-22 по просьбе владельца поменяны местами); в колонке — заголовки.
  - Процедура открывается на тёмном фоне во весь экран, как в галерее (стрелки листают все, Esc закрывает).
  - «הוספת נוהל» — редактор статей с «בקשת אישור: לקרוא, להבין ולאשר» (выбор пользователей, срок, письма, напоминания) и необязательным тестом — как в «מאגר מידע פנימי».
  - Перетаскивание внутри колонки и между колонками; колокольчик «נהלי עבודה לקריאה ואישור».
  - Новое право `portfolio.work_procedures` (none / read / write) в «קבוצות והרשאות». Миграция `l1n3p5r7t9v1` выдала его группам с уровнем их `portfolio.kb`.
  - «נהלי החברה» в базе знаний остаются отдельно.
- **Импорт в базу знаний — целые папки.** Папку можно перетащить в диалог или на боковую панель, либо выбрать кнопкой «בחירת תיקייה»; она приносит все файлы на всех уровнях. Портал спрашивает: «לשמור את מבנה התיקיות» (A → B, C, D с файлами на своих местах; существующая папка с тем же именем используется заново) или «רק הקבצים». До 500 файлов за раз.
- **«בית» — перетаскивание.** Поля, контакты и сами разделы перетаскиваются за ручку ⠿ (стрелки остались); так же в редакторе шаблонов.
- **ScreenConnect — «250 на странице» не работал.** Бесплатная MUI DataGrid не позволяет больше 100 строк на странице и выбрасывала ошибку. Теперь варианты 25 / 50 / 100.
- **«עובדים» — поиск** перенесён в строку «הכל / פעילים / לא פעילים».
- **Привязки один к одному, менять — только после отмены:**
  - Acronis (клиент ↔ компания);
  - ScreenConnect (группа ↔ компания);
  - домены (домен → одна компания; у компании может быть много доменов);
  - Priority (клиент ↔ компания; убран перенос клиента к другой компании в один шаг в мастере, на «דף הבית» и в `relink`).

  Сервер отвечает 409 с объяснением; в интерфейсах вместо замены — «ביטול השיוך», занятые варианты недоступны. Старые двойные привязки не исправляются сами: на dev — один клиент Acronis у двух компаний.
- **Тесты:**
  - `test_work_procedures.py`;
  - проверки «один к одному» в `test_acronis_billing.py`, `test_screenconnect.py`, `test_domains.py`, `test_priority_sync.py`;
  - e2e `work-procedures.e2e.cjs` (11 проверок, включая импорт папки);
  - e2e company-home 19/19, screenconnect 28/28, employees 26/26, kb-sidebar 29/29.

## [2.22.0] - 2026-10-20

**Миграции:** `j8l0n2p4r6t8`, `k9m1o3q5s7u9` (`alembic upgrade head` при деплое). Помощник nginx не менялся.

**После выкатки:**
- первая синхронизация может показать много «הצעות קישור»: раньше такие совпадения привязывались сами, теперь их решает человек;
- у сотрудников, у которых значения расходились с Priority ещё до связи, появится «סתירה»;
- на production выключено «עובד בלי איש קשר → איש קשר חדש ב-Priority»: такие сотрудники будут помечены «לא יישלח» с этой причиной — включите, если нужно создавать;
- права на новое: объединение / связь с контактом и приём людей из M365 / AD — `portfolio.employee_approve`, «סיסמה חדשה למסומנים» — `portfolio.employee_passwords`.

### Отправка в Priority: второе нажатие во время отправки (найдено владельцем на dev 2026-10-20)
- Две отправки подряд: первая записала пароли двух сотрудников в Priority, вторая уже ничего не нашла, и на экране осталось её «לא נשלח דבר ל-Priority».
- Теперь пока идёт отправка, кнопки отключены и показано «שולח ל-Priority…»; сервер не принимает вторую отправку той же компании, пока первая не закончилась (409 с объяснением, `priority_sync_tasks.push_start`); если всё уже в Priority — «הכול כבר מעודכן ב-Priority».
- Тест `test_priority_sync.py::test_a_second_push_while_one_runs_is_refused`.

### «עובדים» — доработки владельца 2026-10-20
- **Перевёрнутое «שם מלא» (фамилия, имя).** Причина в Priority: когда у контакта есть FIRSTNAME / LASTNAME, Priority сама хранит NAME как «фамилия имя» (портал создал «Avigail Engel», Priority сохранила «Engel Avigail»), а портал при следующем чтении копировал это себе.
  - Теперь NAME сравнивается без учёта порядка слов (`engine.canon`), а портал показывает «имя фамилия» (`engine.portal_name` / `contact_value`).
  - Уже перевёрнутые имена исправляются при следующем получении данных из Priority; Priority при этом ничего не пишется.
  - Сопоставление по имени тоже не зависит от порядка слов.
- **«סיסמה חדשה למסומנים».** Кнопка в панели выбранных: новый пароль для сайта клиентов каждому (по правилам), право `portfolio.employee_passwords`; затем предлагается сразу отправить в Priority (`POST …/employees/passwords`, пароли не возвращаются).
- **Импорт из Excel — только предложения.** Строка, похожая на существующего сотрудника, его не меняет: на шаге «בדיקה» есть «השוואה ובחירה» (то же сравнение, что при объединении — выбор значения в каждом поле, где данные есть с обеих сторон), «לאחד את כל ההשלמות», «לא אותו אדם — עובד נפרד», «לדלג». Строка без выбора ждёт как «הצעת קישור» (вид `import`, значения в `employee_link_suggestions.values`); «לא אותו אדם» добавляет её отдельным сотрудником. Режим импорта `suggest` (старое `update` — тот же).
- **История сотрудника.** Кнопка «היסטוריה» в строке: что изменилось, когда, кем и откуда (портал, Excel, M365, AD, Priority, объединение, отправка, ошибки, противоречия, скрытие / восстановление, пароль — без значения). Таблица `employee_history`, сервис `services/employee_history.py`, `GET …/employees/{id}/history`.
- **Отправка в Priority — в Celery** (`priority_sync_push`). API ставит задачу и ждёт до 20 секунд; если задача не успела, страница опрашивает `GET …/employees/proposals/push/{job}`. Блокировка компании прежняя.
- **Иконки.** «מקור» — значок источника (подсказка с названием), отметки «ממתין לאישור» / «אושר» — значками. «מצב מול Priority» — значок состояния (подсказка: что и почему; щелчок по противоречию / предложению открывает выбор).
- Пароль, отправленный без других изменений, считается обновлением в ответе отправки (раньше «ללא שינוי»).
- **Миграция** `k9m1o3q5s7u9` (`employee_history`, `employee_link_suggestions.values`).
- **Тесты:**
  - `test_priority_sync.py::test_name_order_bulk_passwords_history_and_push_job`;
  - импорт в `test_employees.py` (предложение, выбор на шаге проверки, история);
  - `conftest.py` выполняет задачу отправки в цикле тестов;
  - e2e «עובדים» — 26 проверок.

### «עובדים» ↔ Priority / Microsoft 365 / AD / Excel — переработка по аудиту (решения владельца 2026-10-19)
Разбор и таблица «что сделано» — `docs/EMPLOYEES_SYNC_AUDIT.md` §9; правила — `docs/PRIORITY_SYNC.md` «Правила с 2026-10-19».

**Связь и объединение людей**
- **Никто не связывается и не объединяется сам.** Совпадение по e-mail → телефону → имени — одно правило для Priority, M365, AD и Excel (`services/employee_match.py`) — только «הצעת קישור».
- **«הצעות קישור» на «עובדים»:**
  - кнопка в баннере, колокольчик со ссылкой `?suggestions=1`, строки на вкладках M365 / AD;
  - сравнение: каждое поле со значениями сторон, состояния «זהה» / «יושלם» / «בחירה» и объяснение;
  - затем «איחוד» с выбором или «לא אותו אדם» — пара больше не предлагается, а контакт Priority становится отдельным сотрудником.
- **Связь** — только по ключу контакта или номеру контакта Priority (`PHONE`: переименованный контакт остаётся связан), по id M365 / AD и по GUID AD↔M365.
- **«איחוד» выбранных сотрудников** (2 и больше): пустые поля дополняют друг друга, спорные выбирает человек.
  - Значение, выбранное против Priority, ждёт «שליחה ל-Priority».
  - Значение M365 / AD, которое не выбрали, этот источник больше не приносит (`employees.decisions`).
  - Объединить два разных контакта Priority нельзя — с объяснением.

**Чтение из Priority и противоречия**
- Неотправленное больше никогда не заменяется — и расписанием, и кнопкой «קבלת נתונים מ-Priority» (бывш. «סנכרן עכשיו מ-Priority»; `overwrite` / `lost` удалены).
- Если Priority изменила то же поле, или значения расходились до связи, в строке появляется «סתירה» с объяснением. Человек выбирает: «להשאיר את הפורטל» (уйдёт в Priority) или «להשאיר את Priority» — через `POST …/employees/{id}/resolve`.

**Отправка в Priority**
- **Один источник правды** — `employee_identity.outbox`: что уходит и почему не уйдёт (`blocked`). Колонка «מצב מול Priority» показывает одно состояние на строку: מסונכרן / ממתין לשליחה / לא יישלח (почему) / סתירה / הצעת קישור / שגיאה / עוד לא ב-Priority. Модуль выключен = компания без Priority.
- **При «שליחה ל-Priority»** уходит ровно `outbox`:
  - сотрудник без пароля получает созданный пароль;
  - похожий контакт → «הצעת קישור» вместо создания;
  - значение, которое Priority не знает (например «קוד תפקיד V»), исключается, остальное записывается, а значение помечается «Priority סירבה לערך»;
  - последняя ошибка видна в строке.
- **Блокировка.** Каждый запуск, который пишет, держит Redis-блокировку компании: двойное нажатие не создаёт два контакта.
- **«קוד תפקיד»** при любой записи становится `VIP`.

**Удаление, M365 / AD, импорт**
- **Удаление = скрытие навсегда** («מוסתרים»): ни M365, ни AD, ни Priority, ни Excel не возвращают человека. Есть восстановление и «מחיקה לצמיתות». Ожидание удаления в Priority тоже заканчивается скрытием.
- **M365 и AD** — одна функция `services/employee_sources.apply`. Старые пары M365+AD объединяются сами только по GUID; по e-mail — предложение. AD `auto_deactivate` теперь как в M365: Celery `priority_auto_deactivate` после полного пуша.
- **Импорт Excel:** e-mail → телефон → имя; по каждой найденной строке видно, с кем совпала и что изменится (поле за полем). Скрытых файл не возвращает.
- **Форма** предупреждает о длине значения больше, чем хранит Priority.

**Настройки, вкладки, журналы**
- **Настройки:** убраны общее «כיוון» и «конфликт»; разделы «קבלה מ-Priority» / «שליחה ל-Priority» и блок «נכתב מיד בלחיצה»; «איש קשר חדש» — для всех источников.
- **Вкладки одобрения M365 / AD:** один API (`/m365/priority/*` и `services/m365/priority_push.py` удалены); читают нашу копию контактов (≤ 30 мин) и кнопку «רענון מ-Priority». Третий экран одобрения в полосе «עובדים» убран.
- **Журналы запусков** чистятся: 90 дней; строки пробных запусков — 2 дня; одобрения — 180 дней.

**Миграция, тесты, после выкатки**
- **Миграция** `j8l0n2p4r6t8`: `employees.hidden_at` / `hidden_by` / `hidden_reason` / `decisions`, `employee_link_suggestions`, `priority_sync_companies.contacts` / `contacts_at`.
- **Тесты:**
  - переписаны `test_priority_sync.py`, `test_m365.py`, `test_ad_sync.py`;
  - добавлены `test_employees.py::test_import_matches_by_mail_phone_name_and_shows_the_changes`;
  - `conftest.py` не даёт тестам ставить в очередь задачи, которые могут обратиться к Priority;
  - e2e «עובדים» — 22 проверки (объединение, «מוסתרים»).
- **После выкатки:**
  - первая синхронизация может показать много «הצעות קישור» — это бывшие автоматические привязки, теперь их решает человек;
  - у связанных сотрудников со значениями, которые расходятся с Priority ещё до связи, появятся «סתירה».

### Microsoft 365: подключение не завершалось при прямом входе (найдено агентом на production)
- **Причина.** В «כתובת הפורטל לחזרה מ-Microsoft» был записан полный Redirect URI (`…:4444/m365/consent`), а портал добавлял `/m365/consent` ещё раз. Microsoft возвращал на `/m365/consent/m365/consent`, открывалась общая страница M365, завершение (`connect/finish`) не вызывалось, и ошибки не было. Через туннель адрес был правильный — там подключение работало.
- **Исправление:**
  - настройка принимает только адрес портала `https://host[:port]`: вставленный полный путь `/m365/consent` обрезается, другой путь отклоняется с объяснением (`store.clean_redirect_base`);
  - для уже сохранённых значений портал никогда не удваивает `/m365/consent` (`store._with_consent`);
  - подсказка у поля: «רק כתובת הפורטל, בלי נתיב»;
  - ответ Microsoft, пришедший на другой адрес M365, всё равно открывает страницу завершения (`M365Page` → `/m365/consent`), а не теряется молча.
- Тест `test_m365.py::test_redirect_base_is_only_the_address_and_never_doubled`.

### «עובדים» → Priority: отправка говорит, что произошло на самом деле
- **Жалоба.** Сотрудники из Excel → «סנכרון כל השינויים ל-Priority»: «עודכן ב-Priority (15)», а в Priority ничего, кнопка продолжает гореть с 15.
- **Причина.** Сообщение показывало число выбранных (`counts.update || ids.length`), а не результат. Если движок контакт не создал (выключено «עובד בלי איש קשר → איש קשר חדש» / направление только из Priority / нет имени), строка молча получала `none`, а сотрудник оставался «новым».
- **Исправление:**
  - движок отмечает такую строку `skipped` с причиной (`engine.run`), `approval.execute` считает `skipped` / `none`, статус строки `skipped`;
  - сообщение на «עובדים» — по факту: созданы / обновлены / не активны / ошибки / «לא נשלחו» с первой причиной; «לא נשלח דבר ל-Priority», если ничего не сделано;
  - «новый» считается ожидающим, только пока настройки разрешают создать контакт (`employee_identity.mark_create_new`: список, `waiting`, `proposals/push`, колокольчик);
  - история отправок (`PriorityPush`) показывает «לא נשלח» вместо «שגיאה».
- Тест `test_priority_sync.py::test_excel_employees_push_says_what_really_happened`; в `test_m365.py` обновлены ожидаемые `counts`.

### Импорт из Excel: «קוד תפקיד» = VIP при любом значении
- Поле, связанное с колонкой Priority `POSITIONCODE`, — только отметка VIP: любой непустой текст в файле записывается как `VIP`, пустая ячейка остаётся пустой. Тест `test_employees.py::test_import_vip_column_is_only_the_mark`.

### Документация: аудит модуля «עובדים» и синхронизаций
- `docs/EMPLOYEES_SYNC_AUDIT.md` — полный разбор (по просьбе владельца): источники и потоки, сопоставление, правила, все настройки и права, противоречия, дубли, вероятные баги с местом в коде, предложения и план по этапам, вопросы к владельцу. Ссылка в PROJECT_STATE §5.19.

### «תיק לקוח»: имя клиента и на вкладке «בית»
- Имя клиента (и материнской компании) показывается слева от вкладок на всех вкладках, в том числе на «בית» — так же, как на остальных (по просьбе владельца).

## [2.21.1] - 2026-10-19

**Без миграций. Помощник nginx не менялся. После деплоя ничего делать не нужно.**

### «תיק לקוח»: имя клиента на вкладках, булавка списка; AD — правильный счётчик; возврат после входа и после подключения M365
- **Имя клиента на вкладках.** На всех вкладках «תיק לקוח», кроме «בית», слева от вкладок стоит имя клиента (и материнской компании). Длинный ряд вкладок прокручивается.
- **Булавка у списка компаний.** Список остаётся открытым при переходе по вкладкам и клиентам. Выбор запоминается в браузере.
- **Вкладка AD.** Показывала «52 ממתינים לאישור» у компании, где AD ещё не синхронизировали: считались люди, которых привёл Microsoft 365. Теперь считаются только пришедшие из AD (не одобренные, не на удалении).
- **Возврат после входа.** После входа (пароль, Duo, Cloudflare) портал возвращает на страницу, куда человек шёл, вместе с параметрами. Раньше всегда отправлял на главную. Поэтому, если при возврате от Microsoft сессия через Cloudflare закончилась, ответ Microsoft терялся молча, и M365 не подключался.
- **Подключение M365:**
  - после согласия у клиента портал возвращает туда, где подключение начали: «תיק לקוח» → Microsoft 365 клиента (или страница клиента в модуле);
  - если Microsoft подтвердил, а проверка не прошла, ошибка остаётся на экране (раньше — короткое сообщение, которое легко пропустить).
- Тест `test_ad_sync.py::test_ad_tab_counts_only_what_ad_brought`; e2e m365, company-home, admin, screenconnect, firewall — проходят.

## [2.21.0] - 2026-10-18

**Миграции `g5i7k9m1o3q5` (`sc_settings.link_template`), `h6j8l0n2p4r6` (названия и показ столбцов сайта клиентов), `i7k9m1o3q5s7` (столбец VIP по умолчанию). Помощник nginx не менялся.**

После деплоя:
- для входа через Cloudflare добавить в приложение Entra Redirect URI туннеля (виден в настройках Microsoft 365);
- скрипты AD / блоки FortiGate, созданные через Cloudflare, скачать заново;
- в «עובדים» отправить ожидающие изменения кнопками «סנכרון ... ל-Priority».

### «עובדים»: исправлено «Priority סירבה: HTTP 400: A record with the specified key was not found» при щелчке VIP / «גישה לאתר» / «משתמש ראשי»
- **Причина.** Контакт в Priority адресуется по NAME + FIRM. Портал хранил имя обрезанным, поэтому имя с пробелом в начале или в конце не находилось. Не находился и контакт, переименованный в Priority после последней синхронизации. Поэтому ошибка была не у всех.
- **Исправление.** Портал хранит точное имя и FIRM, как в Priority (`priority_key.addr`), и пишет по ним. Это относится к записям в один щелчок, к отправке «סנכרון ... ל-Priority» и к удалению.
- **Если Priority всё же не находит контакт** (например, его только что переименовали), портал один раз перечитывает контакты клиента и находит человека: по номеру контакта Priority, по почте, телефону или имени. Затем исправляет ссылку и повторяет запись.
- **Если человека нет совсем**, понятное сообщение: «איש הקשר לא נמצא ב-Priority … הריצו «סנכרן עכשיו מ-Priority»».
- Тест `test_priority_sync.py::test_one_click_write_finds_a_stale_contact_key`.

### «עובדים»: VIP, кнопки отправки без перезагрузки, изменения из M365 / AD сразу на странице
- **VIP в «קוד תפקיד».** Звезда в таблице.
  - Бледная — в Priority пусто, яркая (золотая) — VIP. Щелчок сразу пишет в Priority «VIP» или очищает поле.
  - Другой код, если он уже есть в Priority, показывается текстом и не перезаписывается.
  - Столбец по умолчанию у всех компаний (миграция `i7k9m1o3q5s7`).
- **Кнопки «סנכרון ... ל-Priority» появляются сразу:**
  - после создания пароля и любого изменения список перечитывается;
  - раз в минуту страница проверяет, не появились ли новые изменения (например, пришли из M365 / AD), и обновляется без перезагрузки.
- **M365 / AD у сотрудников, которые уже на «עובדים».** Изменение после автоматической синхронизации больше не ждёт одобрения на вкладке M365 / AD.
  - Оно сразу видно на странице: оранжевая точка у поля, «סטטוס לא נשלח» и т. п.
  - Ждёт кнопки «סנכרון ... ל-Priority».
  - В колокольчике появляется пункт «עובדים עודכנו מ-Microsoft 365 / Active Directory» по каждой компании со ссылкой на её «עובדים» (виден тем, у кого есть право на «עובדים»).
  - Новых людей, которых на странице ещё нет, по-прежнему одобряют на вкладке.
- Тест `test_priority_sync.py::test_vip_and_auto_changes_of_employees_on_the_page`; e2e employees 18/18, m365 29/29, admin 32/32.

### «עובדים» ↔ Priority: из Priority — синхронизация, в Priority — только по кнопкам; столбцы сайта клиентов; мастер компаний; предупреждение о файрволе хостинга
- **«סנכרן עכשיו מ-Priority» и «בדיקה» только читают Priority** (раньше «סנכרון עכשיו» писал и в Priority).
  - Данные Priority переносятся на страницу «עובדים».
  - Если в портале есть то, что ещё не отправлено (изменения в деталях, «סיסמה לאתר», созданная в портале, сменённый статус), портал сначала делает «בדיקה» и показывает окно «מידע שלא נשלח ל-Priority יוחלף» со списком: что именно и на что заменится. Только после подтверждения синхронизирует.
  - В «בדיקה» такие строки помечены «⚠ יוחלף».
- **Автоматическая синхронизация тоже только читает Priority** и не трогает неотправленное. Значение, которое было только в портале (новая связь, импорт), не стирается: оно становится изменением на отправку.
- **Две кнопки** — появляются, когда есть что отправить: «סנכרון כל השינויים ל-Priority (N)» и «סנכרון המסומנים ל-Priority (N)».
  - Отправляют новых сотрудников, изменения, одобренных из M365 / AD, пароли и статусы.
  - В строке сотрудника видно, что ждёт отправки: «N שינויים», «סיסמה לא נשלחה», «סטטוס לא נשלח».
  - «עדכון ב-Priority» везде переименовано в «סנכרון ל-Priority».
- **Столбцы «משתמש ראשי באתר הלקוחות» и «גישה לאתר הלקוחות»** (бывшие «איש קשר ראשי לשירות» / «איש קשר לאתר שירות») — в таблице по умолчанию.
  - «גישה לאתר הלקוחות» теперь работает как «משתמש ראשי»: щелчок по значку (глобус) сразу ставит или снимает галочку в Priority (`POST …/site-access`).
  - Миграция `h6j8l0n2p4r6` переименовывает поля, у которых осталось старое стандартное название (выбранное человеком не трогает), и включает их в таблицу.
- **Настройки синхронизации** объясняют новую модель. «כיוון» — что разрешено; «שדה שהשתנה בשני הצדדים» — правило при отправке; статус — из Priority в синхронизации, из портала — по кнопке; «לסמן «גישה לאתר הלקוחות»».
- **Мастер «חברות ↔ לקוחות ב-Priority», шаг 3.** Уже привязанные компании больше не выбираются и не синхронизируются заново — «בדיקה» и «החלה» только для привязанных / созданных сейчас (показано, сколько исключено). После «החלה» кнопка становится «סגירה» и закрывает окно.
- **Инструкции подключения AD и FortiGate.** Заметное красное предупреждение: обязательно добавить IP клиента в группу «Clients IP Address for portal» в файрволе хостинга. Оно стоит:
  - в мастере модулей;
  - в окне токена;
  - в «איך מחברים»;
  - в подсказках, когда ничего не пришло.
- Тест `test_priority_sync.py::test_pull_only_sync_warns_and_push_by_buttons`; e2e employees 18/18, m365, firewall, admin, modules — проходят.

### Гибридный вход: интеграции — только на прямой адрес, возврат из Microsoft 365 — через тот адрес, где работает администратор
- **Microsoft 365.** Администратор, работающий через Cloudflare, после входа в Microsoft 365 клиента возвращался на прямой адрес портала, а он ему закрыт, — подключить клиента не получалось.
  - Теперь возврат идёт на адрес, через который он работает: через туннель — на адрес туннеля, напрямую — на прямой (или «כתובת הפורטל לחזרה מ-Microsoft»). Как у Duo.
  - В настройках Microsoft 365 показаны **оба** Redirect URI. **Адрес туннеля нужно один раз добавить в приложение в Entra** (Authentication → Web → Redirect URIs), иначе Microsoft покажет AADSTS50011.
- **Скрипты и блоки для внешних систем** получали адрес Cloudflare, если их создавал администратор через Cloudflare: скрипт AD брал адрес «ссылок в письмах», блок FortiGate и подсказки webhook — адрес открытой страницы. Теперь всё, куда шлют внешние системы, всегда указывает на **прямой** адрес:
  - блок FortiOS и хост SFTP;
  - скрипт AD и строка «יוצא בלבד: HTTPS ל-…» на вкладке AD;
  - подсказки webhook WhatsApp и «בוט טכנאים».

  Источник адреса — `services/portal_address.direct_base`: прямой адрес из «גישה מרחוק» → адрес портала из настроек входа → адрес запроса, если он пришёл напрямую. Если прямой адрес неизвестен, портал объясняет, где его вписать. Исключение — режим «הכול דרך Cloudflare»: прямой адрес там закрыт, системы идут через туннель.
- **Проверены остальные интеграции:**
  - Acronis, Microsoft Graph, Priority, Mail2Priority, ScreenConnect, мониторинг доменов — портал обращается к ним сам, адреса не выдаёт;
  - письма — по выбору «ссылки в письмах»;
  - перенос webhook Meta на туннель — только по кнопке мастера, для режима «הכול דרך Cloudflare».
- **Тесты:** `tests/test_portal_address.py` (4 случая); e2e firewall 19/19, m365 29/29, whatsapp 18/18.

### ScreenConnect: ссылка «פתיחה ב-ScreenConnect» — шаблон в настройках; пункт меню «Screen-Connect»
- **Ссылка.** Она открывала `/Host#Access/All Machines//<SessionID>` и не всегда выделяла нужную машину. Какой адрес на странице Host выделяет машину, зависит от того, как устроены группы и подгруппы на сервере, а без входа в ScreenConnect этого не увидеть. Теперь адрес — шаблон:
  - находится в «ניהול» → «מודולים ואינטגרציות» → ScreenConnect → «חיבור וסנכרון»;
  - поля `{session_id}`, `{host_group}`, `{company}` (CP1), `{site}`, `{tag}`, `{machine}`, `{name}`, значения кодируются;
  - пустой = как раньше;
  - принимается только путь `/Host…` с `{session_id}`;
  - «התחברות» = тот же адрес + `/Join`.
  - Миграция `g5i7k9m1o3q5` (`sc_settings.link_template`).
- **Пункт в верхнем меню** называется «Screen-Connect» (был «מחשבים»).
- Тесты: шаблон, кодирование и отказ на чужой адрес / неизвестное поле в `test_screens_groups_links_and_permissions`; в `e2e/screenconnect.e2e.cjs` — название в меню и поле шаблона (28 проверок).

## [2.20.2] - 2026-10-18

**Миграция `f4h6j8l0n2p4` (`portfolio.screenconnect`: «עריכה» → «צפייה»). Помощник nginx не менялся. После деплоя ничего делать не нужно; группы привязываются на странице «מחשבים» → «קבוצות וחברות».**

### «תיק לקוח» → «מחשבים»: новый вид — разделы по Site / Tag, одна строка инструментов, только просмотр
- **Привязка групп ScreenConnect к компаниям — только на странице модуля** («מחשבים» в шапке → «קבוצות וחברות»).
  - Во вкладке компании привязки, подсказок и строки сайтов больше нет.
  - Право `portfolio.screenconnect` теперь только «צפייה». Миграция `f4h6j8l0n2p4` переводит выданное «עריכה» в «צפייה». Привязку API принимает только с `screenconnect.settings`.
- **Строка заголовка.** Группы компании стоят в одной строке с «מחשבים (ScreenConnect)».
- **Строка инструментов.** Поиск и быстрые фильтры стоят справа в одной строке с «עמודות» и «ייצוא». Второй поиск таблицы убран. Фильтр по колонке — в меню заголовка колонки. «עמודות» запоминается в браузере, есть «ברירת מחדל».
- **Разделы.** Машины лежат в раскрывающихся разделах по Site или Tag, «ללא אתר» всегда первым. Разделы свёрнуты, щелчок раскрывает. Поиск раскрывает разделы с совпадениями.
- **Tag.** Это CustomProperty8; так делятся некоторые клиенты (у одного Tag заполнен у 77 машин из 87, Site — у 4). Портал сам делит по тому, что заполнено. Если есть и Site, и Tag, показывает разделы обоих видов.
  - Машина с обоими значениями попадает в оба раздела и **помечена**: в разделе Site у её имени стоит «גם ב-Tag: <значение>», в разделе Tag — «גם ב-Site: <значение>» (с подсказкой).
  - В заголовке раздела стоит число таких машин («2 גם ב-Tag»).
  - На странице «קבוצות וחברות» у группы видны и сайты, и «Tag: …».
  - В окне машины есть строка «Tag».
- **Колонки по умолчанию** (справа налево): שם ב-ScreenConnect, שם מחשב, מצב, IP חיצוני, IP פנימי, משתמש, מערכת הפעלה, מעבד, זיכרון, יצרן. На странице модуля ещё «חברה» после «מצב». Остальные скрыты и включаются в «עמודות».
- **Тесты:** `test_screens_groups_links_and_permissions` (Tag, привязка только с настройками, вкладка компании без привязки); `e2e/screenconnect.e2e.cjs` — 25 проверок (разделы и порядок, свёрнуты до щелчка, колонки, CSV, нет второго поиска, поиск раскрывает).

## [2.20.1] - 2026-10-18

**Без миграций. Помощник nginx не менялся. После деплоя ничего делать не нужно.**

### ScreenConnect: подгруппы по Site и названия полей как в ScreenConnect
- **Site (CustomProperty2) на странице:**
  - колонка «אתר (Site)» в таблицах машин;
  - во вкладке «מחשבים» у компании — выбор «הכול / сайт / בלי אתר»;
  - в «קבוצות וחברות» у каждой группы — её сайты с числом машин.

  Колонки «מחלקה», «סוג מכשיר», «CustomProperty8» можно включить в «עמודות». Поиск ищет и по этим полям.
- **Подписи CustomProperty1–8** в окне машины — как в нашем ScreenConnect: Company, Site, Department, Device Type (из его `Script.ashx`).
- **Названия групп со страницы Host** (например, «פעמית תבניכל שיווק») через API не приходят: в данных машин их нет. В портале группа показывается под именем привязанной компании (`docs/screenconnect/README.md` §5).
- Тесты: сайты в `test_screens_groups_links_and_permissions`, 3 новые проверки в `e2e/screenconnect.e2e.cjs` (21 всего).

### Шапка: кнопки, которые не помещаются, — в «עוד ▾»
- На страницах «תיק לקוח» (там в шапке поиск) и на узких экранах кнопки меню наезжали друг на друга. Теперь лишние уходят в «עוד ▾»: если открыт один из этих пунктов, его название стоит на кнопке. Проверено на 1000, 1280, 1500 и 1920 px — без наложений и без горизонтальной прокрутки.
- В `e2e/admin.e2e.cjs` поиск компаний ждёт строки, а не фиксированные 300 мс (проверка иногда падала).

### ScreenConnect: понятная причина, когда нет соединения
- При первом подключении на production (2026-10-18) был указан неверный IP, и портал показал только «אין חיבור ל-ScreenConnect (ConnectError)». Теперь ошибка называет адрес и причину:
  - имя не найдено в DNS;
  - порт закрыт;
  - нет ответа (файрвол или неверный адрес);
  - сертификат не совпадает с адресом или не проверен.
- «בדיקת חיבור» при сбое показывает шаги: какой адрес получился из имени, открыт ли порт, прошла ли проверка SSL. Без HTTP-запроса и без секрета.
- IP в поле «כתובת השרת» больше не принимается: сертификат выдан на имя. IP вписывается в «כתובת IP פנימית».
- Клиент ScreenConnect не использует прокси из окружения: сервер в нашей локальной сети.
- Тест `test_connection_errors_say_why_and_diagnose_steps`, проверка IP в адресе в `test_screens_groups_links_and_permissions`.

## [2.20.0] - 2026-10-18

**Миграции `c1e3g5i7k9m1` (домены: `finding_overrides`, `mail_mutes`), `d2f4h6j8l0n2` (боты WhatsApp: лимиты, `wr_files.sender`), `e3g5i7k9m1o3` (ScreenConnect: `sc_*`). Помощник nginx (`scripts/tls/`) не менялся.**

После деплоя:
- выдать группам новые права: `portfolio.employee_approve`, `priority_sync.relink`, `system.diagnostics`, `screenconnect.view`, `screenconnect.settings`, `portfolio.screenconnect`;
- подключить ScreenConnect по `docs/screenconnect/README.md` §8;
- одобренные сотрудники M365 / AD теперь ждут на «עובדים» кнопки «עדכון ב-Priority».

### Новый модуль «מחשבים — ScreenConnect»: все компьютеры клиентов из ScreenConnect (только чтение)
- **Все компьютеры из ScreenConnect.** Портал читает из нашего ScreenConnect (on-premise) все компьютеры, в том числе отключённые и те, где агент ни разу не подключался. Для каждого видно:
  - имя, вошедший пользователь и все пользователи машины, домен;
  - ОС: версия, язык, дата установки;
  - производитель, модель, серийный номер, процессор, память;
  - IP внутренний и внешний, MAC;
  - версия агента, подключён ли сейчас, последнее подключение и загрузка, последний подключавшийся техник;
  - CustomProperty1–8.
- **Страница «מחשבים» в шапке:**
  - итоги: всего / подключены / отключены / ни разу не подключались / серверы / без компании / старый агент;
  - таблица с фильтрами, поиском, выбором колонок и экспортом CSV;
  - окно машины со всеми полями;
  - «התחברות» и «פתיחה ב-ScreenConnect» открывают сам ScreenConnect, техник входит своей учётной записью.
- **Группы и компании.** Группа — CustomProperty1, разные написания одного клиента считаются одной группой. Группу привязывает к компании человек (вкладка «קבוצות וחברות» или «תיק לקוח»). Портал только подсказывает по названию компании, есть «אישור כל ההצעות».
- **«תיק לקוח» → «מחשבים».** Компьютеры групп компании; там же привязка и отвязка групп.
- **Только чтение.**
  - Портал вызывает четыре метода чтения расширения RESTful API Manager, все остальные (команды, сессии, изменения) блокируются ещё до отправки.
  - Секрет хранится зашифрованным и не показывается. Каждый вызов пишется в журнал (14 дней).
  - Скриншоты, заметки техников, токен Wake-on-LAN и ключ агента не сохраняются.
- **Синхронизация.**
  - Полный список раз в час (около 10 МБ, примерно 5 секунд), между ними — изменения раз в 5 минут. Работает только при включённом «סנכרון אוטומטי».
  - Есть кнопки «סנכרון עכשיו» и «רענון» для одной машины.
  - Машина помечается удалённой только после двух полных списков без неё. Подозрительно короткий список ничего не удаляет.
- **Настройки** — в «ניהול» → «מודולים ואינטגרציות» → ScreenConnect: мастер (расширение, подключение и проверка, группы), адрес, внутренний IP, секрет, интервалы.
- **Права:**
  - `screenconnect.view` — все компьютеры;
  - `screenconnect.settings` — настройки, синхронизация, группы;
  - `portfolio.screenconnect` — вкладка «מחשבים» в «תיק לקוח».

  По умолчанию только Creator. Флаг модуля `screenconnect`. Миграция `e3g5i7k9m1o3`.
- **Документация:**
  - `docs/screenconnect/README.md` — как устроено и как подключить на production;
  - `PLAN.md` — анализ и решения владельца;
  - `DISCOVERY.md` — разведка на production-сервере, без списка клиентов;
  - `vendor/` — копии документации ConnectWise и сводка бюллетеней безопасности.

  Обезличенные образцы ответа — `backend/tests/fixtures/screenconnect_samples.json`.
- **Тесты:** `tests/test_screenconnect.py` (поддельный ScreenConnect), `e2e/screenconnect.e2e.cjs` (18 проверок). В `e2e/modules.e2e.cjs` теперь 15 карточек.

### Боты WhatsApp: вся переписка с файлами, «ניקוי קבצים», файлы в окне переписки, напоминание в открытом канале, счётчики, лимиты Meta
- **Оба бота хранят всю переписку вместе с файлами.** Раньше содержимое файлов удалялось после тикета или пересылки технику. Теперь сохраняются и файлы открытого канала в боте техников (от клиента и от техника), и отклонённые (не тот тип, слишком большие, сверх лимита), и присланные вне этапа сбора. Галочки «удалять файлы после…» убраны.
- **«ניקוי קבצים…»** вверху страницы бота: выбираете дату — содержимое файлов, полученных до неё, удаляется; переписка, имена и размеры файлов остаются. Записывается в аудит.
- **Файлы в окне переписки:** превью изображений (по щелчку — полный размер), скачивание любого файла, кто прислал и когда; у очищенного — «התוכן נוקה».
- **Бот техников:** через 10 секунд тишины в открытом канале техник получает «הערוץ פתוח … לסיום לחצו «סגירה»» с кнопкой, чтобы кнопка всегда была внизу. Один раз за паузу. Настройка в «טיימרים», тексты в «הודעות». Клиенту такое же напоминание можно включить.
- **Счётчик отправленных сообщений:** сегодня, 24 часа, 7 / 30 дней, месяц, всего; ошибки за 24 часа (без симулятора).
- **Лимиты:**
  - при подключении через Meta — кнопка «קריאה מ-Meta»: уровень лимита номера (сколько разных людей бот может первым начать разговор за 24 часа), качество номера, пропускная способность;
  - для Green-API или по желанию — «הגדרה ידנית»: люди в сутки, сообщения в сутки, сообщения в месяц;
  - полоски показывают, сколько использовано.
- Миграция `d2f4h6j8l0n2`. Тесты `test_wa_relay.py::test_open_channel_reminder_files_kept_stats_and_purge`, `test_whatsapp.py::test_file_outside_collecting_is_kept_and_stats`, обновлены ожидания о хранении файлов; e2e `wa-relay.e2e.cjs` устойчив к старым сообщениям симулятора.

### «ניהול» → «אבחון מערכת»
- **Новый раздел:** CPU, память, swap и диски — индикаторы с цветом; службы портала (API, worker, beat, nginx, Redis, PostgreSQL, Cloudflare Tunnel) — работает ли, с какого времени, память, перезапуски; сервер (ОС, ядро, время работы, версия); PostgreSQL (размер, задержка, подключения, кеш, миграции, долгие запросы, крупные таблицы); Redis и Celery (очередь, beat); резервные копии, сертификат портала, входы за 24 часа. Сверху — понятные предупреждения (диск, память, служба не работает, миграции, старая копия, сертификат, очередь, подбор паролей…). Обновление раз в 30 секунд, пока страница открыта; сервер почти не нагружается (около 1 секунды, кеш 15 секунд, без внешних запросов).
- **«בדיקה מלאה»:** реальные проверки — запись и чтение БД и Redis, задача Celery туда и обратно, скорость диска, интернет, системный SMTP (без входа и отправки), портал через nginx, синхронизация времени, живая проверка SSL, модули, ошибки в журнале служб, `pip check`, размеры папок. Одна проверка за раз, записывается в аудит.
- Новое право «אבחון מערכת» (`system.diagnostics`): просмотр — сводка, редактирование — полная проверка. По умолчанию только у Creator.
- Тесты `tests/test_diagnostics.py`, шаг в `e2e/admin.e2e.cjs`.

### «עובדים»: «לא פעיל» вместо «עזב»
- Везде, где речь о статусе сотрудника, «עזב» заменено на «לא פעיל»: статус в таблице («לא פעיל מ-<дата>»), фильтр «לא פעילים», кнопка «סימון כלא פעילים», переключатель в форме, экспорт в Excel / CSV, итоги синхронизаций M365 / AD, журнал синхронизации с Priority, настройки синхронизации и одобрение («אושר: סימון כלא פעיל»). Логика не менялась.

### «עובדים»: введённые вручную / из Excel тоже уходят в Priority только по «עדכון ב-Priority»
- Синхронизация больше не создаёт контакт в Priority для сотрудника, введённого в портале или из Excel. Он показывается на «עובדים» с отметкой «עוד לא ב-Priority», считается в баннере. «עדכון ב-Priority» (у строки, для выделенных, «עדכון כולם») создаёт контакт. «ביטול» к нему не применяется — это сотрудник компании.
- Опция «עובד בלי איש קשר → איש קשר חדש ב-Priority» теперь означает «можно создать кнопкой». Если её выключить, кнопка не создаёт новых контактов для введённых вручную (одобренные из M365 / AD создаются всегда — их одобрил человек).
- Связь с уже существующим контактом (по почте / телефону / имени) синхронизация по-прежнему устанавливает сама.
- Тесты `test_priority_sync.py::test_typed_employee_waits_for_push`, обновлён `test_two_way_sync`.

### Одобрение сотрудников M365 / AD в два шага, отдельные права, отмена привязки к клиенту Priority, мастер компаний
- **«אישור לעובדים» больше ничего не пишет в Priority.** Одобренный на вкладке M365 / AD сотрудник появляется на «עובדים» с отметкой «אושר — עוד לא ב-Priority». В Priority он попадает только по «עדכון ב-Priority» на «עובדים» (у строки, для выделенных или «עדכון כולם ב-Priority»). «ביטול» там убирает его с «עובדים» обратно на вкладку M365 / AD — в Priority он не попадает. Синхронизация такого сотрудника тоже не отправляет.
- **Вкладки M365 и AD называются одинаково — «אישור לעובדים»**, кнопка — «אישור לעובדים». На вкладке: поиск по имени и почте, фильтры «ממתינים לאישור» / «רק מאושרים» / …. Одобренные остаются в списке с отметкой «אושר — ב«עובדים»», уже отправленные — «ב«עובדים» · ב-Priority». Если одобрение отменили на «עובדים», отметка снимается.
- **Новое право «אישור עובדים ושליחה ל-Priority»** (`portfolio.employee_approve`): одобрение на вкладках M365 / AD, «עדכון ב-Priority» и «ביטול» на «עובדים». Без него вкладки одобрения не видно. По умолчанию — только у Creator.
- **Новое право «ביטול / החלפת שיוך ללקוח Priority»** (`priority_sync.relink`, по умолчанию только у Creator):
  - в мастере «חברות ↔ לקוחות ב-Priority» у привязанных клиентов — кнопка отмены привязки и выбор другой компании (клиент переносится);
  - на «דף הבית» уже заполненный «מספר לקוח ב-Priority» без этого права не меняется и не стирается;
  - у сотрудников компании, сменившей клиента, связь с контактами снимается — следующая синхронизация сопоставит их заново и не отметит «עזב».
- **Мастер «חברות ↔ לקוחות ב-Priority», шаг 3:** «בדיקה» и «החלה» перенесены вниз, к «הקודם» / «סגירה» (как на других шагах). Синхронизация данных всех привязанных компаний — в неприметном меню «נתוני החברות המשויכות» в заголовке.
- Тесты: `test_m365.py` (одобрение → ничего в Priority → «עדכון ב-Priority»; «ביטול»; демо-тенант), `test_ad_sync.py`, `test_priority_sync.py::test_relink_needs_its_permission`, право на отправку в `test_priority_values_and_proposals`; e2e `m365.e2e.cjs` (новое название вкладки, уникальный номер клиента).

### Уведомления: колокольчик рядом с профилем вместо цифры на «ניהול»
- Цифра на «ניהול» убрана. Рядом с профилем — **колокольчик**: число новых уведомлений, по щелчку краткий список, щелчок по пункту ведёт на нужную страницу.
- Что там: FortiGate, который не присылал данные больше суток (по каждому устройству, с названием компании и сроком — ведёт на её файрволы; от трёх суток — красный), и модули в состоянии «внимание» / «ошибка» (ведут на страницу модуля). Каждый видит только то, что ему разрешено открыть. «Не настроен» больше не считается уведомлением.
- Число — только новые: после открытия списка обнуляется; пункт снова считается новым, если условие изменилось.
- `GET /api/notifications` (`services/notifications.py`); тест `tests/test_notifications.py`.

### «מעקב דומיינים»: «מקובל», смена уровня, «ביטול התראה» в письмах; домены на «דף הבית»; исправлен висящий CNAME
- **Домены на «דף הבית».** В поле «דומיין» — все домены компании из «מעקב דומיינים». Ссылка открывает сайт. Красная или оранжевая точка и подпись, если SSL или регистрация закончились или скоро закончатся; даты — при наведении; значок открывает домен в модуле. То, что вписано вручную, тоже показывается.
- **«ביטול התראה» в письмах.** У каждой строки ежедневной сводки (и отдельных писем) есть ссылка. Она открывает домен в портале с вопросом «לא לשלוח יותר?» — вход и право проверяются там. После этого пункт не приходит в письмах, пока что-то не изменится: другая находка, новая дата окончания, для изменений — та же запись больше не сообщается.
- **У каждой находки домена — значок действий:**
  - «מקובל — כך צריך להיות» с примечанием и сроком (навсегда / 30 / 90 / 365 дней): не снижает оценку, не в уровне и не в письмах, показывается в группе «מקובלים»;
  - «שינוי רמה» (например, «דורש טיפול» → «מידע»);
  - «לא לשלוח במייל» (остаётся в портале и в оценке).
  Если находка изменилась (другая цель, другая запись), она снова активна. «ביטול הסימון» возвращает как было.
- **Сроки, которые не продлеваются осознанно:** на карточках «תעודת SSL» и «רישום הדומיין» кнопка «ביטול התראות תוקף» — до продления (новая дата — оповещения снова идут). В истории изменений значок отключает оповещения по конкретной записи.
- **Исправлена проверка «CNAME מצביע ליעד שלא קיים».** Она поднимала тревогу на исправные DKIM-записи (например, `s761703._domainkey.9119.co.il → dkim.smtp2go.net`: у цели DKIM нет IP-адреса по определению), а настоящий опасный случай (цели не существует, риск захвата поддомена) пропускала. Теперь тревога — только когда цели нет. Служебные записи (`_domainkey`, `_dmarc`, `_acme-challenge`) без адреса — норма, остальные CNAME без адреса — «מידע». Сохранённые отчёты пересчитываются автоматически, без нового сканирования.
- Миграция `c1e3g5i7k9m1` (`domains.finding_overrides`, `domains.mail_mutes`). Тесты `test_domains.py::test_overrides_mutes_digest_and_home_domains`, обновлён `test_findings_security`; e2e `domains.e2e.cjs` +3 проверки.

## [2.19.0] - 2026-10-14

**Миграции `x6z8b0d2f4h6`, `y7a9c1e3g5i7`, `z8b0d2f4h6j8`, `a9c1e3g5i7k9`, `b0d2f4h6j8l0`. Помощник nginx не менялся. После деплоя: выдать группам право «סיסמאות לאתר של העובדים»; первая синхронизация M365 / AD отметит изменения у связанных с Priority сотрудников.**

### Файрволы: несколько FortiGate в одной компании и FortiGate с несколькими VDOM
- **«הוספת FortiGate»** на вкладке «פיירוול»: у каждого следующего FortiGate компании свой токен, своя учётная запись резервного копирования и своя подпись. Новый токен одного FortiGate не отключает остальные (раньше «טוקן והגדרות חדשים» для второго отключал первый). Список «חיבורים נוספים»: «טוקן חדש», «מחיקה».
- **Резервная копия больше не угадывается:** копия по SFTP привязывается к FortiGate по hostname, затем по подключению, приславшему её, затем — единственное устройство или модель. Если у компании несколько FortiGate и определить нельзя, копия не сохраняется, а в «מה הגיע» написана причина. Раньше копия уходила устройству, отчитавшемуся последним.
- **FortiGate с несколькими VDOM:** в диалоге галочка «כמה VDOM» и список имён. Блок оборачивается в `config global`. Портал показывает VDOM у каждого туннеля VPN и интерфейса, а проверки безопасности — отдельно по каждому VDOM (политики, VIP, SSL-VPN) и по общим настройкам. Резервная копия — вся конфигурация (global и все VDOM). Портал видит список VDOM из статуса и подсказывает его.
- Исправлено: в FortiOS 7.4 состав кластера HA разбирался неверно (вместо серийного номера «HA»).
- Миграция `b0d2f4h6j8l0` (`fw_links`, `fw_devices.vdoms`). Тесты `test_firewall.py::test_multi_vdom_cli_and_parse`, `test_several_fortigates_and_vdom_push`; e2e `firewall.e2e.cjs` +3 проверки.

### «עובדים»: убрана кнопка «כמו ב-Priority»
- Она дублировала пункт «כמו ב-Priority — כל העמודות» в списке «תצוגת עמודות»; встроенное представление осталось в списке (его можно сделать главным).

### «עובדים»: Priority — основная база, изменения ждут «עדכון ב-Priority»
- **У сотрудника, связанного с Priority, таблица показывает значения Priority.** Что приносят Microsoft 365, Active Directory, импорт Excel или ручная правка в портале, в поле не записывается. Это становится «предложением»: поле отмечено оранжевой точкой, при наведении видно «ב-Priority: … / מוצע: … / מקור, время». В столбце «מקור» — «N שינויים» и кнопки **«עדכון ב-Priority»** (отправить) и **«ביטול»** (не отправлять; то же значение из того же источника больше не предлагается). Для выбранных строк — «עדכון ב-Priority (N)», в баннере — «עדכון כולם ב-Priority».
- **Ничего не уходит в Priority само.** Синхронизация только подтягивает изменения из Priority. Если в Priority появилось предложенное значение, предложение снимается само.
- Первое связывание импортированного человека с существующим контактом: в портал приходят значения Priority, а значения M365 / AD становятся предложениями. Раньше они оставались в портале (`_kept`). Пустое поле контакта тоже заполняется только через «עדכון ב-Priority». Строки, сохранённые по старому правилу, переводятся так же при следующем прогоне.
- «איש קשר לאתר שירות» и автопароль — только для **новых** одобренных (при «עדכון ב-Priority» существующего контакта не ставятся).
- **Баннер на «עובדים» (п. 9)** — только при изменениях: сотрудники с неотправленными изменениями и люди из M365 / AD, пришедшие или изменившиеся **после последнего одобрения** на их вкладке. Оставленных невыбранными при одобрении баннер больше не считает — они остаются на вкладке источника. Одобрение компании без Priority тоже пишется в историю (`m365_push_runs`, trigger `local`), чтобы баннер знал время.
- Форма сотрудника, связанного с Priority, предупреждает, что изменения полей Priority будут отмечены и отправятся по кнопке.
- `employees.proposed` (миграция `a9c1e3g5i7k9`), `services/employee_proposals.py`, `POST /companies/{id}/employees/proposals/push` и `/discard`. Тесты: `test_priority_sync.py::test_priority_values_and_proposals`, обновлены `test_m365.py` (имя Priority остаётся, M365 — предложение; ничего не уходит само), `test_ad_sync.py` (пустое поле контакта — предложение).

### «עובדים»: шаблоны представлений для всех компаний и экспорт по выбранному представлению
- **Экспорт в Excel / CSV — столбцы выбранного представления**, в его порядке (в том числе «כמו ב-Priority» со скрытыми полями). Статус и дата ухода — как раньше, в конце. Пароль в экспорт не попадает.
- **Кнопка «תבניות»** рядом с представлениями: список общих шаблонов; щелчок добавляет шаблон в представления этой компании. Creator может сохранить текущее представление как шаблон («שמירת התצוגה הנוכחית כתבנית…»), сразу добавить его во все компании и сделать главным, позже — «לכל החברות» для любого шаблона и удалить шаблон (добавленные в компании представления остаются).
- Шаблон хранит не ключи полей (они у каждой компании свои), а ссылки: встроенное поле / колонка Priority / название поля. В компании, где такого столбца нет, он просто пропускается; компания без единого подходящего столбца пропускается и попадает в счётчик.
- `system_settings.employee_view_templates` (миграция `z8b0d2f4h6j8`), `services/employee_view_templates.py`, `/api/employee-view-templates`; повторное применение заменяет то же представление (id `v_` + id шаблона). Тесты `test_employees.py::test_view_templates_for_all_companies`, экспорт — `test_template_and_export_follow_the_field_order`.

### «עובדים»: «סיסמה לאתר», «איש קשר לאתר שירות», «איש קשר ראשי לשירות»
- **Пароль для сайта клиентов хранится в портале.** Колонка «סיסמה לאתר»: пароль скрыт (••••), «глаз» показывает его (каждый показ записывается в журнал аудита), ключ создаёт новый. После создания подсвечивается кнопка «סנכרון עם Priority» — она записывает пароль в Priority («סיסמה לאתר»). Пароли, которые уже есть в Priority, подтягиваются при синхронизации. Хранится зашифрованным; не попадает в журналы синхронизации, экспорт и ответы API (кроме показа).
- **Новое право «סיסמאות לאתר של העובדים»** (`portfolio.employee_passwords`): чтение — видеть, запись — создавать и отправлять. У существующих групп его нет — выдать нужным (Creator — всегда).
- **Новым и одобренным контактам** синхронизация сама ставит «איש קשר לאתר שירות» и, если пароля нет, создаёт его: 8 символов — заглавная, строчная, цифры, знак. Существующие контакты не трогаются.
- **Правила пароля настраиваются**: «ניהול» → «סנכרון עובדים ↔ Priority» → «אתר הלקוחות» (длина, сколько заглавных / строчных / цифр / знаков, какие знаки, без похожих символов); там же можно выключить флаг и автопароль.
- **«איש קשר ראשי לשירות»** — значок в этом столбце на «עובדים» сразу обновляет Priority.
- Убрана прежняя «одноразовая» генерация пароля (ключ в строке, ничего не сохраняла).
- Исправлено: при сбое прогона синхронизации запись в журнал обращалась к объекту компании после отката и падала (`MissingGreenlet`), из-за чего прогон оставался без статуса ошибки.
- Миграция `y7a9c1e3g5i7`; тесты `test_priority_sync.py` (`test_site_password_and_service_main`, `test_site_password_policy`, дополнен `test_two_way_sync`); e2e `employees.e2e.cjs` (+3 проверки, теперь на свежей компании со старыми настройками).

### «עובדים»: сохранённые представления столбцов и пароль для каждого сотрудника
- **Представления столбцов.** Набор и порядок столбцов можно сохранить под именем («תצוגה חדשה»: галочки и стрелки), изменить, удалить и назначить главным («קביעה כראשית» / ★) — страница откроется в нём у всех. Выбор пользователя запоминается в браузере для каждой компании.
- **«כמו ב-Priority»** — встроенное представление и кнопка: все столбцы, связанные с Priority, в порядке и с названиями Priority (включая скрытые в портале поля). Его нельзя изменить или удалить — всегда можно вернуться. Встроенное «שדות הטבלה» — как раньше (поля с отметкой «в таблице»).
- Хранение: `employee_settings.views` / `default_view` (через `employee_fields.normalize_views` / `validate_views`, `PUT /companies/{id}/employees/views`); сохранение полей не трогает представления, удалённое поле уходит из них. Тест `test_employees.py::test_saved_column_views`.

### «עובדים»: основная база компании, импорт ждёт на своей вкладке, без дублей M365 + AD
- **«עובדים» = сотрудники компании в Priority** (и введённые в портале / из Excel). Кого принесли Microsoft 365 или Active Directory, но кого ещё нет в Priority, показывается только на вкладке своей системы: M365 → «שליחה ל-Priority», AD → новая вкладка «אישור לעובדים». После одобрения сотрудник создаётся в Priority и появляется на «עובדים». На «עובדים» — уведомление «N ממתינים לאישור» со ссылками. У компании без Priority одобрение просто добавляет их на «עובדים».
- **Один человек — одна строка.** Раньше, если у компании подключены и AD, и M365, один человек мог стать двумя сотрудниками (каждая система держала свой ID и не признавала строку другой). Теперь у строки оба ID; связь — `onPremisesImmutableId` из M365 (GUID пользователя в AD), затем почта / UPN. Существующие пары объединяются автоматически при следующей синхронизации (кроме случая, когда обе уже стали контактами в Priority — тогда остаются для решения человеком).
- Одобрение (`/priority-sync/company/{id}/approval`) — с фильтром по источнику; вкладка M365 показывает только своих, AD — своих.
- **Если человек уже есть в Priority — дополняем, а не создаём и не перезаписываем.** Сотрудник из M365 / AD, чья почта (или телефон / имя) уже есть у контакта клиента в Priority, связывается с этим контактом; заполненные в Priority поля не трогаются и не перезаписываются и на следующих прогонах (`priority_fields._kept`), уходят только пустые. Если по почте нашёлся сотрудник портала, который уже в Priority (введённый, из Excel, из Priority), M365 / AD только дополняют его пустые поля и не забирают его себе.
- **На вкладке одобрения новые сотрудники не отмечены по умолчанию** (обновления существующих — отмечены): каждого нового выбирают сознательно. Кнопка «סימון המוצגים».
- Миграция `x6z8b0d2f4h6`; тесты `test_ad_sync.py` (`test_one_person_one_row_and_the_core_list`, `test_existing_priority_contact_is_completed_not_duplicated`, `test_import_only_fills_a_person_already_in_priority`), `test_m365.py`; e2e `m365.e2e.cjs` обновлён.

## [2.18.0] - 2026-10-13

**⚠ На сервере после деплоя: `sudo bash scripts/install_tls_helper.sh`, затем «החל על האתר» (помощник nginx v3). Миграция `w5y7a9c1e3g5`.**

### Пользователи: 2FA включается при создании; выключить может только тот, у кого есть право
- **При создании пользователя — «אימות דו-שלבי (Duo) מופעל מההתחלה»** (по умолчанию включено, доступно, только если Duo настроен). Пользователю ничего не нужно включать: при первом входе после пароля Duo сам предложит зарегистрировать телефон. Приветственное письмо говорит именно это (новая подстановка `{duo_step}` в шаблоне: «уже включено» или «включите сами»).
- **Новое право «אימות דו-שלבי של משתמשים» (`users.mfa`, только «עריכה»)** — включать и выключать 2FA другим пользователям, только тем, у кого права не выше ваших. Без него выключить включённую 2FA нельзя (раньше — только Creator; Creator по-прежнему может всё). Переключатель 2FA в списке пользователей — по этому праву.
- Тесты: `test_mfa.py::test_create_with_2fa_and_only_users_mfa_turns_it_off`, `test_user_mail.py`.

### Письмо «что нового» при каждом выпуске («דוח גרסה»)
- После деплоя новой версии портал один раз отправляет красивое письмо на иврите с её описанием: главное, новые функции, улучшения, исправленные ошибки, безопасность и что нужно сделать администратору. Письмо можно пересылать как есть руководству и пользователям; отправляется через системный SMTP.
- Описание каждой версии лежит в `backend/app/release_notes/<версия>.json` и пишется при выпуске. Тест не даст выпустить версию без описания. Версия бэкенда теперь в `backend/app/version.py`.
- «ניהול» → «דואר יוצא» → «דוח גרסה»: включение, получатели (по умолчанию пользователи Creator), предпросмотр каждой версии, «בדיקה אליי», «לכל הנמענים», журнал. Миграция `w5y7a9c1e3g5`.

### Помощник nginx: версия, отказ на незнакомые поля, проверка входа туннеля (по отчёту production 2026-10-13)
- **⚠ При выпуске на сервере выполнить `sudo bash scripts/install_tls_helper.sh`**, затем «החל על האתר» (на production уже сделано 2026-10-13, но помощник нужно обновить ещё раз — до версии 3).
- **Что было:** на production стоял помощник v2 (2026-10-01), который не знал поле `tunnel`, молча его пропустил и ответил «ok» — nginx остался без входа `127.0.0.1:8088`, Cloudflare показывал 502, а портал — успех.
- Помощник теперь `version: 3` с `features` и **отказывает на незнакомые поля**; портал считает ответ старого помощника ошибкой («רכיב ה-nginx בשרת ישן … sudo bash scripts/install_tls_helper.sh») — и при «החל על האתר», и при сохранении «גישה מרחוק» (настройки откатываются).
- «תעודת SSL» показывает предупреждение об устаревшем помощнике; «מצב cloudflared» проверяет также, отвечает ли nginx на порту туннеля (именно это показало бы 502 сразу) и версию помощника.
- `docs/PROJECT_STATE.md` §5.14: актуальная схема production (FortiGate, :4444, 172.18.100.53, hybrid через portalSSO).

### «גישה מרחוק»: мастер находит аккаунт Cloudflare и без «Account Settings: Read»
- На production токен давал «הטוקן לא רואה אף חשבון Cloudflare»: `GET /accounts` возвращает пустой список токену без права «Account Settings: Read», хотя всё остальное он может. Теперь аккаунт берётся и из зон, которые видит токен (у каждой зоны есть её аккаунт); если не видно и зон — можно вписать Account ID (проверяется сразу через API туннелей). Сообщение объясняет, что именно не так. В инструкции к токену — необязательная строка «Account · Account Settings · Read».

## [2.17.0] - 2026-10-11

### «מעקב דומיינים»: переработка — меньше шума, понятные уровни, клиенты, готовые исправления, ежедневная сводка
- **Точность.** Изменения DNS больше не «мигают»: удаление засчитывается после двух сканов подряд без записи, смена IP за Cloudflare не изменение, DNS-запрос при сбое повторяется. Из 2126 записей истории осталось 118 настоящих. Неответивший запасной MX (когда основной отвечает) — «מומלץ לשפר», а не проблема; если не отвечает ни один — «דורש טיפול». Cloudflare без права на зону — «אין הרשאה לאזור», а не «שגיאה». Если у сервера портала закрыт исходящий порт 25 — SMTP помечается «не проверено», а не предупреждения всем доменам.
- **Уровни и балл.** Вместо «N אזהרות»: «דורש טיפול» (сломано или скоро сломается), «מומלץ לשפר» (не хватает хорошей практики), «תקין» и балл 0–100; главная проблема строкой. CVE от Shodan, DMARC, TLS 1.0, сертификаты внутренних имён (cam., brc1.) — «מומלץ לשפר». Одинаковые находки для домена и www объединяются. На dev: 20 «דורש טיפול», 32 «מומלץ לשפר».
- **Список.** Плитки-фильтры, частые проблемы по портфелю, фильтр по клиенту, компактная таблица (клиент, уровень, главная проблема, дни SSL и регистрации, почта + DMARC), на телефоне — карточки, важные изменения отдельно от остальных. Подсказка при наведении на каждый параметр и значение.
- **Страница домена.** «מה למצוא ולתקן» по уровням; под находкой — готовая DNS-запись / заголовок для копирования (DMARC, SPF по найденным почтовым провайдерам, CAA по издателю сертификата, HSTS); клиент домена; в истории — только важные изменения.
- **Клиенты.** Домен привязывается к компании; портал предлагает по доменам Microsoft 365, почтам сотрудников и владельцу в WHOIS — подтверждает человек («אישור», «לא זה», «אישור כל ההצעות הבטוחות»). Новая вкладка «דומיינים» в «תיק לקוח» (право `portfolio.domains`).
- **Ежедневная сводка** вместо письма на каждое событие: в настраиваемый час (по умолчанию 08:00), с кнопкой «שליחת סיכום עכשיו». Первая — в ближайший выбранный час.
- Миграция `v4x6z8b0d2f4` (пересчитывает последние сканы и удаляет мигавшие изменения); тесты `test_domains.py` (43), e2e `domains.e2e.cjs` (25).

### «גישה מרחוק»: мастер настройки — «היברידי» или «הכול דרך Cloudflare» (docs/REMOTE_ACCESS.md)
- **Два маршрута.** «היברידי»: прямой адрес остаётся как есть, плюс адрес Cloudflare для работы снаружи — интеграции не трогаются. «הכול דרך Cloudflare»: весь трафик, включая Meta, FortiGate и скрипты AD, идёт через Cloudflare; в конце прямой адрес закрывается.
- **Cloudflare настраивает сам портал.** Нужен один API-токен (мастер показывает, какие 5 прав выбрать и где). Портал создаёт Tunnel, DNS-запись, приложение Access (вход только для отмеченных пользователей портала, через выбранный способ — например, Duo) и, во втором маршруте, пути для систем без входа. Повторный запуск ничего не дублирует. «ביטול» удаляет только созданное и возвращает заменённую DNS-запись.
- **Сервер.** Одна команда с готовым токеном; мастер сам видит, когда сервер подключился.
- **Проверка снаружи.** Портал обращается к новому адресу как браузер, Meta и FortiGate и объясняет, что не так: Access не включён, путь не освобождён, Bot Fight Mode, сервер не подключён.
- **Перенос интеграций.** Адрес портала одной кнопкой; webhook WhatsApp в Meta — кнопкой (меняется только адрес, путь с токеном остаётся); список FortiGate и AD-скриптов, которые ещё шлют на старый адрес (портал запоминает адрес последнего push); Redirect URI для Azure со ссылкой на нужную страницу.
- **Закрытие прямого адреса.** Только когда вы сами зашли через Cloudflare — запереть себя нельзя. Офисная сеть может остаться открытой. Аварийная разблокировка на сервере: `venv/bin/python -m app.remote_unlock`.
- Миграция `u3w5y7a9c1e3` (`portal_host` у FortiGate и AD); тесты в `test_remote_access.py`, e2e `remote-wizard.e2e.cjs`. Исправлены устаревшие проверки в `modules.e2e.cjs` (14 модулей, ожидание состояний) и `admin.e2e.cjs` (вкладка «הגדרות מתקדמות», включённый на сервере удалённый доступ).

## [2.16.0] - 2026-10-10

### Межсетевые экраны: какую версию FortiOS ставить
- **Каталог версий по модели.** Раз в сутки портал читает из Fortinet Upgrade Path Tool все версии FortiOS для моделей клиентов (код модели — по серийному номеру) и показывает: последнюю в ветке, последнюю Mature, самую новую и **рекомендуемую** — ближайшую Mature без известных уязвимостей PSIRT, с путём обновления по шагам и ссылками на release notes.
- **Запасной источник — сам FortiGate.** В ежедневный блок добавлена последняя часть: `diagnose test application forticldd 14` и `diagnose fdsm image-list` (только чтение) — что FortiGuard предлагает устройству. Нужно вставить обновлённый блок.
- **Где видно:** вкладка «עדכוני קושחה» у устройства, строка в блоке прошивки, колонка «עדכון מומלץ» и счётчик в списке; оповещение по почте «גרסת קושחה מומלצת חדשה».
- **Исправлено по реальному FortiGate:** `diagnose fdsm image-list` пишет версии как `v7.6 MR6-GA-M P7 b3704 (upgrade)` (ветка + патч), а не `7.6.7` — разбор переписан по реальному выводу (90 образов на 60F / 7.4.12); `forticldd 14` на 7.4.12 ничего не выводит. На экране — только доступные обновления (рекомендуемая отмечена ★), старые версии свёрнуты.
- Миграция `t2v4x6z8b0d2`; тесты `test_firewall.py` (11), e2e `firewall.e2e.cjs` (16).

### Межсетевые экраны: уязвимости прошивки FortiOS и оповещения по почте
- **Уязвимости прошивки.** Портал читает публичные бюллетени Fortinet PSIRT (RSS + CSAF) и список CISA KEV, хранит их в `fw_advisories` и для каждой версии FortiOS показывает: сколько уязвимостей, какие эксплуатируются, до какой версии обновиться в ветке или на какую ветку перейти. У устройства — блок прошивки в «סקירה» и вкладка «פגיעויות קושחה»; в модуле — колонка уязвимостей и вкладка «פגיעויות FortiOS».
- **Оповещения по почте** (настройки в хабе модулей): нет связи, истекающие лицензии, упавший VPN, уязвимости по порогу CVSS, нет резервной копии, перезагрузка, изменение конфигурации, серьёзные проверки. Одно письмо на устройство, без повторов (`fw_alert_log`), тестовое письмо.
- **Лицензии FortiGuard** сгруппированы по дате окончания; время работы отображается слева направо.
- **Celery:** `firewall_tick` каждые 600 с. Миграция `s1u3w5y7a9c1`. Тесты `test_firewall.py` (9), e2e `firewall.e2e.cjs` (15).

### Межсетевые экраны: полная резервная копия конфигурации по SFTP (вариант A)
- **Приёмник SFTP в портале.** Включается в «ניהול» → «מודולים» → «פיירוולים» → «הגדרות, גיבוי והסבר», когда порт будет согласован. Выключенный приёмник ничего не слушает. Настраиваются:
  - порт на сервере;
  - внешний адрес и порт для NAT;
  - максимальный размер файла.

  На той же странице видно, слушает ли он, ошибку, последний файл, последнюю неудачную попытку входа и отпечаток ключа сервера.
- **Что делает FortiGate.** При включённом приёмнике новый блок FortiOS отправляет полный файл конфигурации встроенной командой `execute backup config sftp` — раз в день и сразу после каждого изменения. Сохраняется новая версия, только если конфигурация изменилась, в зашифрованном виде, со сравнением версий.
- **Безопасность:**
  - у каждой компании отдельная учётная запись, которая может только загрузить файл — без чтения, списка файлов, удаления и командной строки;
  - файл не пишется на диск, а сразу сохраняется зашифрованным;
  - блокировка IP после 10 неверных паролей;
  - постоянный ключ сервера.
- **Описание на странице.** Подробное описание на иврите прямо в настройках: как работает модуль, включение по шагам, открытие порта, безопасность, устранение неполадок. На русском — в `docs/FIREWALL.md`.
- **Технически:** миграция `r9t1v3x5z7b9`; зависимость `asyncssh` (в `requirements.txt`, ставится при деплое).
- **Тесты:** реальный SFTP-клиент (загрузка проходит; чтение, список, удаление, mkdir, exec, неверный пароль и большой файл отклоняются), включение и переключение приёмника по настройкам, настройки и блок FortiOS.

### FortiGate: ограничение тела webhook примерно 16 КБ
- Состояние передаётся тремя небольшими частями (основное и нагрузка; VPN и интерфейсы; лицензии). Каждая часть обновляет только свои данные.
- Конфигурация, обрезанная FortiGate, не сохраняется как резервная копия. Проверки безопасности считаются по пришедшей части.

### FortiGate: вывод команд — `%%results%%`
- `%%results.<имя действия>%%` FortiOS не подставляет: так обозначается поле результата, а не имя действия. Вывод предыдущего действия передаётся как `%%results%%`.
- FortiOS вставляет его в виде JSON — строки с `\n` или объекта. Портал разворачивает его сам.

### FortiGate: адрес передачи без «?»
- На реальном FGT60E строка `set uri "…/push?kind=status"` оборвалась при вставке: CLI FortiOS воспринимает `?` как подсказку. Данные уходили на `…/pushkind=status` и получали 404.
- Теперь тип передаётся в пути: `/push/status`, `/push/config/schedule`, `/push/config/change`, `/push/event`. Старый вид адреса по-прежнему принимается.
- Заголовок события берётся из `logdesc` / `msg` журнала FortiGate.

### Новый модуль «פיירוולים» — FortiGate клиентов (docs/FIREWALL.md)
- **FortiGate сам отправляет данные в портал.** Встроенная автоматизация FortiOS (Automation Stitch + Webhook) запускает только команды чтения и отправляет вывод по исходящему HTTPS. Портал не подключается к межсетевому экрану и не хранит от него паролей. Интерфейс управления не нужно открывать в интернет.
- **Подключение за 5 минут.** На странице компании «חיבור FortiGate»: портал создаёт токен и готовый блок CLI (FortiOS 7.0 / 7.2+). Его вставляют в FortiGate, запускают проверку — устройство появляется в портале. Есть блок для удаления.
- **Что видно по каждому FortiGate:**
  - модель, серийный номер, версия прошивки, HA;
  - нагрузка (CPU, память, сессии, uptime);
  - лицензии FortiGuard и сроки окончания;
  - туннели IPsec (поднят или упал), интерфейсы;
  - проверки безопасности конфигурации: управление открыто из интернета, администраторы без 2FA или trusted hosts, правило «всё разрешено», открытые наружу порты, SSL-VPN и другие.
- **Резервные копии конфигурации:**
  - раз в день и сразу после каждого изменения;
  - новая версия сохраняется только если что-то изменилось;
  - хранятся в зашифрованном виде;
  - можно сравнить две версии («что изменилось»).

  Скачивание и сравнение требуют отдельного права, каждое такое действие пишется в аудит.
- **События:** перезагрузка, переключение HA, лицензия скоро истекает, изменение конфигурации.
- **Журнал «מה הגיע»** показывает каждую передачу — чтобы проверить подключение.
- **Где в интерфейсе:** вкладка «פיירוול» в «תיק לקוח», модуль `/firewall` со всеми межсетевыми экранами, карточка в хабе модулей.
- **Миграция и права:** миграция `q8s0u2w4y6a8`; права `firewall.view` / `firewall.backups` / `firewall.settings` / `portfolio.firewall`.
- **Тесты:** `test_firewall.py`, e2e `firewall.e2e.cjs` (11).

### Имя клиента открывает его консоль: Microsoft 365 и Acronis
- **Microsoft 365.** Имя клиента на его странице (в модуле и в «תיק לקוח») открывает центр администрирования Microsoft 365 этого клиента в новой вкладке. В настройках модуля можно выбрать вид ссылки:
  - «גישת שותף» (по умолчанию): CSP/GDAP, сразу в тенант клиента;
  - «כניסה רגילה»: вход учётной записью администратора клиента.
- **Acronis.** Имя клиента открывает консоль управления Acronis на том дата-центре, откуда приходят его данные. Если таких подключений несколько, портал спрашивает, какое открыть.

### Microsoft 365: понятное название поля разрешённых стран
- Поле «מדינות כניסה מותרות» переименовано в «מדינות שכניסה מהן לא נחשבת חשודה (בדיקה בפורטל בלבד)». Под ним добавлено пояснение: настройка только для анализа входов в портале, в Microsoft 365 ничего не меняется и не блокируется; блокировка по странам делается у клиента в Conditional Access.

### Microsoft 365: кнопка «עדכון הרשאות»
- **Где:** в шапке страницы клиента (рядом с «סנכרון עכשיו» и отключением), в предупреждении о недостающих правах и на вкладке «סנכרון ופרטים».
- **Что делает:** клиент заново подтверждает доступ и получает все разрешения, которые сейчас есть в приложении портала.
  - Данные клиента не теряются.
  - После возврата видно, какие права добавились и каких ещё не хватает.
  - Сразу запускается синхронизация.
- **Подсказка:** если не хватает прав, кнопка выделена цветом. На вкладке «סנכרון ופרטים» видно, какие права выданы (✓) и каких нет (✗).

### Microsoft 365: безопасность, находки, оценка клиента, оповещения на e-mail (docs/m365/SECURITY.md)
- **Страница клиента, вкладка «סקירה» по умолчанию:**
  - оценка состояния 0–100 с буквой;
  - находки с объяснением, «что делать», списком пользователей и ссылкой в центр администрирования Microsoft;
  - карточки безопасности и лицензий с ближайшими продлениями, 8 ключевых показателей;
  - тренды за 120 дней;
  - данные организации, открытые сбои Microsoft, ссылки на центры администрирования.
- **Центр безопасности клиента:**
  - **Secure Score** и действия, которые поднимут его больше всего;
  - **2FA и администраторы**;
  - **журнал входов**: по странам, входы из-за рубежа, «невозможное путешествие», подбор паролей и spray, устаревшие протоколы в обход 2FA;
  - **подозрительные события** с подробной карточкой;
  - **угрозы**: пользователи в зоне риска, оповещения Defender, почтовые правила, которые пересылают наружу или прячут письма, сторонние приложения с доступом к почте и файлам;
  - **журнал важных изменений**: новые администраторы, согласия, Conditional Access.
- **Новые вкладки:**
  - «מכשירים» (Intune): соответствие политикам, шифрование, синхронизация;
  - в модуле — «אירועי אבטחה» по всем клиентам, «מכשירים» и «התראות במייל».
- **Оповещения на e-mail.**
  - 23 типа:
    - лицензии: продление / окончание за N дней, окончание пробной подписки, льготный период, заканчиваются, не используются;
    - безопасность: администратор без 2FA, новый администратор, подозрительные входы, Defender, пересылка почты, приложения, падение Secure Score;
    - использование: заполненный почтовый ящик, неактивные пользователи, устройства;
    - подключение: ошибка подключения, истекающий секрет приложения портала.
  - **Настройка правила:** клиенты, получатели, повтор; предпросмотр «что правило находит сейчас»; тестовое письмо; история отправок.
  - **Получатели и пороги:** получатели по умолчанию и пороги определения подозрительных входов (разрешённые страны — в том числе для отдельного клиента).
  - **Когда отправляются:** правила проверяются после каждой синхронизации; каждый пункт отправляется один раз (или повторно через N дней); через системный SMTP.
- **7 новых разрешений Graph, все только на чтение и необязательные:**
  - SecurityEvents.Read.All, SecurityAlert.Read.All;
  - IdentityRiskyUser.Read.All, IdentityRiskEvent.Read.All;
  - MailboxSettings.Read, ServiceHealth.Read.All;
  - DeviceManagementManagedDevices.Read.All.

  Их нужно добавить в приложение портала, а каждый клиент — заново дать согласие («חיבור מחדש»).
- **Исправлено:**
  - Сбой чтения лицензий (например, 503 от Microsoft) больше не помечает всех сотрудников ушедшими и не деактивирует их в Priority.
  - Дата продления лицензии пересчитывается и может отодвигаться на более позднюю.
  - Час синхронизации 0 работает.
  - «Просроченные» подписки считаются правильно, отдельно показывается льготный период.
  - Полоса 2FA больше не считает «неизвестных» «зарегистрированными».
  - Изменение опций тенанта записывается в аудит.
- Миграция `p7r9t1v3x5z7`. Тесты: `test_m365_security.py` (5), e2e `m365.e2e.cjs` — 28 проверок.

### Новый модуль «בוט טכנאים»: фото и сообщения от клиентов техникам через WhatsApp (docs/WA_RELAY.md)
- **Отдельный номер WhatsApp (Meta).** Номер техника клиенту не виден.
  - Если номер в том же приложении Meta, что и бот заявок, достаточно указать его Phone number ID: общий webhook делит сообщения по номеру.
- **Клиент.**
  1. Получает меню услуг кнопками; пока услуга одна — «שליחת תמונות לטכנאי».
  2. Выбирает техника: каждый техник — кнопка. У техника один канал за раз; если он занят, клиент получает «עסוק» и выбирает другого.
- **Согласие техника.**
  - Техник получает «открыть канал?» с кнопками כן / לא.
  - Нет ответа минуту — повторный запрос технику и «מנסים ליצור קשר» клиенту. Ещё минута — клиент получает «הטכנאי לא זמין».
  - «לא» — клиент получает «לא זמין».
- **Фото.**
  - После «כן» клиент отправляет до 5 фото и текст, затем «סיימתי»; бот пересылает всё технику.
  - Дальше ответы техника уходят клиенту, сообщения клиента — технику, сразу.
- **Закрытие канала.**
  - 10 минут без сообщений с обеих сторон — техник получает «לסגור את הערוץ?». «כן» закрывает канал: следующее сообщение клиента начинается с меню.
  - Сообщение техника без открытого канала не пересылается, он получает «אין ערוץ פתוח».
- **Дополнительно.**
  - Техник может написать «לא זמין» / «זמין».
  - Канал можно закрыть из портала.
  - Неотправленные фото уходят сами перед вопросом о закрытии.
  - Канал закрывается сам, если на вопрос нет ответа (30 мин, настраивается).
- **Шаблон Meta.** Запрос технику, который не писал боту 24 часа, уходит одобренным шаблоном. Как его создать, описано в мастере и в настройках.
- **Настройки** («ניהול» → «מודולים» → «בוט טכנאים»): все тексты для клиента и техника, все интервалы, слова, лимиты фото, типы файлов, префиксы, поведение при закрытии, шаблон, техники (пользователи портала + личный номер).
- **Страница `/wa-relay`.**
  - Журнал каналов: обе стороны переписки, фото, закрытие.
  - Симулятор: клиент и техник рядом, на реальные номера ничего не уходит.
- Миграция `o6q8s0u2w4y6`, права `wa_relay.journal` / `wa_relay.settings` (по умолчанию «нет»).
- Тесты: `test_wa_relay.py` (10), `e2e/wa-relay.e2e.cjs` (19).

## [2.15.1] - 2026-10-09

### Исправлено: не удалялись папки, которые указаны родителем самим себе
- **«מאגר מידע» компании.** На production у одной компании удаление двух папок падало с ошибкой 500 (`CircularDependencyError`). Эти папки были созданы до появления проверки дерева (апрель 2026) и были указаны родителем сами себе. С Priority и M365 это не связано.
- **Удаление папок.** В «מאגר מידע» и «מאגר מידע פנימי» папка в такой петле теперь удаляется, а её содержимое уходит на верхний уровень (`_surviving_parent`).
- **Миграция `n5p7r9t1v3x5`.** Разрывает существующие петли в `kb_folders` / `kms_folders`: такие папки становятся корневыми, ничего не удаляется. Ещё она добавляет в базу запрет `parent_id = id`.
- Тесты в `test_kb_tree.py` и `test_kms_tree.py`.

## [2.15.0] - 2026-10-09

### WhatsApp-бот: кнопки, напоминание «סיימתי / ביטול», вопрос «את/ה כאן?»
- **Кнопки вместо слов и цифр.** Сообщения, где клиент выбирает, уходят с кнопками:
  - «סיימתי» / «ביטול»;
  - выбор компании;
  - «כן» / «לא»;
  - «קריאה חדשה».

  Ввод слов вручную по-прежнему работает. Если провайдер не принял кнопки, уходит обычный текст.
- **«סיימתי / ביטול» внизу чата.** В WhatsApp нет постоянной клавиатуры. Поэтому через N секунд паузы во время сбора (по умолчанию 10) бот присылает короткое сообщение с этими кнопками, и они оказываются внизу.
- **«את/ה כאן?»** Если клиент ничего не делает N секунд (по умолчанию 40) на любом этапе, бот спрашивает, здесь ли он:
  - «כן» — бот повторяет, чего ждёт, и продолжает ждать;
  - «לא» — отмена.
- **Настройки.** Всё настраивается в «הגדרות» → «כפתורים והמתנה»: переключатели, секунды, слова ответа. Тексты новых сообщений — в «הודעות».
- Симулятор показывает кнопки под сообщениями бота, по ним можно нажимать.
- Миграция `m4o6q8s0u2w4`.
- Тесты: 3 новых в `test_whatsapp.py`; шаги в `e2e/whatsapp.e2e.cjs`.

### Тест перед одобрением; «תיק לקוח»: список компаний не открывается сам
- **«מאגר מידע פנימי».** К запросу «прочитать, понять и одобрить» можно добавить необязательный короткий тест:
  - до 5 вопросов с вариантами ответа, правильный отмечается;
  - одобрить статью можно, только ответив правильно на все вопросы; при ошибке видно, в каком вопросе, но не правильный ответ;
  - правильные ответы не отправляются в браузер тем, кто проходит тест;
  - запросивший видит число попыток каждого (и в CSV).
  - Миграция `l3n5p7r9t1v3`, тест `test_quiz_before_approving`.
- **«תיק לקוח».** На вкладках Acronis, Microsoft 365 и Active Directory больше не открывается правая панель со списком компаний. Она свёрнута на любой вкладке компании и открывается сама только на `/portfolio` без выбранной компании. Ручное открытие действует до перехода на другую вкладку (`PortfolioPage.tsx`).

### «מאגר מידע פנימי»: «прочитать, понять и одобрить», меню, фавикон
- **Вход** в «מאגר מידע פנימי» снова через меню пользователя (значок пользователя в шапке), не через главное меню.
- **Новое право «בקשת אישור קריאה»** (`kms.confirm_request`). Миграция `k2m4o6q8s0u2` выдала его группам, которые пишут в общую зону.
- **Запрос.** С этим правом можно опубликовать статью в «כללי» и попросить выбранных пользователей или целые группы прочитать, понять и одобрить её, при желании со сроком «לאשר עד».
- **Ответ пользователя:**
  - пользователь получает письмо и отвечает «קראתי, הבנתי ומאשר/ת» или «יש לי שאלה» с комментарием;
  - вопрос уходит письмом тому, кто просил.
- **Что видит запросивший:**
  - кто одобрил, кто задал вопрос и кто молчит;
  - «שליחת תזכורת» и выгрузка в CSV;
  - вкладка «אישורי קריאה» — все запросы с прогрессом и просрочками.
- **Напоминания:** ежедневно в 09:00 автоматически — за день до срока и после него (до 14 дней).
- **Фавикон** — замок CloudApps из `CA-logo sign.pdf`:
  - SVG: в тёмной теме чёрная часть становится белой;
  - ICO 16/32/48 с утолщёнными линиями для маленьких размеров;
  - PNG, иконка для iOS, манифест с иконками 192/512;
  - заголовок вкладки — «CloudApps» (был «frontend»).

### «מאגר מידע פנימי»: переработка внутренней базы знаний
- **Название и вход.** Модуль везде называется «מאגר מידע פנימי» и есть в главном меню (раньше был только в меню профиля).
- **Зоны.** «כללי» — статьи организации. «אישי» — свои статьи, инструкции, скрипты и код; их видит только владелец.
- **Перевод в общую зону:**
  - кнопка «הצעה לאזור הכללי» отправляет запрос;
  - его одобряет пользователь с новым правом «אישור העברה לאזור הכללי» (`kms.approve`, в «קבוצות והרשאות»), во вкладке «בקשות לאישור» со значком;
  - одобряющий может поменять заголовок и папку; при одобрении создаётся копия с файлами;
  - отказ — с причиной;
  - письма: одобряющим о новом запросе, запросившему о решении; «הבקשות שלי» — список своих запросов.
- **Тип статьи** — מאמר / הוראות / סקריפט / קוד. Скрипт и код начинаются с блока кода на выбранном языке (с кнопкой копирования).
- **Удобства:**
  - избранное;
  - копия общей статьи себе;
  - поиск по всему хранилищу из шапки страницы;
  - фильтры по типу и тегам, карточки статей;
  - автор и последний редактор;
  - выбор папки в редакторе, предупреждение о несохранённых изменениях;
  - несколько файлов за раз, значки форматов;
  - версия на телефоне.
- **Корзина** теперь есть и в личной зоне: 30 дней, видно, когда удалено и сколько дней осталось.
- **Версии** создаются в обеих зонах и только при реальном изменении текста. Каждую версию можно открыть и посмотреть.
- **Подтверждение прочтения:**
  - сохранение статьи больше не стирает уже данные подтверждения;
  - «לבקש מכולם לאשר שוב»;
  - статистика «X מתוך Y» для редакторов;
  - блок «לקריאה ואישור» и значок на вкладке;
  - письма назначенным;
  - список пользователей без права `users:read`.
- **Исправлено:**
  - вкладка «כללי» не нажималась;
  - версии, подтверждения и файлы не проверяли доступ к статье;
  - 500 при пустом заголовке и при ошибочном списке назначенных;
  - корзина не показывала дату удаления;
  - 0 вложений в поиске;
  - дерево и поиск отдавали полный текст всех статей;
  - перестановка затрагивала статьи из корзины;
  - очистка корзины не учитывала выключение модуля;
  - не было аудита общей зоны;
  - блокирующая загрузка файлов;
  - при удалении пользователя файлы его личных статей оставались на диске.
- Чужая личная статья отвечает 404 (раньше 403).
- Миграция `j1l3n5p7r9t1`. Тесты `tests/test_kms_overhaul.py`, `e2e/kms.e2e.cjs`; документация `docs/INTERNAL_KMS.md`.

### «לוח הערות»: три цвета сайта
- У заметки на «דף הבית» теперь три цвета — зелёный, жёлтый и красный. Это светлые оттенки тех же цветов статусов, что используются на всём портале (`theme/colors.ts`).
- Сервер тоже принимает только их (`company_notes.NOTE_COLORS` / `note_color`).
- Старые цвета переведены в ближайший: светло-зелёный стал зелёным, розовый — красным, остальные — жёлтым. Миграция `i0k2m4o6q8s0`, тест `tests/test_note_colors.py`.

### «נהלי החברה» в базе знаний компании
- В «תיק לקוח» → «מאגר מידע», сразу под «מאמר חדש», — выделенный блок «נהלי החברה» с одной-двумя статьями-нормами компании.
  - Если норм нет, а у пользователя нет права, блок не показывается.
  - Норма видна: в дереве статей — значком; на самой статье — плашкой «נוהל של החברה» с датой и автором обновления; на пустой странице базы знаний; в шапке «דף הבית» компании.
- Новое право «נהלי החברה» (`portfolio.procedures`) в «קבוצות והרשאות». Только с ним можно:
  - назначить норму («נוהל חדש», «מאמר קיים» или кнопкой на статье);
  - изменить или удалить норму, её файлы и версии.
  - Остальные видят нормы только для чтения. Сервер это проверяет; больше двух норм нельзя.
- Миграция `h9j1l3n5p7r9`. Тесты: `tests/test_kb_procedures.py`, `e2e/kb-procedures.e2e.cjs`.

### Общие подключения и «אבטחה וגישה»
- **«חיבורים משותפים»** — новая первая группа в «מודולים ואינטגרציות», с карточками без переключателя:
  - **«חיבור ל-Priority»** — одна страница для адреса API, пользователя, пароля и MOCK/LIVE:
    - есть проверка подключения; переход в LIVE — через окно с подтверждением;
    - видно, какие модули пользуются подключением и сколько вызовов API было сегодня;
    - Mail2Priority, WhatsApp («החיבור המשותף») и синхронизация с Priority берут подключение отсюда;
    - в форме Mail2Priority вместо полей Priority — строка подключения со ссылкой;
    - мастера Mail2Priority и синхронизации показывают эту же форму;
  - **«דואר יוצא (SMTP)»** — карточка со ссылкой на настройки системной почты.
- Новое право `system.priority` («חיבור ל-Priority»). Миграция `g8i0k2m4o6q8` выдала его группам, у которых было право настроек Mail2Priority или синхронизации.
- Mail2Priority не сканирует, пока не задан ящик IMAP.
- **«אבטחה וגישה»** — раздел вместо «תעודת SSL», «אבטחת כניסה» и «גישה מרחוק»:
  - карточки с живым состоянием: срок SSL; Duo и число пользователей с 2FA (предупреждение, если у Creator нет 2FA); удалённый доступ;
  - страницы и мастера с пошаговыми объяснениями: способ выпуска SSL; приложение Duo с адресом возврата; Cloudflare Tunnel + Access;
  - старые адреса перенаправляют.
- API: `/priority-connection` (GET / PUT / test), `GET /system/security/status`. Тесты: `tests/test_modules_hub.py`, `e2e/modules.e2e.cjs`, `e2e/admin.e2e.cjs`.

### «ניהול» → «מודולים ואינטגרציות»: все модули и их настройки в одном месте
- Новая витрина модулей: карточки по группам (Priority / ענן ותשתית / כלי עבודה), поиск и фильтры «פעילים / דורשים טיפול / כבויים».
  - На каждой карточке: переключатель, живое состояние (פועל / דורש תשומת לב / שגיאה / מושהה / לא הוגדר / כבוי) с пояснением, 2–3 цифры, последняя активность, зависимости («חסר: חיבור ל-Priority»).
- Страница модуля `/admin/modules/<модуль>`: состояние, следующий шаг, кто и когда менял настройки, «פתיחת המודול», «אשף הגדרה» и все настройки модуля.
- **Мастер настройки** при первом включении ненастроенного модуля: «что это и что подготовить» → пошаговые объяснения с готовыми значениями для копирования (redirect URI для Entra, webhook для Meta) и настоящими формами → проверка → готово. Шаг запоминается, можно продолжить позже.
  - Мастера есть у Mail2Priority, WhatsApp, синхронизации с Priority, Microsoft 365, Acronis и «מעקב דומיינים».
- Выключение — через окно, которое объясняет последствия. Повторное включение — сразу, без перенастройки.
- Перенесено сюда:
  - вкладки «הגדרות» Mail2Priority, WhatsApp, M365 и Acronis;
  - окна «נמענים / הגדרות / אינטגרציות» из «מעקב דומיינים»;
  - раздел «סנכרון עובדים ↔ Priority».
  - В модулях вместо них кнопка «הגדרות»; старые адреса перенаправляют.
- Новые переключатели модулей «סנכרון עובדים ↔ Priority» и «Active Directory». Выключенный модуль действительно останавливается: API, фоновые задачи (в том числе проверки «מעקב דומיינים»), приём push AD.
- Один переключатель у Microsoft 365: внутренний «האינטגרציה פעילה» убран. Подключение работает, когда введены Client ID и Secret; включает и выключает модуль только его переключатель.
- У WhatsApp внутренний переключатель оставлен как «выход в бой» и подписан понятно: «הבוט עונה ללקוחות» / «הבוט לא עונה ללקוחות — רק בדיקה בסימולטור».
- В меню у «ניהול» появился значок с числом модулей, которым нужно внимание (ошибка, предупреждение, включён, но не настроен). Его видят те, кто переключает модули; данные обновляются каждые 5 минут и при каждом открытии раздела «מודולים».
- Телефон: мастер открывается на весь экран, шаги показаны точками, кнопки внизу короче.
- `e2e/whatsapp.e2e.cjs` больше не рассчитывает на то, что выбран провайдер «סימולטור».
- API: `GET /system/modules/status`, `PATCH /system/modules/{key}`, `GET /ad-sync/companies`. Тесты `tests/test_modules_hub.py`, `e2e/modules.e2e.cjs`; документация `docs/MODULES_HUB.md`.

### «דף הבית» заполняется автоматически из Microsoft 365 и Active Directory
- После каждой синхронизации M365 и каждого push AD, а также кнопкой «מילוי אוטומטי» на странице компании, заполняются:
  - все домены (M365 и AD вместе), адрес и телефон организации, почта (Exchange Online / локальный Exchange);
  - внешний IP (адрес, с которого пришёл push AD), внутренние сети, шлюз, DNS, DHCP;
  - новые разделы «Microsoft 365» (тенант, домены, лицензии, администраторы, безопасность, синхронизация с AD, ближайшее продление) и «Active Directory» (NetBIOS, Forest, уровень, контроллеры домена, сайты и подсети, серверы, рабочие станции по ОС, политика паролей, Entra Connect, сервер скрипта).
- Значения, введённые человеком, никогда не перезаписываются; автоматические обновляются, пока их не изменили. Автоматические поля отмечены значком ✨.
- Скрипт AD 1.1 отправляет сведения о среде при первом подключении и затем только при изменении (проверка раз в сутки, повтор раз в неделю). Новая вкладка AD «סביבה ורשת» с кнопкой «לבקש שוב מהשרת». Обновление скрипта на сервере: `-Install` без токена.
- Переключатели «למלא את דף הבית» — в настройках Microsoft 365 и на вкладке AD (по умолчанию включены).
- Миграция `f7h9j1l3n5p7`: `m365_tenants.organization`, `ad_sync_sources.environment` / `environment_at`.
- Код: `services/home_autofill.py`, тесты `tests/test_home_autofill.py`; документация `docs/PORTFOLIO_HOME.md` § Автозаполнение, `docs/AD_SYNC.md` § Среда клиента.

### Microsoft 365 и Acronis: страница одной компании / клиента без верхнего меню
- При переходе в компанию (Microsoft 365) или клиента (Acronis) заголовок модуля и вкладки скрыты — больше места для пользователей и устройств (просьба владельца 2026-10-08).
- Вверху кнопка «כל החברות» / «כל הלקוחות» возвращает к списку; в Acronis она стоит в одной строке с выбором клиента.
- Код: `pages/M365Page.tsx`, `pages/AcronisPage.tsx`, `AcrCustomersTab` получил проп `back` (`components/Acronis/AcrMonitor.tsx`).

### Active Directory: отключение и удаление со стороны клиента
- **Кнопка «ניתוק והסרה»** на вкладке Active Directory:
  - на портале сразу отзывает токен, так что оставшийся на сервере скрипт больше ничего не отправит;
  - по желанию удаляет собранный список пользователей AD;
  - сотрудники в «עובדים» остаются.
- **Скрипт удаления `cloudapps-ad-remove.ps1`** для сервера клиента:
  - удаляет задание в планировщике и папку со скриптом, токеном и журналом;
  - проверяет, что ничего не осталось;
  - Active Directory не меняет.

### Новый модуль: локальный Active Directory клиентов (docs/AD_SYNC.md)
- **Вкладка «Active Directory» в «תיק לקוח».** Портал генерирует токен (показывается один раз) и PowerShell-скрипт для компании. Администратор клиента запускает на любом сервере домена одну команду. Скрипт сам создаёт задание в планировщике (от SYSTEM, без пароля) и раз в N часов отправляет пользователей на портал по исходящему HTTPS — без VPN, без открытия портов, без установки ПО.
- **Скрипт:**
  - читает AD через встроенный ADSI (не нужен RSAT);
  - отправляет полный снимок, поэтому видно, кто ушёл;
  - правильно передаёт иврит;
  - токен хранит в файле, доступном только SYSTEM и администраторам.
- **Пользователи** попадают в «עובדים» по той же модели полей, что и Microsoft 365, а в Priority — только после одобрения. Служебные учётки не становятся сотрудниками.
- **Если у компании есть и Microsoft 365**, можно выбрать главный источник; второй источник только заполняет пустые поля.
- **Защита:**
  - в базе хранится только хеш токена;
  - токен работает только из домена первого push;
  - не больше одного push в минуту;
  - каждый push записывается в аудит;
  - если push давно не приходил, вкладка предупреждает.
- **Общее одобрение.** На странице «עובדים» появилась кнопка «N ממתינים לאישור ל-Priority» — одобрение для M365 и AD в одном месте. Источник «Active Directory» отмечается в колонке «מקור».
- **Право** `portfolio.ad`. Миграция `e6g8i0k2m4o6`.

## [2.14.0] - 2026-10-08

### Microsoft 365 ↔ «עובדים» ↔ Priority: одна модель полей, одобрение, источник сотрудника
- **Одна модель полей.** Поля из Microsoft 365 записываются в те же поля сотрудника, что связаны с колонками контакта в Priority: имя, фамилия, отдел, руководитель, имя на английском, а также встроенные поля — полное имя, e-mail, телефоны, должность. Существующие поля с тем же названием привязываются, а не дублируются.
- **Сначала портал, потом Priority после одобрения.** Всё, что пришло из M365 (новые сотрудники, изменения, уход или возврат), появляется в «עובדים» сразу, но в Priority уходит только после одобрения во вкладке M365 «שליחה ל-Priority».
- **Один путь записи в Priority.** Отправка из M365 и общая синхронизация больше не конкурируют: в Priority пишет одна синхронизация, а неодобренное она придерживает.
- **Без перезаписи туда-обратно.** Значения, которые даёт M365, Priority на портале не перезаписывает.
- **Ночная деактивация ушедших** из M365 работает как раньше и без одобрения, но отправляет только статус.
- **Колонка «מקור»** в таблице «עובדים»: ידני / Excel / Microsoft 365 / Priority, плюс отметки «ממתין לאישור» и «Priority ✓».
- **Настройки M365.** Старые правила полей Priority заменены таблицей единого соответствия M365 → поле → колонка Priority.
- **Миграция** `d5f7h9j1l3n5`: сотрудники из M365, которых ещё нет в Priority, помечены как ожидающие одобрения.

### Синхронизация с Priority: видно, что происходит (жалоба «ничего не произошло»)
- **Компания без клиента Priority.** На странице «עובדים» вместо пустого места теперь написано, что компания не привязана к клиенту Priority, и клиента можно выбрать прямо там. Так было у GY פתחיה, GY גני ילדים, ברנד 13 3905.
- **«סנכרון עכשיו» сотрудников** показывает «מסנכרן…» до конца синхронизации, а затем итог.
- **«סנכרון עכשיו» данных компаний в мастере** идёт пачками с полосой прогресса и таблицей результатов по каждой компании.
- **«בדיקה» в мастере** показывает и будущие материнские компании; назначаются они при «החלה».

### Компании ↔ Priority: ход импорта, название, материнская компания, экономия обращений к API
- **Ход импорта.** Импорт и проверка идут пачками: полоса прогресса, счётчики (привязано / новые / материнские / ошибки), результаты по мере выполнения, фильтр «только ошибки», итоговая сводка.
- **Название из Priority.** При сопоставлении, если название на портале отличается, можно заменить его на название из Priority — для одной строки или для всех.
- **Материнская компания.** Для каждой строки можно выбрать материнскую компанию: компанию портала или компанию другого клиента из этой же загрузки. Предложение берётся из «לקוח מרכז» в Priority, есть кнопка «для всех». Циклы не допускаются.
- **Меньше обращений к Priority** (API платный):
  - клиенты хранятся в портале (`priority_customers`) и обновляются одним обращением; выбор, сопоставление и импорт обращений не делают;
  - контакты для синхронизации сотрудников читаются пачками по 20 клиентов в одном обращении (раньше — 2 обращения на компанию);
  - ключ нового контакта берётся из ответа Priority без повторного чтения;
  - в настройках появился счётчик обращений к Priority по дням и видам операций.
- **Миграция** `c4e6g8i0k2m4`.

### Компании ↔ клиенты в Priority
- **Выбор клиента из списка.** В «ניהול» → «סנכרון עובדים ↔ Priority» → «חברות» клиента Priority теперь выбирают из списка: поиск по номеру или названию. Номер записывается в «מספר לקוח ב-Priority» на «דף הבית» компании.
- **Мастер «ייבוא וסנכרון מ-Priority»** в «ניהול» → «חברות»:
  - все клиенты Priority с найденными совпадениями — по номеру, по названию, по похожему названию (только как предложение);
  - для каждого клиента: привязать к компании, создать новую компанию или пропустить;
  - выбор, какая из 117 колонок клиента идёт в какое поле компании (название, описание, поле «דף הבית», новое поле) и в каком направлении;
  - «בדיקה» без изменений, затем применение.
- **Двусторонняя синхронизация данных компаний** — по расписанию (по умолчанию выключена, раз в 48 часов) или вручную. При первой привязке по умолчанию заполняются только пустые поля, разные значения не перезаписываются.
- **Право** `priority_sync.customers`. Миграция `b2d4f6h8j0l2`.
- **Тесты** обновлены и больше не зависят от настроек синхронизации на dev: на время тестов ставятся значения по умолчанию, потом возвращаются ваши.

### Новый модуль: синхронизация «עובדים» ↔ אנשי קשר ללקוח в Priority (docs/PRIORITY_SYNC.md)
- **Две стороны.** Сотрудники компании синхронизируются с контактами её клиента в Priority (номер клиента — из «דף הבית»), в обе стороны. Все 47 колонок контакта Priority по умолчанию стали полями «עובדים»: их названия меняются в каждой компании («שדות») и по умолчанию — в настройках. Пароль портала клиента не синхронизируется никогда.
- **Статус.** «עזב» на портале ↔ «לא פעיל» в Priority, в обе стороны.
- **Когда запускается.** Автоматически каждые 48 часов (настраивается) или кнопкой «סנכרון עכשיו». «בדיקה» показывает, что изменится, ничего не записывая.
- **Удаление сотрудника, связанного с Priority.** Он ждёт 7 дней (настраивается) в состоянии «יימחק». Группа Creator получает письмо: кто будет удалён, кто удалил, когда, ссылка для отмены. После срока контакт удаляется в Priority (если Priority отказал — помечается «לא פעיל»), а сотрудник — с портала.
- **Права в «קבוצות והרשאות»:** `priority_sync.run`, `priority_sync.settings`, `priority_sync.delete`, `priority_sync.cancel`.
- **Настройки — все правила**, раздел «ניהול» → «סנכרון עובדים ↔ Priority»:
  - направление и правило конфликта;
  - создание записей с каждой стороны;
  - что делать, когда контакт удалён в Priority;
  - срок ожидания, удаление или «לא פעיל», на кого распространяется ожидание;
  - письма и дополнительные получатели;
  - направление каждой колонки.

  По умолчанию синхронизация выключена.
- **Миграция `a1c3e5g7i9k1`.** Тесты — `tests/test_priority_sync.py` (Priority в памяти); e2e — `priority-sync.e2e.cjs`.

## [2.13.0] - 2026-10-07

### Права на вкладки Acronis и Microsoft 365 в «תיק לקוח»
- **Новые права в «משתמשים» → «קבוצות והרשאות» → «תיק לקוח»:** «Acronis של החברה» (`portfolio.acronis`) и «Microsoft 365 של החברה» (`portfolio.m365`), уровни אין / צפייה / עריכה — как у остальных вкладок. Вкладки и плитки на «דף הבית» показываются только по ним.
- **Что даёт уровень:**
  - **צפייה** — данные только этой компании: привязанного клиента Acronis или её тенанта M365. Обзоры, отчёты всех клиентов, биллинг и настройки модулей по-прежнему требуют прав самих модулей;
  - **עריכה** — привязка компании к клиенту Acronis; подключение, синхронизация и отключение тенанта M365.
- **Миграция `f9b1d3e5a7c9`.** Группы, которые уже видели эти вкладки, получили новые права автоматически.

## [2.12.1] - 2026-10-07

### Исправлено: «застывание» портала при переходах по верхнему меню
- **Причина.** Пока сканирование Mail2Priority на паузе, сервер отдавал прошедшее время «следующего запуска». Страница Mail2Priority запрашивала его снова и снова — около 45 запросов в секунду. Однопроцессный API и браузер забивались, и клики по разделам (ניהול, תיק לקוח, משתמשים…) не срабатывали примерно 30 секунд.
- **Что изменилось:**
  - на паузе `/worker/schedule` возвращает `paused` и не отдаёт «следующий запуск», на панели показывается «מושהה»;
  - прошедшее время перезапрашивается не чаще раза в 30 секунд;
  - опрос статуса не продолжается после ухода со страницы.

## [2.12.0] - 2026-10-07

### База знаний компании
- **Исправлено.** Создание статьи со связанными статьями («מאמרים קשורים») падало с ошибкой 500 (`MissingGreenlet`). Связывать теперь можно только статьи той же компании.
- **Файлы и диаграммы при создании статьи.** Их можно выбрать сразу, ещё до сохранения: блоки «קבצים מצורפים» и «דיאגרמות מקושרות» в новой статье. После сохранения файлы загружаются, а диаграммы привязываются автоматически.
- **Сообщение об ошибке сохранения** теперь показывает причину.
- **Тесты:** `test_create_article_with_related`, e2e `kb-create.e2e.cjs`.

### Acronis — тарифы и счета партнёрам, колонки отчёта Acronis
- **Колонки отчёта Acronis в «דוח שימוש לתקופה».** Location, Metric unit, Beginning of the billing period, Quota, Production usage, Trial usage, Total usage — включаются галочками; кнопка «כמו הדוח של Acronis». Колонки хранятся в истории (из CSV, отчётов Acronis и API) и выгружаются в Excel / CSV. Миграция `e8a0c2d4f6b8`.
- **Тарифы («תעריפים»).** Всё выбирается на портале:
  - валюта ILS / USD / EUR;
  - НДС добавлять / включён / без и его процент;
  - как брать количество за период;
  - округление количества и сумм;
  - скидка и минимум счёта;
  - строки по любой метрике: цена за ГБ или единицу, бесплатный объём, минимум строки;
  - постоянные платежи, заметки, курс $ для маржи.

  Можно задать тариф по умолчанию, у каждого партнёра — свой тариф или собственные настройки и имя в счёте.
- **Счета («חשבונות ללקוחות»).**
  - расчёт месяца без сохранения;
  - черновики, ручная правка строк, статусы טיוטה / מאושר / נשלח / בוטל;
  - себестоимость из счёта Acronis и маржа;
  - Excel (лист на счёт + сводка), CSV, печать / PDF.

  Ничего не отправляется наружу и не пишется в Priority.
- **Исправлено:**
  - с подключением второго аккаунта (06:06) синхронизация Acronis не завершалась: после ошибки части читался истёкший объект, и запуск оставался «running». Дневная история API тоже не записывалась — конфликт одинаковых имён корней IL и EU. Теперь снимок пишется по подключению, прерванные запуски помечаются, тенант без данных ищется делением пачки пополам;
  - загрузка из Acronis заменяет прежнюю по номеру подключения, даже если подключение переименовали.

### Acronis — потребление за прошлые месяцы прямо из Acronis
- **«טעינה מ-Acronis»** во вкладке «חיוב ושימוש» → «קבצים מ-Acronis»: выбираете диапазон месяцев и подключения, портал загружает данные в фоне. Статусы заданий видны на экране.
- **Как это работает:** для каждого месяца и подключения портал создаёт в Acronis разовый отчёт «Summary for period» (сохраняется только там, без писем), скачивает его и импортирует. Повторно за тот же месяц отчёт не создаётся.
- **Единственная запись в Acronis** — по разрешению владельца от 2026-10-07. Клиент проверяет её строго; любые другие изменения по-прежнему блокируются.
- **SKU из отчётов** пополняют каталог SKU — даже те, которых ещё нет в счетах.
- **История:** проверено, что доступна минимум с 01.2025.
- **Исправлено:**
  - собственный корневой аккаунт подключения больше не считается партнёром;
  - загрузки двух аккаунтов с одинаковым именем больше не затирают друг друга;
  - строка, пришедшая из двух источников за один день, больше не удваивается.
- **Миграция** `d7f9b1c3e5a7`. Тесты: защита записи, формат Summary, цикл загрузки; e2e Acronis — 22 проверки.

### Acronis — несколько подключений; «חיוב ושימוש» объединяет API и CSV
- **Можно подключить несколько аккаунтов или дата-центров Acronis** («חיבור והגדרות» → «+ הוספת חיבור ל-Acronis»):
  - у каждого подключения своё имя, URL, API-клиент, проверка, дерево тенантов и удаление (со своими данными на портале);
  - синхронизация обходит подключения, данные всех показываются вместе;
  - в журнале запросов и в истории синхронизаций видно подключение;
  - в проводнике API — выбор подключения.

  Миграция `c5e7a9b1d3f5`.
- **«חיוב ושימוש»:**
  - строки загруженного CSV привязываются к тенантам из API (один партнёр — одна строка; проверено на FreakControl);
  - Class 1 / Class 2 облачного хранилища вычисляются из API (Class 2 — то, за что Acronis выставляет счёт; сверено с CSV).
- **Тесты:** подключения, привязка CSV.

### Acronis — «חיוב ושימוש»: потребление за период для выставления счетов (docs/acronis/BILLING.md)
- **История потребления по дням:**
  - из API после каждой синхронизации (партнёры, клиенты, юниты, местоположения хранилищ);
  - из загруженных отчётов Acronis «Current usage» (CSV) — прошлые месяцы и аккаунты в других дата-центрах (DEBUG в UK, которого не видит API-клиент il01).
- **Отчёт как «Current usage» Acronis, но настраиваемый:**
  - любой период (месяц или диапазон);
  - расчёт: последний день / максимум / среднее;
  - партнёры (по умолчанию) или клиенты;
  - выбор и порядок метрик, по умолчанию Local Storage used total + Cloud Storage used - Total по каждому местоположению;
  - объединение местоположений, итог в GB, сохранённые представления, Excel/CSV.

  Проверено: DEBUG за июнь 2026 = 45 810,52 / 35 576,44 / 3 096,53 ГБ, как в файле.
- **Загрузка счёта Acronis (xlsx):**
  - каталог SKU (код, описание, единица, себестоимость, DC, заметка);
  - разбивка счёта по клиентам.

  SKU через наш API недоступны (Pricelist API — уровень дистрибьютора, 401).
- **Право** `acronis.billing`. Миграция `b4d6f8a0c2e4`.
- **Тесты:** `tests/test_acronis_billing.py`; e2e Acronis — 21 проверка.

### Новый модуль: Microsoft 365 клиентов (docs/m365/README.md)
- **Подключение клиента одним кликом:**
  - одно мультитенантное приложение Entra у CloudApps; администратор клиента подтверждает согласие (admin consent), возврат на `/m365/consent`;
  - одноразовый state, проверка тенанта и выданных прав;
  - запасной вариант — приложение, зарегистрированное у клиента;
  - демо-тенант для Creator;
  - пошаговая инструкция регистрации приложения прямо в настройках (адрес возврата и права с кнопкой копирования).
- **Только чтение в Microsoft 365:** клиент Graph пропускает только GET (+ токен и `$batch` только с GET); журнал всех запросов.
- **Ежедневная синхронизация** (Celery `m365_tick`, час настраивается) и кнопка «סנכרון עכשיו». Что читается:
  - пользователи со всеми полями и руководителем;
  - лицензии каждого пользователя;
  - купленные, используемые и свободные лицензии;
  - даты продления или окончания подписок (trial, grace);
  - 2FA: зарегистрированные методы, обязательна ли, MFA per-user;
  - администраторы;
  - Security defaults и Conditional Access;
  - последний вход и активность по сервисам, размер ящиков и OneDrive.

  Что не удалось прочитать (нет права / P1), показано отдельно.
- **Экраны** (обзор, компании, пользователи, лицензии и продления, безопасность и 2FA, отчёты, настройки):
  - KPI;
  - быстрые фильтры (без 2FA, неактивные 30 дней, админы, заблокированные с лицензией);
  - карточка пользователя;
  - карточки лицензий с подписками;
  - покрытие 2FA;
  - 10 готовых отчётов с Excel / CSV;
  - вкладка «Microsoft 365» в «תיק לקוח»;
  - плитка на «דף הבית».
- **Пользователи → «עובדים» компании** автоматически:
  - имя, email, телефоны в израильском формате, должность, отдел, руководитель;
  - ушедшие (заблокированы, удалены, без лицензии) помечаются уволенными, вернувшиеся восстанавливаются.
- **«עובדים» → контакты клиента в Priority** (`CUSTPERSONNEL_SUBFORM`):
  - номер клиента — из нового поля «מספר לקוח ב-Priority» на «דף הבית» (тип поля `priority`; добавлен в шаблоны и страницы);
  - предпросмотр по каждому сотруднику: создать / обновить (было → станет) / неактивен;
  - отправка только после одобрения;
  - ушедшие из M365 помечаются неактивными автоматически ночью (опция);
  - поля настраиваются (always / empty / never) — максимум полей контакта по `$metadata`;
  - пароль сайта и флаги не трогаются, контакты не удаляются;
  - история отправок.
- **Права:** `m365.view`, `m365.priority`, `m365.settings`; флаг модуля `m365`. Миграция `a3c5e7f9b1d3`.
- **Тесты:** `tests/test_m365.py`; e2e `m365.e2e.cjs` (16). Поле «מספר לקוח» распознаётся при импорте компаний.

## [2.11.0] - 2026-10-05

**Выпуск:**
- модуль Acronis (только чтение);
- новый «דף הבית» компании с именованными шаблонами;
- импорт компаний из Excel с сопоставлением колонок;
- переработанные отчёты Acronis.

**Production:** при деплое применяются 5 миграций (`a6b8c0d2e4f6` … `f2a4b6c8d0e2`). Acronis не работает, пока не подключён в «Acronis → חיבור והגדרות». Виджеты «דף הבית» во всех сохранённых страницах выключаются (кроме заметок); прежний шаблон становится «תבנית ברירת מחדל».

### «דף הבית»: шаблоны с именами, применение к компании, ширина «רבע», виджеты выключены по умолчанию
- **Виджеты по умолчанию:** «שורת נתונים», «מצב הגיבויים (Acronis)», «מאגר מידע» и «הסתרת שדות ריקים» выключены во всех компаниях (миграция выключила их и в уже сохранённых страницах); «לוח הערות» включён.
- **Несколько шаблонов с именами** (таблица `portfolio_home_templates`):
  - управление в «ניהול» → «חברות» → «תבניות דף הבית»: создание, редактирование структуры (разделы, поля, типы, ширина, виджеты), переименование, «по умолчанию», дублирование, удаление;
  - со страницы компании — «שמירת המבנה כתבנית…»: новый шаблон или вместо существующего.
- **«החלת תבנית» на странице компании.** Если есть дочерние компании, окно спрашивает, применять ли шаблон и к ним.
- **Применение без потери данных:**
  - заполненные поля не меняются;
  - недостающие поля и разделы появляются;
  - поля и разделы, которых нет в шаблоне, исчезают только если пустые;
  - контакты, текст, описание и теги сохраняются;
  - в уведомлении — сколько сохранено, добавлено и удалено.
- **Импорт из Excel:** выбор шаблона для новых компаний; новые поля добавляются в выбранный шаблон.
- **Новая ширина раздела** «רבע» (четверть).
- **Миграция** `f2a4b6c8d0e2`: прежний шаблон перенесён как «תבנית ברירת מחדל», колонка `system_settings.portfolio_home_template` удалена.
- **API:**
  - `/portfolio-home/templates` (CRUD);
  - `POST /portfolio-home/{id}/apply-template`;
  - `PUT /portfolio-home/template` удалён.
- **Тесты:** `test_portfolio_home.py` (CRUD, слияние, применение с дочерними), e2e `company-home.e2e.cjs` — 19 проверок.

### «תיק לקוח»: «הוסף חברה» — одна компания или импорт из Excel
- Кнопка открывает меню из двух пунктов: «חברה אחת» (прежняя форма) или «ייבוא מ-Excel» (тот же мастер с сопоставлением колонок, что в «ניהול»).
- Форма одной компании:
  - ошибки (например, занятый идентификатор) показываются, а не теряются в консоли;
  - пустой идентификатор создаётся автоматически;
  - после создания сразу открывается «דף הבית» новой компании.
- e2e `company-home.e2e.cjs` — 14 проверок.

### Импорт компаний из Excel с сопоставлением колонок (docs/PORTFOLIO_HOME.md § Импорт)
- **Мастер как у сотрудников:** файл → «מה נכנס לאן» → проверка без записи → импорт → отчёт. Одна строка — одна компания.
- **Куда может идти колонка:** имя, slug, родительская компания, активность, описание, теги, любое поле страницы «בית» (из шаблона), контакт (до 3 на строку) или новое поле с выбором типа и раздела. Значения сразу видны на странице «בית» компании.
- **Автоподсказки:** по прошлому импорту, названию колонки, известным синонимам и содержимому (телефоны, почта, IP, ссылки). Пустые колонки пропускаются.
- **Существующие компании:** пропустить или дополнить их страницу; пустые ячейки ничего не стирают.
- **Значения:** телефоны, сохранённые числом, получают ведущий 0; да/нет, даты и числа нормализуются.
- **Опции:** добавить новые поля в шаблон «דף הבית»; запомнить сопоставление.
- **Шаблон Excel** со всеми полями страницы «בית».
- **Удалено:** старый `/companies/import-excel`.
- **Миграция** `e1f3a5b7c9d1`.
- **Тесты:** `tests/test_company_import.py`; e2e `admin.e2e.cjs` проверяет сопоставление и значения на «בית».

### «דף הבית» компании переработана (docs/PORTFOLIO_HOME.md)
- **Сводка вверху:**
  - шапка: родитель и дочерние компании ссылками, короткое описание, теги;
  - плитки модулей: сотрудники, статьи, карты сети, диаграммы, заметки, состояние бэкапов Acronis. Каждая открывает свою вкладку и видна только при наличии права и включённом модуле.
- **Разделы настраиваются полностью:**
  - поля с типами: телефон и почта — ссылки, URL, IP, да/нет, дата, число, длинный текст; у значений есть кнопка копирования;
  - контакты (имя, роль, телефон, почта) и свободный текст;
  - ширина (треть / половина / вся), порядок, удаление;
  - 11 готовых разделов в «הוספת סעיף».
- **Настройки страницы:** что показывать (плитки, Acronis, база знаний, заметки) и «скрывать пустые поля».
- **Карточка базы знаний:** закреплённые и недавно изменённые статьи.
- **Редактирование черновиком:** «שמירה» / «ביטול» с подтверждением; при уходе со страницы с несохранёнными правками браузер предупреждает.
- **Шаблон для незаполненных страниц:**
  - сохраняется со страницы (`companies:write`);
  - просмотр и сброс — «ניהול» → «חברות» → «תבנית דף הבית»;
  - «הוספת סעיפים חסרים מהתבנית».
- **Данные:** `portfolio_data` версии 2; старые данные переводятся автоматически, тип поля угадывается.
- **Новый API:** `/portfolio-home/{id}` и `/portfolio-home/template`. Миграция `d9e1f3a5b7c9`.
- **Поиск компании** в боковой панели ищет по всем данным страницы.
- **Исправлено:**
  - тексты доски заметок были на русском;
  - кнопки правки и удаления были видны без права записи;
  - при быстрой правке заголовка и текста терялось одно из полей;
  - правки в последние полсекунды терялись при уходе со страницы;
  - удаление шло без подтверждения;
  - старая страница меняла данные компании до сохранения, и «отмена» не возвращала их;
  - двоеточие у латинских названий полей стояло не с той стороны («:Acronis»);
  - страница была фиксированной высоты, контент обрезался;
  - создание заметки для несуществующей компании давало 500;
  - у кнопки раскрытия списка компаний не было подписи для доступности.
- **Тесты:** `tests/test_portfolio_home.py`, e2e `company-home.e2e.cjs` (12).

### Acronis — «דוחות» переработаны (docs/acronis/README.md)
- **Галерея готовых отчётов.** 21 отчёт в 7 темах с описанием; по клику отчёт открывается и сразу формируется. Темы:
  - исправность — без успешного бэкапа, критичные, без плана, без расписания, отключённые;
  - сводка по клиентам и проблемные клиенты;
  - планы защиты;
  - объём — по клиенту, крупные и устаревшие архивы, облако против локального хранения;
  - потребление и облачное хранилище для счёта;
  - алерты — критичные за неделю, бэкап за месяц;
  - инвентарь, версии агентов, низкий CyberFit.
- **Сохранённые отчёты — карточки** со значком расписания; меню: расписание, копия, удаление; поиск по отчётам.
- **Пошаговый редактор** (5 шагов с пояснениями). Колонки упорядочиваются стрелками.
- **Результат:** карточки итогов, сортировка по клику на заголовок, поиск по строкам, печать / PDF.
- **Новые уровни:** «תוכניות הגנה» (план × клиент) и «התראות» (за период, по важности и категории).
- **Новые фильтры:** нет следующего бэкапа, CyberFit не выше N, только клиенты / планы с проблемами.
- **Кнопка «דוח ללקוח»** на странице клиента Acronis.
- **Тесты:** `test_report_alert_and_plan_levels_and_summary`; e2e Acronis — 18 проверок.

### Acronis — этап 3: тренды, потребление, рассылка, связь с компаниями
- **Тренды:**
  - ежедневные снимки `acr_daily` после полной синхронизации;
  - алерты по дням за 90 дней;
  - графики на SVG — статусы, объём, «без бэкапа» и отключённые, алерты; цвета проверены валидатором палитры;
  - раздел в обзоре и вкладка у клиента.
- **Отчёт «שימוש ומכסות»:** потребление, квоты и процент по каждому сервису, единицы, названия на иврите.
- **Рассылка отчётов по расписанию:** ежедневно, раз в неделю или раз в месяц, по израильскому времени, Excel или CSV, через системный SMTP; кнопка «שליחה עכשיו»; статус последней отправки.
- **Связь клиента Acronis с компанией портала** и вкладка Acronis в «תיק לקוח».
- **Task Manager (activities):** тяжёлый и ненадёжный на рабочем API — не синхронизируем, подробности в README. Пагинатор получил режим `cursor_only`.
- Миграция `c8d0e2f4a6b8`.
- Тесты: расписание рассылки, отчёт по потреблению; e2e Acronis — 13 проверок.

### Acronis — этап 2: мониторинг всех клиентов и конструктор отчётов (docs/acronis/README.md)
- Изучен реальный аккаунт: 347 тенантов, 1664 ресурса, 580 архивов, ~18,5 тыс. алертов. Находки записаны в README: токен клиента для хранилищ; `usages` только для тенантов одного родителя; клиенты, закрывшие доступ партнёру; наносекунды во времени; поля атрибутов.
- Локальная копия только для чтения (`acr_*`, миграция `b7c9d1e3f5a7`). Синхронизация в Celery: полная ~70 с раз в час, алерты раз в 10 минут, настраивается.
- `/acronis`:
  - **обзор** — KPI, статусы, объём по виду хранилища, проблемные клиенты, худшие устройства, крупнейшие по объёму;
  - **клиенты** — таблица и переключатель с поиском и последними; страница клиента: устройства, архивы, хранилища и потребление с квотами, алерты, контакты;
  - **устройства** — фильтры статуса и типа, «без бэкапа 2+ дней»;
  - **карточка устройства** — защита по модулям, архивы с объёмами, точки восстановления в реальном времени, алерты, железо;
  - **алерты** — фасеты, фильтры, подробности.
- **Конструктор отчётов по бэкапам:**
  - уровни: устройство, архив, клиент;
  - фильтры, выбор колонок, сортировка, группировка по клиенту, итоги;
  - 5 готовых отчётов, сохраняемые шаблоны;
  - экспорт в Excel (RTL, раскраска по статусу) и CSV.
- Права: новое `acronis.reports`.
- Тесты: `tests/test_acronis.py` (отчёты, разбор времени, атрибуты), `e2e/acronis.e2e.cjs` (10).

### Новый модуль Acronis Cyber Protect Cloud — этап 1, только чтение (docs/acronis/)
- Страница `/acronis`:
  - подключение (дата-центр, Client ID, secret — зашифрован);
  - проверка: токен → API client → его тенант → дети;
  - дерево тенантов (партнёры, папки, клиенты, юниты);
  - журнал всех запросов к Acronis;
  - вкладка «חוקר API» для Creator — GET на любой `/api/...`.
- Клиент `services/acronis/client.py` только читает: наружу уходят лишь GET и запрос токена, остальное блокируется локально (`ReadOnlyViolation`). Тест `tests/test_acronis.py`.
- Права `acronis.view` / `acronis.settings`, флаг модуля `acronis`, миграция `a6b8c0d2e4f6`.
- Справочник `docs/acronis/API.md` (около 1100 строк) по официальным OpenAPI-спецификациям 12 API. Учтено в клиенте:
  - токен для одного тенанта — обмен базового токена (`jwt-bearer` + `assertion` + `scope`);
  - кэш до `expires_on`.
- Рекомендация: API client создавать под Read-only administrator — вторая защита на стороне Acronis.

## [2.10.0] - 2026-10-03

### Шаги на production после выпуска
- `sudo bash scripts/install_tls_helper.sh`, затем «החל על האתר» в «ניהול» → «תעודת SSL». Шаблон nginx изменился: основной вход теперь удаляет `X-Portal-Ingress` и `Cf-*`.
- Удалённый доступ выключен по умолчанию. Включение — по `docs/REMOTE_ACCESS.md` (Cloudflare, `scripts/install_cloudflared.sh`, «ניהול» → «גישה מרחוק»).

### Удалённый доступ через Cloudflare Tunnel + Access (Duo) — опционально, по умолчанию выключено (docs/REMOTE_ACCESS.md)
- **Новый раздел «ניהול» → «גישה מרחוק» (Creator).** В нём:
  - включение функции, адреса прямого входа и туннеля, порт туннеля;
  - Team domain и теги AUD Cloudflare Access;
  - проверка на каждом запросе; бесшовный вход (email или username, разрешённые группы, доверие Duo Cloudflare, сессия только через туннель, срок, выход через Access, показ формы входа);
  - пути без Access, доверенные прокси;
  - проверки (cloudflared, JWKS, «моя проверка входа»), пошаговая инструкция, журнал удалённых входов;
  - карточка в «סקירה».
- **nginx** (`servicedesk-nginx`): основной вход всегда удаляет `X-Portal-Ingress` и `Cf-*`; при включённой функции открывается вход `127.0.0.1:<port>` для cloudflared. После обновления помощник нужно переустановить на каждом сервере.
- **Backend:**
  - `services/remote_access.py` — проверка подписанного `Cf-Access-Jwt-Assertion` (RS256, JWKS, `aud`, `iss`, `exp`), fail-closed;
  - `RemoteAccessMiddleware`;
  - сверка email пользователя портала с личностью Cloudflare;
  - `GET /auth/sso/status`, `POST /auth/sso/cloudflare` через `issue_session`, claim `ing=tunnel`;
  - Duo портала возвращает на адрес туннеля;
  - ссылки в письмах — по выбранному входу.
- **Frontend:**
  - автовход на `/login` через туннель и кнопка «כניסה כ-…»;
  - выход закрывает и сессию Access;
  - перезагрузка страницы, если сессия Access истекла.
- **`scripts/install_cloudflared.sh <token>`.**
- **Тесты:** `tests/test_remote_access.py` (5), расширены `test_tls.py` и `e2e/admin.e2e.cjs`.
- **Миграция** `f5a7b9c1d3e5`.

### Документация
- `docs/REMOTE_ACCESS_PLAN.md`: анализ и план удалённого доступа (Cloudflare Tunnel + Access с Duo, бесшовный вход по подписанному `Cf-Access-Jwt-Assertion`, разделение входов в nginx, webhook-и через туннель).

## [2.9.0] - 2026-10-02

### WhatsApp: исправления
- Документация: как получить диапазоны IP Meta (AS32934, RADb) для файрвола (docs/WHATSAPP_MODULE.md, «Подключение»).
- Meta: входящие сообщения не приходили — приложение не было подписано на события WhatsApp Business-аккаунта (webhook только подтверждался). «בדיקת חיבור» теперь проверяет `subscribed_apps`, новая кнопка «רישום האפליקציה לאירועים» (`POST /whatsapp/test/meta-subscribe`). WABA ID нужен для проверки.
- Пароль портала виден в журнале обращения и в симуляторе, а не «••••••». Настройка «להציג את הסיסמה ביומן הפניות» (`ticket.log_password`), по умолчанию включена. Если её выключить, пароль снова скрывается и не сохраняется.
- В сообщении об успехе не было логина и пароля портала. Бот искал «סיסמה לאתר» в `PHONEBOOK`, а она хранится в контактах клиента — `CUSTOMERS('…')/CUSTPERSONNEL_SUBFORM` (`EPIL_SITEPASS`). Теперь контакт ищется там по имени, при одноимённых — по email, затем по телефону. Сохранённые настройки переведены автоматически (`normalize_flow`).
- Из текста тикета убран блок «שם / טלפון / דוא"ל / חברה»: заголовок по умолчанию пуст, имя и время уже есть в строке записи. Сохранённый старый шаблон по умолчанию заменяется автоматически (`OLD_DEFAULTS`), изменённый вручную — остаётся.

### Новый модуль WhatsApp → Priority (docs/WHATSAPP_MODULE.md)
- Бот открывает тикеты в Priority из WhatsApp по ТЗ:
  - идентификация по телефону в PHONEBOOK; «не распознан» — отказ;
  - приветствие с данными клиента и инструкциями;
  - сбор текста и до N файлов по M МБ, команды «סיימתי» / «ביטול»; «קריאה חדשה» во время сбора — часть описания;
  - проверка, что описание есть;
  - один тикет: клиент, все тексты, файлы;
  - при ошибке — поиск созданного тикета по уникальному `{ref}`, сообщение «не удалось подтвердить» и статус «לבדיקה»;
  - итоговое сообщение: номер, ссылка на портал, логин и пароль из Priority, предупреждение о лишних файлах;
  - лимит: не больше 3 открытых сегодня тикетов в статусах «שיבוץ לטכנאי» / «קריאה חדשה».
- Всё настраивается на портале:
  - провайдер: Meta Cloud API, Green-API (webhook или опрос) или симулятор;
  - бренд: имя, номер, логотип, подпись;
  - Priority: подключение Mail2Priority или своё, MOCK;
  - слова команд, режим старта, выбор компании, тайм-аут;
  - файлы, лимит тикетов (статусы, контакт или клиент);
  - шаблоны тикета, поля для входа на портал;
  - каждое из 26 сообщений: вкл/выкл, текст, плейсхолдеры, предпросмотр;
  - письма команде.
- Кнопки проверки: соединение с провайдером, тестовое сообщение, Priority, проверка номера (контакты, открытые тикеты, наличие пароля).
- Полный журнал:
  - карточка каждого обращения: статус, клиент, тикет, файлы, хронология в виде чата со всеми шагами Priority, ошибками и статусами доставки;
  - панель: провайдер, последний webhook / опрос, очередь, обращения за сегодня и за 7 дней, ошибки за 24 ч;
  - фильтры и поиск;
  - действия: «ניסיון חוזר», «סימון כטופל», ручное сообщение клиенту.
- Симулятор чата на портале: проходит настоящий сценарий и Priority, ответы бота никуда не уходят.
- Права `whatsapp.journal` и `whatsapp.settings`, флаг модуля `whatsapp`. Миграция `e3f5a7b9c1d3`. Задачи `whatsapp_process` / `whatsapp_tick` / `whatsapp_retry`.
- Тесты: `tests/test_whatsapp.py` (12), `e2e/whatsapp.e2e.cjs` (15).

## [2.8.0] - 2026-10-01

### «ניהול» — единый модуль администрирования (docs/ADMIN_MODULE.md)
- Новая страница `/admin/:section` с разделами: סקירה, חברות, דואר יוצא, מודולים, גיבוי ושחזור, תעודת SSL, אבטחת כניסה (по правам). На телефоне разделы показываются вкладками. Старые адреса (`/companies`, `/global-smtp`, `/companies/:id/smtp`, `/ssl`) перенаправляют на новые.
- Настройка SSL портала перенесена из меню профиля в «ניהול» → «תעודת SSL».
- «סקירה»: `GET /system/overview` — версия, SMTP, последний бэкап, SSL, Duo, Redis и предупреждения.
- Исходящая почта: новый `services/system_mail.py`. Все сервисы без собственного SMTP шлют через системный SMTP из «ניהול»; fallback `resolve_any_smtp` на SMTP модуля доменов убран. Свой SMTP остался у «מעקב דומיינים» и Mail2Priority.
- SMTP: выбор безопасности (STARTTLS / SSL / без шифрования) и имя отправителя (миграция `d8f0b2c4e6a8`), relay без логина, «оставить сохранённый пароль», удаление пароля. Тест проверяет значения формы и шлёт на указанный адрес, а не на `recipients`. Таблица «кто через что шлёт». Для каждой компании — получатели и, при необходимости, свой сервер. `GET /smtp/global` больше не отвечает 404.
- Уведомления о тикетах — RTL HTML на иврите с названиями полей формы, вместо английского plain text. Удалён старый `email_service.py` (только STARTTLS, `print`).
- Компании:
  - убран `limit=100` (101-я компания пропадала);
  - slug генерируется и проверяется: дубликат даёт 409, а не 500;
  - запрет циклов родителя;
  - переключатель «פעילה»; неактивные скрыты из выбора компании;
  - поиск, счётчики сотрудников, статей и тикетов, локаль `heIL`;
  - удаление показывает, что будет удалено, и требует ввести имя;
  - импорт xlsx/xls/ods/csv по точным заголовкам (раньше «שם מלא» считался именем), с колонками «חברת אם» и «פעילה», отчётом по строкам и шаблоном;
  - аудит изменений.
- Тесты: `tests/test_admin.py`, `e2e/admin.e2e.cjs` (25 проверок). `e2e/ssl.e2e.cjs` переведён на `/admin/ssl`.

### Страница «תעודת SSL»: две минуты ожидания и ложные ошибки
- Очередь помощника nginx останавливалась навсегда (`servicedesk-nginx.path` → `unit-start-limit-hit`). Причина: юнит `.path` (`DirectoryNotEmpty`) срабатывал и на временный файл приложения, который ещё не переименован. Помощник выходил, оставив каталог непустым, systemd тут же перезапускал его, пока не сработал лимит запусков. После этого каждый `GET /tls/status` ждал ответа 120 с.
  - Исправление: `spool()` работает, пока inbox не опустеет; у сервиса `StartLimitIntervalSec=0`, у `.path` задан `TriggerLimit*`; при установке выполняется `reset-failed`.
  - Приложение теперь ждёт подхвата запроса не дольше 8 с, если помощник не запущен (`systemctl is-active`), и показывает команду для исправления.
- Живая проверка HTTPS проверяла имя `localhost` (первое в списке), поэтому действительный сертификат Let's Encrypt помечался «לא מאושרת / שם לא תואם». Теперь проверяется имя, которое покрывает активный сертификат.
- В истории было около 50 событий от тестов. Откаты «השינוי לא אושר» писались от имени `system`, а `test_tls.py` такие события не удалял. Очистка исправлена, накопленный мусор удалён.
- Загрузка портала: JS отдавался без сжатия (3,6 МБ). В шаблон сайта у `servicedesk-nginx` добавлен gzip, а страницы в `App.tsx` загружаются лениво (`React.lazy`). Основной бандл теперь 690 КБ (222 КБ в gzip); через внешний адрес dev-сервера страница SSL открывалась за 2 минуты, теперь за 9 с.
- **На production после обновления:** выполнить `sudo bash scripts/install_tls_helper.sh` и один раз нажать «החל על האתר», чтобы шаблон с gzip попал в nginx.

## [2.7.0] - 2026-10-01

Deploy: automatic (`update.sh` runs migration `c7e9a1b3d5f7`, the `mail_templates` table). No manual steps. The texts work with the built-in defaults until Creator edits them. Check the system SMTP with «שליחת בדיקה אליי».

### 2026-10-01: Login details and password resets by e-mail
- **New user:** the portal e-mails the login details: portal address, user name and temporary password. "שליחת פרטי הכניסה במייל" is on by default and can be unchecked.
- **Password reset:** the new temporary password is e-mailed too, with its own checkbox.
- **Editable texts** (Creator, "מיילים למשתמשים" on the users page):
  - subject and text with placeholders `{name} {username} {email} {password} {portal_url} {admin}`;
  - one attachment, e.g. a Duo guide;
  - a preview with sample values, a test e-mail to yourself, and "ברירת מחדל".
- **Default texts:** when nothing was written, a Hebrew default is used. It explains the first login (changing the temporary password) and that turning on the two-factor login (Duo) is mandatory, with the exact steps in the portal.
- **If the e-mail fails** (no SMTP, or a send error), the user is still created or reset, and the admin sees the reason. Sending uses the system SMTP; the portal address comes from the Duo settings or the current address.
- **Password generator:** the create and reset dialogs have a strong password generator and a show/hide button.
- **Backend:** table `mail_templates` (migration `c7e9a1b3d5f7`), `services/user_mail.py`, `routers/mail_templates.py`. The result of sending is written to the audit log.
- **Tests:** `tests/test_user_mail.py` (4); `e2e/user-mail.e2e.cjs` (10 checks, no real e-mail sent).

## [2.6.0] - 2026-10-01

Deploy: automatic. `update.sh` runs migrations `a5c7e9b1d3f5` (folder colors) and `b6d8f0a2c4e6` (KMS search trigger, fills existing articles) and restarts the services. There are no manual steps. Employee settings convert on read, so there is no data migration.

The version is now set in every place: package.json, the package-lock root, version.ts, the FastAPI app (`/api/docs`) and the README.

### 2026-10-01: Employees module reworked — field schema, field editor, Excel import wizard
- **Analysis:** `docs/EMPLOYEES_MODULE.md` describes the old module, 13 problems, the new schema and the exact rules of how Excel columns map to portal fields. Real data on this host showed companies hiding every system field and recreating them as own fields. As a result, names were imported as "Employee N", and an «מייל» column went into the hidden system e-mail field and became invisible.
- **Field schema v2** (`services/employee_fields.py`, stored in `companies.employee_settings`; v1 is converted on read, so no data migration):
  - ordered fields, with one order for the table, form, export and template;
  - types: text, long text, e-mail, phone, number, date, select, yes/no, link; values are validated on the server;
  - shown / in table / required flags and select options;
  - own fields get stable keys, so they can be renamed; old keys are kept;
  - the employee name can be built from chosen fields, e.g. first + last name;
  - deleting an own field deletes its values (the editor shows how many employees have one).
- **Field editor:** drag or ↑↓ to reorder; rename, type, visibility, table, required, options, add or delete fields, the name fields and the page title.
- **Import wizard:** file → column mapping → dry run → import.
  - Every column gets a suggested field with its reason: earlier import of this company / same name as a field / known name / recognized by content / new field. The type of a new field is guessed from the values.
  - Aliases of a hidden system field go to the visible own field with the same meaning, and hidden fields are never suggested.
  - The header row and sheet are detected automatically and can be changed.
  - Existing employees can be updated, skipped or added again. They are matched by e-mail, user name or name, also when the e-mail is kept in an own field.
  - New fields and select options are created on import, and the mapping is remembered.
  - .xls, .ods and .csv (UTF-8 / Windows-1255) are supported, and so is the template download.
- **Fixed:**
  - an empty header cell shifted every later column;
  - leading zeros of phones and IDs stored as numbers were lost;
  - unknown columns were dropped silently;
  - re-import created duplicates;
  - .xls failed;
  - the Russian word in a Hebrew dialog;
  - `/companies/:id/employees` loaded forever;
  - export was hidden from read-only users, and the settings button was shown to them.
- **Page:**
  - the status filter with counts and search in all fields;
  - bulk "left" / "active again" / delete (`POST /bulk-status`);
  - typed cells (mailto / tel / links / ✓ / dates), double click to edit, a Hebrew data grid.
- **Tests:** `tests/test_employees.py` (9) and `e2e/employees.e2e.cjs` (15 checks, stable). All 13 companies' stored settings convert and validate. 486 backend tests pass.

### 2026-10-01: Knowledge base — import several files at once
- **New:** "ייבוא מאמרים מקבצים" imports many files in one go, and every file becomes its own article. The dialog is `components/KnowledgeBase/KbImportDialog.tsx`.
- **Adding files:** pick several files, or drop them on the dialog. Files dropped from the computer on the sidebar open the dialog too; dropped on a folder, they go into that folder.
- **Before import:** there is a target folder. Unsupported types, files over 50 MB, empty files and duplicates are marked and skipped before upload. Up to 100 files per run.
- **During import:** files go to the existing import endpoint one at a time. Each file shows its state, warnings and an "open" link; failed files can be retried, and the run can be stopped after the current file. A summary closes the run.
- **Tests:** `e2e/kb-sidebar.e2e.cjs` has 29 checks now, including the multi-file import into a folder and a file dropped on a folder row.

### 2026-09-30: Same page width everywhere
- **The problem:** Domains, the domain page, Mail2Priority, SSL and «דיווחים והצעות» had their own centered `maxWidth` of 1300–1600 px, so their working area was narrower than on ניהול / משתמשים. משתמשים had no inner padding (8 px from the edge instead of 32).
- **The fix:** all pages use the full width with the same padding as ניהול (`p: { xs: 1.5, md: 3 }`). Checked at 1920 px: every page is 1856 px wide and starts 32 px from the edge.

### 2026-09-30: KB sidebar, second stage — KMS on the same panel, modern folders, mobile header, search per company
- **New folder look** in both sidebars:
  - folders are rounded tinted tiles with eight colors, chosen in the folder menu (`color` on `kb_folders` / `kms_folders`, migration `a5c7e9b1d3f5`, validated by the API);
  - counts are pills, and nesting guides take the folder color;
  - articles have thin outline icons;
  - menus are rounded, with a shadow.
- **Internal KMS** now uses the shared sidebar (`KbSidebar`): folders and articles in one tree, item menu, drag and drop, pins, colors, content search, keyboard. The trash is in the "⋯" menu, and `?zone=&open=` links open an article.
- **KMS bugs found and fixed:**
  - `/kms/search` never found anything: `search_vector` had no trigger. Migration `b6d8f0a2c4e6` adds the trigger (title, content, tags) and fills the existing articles.
  - `/kms/tree` omitted `folder_id`, so a folder's article list was always empty.
  - The editor moved an edited article to the selected folder, usually the top level.
  - Deleting a folder cascade-deleted its subfolders and dropped their articles to the top level, bypassing the trash. Subfolders now move up to the parent.
  - Parents were not checked against zone and owner, and cycles were not checked. The same `check_parent` as the KB is now used.
  - The search query was concatenated into the URL without encoding.
- **KB search:**
  - `GET /search?company_id=` searches inside one company; the sidebar uses it.
  - Only word characters reach `to_tsquery`, so `'`, `:` or `&` in a query no longer cause a 500. The same applies to KMS.
- **Mobile header** (`Header.tsx`): below `md` the navigation moves to a ☰ drawer and the KB search to its own row. Before, every page was wider than a phone screen. On phones the KB list button is labelled "מאמרים ותיקיות".
- **Tests:**
  - backend: `tests/test_kms_tree.py` (4), new cases in `tests/test_kb_tree.py`; 472 backend tests pass;
  - e2e: `e2e/kms-sidebar.e2e.cjs` (7), and `e2e/kb-sidebar.e2e.cjs` now has 26 checks, including the color from the menu.

### 2026-09-30: Knowledge base sidebar («מאגר מידע») reworked
- **Analysis:** `docs/KB_SIDEBAR_UX.md` lists 10 bugs and the usability issues of the old panel, with what was fixed.
- **Bugs fixed:**
  - the open article inside a folder was never highlighted;
  - a folder dropped into its own subfolder formed a cycle, and the whole branch vanished;
  - `PUT /kb/reorder` and the folder endpoints accepted items and parents of another company (IDOR);
  - content search ran on every keystroke, but its results were never shown;
  - every pin created an article version;
  - Enter on a row started a drag instead of opening the item;
  - subfolders could not be created from the UI;
  - deleting a folder flattened its content to the top level instead of moving it to the parent.
- **New panel** (`frontend/src/components/KnowledgeBase/`):
  - The tree shows article counts per folder, "empty folder" hints and nesting guides.
  - Expanded folders are remembered, and opening an article (also by link) reveals it.
  - Each item has a menu (⋮, right click or the keyboard): new article or subfolder here, import here, rename, move to…, pin, export the folder, copy the link, delete.
  - Drag and drop works before, after or into a folder, with a drop indicator. Touch uses a long press.
  - Pinned items are shortcuts at the top.
  - Search covers titles, tags, folders and article content, with the folder path and highlighted matches.
  - The keyboard follows the WAI-ARIA tree pattern (RTL).
  - The sidebar can be resized and hidden. On mobile it is a drawer.
  - Batch export has a filter, select all and folder paths.
- **API** (`routers/knowledge.py`):
  - tree integrity checks (`_check_parent`) on create and update of folders and articles, and on reorder;
  - reorder accepts only items of this company;
  - deleting a folder moves its content one level up and returns `moved_to`.
- **Tests:**
  - `tests/test_kb_tree.py` (3), `kbTree.test.ts` (8), `e2e/kb-sidebar.e2e.cjs` (25 checks, stable over 4 consecutive runs);
  - 466 backend tests pass;
  - the Mail2Priority API tests no longer depend on the real pause state of the host.
- **Known, not in this change:** the global header (`Header.tsx`) overflows on phone widths and shifts every page sideways; that needs a separate fix.

## [2.5.0] - 2026-09-30

Deploy: automatic (`update.sh` runs migration `f4d6a8c0e2b3` and restarts api, worker and beat). No manual steps.

### 2026-09-30: Mail2Priority — pause scanning
- **New:** a «עצור סריקה» / «חדש סריקה» button on the panel (permission `mail2priority.journal:write`, audited).
  - While paused, no scheduled or manual pass runs: «הפעל כעת» is disabled and the API answers 409. «נסה שוב» and the company choice only queue the email.
  - A pass that is already running stops before the next email, writes «⏹️» to its log, and still expunges the emails it has processed.
  - The pause is stored in the database (migration `f4d6a8c0e2b3`), survives restarts, and shows who paused and when.
  - After resume, the next scheduled pass runs one interval later.
- **Tests:** a pause/resume API case and a worker-loop stop case; 463 backend tests pass.
- **Deploy:** `alembic upgrade head`, restart api, worker and beat, build the frontend.

### 2026-09-30: Guide — production behind FortiGate on port 4444
- `deployment_guide.md` has a new section for the production move: a new subnet and external IP, a FortiGate VIP and policy, the port `portal.cloudapps.co.il:4444`, split DNS, outbound access, and the SSL and Duo settings.
- **Key point:** forward 4444 → 4444, not → 443. The http:// → https:// redirect (nginx 497) uses the port the request arrived on.
- No code change is needed.

### 2026-09-30: Dev host lost its address after a reboot (no code change)
- **The problem:** after the reboot DHCP gave the host 10.0.0.11 instead of 10.0.0.12, so the site at 10.0.0.12 was unreachable.
- **The fix:** 10.0.0.12 is now a fixed second address in `/etc/netplan/90-servicedesk-static-ip.yaml`; the DHCP address stays.
- **Note:** from the internet, getupway.com is reachable only from allow-listed IPs; that is by design.

## [2.4.0] - 2026-09-30

Deploy (automatic update, then on each server):
1. `update.sh` must install the new Python packages (`imap-tools`, `pyspnego`) and run `alembic upgrade head` (migration `e2b4d6f8a0c1`).
2. Restart `servicedesk-api`, `servicedesk-worker` **and `servicedesk-beat`**: beat carries the new Mail2Priority tick.
3. For the http:// → https:// redirect on the HTTPS port: `sudo bash app/scripts/install_tls_helper.sh`, then press "Apply" on the SSL page.
4. Mail2Priority starts in MOCK mode and without permissions: grant `mail2priority.*` to the groups that need it, and check the connections with the test buttons in its settings. The server must be able to reach the mail server's IMAP/SMTP ports and Priority.

### 2026-09-29: Mail2Priority — why emails were not processed, and test buttons in the settings
- **Diagnosis on the dev host:** every pass ended with `[Errno 110] Connection timed out`.
  - `webmail.mailee.co.il` (37.19.114.146) answers only port 443 from this host (62.56.232.13); IMAP 993/143 and SMTP 587/465/25 time out. Other IMAP servers (Gmail, Office 365) are reachable from here, so the block is on the mail provider's side, probably an IP allow-list. The provider has to open IMAP for this IP, or give the right host.
  - The saved Priority credentials are refused as well: `ApiUser` gets HTTP 401 on `pr.compu-center.co.il/…/test/`.
- **Fixes:**
  - IMAP connections time out after 30 s; before this, an unreachable server hung the pass for minutes.
  - The last run log explains the connection error in Hebrew: timeout, DNS, refused, login.
  - Port 143 now uses STARTTLS as the settings hint says; the original always used SSL.
- **Test buttons next to each settings section:**
  - Priority, IMAP (login, folder, how many emails the scan date covers) and SMTP (login only, no email sent), through `POST /api/mail2priority/settings/test/{priority,imap,smtp}`. They use the values typed in the form; an empty password means the stored one.
  - An attachment check (file name + size against the typed rules) and a scan agent check (beat alive, next and last pass, the error line of the last log).
- **Tests:** `tests/test_m2p_checks.py` and a new case in `test_m2p_api.py`; 459 backend tests pass.

### 2026-09-29: Mail2Priority module (support mailbox → Priority service calls)
- **What:** the standalone Mail2Priority service is now a portal module at `/mail2priority`, with the tabs לוח בקרה, ייבוא אנשי קשר and הגדרות.
  - The mailbox is scanned on a schedule. For each email the module opens a Priority ticket for the sender's contact, or appends a reply to an `SC########` ticket.
  - Attachments go to the ticket. Wix and שידורית form emails are parsed.
  - The customer gets an auto-reply. Processed emails get a subject prefix and are moved.
  - The journal has «נסה שוב» and a manual company choice for Many Companies. Customer contacts can be imported from Excel.
  - The business logic (docs/mail2priority/PLAN.md v14) is ported unchanged, together with all 8 original test files.
- **Replaced with the portal's stack:**
  - SQLite → PostgreSQL (migration `e2b4d6f8a0c1`);
  - the separate `FERNET_KEY` → the portal `ENCRYPTION_KEY`;
  - APScheduler in the API process → a Celery beat tick every 10 s plus Redis state and a lock (one pass at a time, fail closed without Redis);
  - the sync DB session in a thread → `AsyncSession.run_sync` in the Celery task;
  - Jinja2 / vanilla JS → React + MUI pages.
- **New in the portal:** permissions `mail2priority.journal`, `mail2priority.settings` and `mail2priority.contacts`, the module switch `mail2priority`, and audit events for settings changes and contact imports.
- **Deliberate differences from the original:**
  - the counters and the last log survive restarts;
  - an interval change applies on save;
  - IMAP UIDs are stored as BIGINT;
  - GET of the settings creates no row.

  Details are in docs/PROJECT_STATE.md §5.15.
- **New dependencies:** `imap-tools==1.15.0` and `pyspnego==0.12.2`. They were checked with `pip install --dry-run` in a clean venv.
- **Tests:** 93 new tests, 450 backend tests pass in total; vitest passes and the frontend builds.
- **Deploy:**
  1. `pip install -r requirements.txt` and `alembic upgrade head`.
  2. Restart the API, the worker and **beat** (beat carries the new tick).
  3. Build the frontend.
  4. The module starts in MOCK mode: no real tickets until MOCK is switched off in the settings.
  5. Stop the old standalone service if it watches the same mailbox.

### 2026-09-29: http:// on the HTTPS port redirects instead of "400 Bad Request"
- **The problem:** on production, `portal.cloudapps.co.il:11443` typed without `https://` opened as http:// and nginx answered "400 — The plain HTTP request was sent to HTTPS port". The certificate itself was fine.
- **The fix:** the helper template now has `error_page 497 =308 https://$host:$server_port$request_uri;` in the HTTPS server block, so plain HTTP on any HTTPS port goes to https:// on the same port.
- **Checked on the dev host:** `http://…:11443/ssl` redirects with 308 to `https://…:11443/ssl`.
- **Deploy:** after the next deploy, re-install the helper and press "Apply" on the SSL page, or re-apply the current state.

## [2.3.1] - 2026-09-29

Deploy: automatic. Then, on each server that uses the SSL page: `sudo bash app/scripts/install_tls_helper.sh` (installs the queue units, may restart api / worker).

### 2026-09-29: Portal SSL works under systemd NoNewPrivileges (production)
- **The problem:** on production the SSL page showed `sudo: The "no new privileges" flag is set`, because the API unit is hardened with `NoNewPrivileges=yes`. `/api/tls/status` answered 500, and uploading the `*.cloudapps.co.il` certificate could not work.
- **Queue mode, no sudo needed:**
  - the app drops a request into `/var/lib/servicedesk-tls/in`;
  - `servicedesk-nginx.path` starts the helper as root, which validates the request as before;
  - the answer appears in `/var/lib/servicedesk-tls/out`.

  `install_tls_helper.sh` creates the directories and the units. The app uses the queue when it is available and falls back to sudo otherwise.
- **Hardened units:** when `servicedesk-api` or `servicedesk-worker` has `ProtectSystem`, the script adds a drop-in with `ReadWritePaths` for `backend/data/tls` and the queue, then restarts the services.
- **Clearer errors:**
  - `/tls/status` never answers 500;
  - a storage write error on upload has a clear message;
  - a certificate that covers none of the site names (e.g. `*.cloudapps.co.il` with only `172.22.15.120` and `localhost`) says which name to add.
- **Checked on the dev host:** under `setpriv --no-new-privs`, sudo is refused but status and apply go through the queue in under a second. 340 tests pass.
- **After deploy, on production:** run `sudo bash app/scripts/install_tls_helper.sh`.

## [2.3.0] - 2026-09-29

Deploy: automatic (includes migration `d1a3c5e7f9b2`). Then, once on each server that uses the SSL page: `sudo bash app/scripts/install_tls_helper.sh`.

### 2026-09-29: Portal SSL on a non-standard public HTTPS port (NAT, e.g. pfSense 11443)
Migration `d1a3c5e7f9b2` (`system_settings.tls_https_port`). Re-install the helper on each server: `sudo bash app/scripts/install_tls_helper.sh`.
- **New setting "פורט HTTPS חיצוני".** Use it when port 443 of the external IP is taken and the firewall forwards another port.
  - nginx listens on 443 and on that port.
  - The HTTP→HTTPS redirect goes to `https://$host:<port>`, and so do the browser reachability check and the jump after applying.
  - A port change goes through confirm-or-revert.
- **Server names:** `localhost` and IP addresses no longer need to be covered by the certificate, but at least one name must be.
- **Checked:** port 11443 on the dev host's real nginx (listen, redirect, revert). New tests cover the helper template with a port, invalid ports and IP names.
- **Docs:** `deployment_guide.md` explains pfSense NAT, NAT reflection / DNS override, Cloudflare "DNS only", Let's Encrypt DNS-01 and the Duo URL with a port.

## [2.2.2] - 2026-09-28

Deploy: automatic. Then, once on each server that uses the SSL page: `sudo bash app/scripts/install_tls_helper.sh --reconfigure --diff`.

### 2026-09-28: SSL helper template keeps the site's logs, caching and timeouts
- **Found with `--diff` on production:** taking over the hand-made nginx site would have dropped its own log files, the browser caching of static files and `proxy_connect_timeout`.
- **What the template now has:**
  - `access_log` / `error_log` from `nginx.json`, path-validated;
  - `location ^~ /assets/`: 1 year, `immutable` (Vite file names are content-hashed);
  - `/static` cached for 7 days, `proxy_connect_timeout 30s` and `index index.html`.
- **The install script** reads `access_log`, `error_log` and the `proxy_pass` address from the current site when it writes `nginx.json` (with `--reconfigure` for an existing file). The default API address is `http://127.0.0.1:8000`.
- **Checked on the dev host:** the helper was re-installed and re-applied (HTTP, HTTPS and API are 200; `/assets/` sends `expires` and `immutable`).
- **Production, after the next deploy:** run `sudo bash app/scripts/install_tls_helper.sh --reconfigure --diff`.

## [2.2.1] - 2026-09-28

- **Fix for the production deploy of 2.2.0.** `pip install -r requirements.txt` failed with ResolutionImpossible: `certbot` and `pdfminer.six` need a newer `cryptography` than the pinned 44.0.0. The dev host had silently upgraded it to 50.0.1 when certbot was installed. `cryptography` is now pinned to `50.0.1`, the version all tests run with.
- **Check before every release:** the requirements are resolved in a clean virtualenv with `python3 -m venv /tmp/x && /tmp/x/bin/pip install --dry-run -r requirements.txt`.
- **Deployed to production** by GitHub Actions (run 36425251277, success). `update.sh` runs pip, migrations, the restart of api / worker / beat, the build and a health check. The SSL helper still has to be installed by hand on production if it is needed.
- **SSL helper on production:** the owner ran `install_tls_helper.sh` there and it succeeded (user `servicedesk`). Production runs in a closed network without a domain; `getupway.com` is the test domain of the dev host. The docs now say so.

## [2.2.0] - 2026-09-28

Domain monitoring rebuilt (full DNS / mail / SSL / registration report per domain, integrations, Excel export), feedback button with screenshots, Cisco Duo two-factor login, SSL management of the portal's own site, and fixes.

**Deploy to a server (in this order):**
1. `cd backend && venv/bin/pip install -r requirements.txt`. New packages: `dnspython`, `httpx`, `tldextract`, `duo_universal`, `certbot`, `certbot-dns-cloudflare`; `python-whois` was removed.
2. `alembic upgrade head`. Migrations `d4a6c8e0f2b1`, `e5b7d9f1a3c4`, `f6c8e0a2b4d5`, `a7d9f1b3c5e7`, `b8e0a2c4d6f8`, `c9f1b3d5e7a9`.
3. Restart **api, worker and beat**. New Celery tasks: `scan_domain`, `scan_all_domains_periodic`, `tls_issue`, `tls_renew_daily`, `tls_revert_unconfirmed`.
4. `cd frontend && npm run build`.
5. Once per server, as root: `sudo bash scripts/install_tls_helper.sh`. This is needed only for the SSL page; the current nginx is not changed until "Apply" there.
6. Outbound access the server needs:
   - DNS (53) and WHOIS (43);
   - HTTPS to RDAP, crt.sh, Cert Spotter, HackerTarget, InternetDB, Duo (`api-*.duosecurity.com`) and Let's Encrypt;
   - SMTP (25) to the domains' mail servers.

   Inbound: ports 80 and 443 for HTTPS / Let's Encrypt HTTP-01.

### 2026-09-28: Duo — the redirect URI must be https://
- Turning 2FA on failed with Duo's `invalid_grant: Redirect URI 'http://getupway.com/login/duo-callback' must begin with 'https://'`. The Duo dialog had pre-filled the portal URL from a page opened over HTTP.
- The portal URL in the Duo settings now accepts only `https://`, with a Hebrew 422 message; the dialog suggests the https:// form of the current address.
- `redirect_base` upgrades an http:// base to https:// when the portal serves HTTPS (`tls_https`). Otherwise it returns a clear error instead of sending the user to a Duo error page.
- On this host the stored value was fixed to `https://getupway.com`.
- Tests added to `test_mfa.py`.

### 2026-09-28: Portal SSL — no more lock-out when HTTPS is not reachable
Incident: the owner issued a Let's Encrypt certificate for getupway.com and turned on the HTTP→HTTPS redirect. The router forwards only port 80 to this host, so browsers outside could not open HTTPS and the site "hung"; the login POST of an already open page also broke, because a 301 turns it into a GET. Access was restored by keeping HTTPS on without the redirect. Migration `c9f1b3d5e7a9` (`system_settings.tls_pending`); re-run `sudo bash scripts/install_tls_helper.sh` on every server.

- **Confirm or revert:** a risky change (HTTPS on/off, redirect or HSTS on) is reverted automatically after 3 minutes unless the SSL page confirms it from the new address (`POST /api/tls/confirm`, Celery task `tls_revert_unconfirmed`). A banner shows a pending change.
- **Browser check first:** to force HTTPS, the page first turns HTTPS on without the redirect, then checks from the user's own browser that `https://<host>` opens. Only then does it turn the redirect on; otherwise it explains that port 443 or the certificate is the problem.
- **Redirect code:** the HTTP→HTTPS redirect is now `308`, which keeps the request method.
- **HSTS:** the API no longer sends a fixed one-year `Strict-Transport-Security` header. HSTS comes only from nginx, and only when it is enabled in the SSL settings.

### 2026-09-28: SSL certificate management of the portal's own site (Let's Encrypt, upload, self-signed)
Migration `b8e0a2c4d6f8` (`tls_certificates`, `tls_events`, `system_settings.tls_*`). New deps: `certbot==5.8.0` and `certbot-dns-cloudflare==5.8.0`.
**One-time root step on each server:** `sudo bash scripts/install_tls_helper.sh`. Then `pip install -r requirements.txt`, `alembic upgrade head`, restart api / worker / beat (new tasks `tls_issue` and `tls_renew_daily`), and `npm run build`.

- **Creator page `/ssl`** ("תעודת SSL של הפורטל" in the user menu). It shows what the site actually serves (a live check over 127.0.0.1:443 with SNI) and has the site settings: server names, HTTPS on/off, HTTP→HTTPS redirect, HSTS.
- **Certificate sources:**
  - Let's Encrypt, free: HTTP-01 through the ACME webroot, with a reachability test first; or DNS-01 through a Cloudflare integration, which also works for internal servers and wildcards. Staging mode is available. Issuance runs in Celery.
  - Upload: PEM/DER files or pasted text, or PFX/P12. Encrypted keys, chain reordering, and checks that the key matches and the certificate is not expired are supported.
  - Self-signed, for internal hosts.
- **Automatic renewal:** daily at 04:15 UTC, 30 days before expiry; the active certificate is re-applied to nginx. Creator gets an e-mail when the active certificate expires within 14 days.
- **The only privileged piece is the root helper** `/usr/local/sbin/servicedesk-nginx` (`scripts/tls/servicedesk-nginx`), run through a sudoers rule limited to that one command.
  - It writes the portal's nginx site from its own template, taking only validated flags and names, and reads certificates only from the app store after an openssl key/certificate check.
  - It runs `nginx -t` and rolls back on failure, keeps backups, and picks the `http2` syntax for the installed nginx version.
- **Takeover of the nginx site:** the existing file is not touched until the first "Apply". If that file already serves HTTPS, a warning is shown first.
- **Keys:** private keys stay on the server (0600) and are never returned by the API.
- **Tests:** `backend/tests/test_tls.py` (parsing, PFX, chain order, helper template, API; the helper and certbot are fakes) and `frontend/e2e/ssl.e2e.cjs` (with `E2E_APPLY=1` it really switches nginx and reverts).
- **On this host:** the helper is installed and nginx is now portal-managed, still HTTP-only as before; the new file matches the old one plus the ACME location. HTTPS on/off, rollback, and a Let's Encrypt staging request were verified.

### 2026-09-27: Two-factor login with Cisco Duo
Migration `a7d9f1b3c5e7` (`users.mfa_enabled`, `mfa_enabled_at`; `system_settings.duo_*`, `portal_url`). New dependency `duo_universal==2.3.1`. Deploy: `pip install -r requirements.txt`, `alembic upgrade head`, restart the API, `npm run build`. The server needs outbound HTTPS to `api-*.duosecurity.com`.

- **Duo Web SDK v4 (Universal Prompt).**
  - Creator enters the Client ID, the Client Secret (encrypted, never shown again) and the API hostname under "אימות דו-שלבי (Duo)" on the Users page, and can test the connection there.
  - The same dialog sets the name sent to Duo (username or e-mail) and the portal URL used for the redirect back.
- **Per user, off by default.**
  - A user can turn two-factor on for themselves from the user menu; one successful Duo login is required first.
  - Creator can turn it on or off for anyone from the 2FA column on the Users page. **Only Creator can turn it off.**
- **Login:** after the password, the browser goes to Duo and returns to `/login/duo-callback`, where the session token is issued.
  - The pending login is kept in Redis for 10 minutes and can be used once.
  - A password change or logout-all between the two steps cancels it.
  - Without Redis, two-factor login fails closed.
- **When Duo is unreachable,** only Creator users can request a one-time 6-digit code by e-mail: valid 10 minutes, 5 attempts, a new code at most once a minute. Everyone else sees "Duo unavailable" with a retry button.
- **When Creator switches Duo off,** accounts with two-factor on log in with the password alone. This is audited, and the settings dialog shows a warning.
- **Audit events:** `LOGIN_PASSWORD_OK`, `LOGIN` with `details.mfa`, `MFA_DUO_FAILED`, `MFA_DUO_UNAVAILABLE`, `MFA_EMAIL_SENT`, `MFA_EMAIL_FAILED`, `MFA_ENABLE`, `MFA_DISABLE`, `DUO_SETTINGS`, `LOGIN_MFA_SKIPPED`.
- **The login page is now in Hebrew** and shows the server's message, for example the lockout text, instead of a generic English error.
- **Tests:** `backend/tests/test_mfa.py` (8). The four pre-session MFA routes are added to the `PUBLIC` list of `test_rbac_inventory.py` on purpose.

### 2026-09-27: Feedback — closing e-mail to the reporter; red-panda icon saved
Migration `f6c8e0a2b4d5` (`feedback_reports.reporter_notified_at`, `reporter_notified_by`, `reporter_message`).

- **"עדכן את המדווח במייל"** on the report card (Creator) e-mails the technician who sent the report and sets the status at the same time.
  - Starting texts are provided for "טופל" (separate ones for a bug, a suggestion and a question), "בטיפול" and "לא יטופל", and can be edited before sending.
  - The e-mail shows the status and quotes the original report; Reply-To is the Creator who sent it.
  - The endpoint is `POST /api/feedback/{number}/notify-reporter`. If sending fails, it returns 502 and the status is not changed.
  - The card shows when the reporter was notified and by whom. A closed report whose reporter was not notified shows a hint; the list marks notified reports.
- **The red-panda icon** approved by the owner is saved as `frontend/src/assets/brand/red-panda.svg`, with PNG renders at 64, 128, 256 and 512 and a README. `backend/app/assets/red-panda-128.png` is now embedded in both feedback e-mails. The PNGs were rendered with headless Chrome through `playwright-core`: open the SVG in a page sized N×N and take a screenshot with `omitBackground: true`.

### 2026-09-27: Feedback button (red panda) — bug reports and suggestions by e-mail
Migration `e5b7d9f1a3c4` (tables `feedback_reports`, `feedback_attachments`; `system_settings.feedback_recipients`). Deploy: `alembic upgrade head`, restart the API, `npm run build`. Screenshots are stored in `backend/data/feedback/`, which is not part of the `pg_dump` backups.

- **Floating button** with a hand-drawn red-panda SVG on every page for signed-in users.
- **Opening the form** captures the visible page automatically. The form has: bug / suggestion / question, severity, title, description, steps to reproduce, expected and actual result.
- **Screenshots:** up to 6. Capture the page again, take a real browser screen capture (HTTPS only), paste with Ctrl+V, drag in, or attach a file. Each screenshot can be marked up with a rectangle, an arrow or a pen.
- **Optional technical data:** recent JS errors and `console.error`, failed API calls (axios interceptor), recent pages, screen and browser. It is kept in memory only and sent only with a report.
- **After submitting:**
  - the report is stored and e-mailed to `system_settings.feedback_recipients` (empty = all Creator users);
  - SMTP: the system SMTP, otherwise the domain module's SMTP;
  - screenshots are inline, the diagnostics are attached as JSON, Reply-To is the author, and the mail links to the report;
  - the recipient on this host is set to alex@cloudapps.co.il: the Creator account's own address is a placeholder.
- **Creator page `/feedback`** ("דיווחים והצעות" in the user menu): status workflow, screenshots, diagnostics, internal note, resend e-mail, delete, recipient settings.
- **Security:** submitting needs any signed-in user, limited to 20 per hour; everything else is Creator only. Images are validated with Pillow (PNG/JPEG/WEBP/GIF only, 8 MB each, 25 MB total). Files are served only through the API with `CSP default-src 'none'`.
- **Other:** `frontend/src/version.ts` (`APP_VERSION`) replaces the version hard-coded in `Footer.tsx`. `domain_email_service` can now send attachments and inline images (`MailAttachment`, `resolve_any_smtp`).
- **Tests:** `backend/tests/test_feedback.py`, `frontend/e2e/feedback.e2e.cjs`.

### 2026-09-27: Domain monitoring — clearer "certificate does not match the name"
- The `tls.hostname_mismatch` finding now lists the names the certificate covers, its owner name (CN), and which name is missing.
- The advice now suggests what to do: add the name to the certificate, install a separate one, or point the name elsewhere.
- The SSL tab shows the certificate's names on hover and marks a mismatch explicitly.
- Found on `mailee.co.il`: its root name returns the mail server certificate `webmail.mailee.co.il`, which does not include `mailee.co.il`.

### 2026-09-27: Tabs no longer jump on hover (whole app)
- The global `button` / `button:hover` / `button:focus` rules in `frontend/src/index.css` hit every MUI component, because MUI renders `<button>` too. On hover a tab was filled blue with unreadable text and shifted 1px (`translateY`); after a click it kept a 2px focus outline.
- The rules now apply only to plain buttons (`button:not(.MuiButtonBase-root)`). MUI components use their own theme styles, so the intended 1px lift of `MuiButton` from `theme/index.ts` stays.

### 2026-09-27: Domain monitoring — Excel export
- "ייצוא לאקסל" on the domain list exports everything into one workbook; the same button on a domain page exports that domain only. Endpoints: `GET /api/domains/export.xlsx` and `GET /api/domains/{id}/export.xlsx`, both need `domains:read`.
- Built by `app/services/domain_export.py` from the latest full scan of each domain.
- 16 right-to-left sheets with filters and a frozen header: domains, findings (coloured by level), registration and owner, contacts, DNS names, DNS records, names that no longer exist, MX, SPF/DMARC/DKIM, blacklists, SSL certificates, web, name servers, IP addresses, changes (last 90 days, or the whole history for one domain), and data sources.
- Values that start with `=` are written as text, never as formulas. All 44 domains take about 2 s and 200 KB.

### 2026-09-27: Domain monitoring rebuilt
Migration `d4a6c8e0f2b1` (tables `domain_scans`, `domain_changes`, `domain_integrations`; new columns in `domains` and `domain_settings`; the module SMTP password is moved to `smtp_password_enc`, Fernet). New Python deps: `dnspython`, `httpx`, `tldextract` (`python-whois` removed). Deploy: `pip install -r requirements.txt`, `alembic upgrade head`, restart **api, worker and beat** (new tasks `scan_domain`, `scan_all_domains_periodic`), then `npm run build`.

- **Domain page** `/domains/:id` (click a domain in the list). Tabs:
  - overview with findings and advice;
  - registration and owner: registrant, contacts, registrar, dates, statuses, history, raw WHOIS;
  - every DNS name found, with IPs, IP owner (ASN) and source; all records, a type filter and CSV export;
  - mail: MX, PTR, provider, SMTP/STARTTLS, SPF lookup count, DMARC, DKIM, MTA-STS, TLS-RPT, BIMI, blacklists;
  - SSL and web for up to 25 names: TLS versions, HTTPS redirect, security headers;
  - name servers: authority, SOA serial, delegation, open recursion, DNSSEC, AXFR;
  - security: open ports and CVEs from Shodan InternetDB, VirusTotal, Safe Browsing, AbuseIPDB;
  - history: changes, past scans, sent e-mails.
- **Full scan engine** `app/services/domain_intel/`, fully async:
  - runs in Celery on demand and nightly at 01:30 UTC;
  - names come from crt.sh, Cert Spotter, HackerTarget, a wordlist, AXFR and the optional integrations;
  - the last 30 reports are kept; changes between scans are recorded and can be e-mailed (NS, MX, registration, blacklist, invalid certificate; all DNS changes / new names optional).
- **Optional integrations** (dialog "אינטגרציות"): Cloudflare (several accounts, exact zone records, import of all zones), SecurityTrails, VirusTotal, AlienVault OTX, Google Safe Browsing, AbuseIPDB. Keys are encrypted and write-only. Without any of them the scan still uses every public source; each keyless source can be switched off.
- **List page:** health column, owner / DNS provider / mail provider, filters, sorting by any column (sorting did not work before), 7-day change feed, check buttons only for users with write access.
- **Settings:** module SMTP or the system SMTP, notification days and types, e-mail template; recipients can be paused.
- **Fixed** (docs/DOMAIN_EVALUATION.md):
  - an expired or mismatched certificate returned no date and no alert (M1);
  - mail-only domains without an A record were flagged as errors (M2);
  - `.il` WHOIS without expiry crashed (M3);
  - "check now" blocked the whole API (M4);
  - only one e-mail was sent when both expiries fell on the same day (M5);
  - expired items never alerted (M6);
  - URLs were not normalized, and renaming to an existing domain gave a 500 (M8);
  - UI issues: buttons shown without permission, wrong "added" count (M9);
  - the module SMTP password was stored in plain text, port 465 was not supported and login errors were ignored (M10);
  - `.xls` was accepted but could not be read, and a header-less Excel file lost its first row (M11);
  - the domain name was not HTML-escaped in e-mails (M12).
- Celery tasks of the module are bound to `celery_app`: a `shared_task` queued from the API went to Celery's default broker, not Redis.
- Tests: `backend/tests/test_domains.py` (34), `frontend/e2e/domains.e2e.cjs` (16 checks).
- After the first scan of all 44 domains:
  - DS records are read directly from the parent zone's server, because systemd-resolved answered DS queries with SERVFAIL and every signed zone looked unsigned;
  - a signed zone without DS at the registrar is now a warning ("DS missing"), not "DNSSEC invalid"; dnspython's signature check needs a newer `cryptography`, so it is reported as unknown and trust is decided by matching DS to the KSK;
  - an NS name with one dead address among several working ones is a warning, not a failure;
  - privacy-proxy owners ("Registration Private") are shown as hidden;
  - a TLD without public registry data (`.gr`) is no longer a check error.

### 2026-09-27: Domain monitoring analysis
- Added `docs/DOMAIN_EVALUATION.md`: review of the domain tracking module (13 bugs, M1–M13, verified on the 44 live domains), what DNS/WHOIS/RDAP/crt.sh data is actually obtainable, and the plan to keep the tables and API while rewriting the check engine and adding a per-domain page. No code changed yet.

## [2.1.0] - 2026-09-27

Production was updated to this version on 2026-09-27 by the Claude agent on the production server; `update.sh` now uses `git fetch` + `reset --hard origin/main`, so it works with the rewritten history.

Diagram module rebuilt on self-hosted draw.io, and diagrams linked to knowledge-base articles. Deploy: `alembic upgrade head` (migrations `b7d4e2a9c1f0`, `c3e8f1a2d4b6`), then `npm run build`. The build installs draw.io into `vendor/drawio` and needs internet access the first time. nginx needs the `location ^~ /drawio/` block from `deployment_guide.md`.

### 2026-09-27: Diagrams linked to KB articles
- Update: diagrams open in a new tab, both from the linked-diagrams block and from links in the article text, so the article stays open.
Migration `c3e8f1a2d4b6` (table `kb_article_diagram_links`). Deploy: backend first, then `npm run build`.

- **Linked diagrams under an article.**
  - The diagram toolbar button "מאמרים מקושרים (N)" replaces "קישור למאמר", which only copied a URL; it opens a checklist of company articles.
  - Linked diagrams appear under the article, next to its attachments, with previews and names; a click opens the diagram.
  - In edit mode the article can also link or unlink diagrams itself ("קשר דיאגרמה").
  - Links are limited to one company, need `portfolio.kb:write`, and cascade when either side is deleted.
- **Diagram link inside the article text.**
  - New editor toolbar button "קישור לדיאגרמה": pick a diagram and give the link your own text (defaults to the selected text or the diagram name).
  - Links look like `/portfolio/<company>/diagram?open=<id>`; the portfolio page opens the diagram from `?open=`, and clicks in an article navigate without a page reload.
- **Fixed.**
  - Saving only a preview no longer changes a diagram's "updated" date.
- **Tests.**
  - `test_article_diagram_links`, a sanitizer test for diagram links, and 6 new e2e checks in `e2e/diagram.e2e.cjs` (21 in total).
  - 226 backend tests pass.

### 2026-09-26: Diagram editor replaced with self-hosted draw.io
Implements option A of `docs/DIAGRAM_EVALUATION.md` and fixes D1–D13 there. Deploy: backend first (`alembic upgrade head` → migration `b7d4e2a9c1f0`, restart API), then `npm run build`. The build runs `scripts/install_drawio.sh` first; the nginx block `location ^~ /drawio/` is in `deployment_guide.md`.

- **Editor.**
  - draw.io 31.5.3 (Apache-2.0) is served from our own host (`vendor/drawio`, pinned version and checksum) and embedded with the JSON protocol.
  - It runs in a sandboxed iframe without `allow-same-origin`, so it cannot read the app token.
  - The UI is in Hebrew and gets real shapes, connectors with labels and arrows, containers, layers, alignment, copy/paste, PNG/SVG/PDF export and Visio (.vsdx) import/export.
  - Libraries: our "CloudApps MSP" (37 MSP devices with IP/VLAN/description fields) plus Network, Active Directory, Office, Azure, Rack and flowcharts; Cisco, AWS, GCP and more via "more shapes".
- **Saving.**
  - Debounced autosave with `base_version`: a concurrent save by someone else returns 409 and a choice ("load latest" / "save mine as a copy") instead of a silent overwrite.
  - Edits made during a save are queued, and edits are no longer lost when leaving the tab.
  - Documents are stored as uncompressed XML (defusedxml validation, 10 MB limit).
- **History.**
  - Version snapshots (at most one per 10 minutes per user, always before a restore) with read-only view and restore.
- **List.**
  - Real SVG previews (inert `<img>`; the endpoint sends `CSP default-src 'none'`), generated on first open for converted diagrams.
  - Rename, duplicate, import `.drawio`, author and version shown.
  - "Link to article" copies a KB article URL to put on a shape.
- **Migration.**
  - The 6 existing diagrams were converted: positions, labels, IP/VLAN/description, colors, groups → containers, edges with the same connection points.
  - The old graph is kept in `legacy_json` for downgrade.
- **Removed.**
  - The React Flow editor (InfraDiagramEditor, ShapeLibrary, PropertiesPanel, DiagramToolbar, nodes) and zustand. React Flow and dagre stay for the network map.
- **Fixed on the way.**
  - The global security-headers middleware no longer overwrites a stricter CSP set by an endpoint.
  - API tests share one TestClient (`tests/conftest.py`): separate event loops broke the DB pool when several API test modules ran together.
- **Tests.**
  - `tests/test_diagrams.py` (conversion, XML validation, conflicts, versions, previews, permissions): 220 backend tests pass.
  - `e2e/diagram.e2e.cjs`: 15 checks, including sandbox isolation, conflict handling and uncompressed storage; passes against both the dev server and the nginx production build.

## [2.0.0] - 2026-09-26

Major release that bundles everything below dated 2026-09-26: RMM removal, security fixes, new KB editor (TipTap) and document import, OCR, and the RBAC rework. Breaking: the permission format changed (migration `f1a2b3c4d5e6`), everyone must log in again, and the API refuses to start without a proper `SECRET_KEY`.

### 2026-09-26: Diagram module analysis (docs only)
- `docs/DIAGRAM_EVALUATION.md`: how the infrastructure diagram editor works, bugs D1–D14 (autosave can lose edits, device type does not change the icon, fixed connection directions, no edge labels/arrows, groups do not contain nodes, export PNG is clipped), and options: self-hosted draw.io embed (recommended) vs. extending React Flow.

### 2026-09-26: Git history cleaned of secrets
- History rewritten with `git filter-repo`:
  - `backend/.env.bak` (contained the current Fernet `ENCRYPTION_KEY`), `backend/app/rmm_ca/ca.key`, `backend/test.db` and `backend/scripts/add_alex.py` (contained a real server password) were removed from every commit;
  - hard-coded seed passwords were replaced with `***REMOVED***`.
- All branches and tags were force-pushed, so every commit hash changed and existing clones must be re-cloned.
- gitleaks reports no leaks afterwards.
- `celerybeat-schedule`, `*.env.bak` and `backend/test.db` are now git-ignored.
- The leaked secrets still have to be rotated: the sudo password and `ENCRYPTION_KEY`.

### 2026-09-26: RBAC rework (users, groups, permissions, sessions)

Implements `docs/RBAC_REWORK_PLAN.md` (owner's decisions recorded there); fixes `docs/RBAC_AUDIT.md` V1–V14 and F1–F8.

Deploy steps (order matters):
1. Backend: `alembic upgrade head` (migration `f1a2b3c4d5e6`), then restart `servicedesk-api`, `servicedesk-worker` and `servicedesk-beat`.
2. `backend/.env` needs a `SECRET_KEY` of at least 32 characters (the API refuses to start otherwise) and a valid Fernet `ENCRYPTION_KEY`.
3. nginx: add `location ^~ /static/attachments/ { return 404; }` and the same for `/static/kms_attachments/` before `location /static` (see `deployment_guide.md`), then reload nginx.
4. Then `npm run build`.

Everyone has to log in again: the token format changed.

### Security
- **Permission catalog** in `app/core/permissions.py` is the single source of truth.
  - Groups store a flat, validated map `{key: none|read|write}`.
  - "Management" is split into `companies`, `tickets.forms`, `system.smtp`, `system.modules` and `system.backup`.
  - Users is split into `users`, `users.groups` and `users.audit`.
  - Portfolio gains `portfolio.notes` and a real `portfolio.home`.
  - `GET /api/rbac/catalog` serves the catalog to the UI.
- **No privilege escalation.**
  - Non-Creators cannot edit their own account or group.
  - Groups can only be assigned or edited within the actor's own permissions.
  - System groups are editable only by Creator, and `is_system` is no longer client-settable.
  - The last active Creator is protected, and nobody deletes or deactivates themselves.
  - Creator is identified by `user_groups.is_superuser`, not by the group name.
- **Passwords.**
  - Users change only their own password (old password required; other sessions end; a new token is returned).
  - Only Creator resets others' passwords (`POST /users/{id}/reset-password`), which sets a temporary password and forces a change.
  - The `password` field was removed from `PUT /users/{id}`.
  - New users get a temporary password that must be changed at first login.
  - Policy: 10–128 characters, no username, not a common password.
- **Sessions.**
  - JWT carries the user id, `ver` (`users.token_version`) and `jti`; the lifetime is 12 hours instead of 8 days.
  - Password change or reset, deactivation and "log out everywhere" invalidate old tokens.
  - `POST /auth/logout` revokes the current token; `/auth/logout-all` and `/users/{id}/logout-all` end all of a user's sessions.
  - An account is locked for 15 minutes after 10 failed logins.
  - Usernames and emails are case-insensitive, with unique lower-case indexes.
- **Fail-closed authorization.**
  - The fail-open `RBACMiddleware` was removed; every route has its own dependency.
  - `tests/test_rbac_inventory.py` fails on an unguarded route.
  - Module switches are enforced on the backend for all modules.
  - Users without a group were moved to the system group "ללא הרשאות".
- **Audit.**
  - Only denials and changes are logged, with before/after `details` for users, groups and modules.
  - Cleanup is Creator-only and keeps at least 90 days.
- **Backups.**
  - Restore, directory browsing and `backup_path` changes are Creator-only.
  - Restore validates the file name.
  - The Docker fallback no longer uses `shell=True` (command injection through the path).
- **Files.**
  - KMS attachment download checks zone and owner.
  - FastAPI no longer serves `attachments/` or `kms_attachments/` under `/static`; nginx still needs the rule from step 3.
  - `/upload` accepts only PNG/JPEG/GIF/WebP/BMP/MP4/WebM (no SVG), up to 50 MB, with random file names.
- `DEBUG` and `SQL_ECHO` settings are off by default (tracebacks no longer reach clients, SQL is no longer logged).
- `backend/.env` got the Fernet `ENCRYPTION_KEY`; before this, saving SMTP passwords failed.
- Removed `backend/scripts/add_alex.py`, `seed_alex.py` and `seed_admin.py`: they no longer ran (`UserRole` is gone) and hard-coded passwords (one of them is a real server password and remains in git history, so it must be changed). Replaced by `scripts/create_superuser.py`, which prompts for the password and applies the policy.

### Fixed
- Users with only ticket submission can open the ticket form (it used to need "management").
- A users admin can list groups.
- Portfolio editors can save the company card and employee field settings without `companies:write`.
- KMS users can paste images.
- The KMS personal zone works without the general-zone permission.
- Deleting a user no longer fails on audit rows, notes or attachments (FKs are now `ON DELETE SET NULL`).
- KB/KMS attachment files are deleted from disk together with their articles, personal folders and the 30-day KMS purge.

### Frontend
- `checkPermission` reads `/auth/me.permissions` (no own inheritance logic).
- Routes are guarded by permission and module; `/` redirects to the first allowed section; there is a "no access" screen.
- The group editor is rebuilt from the catalog (Hebrew levels, whole-category buttons, locked levels above your own, change counter).
- The users page:
  - buttons by permission;
  - Creator-only password reset;
  - "log out everywhere";
  - no password field when editing.
- Everyone gets "שינוי סיסמה" and "יציאה מכל המכשירים" in the user menu; the forced change dialog accepts the new token.
- A 401 interceptor sends the user to the login page.
- Module switches moved to `GET/PUT /api/system/modules`.

### Tests
- `tests/test_permissions.py` and `tests/test_rbac_inventory.py`.
- `tests/test_rbac_api.py`: 22 end-to-end rule checks on the real DB with temporary `rbactest_*` users.
- 204 backend tests pass; editor e2e passes 43/43.

### 2026-09-26: RBAC audit and rework proposal (docs only)

### Added
- `docs/RBAC_AUDIT.md`: audit of users, groups and permissions, with vulnerabilities V1–V14 and permission bugs F1–F8. The file had been truncated mid-section and is now complete.
- `docs/RBAC_REWORK_PLAN.md`: proposed rework, awaiting the owner's decision. It covers:
  - a permission catalog in code, and splitting "management" into separate categories;
  - anti-escalation rules;
  - passwords: users change only their own, Creator resets anyone's;
  - fail-closed guards, session revocation and protected attachments;
  - migration of existing groups, done in three stages.
- No code changed. Verified during the audit: `ENCRYPTION_KEY` is missing from `backend/.env`, so `encrypt_password()` raises `ValueError` (saving an SMTP password would return 500).

### 2026-09-26: Large PDF import (nginx) and Word-manual fidelity

### Fixed
- **Importing PDFs larger than 1 MB failed.** nginx rejected them with 413 before the API, because of its default `client_max_body_size` of 1 MB. The same limit silently broke KB attachments over 1 MB (advertised limit is 600 MB). The nginx site now sets `client_max_body_size 600m` and `proxy_read_timeout/proxy_send_timeout 300s` for long OCR/LibreOffice imports; `deployment_guide.md` is updated.
- **Import error messages:** the import UI now shows a Hebrew message for 413 (file too large) and 504/timeout instead of a generic error.
- **PDF import of Word manuals:**
  - **Table of contents:** dot leaders and page numbers are removed, and the leader acts as a bidi segment separator ("של iTest", not "של 4 ...... iTest").
  - **Bordered/shaded note boxes** are no longer imported as broken tables; they become info callouts.
  - **Repeated template images** (footer bands and logos on most pages) are skipped: 73 → 47 images on the test manual. Running footers are compared without page numbers.
  - **Brackets split across lines** follow a document-level mirroring vote.
  - **Headings keep their numbers** ("1. כללי").
  - **Lists:**
    - Word sub-bullets ("o" in Courier New, Wingdings) are recognised;
    - Hebrew letter numbering (א. ב.) is rendered with `list-style-type: hebrew` and the correct `start`;
    - English continuation lines of RTL list items stay in the item.
- **Tests:** added a regression test on a private 27-page Word 2016 manual (23 backend tests).

### 2026-09-26: New article editor (TipTap) and OCR for broken/scanned PDFs

Deploy steps:
- Backend:
  - `pip install -r requirements.txt`;
  - optional `apt install tesseract-ocr tesseract-ocr-heb` (OCR);
  - restart the API.
- Frontend: `npm install --legacy-peer-deps && npm run build`. Quill packages are removed.
- No DB migration: existing Quill-era articles are converted when opened in the editor and render as before.

### Changed
- **Article editor replaced: Quill 2 + quill-better-table → TipTap 3 (ProseMirror, MIT)** for the portfolio KB and the internal KMS (`src/components/RichTextEditor/`).
  - **Hebrew:** per-paragraph direction by the share of Hebrew letters, the same rule as read mode. Automatic direction is not stored; toolbar RTL/LTR buttons store `dir`.
  - **Tables:** real tables with a header row, merge/split and column resize.
  - **Blocks:** callouts (info/warning/success/danger), task lists, code blocks with syntax highlighting (PowerShell, CMD, Bash, SQL, …).
  - **Media and links:** image upload on toolbar, paste and drop, with resize; links and wiki links to other articles.
  - **HTML blocks:** raw HTML is now a proper node with preview, edit and delete.
  - **Paste from Word:** cleaned up on paste.
  - **Toolbar:** in Hebrew.
- Quill-era HTML is converted on load (`prepareHtmlForEditor`): `ql-align-*`, `ql-direction-rtl`, Quill code blocks, better-table tables, bullet `ol`.
- Read mode highlights code blocks with lowlight/highlight.js, and styles callouts and task lists.

### Added
- **PDF import with OCR** (`app/utils/kb_ocr.py`, Tesseract `heb+eng`):
  - pages with a broken text layer are recognised with OCR, for example WeasyPrint PDFs where Hebrew glyphs map to empty text and spaces to whole phrases;
  - scanned pages are recognised with OCR instead of being imported as an image.
- **OCR words are cross-checked with the PDF layer:**
  - intact English terms, versions and code chips come from the PDF;
  - script is inferred from the glyph font;
  - low-confidence words are re-recognised per script from a 400-DPI crop;
  - icon and border noise is dropped;
  - geometric word-level reading order, merged same-line segments, numbered headings.
- `<ol start>` is kept for numbered lists split by paragraphs.
- **Tests:**
  - backend: OCR tests (a generated Hebrew scan, and a private customer fixture in the git-ignored `tests/fixtures/private/`) and a sanitizer test for TipTap attributes — 22 backend tests;
  - frontend: vitest unit tests for `articleHtml.ts` (happy-dom) and a Playwright e2e test of the editor, `frontend/e2e/editor.e2e.cjs` (43 checks).

### Fixed
- **Import from the UI failed with 422.** The rebuilt frontend was served while the API still ran old code. The API was restarted, and the client keeps sending the legacy `format` hint.
- **Editor, found by e2e:**
  - an image inserted and still selected was replaced by the next insert;
  - Ctrl+Home and Ctrl+End did not move the cursor.
- **Read mode:** paragraphs inside list items got their own direction; they now follow the list.

### Removed
- `quill`, `react-quill-new`, `quill-better-table`, the Quill `kbHtml` blot, the `quill-better-table` type stub, `.ql-*` CSS in `App.css` and the Vite `optimizeDeps` for Quill.

### 2026-09-26: Knowledge base import, HTML blocks, Hebrew rendering

Deploy steps:
- `pip install -r requirements.txt`: new packages pdfplumber, pdfminer.six, pypdfium2, pillow, tinycss2, plus bleach, slowapi and requests, which were used but not pinned before.
- Optional: install LibreOffice on the server for `.doc/.odt/.rtf/.xls/.ods` import.
- Frontend: `npm install --legacy-peer-deps && npm run build`.
- No DB migration.

### Added
- **Document import rewritten.** `app/utils/kb_import.py` dispatches by file extension; PDF lives in `app/utils/kb_pdf.py`.
  - **PDF:** glyph-level layout reconstruction with pdfplumber. It produces correct Hebrew logical order with spaces and punctuation, paragraphs from wrapped lines, headings by font size, bold/italic/code runs, `<pre>` for monospace lines, bullet and numbered lists with nesting, RTL tables with header detection, and images at their position.
  - **PDF clean-up:** page numbers and running headers/footers are dropped. Scanned pages are imported as images with a warning.
  - **PDF producers handled:** LibreOffice/Word (logical brackets) and Chrome/Skia (mirrored brackets, vector bullets), as well as the app's own xhtml2pdf export.
  - **DOCX:** monospace paragraphs become `<pre>`; Hebrew and English style maps; header rows become `thead/th`; single `<p>` in cells is unwrapped; BMP/TIFF images are converted, EMF/WMF are skipped with a warning.
  - **New formats:** `.doc/.odt/.rtf` and `.xls/.ods` via LibreOffice; `.html/.htm`; `.csv`; `.md/.log`.
  - **TXT:** encoding detection including Windows-1255, escaping, links, `=====` becomes `<hr>`.
  - **XLSX:** all sheets, header row, date formatting.
  - **Endpoint:** returns `warnings[]` and `images_count`, and accepts `folder_id`. Parsing runs in a threadpool. User-facing errors in Hebrew come back as 422. Size limit 50 MB. `updated_at` is set.
- **HTML blocks in the KB editor.** Toolbar button `</>` opens a dialog with the code on one side and a live preview on the other. The block is stored as `<div class="kb-html-block">`, and double-clicking it edits or removes it. Markup Quill cannot represent (`hr`, styled `div`, `details`, figures, nested tables) is wrapped into such blocks automatically when an article is opened for editing, so it is no longer silently dropped. KMS editor keeps them too.
- **Shared article HTML pipeline (`app/utils/kb_html.py`, KB and KMS):**
  - bleach with a CSS sanitizer;
  - quill-better-table attributes are allowed;
  - pasted base64 images are saved to `/static`;
  - `&nbsp;` is normalized.
- **Tests:** `tests/test_kb_import.py` and `tests/test_kb_html.py` (19 passing together with `test_kb_export.py`), with fixture files in `tests/fixtures/kb_import/`. `requirements-dev.txt` added.
- `vite.config.ts`: `API_TARGET` and `PORT` env overrides for running the dev server against a second backend.

### Fixed
- **Inline styles were wiped on every save.** bleach allowed `style` without a CSS sanitizer, so colours, font sizes and backgrounds were emptied.
- **Tables created in the editor were corrupted after one save/reopen.** better-table `data-*` attributes were stripped; a 3×3 table came back as 3×1 and cell contents were lost.
- **Pasted screenshots lost their `src` on save** (`data:` URIs were stripped).
- **Text did not wrap by words.** Quill 2 writes every space as `&nbsp;`, and a CSS workaround (`word-break: break-word`, `white-space: pre-wrap`) broke Hebrew words mid-word. Now `&nbsp;` is normalized on save and on render, and the workaround is removed.
- **Imported HTML was stored unsanitized** (stored XSS). Import now goes through the same pipeline.
- **Import response crashed** with `MissingGreenlet` (lazy `related_articles`).
- **RBAC middleware re-ran `call_next` when an endpoint raised,** which hung the request forever because the body was already consumed. It also held a DB session for the whole request.
- **Read-mode direction.** Per-block direction now comes from the share of Hebrew letters (≥30%), not the first letter. URLs and commands in Hebrew articles render LTR, and Hebrew sentences starting with an English term stay RTL. List items and table cells follow their list or table.
- **Read-mode styling:**
  - Quill alignment and indent classes, `li[data-list=bullet]` and Quill 2 code blocks are now styled outside the editor;
  - tables have borders, a header and horizontal scroll;
  - code blocks are dark LTR with a copy button, using event delegation instead of inline `onclick`.

### Fixed after first rollout
- Import failed with 422 when the rebuilt frontend was served while the API still ran the old code: the old endpoint requires `?format=`. The client sends the legacy `format` hint again; it is harmless for the new API. Even with the hint, the **old** API still hangs on import (MissingGreenlet plus the middleware retry, both fixed here), so the API must be restarted with the new code.

### Changed
- `SmartArticleRenderer` now uses `utils/articleHtml.renderArticleHtml`. All article content CSS moved to `src/styles/article.css`; global `pre`, `code`, `.copy-code-btn` and article `img` rules with `!important` were removed.
- Old import functions were removed from `knowledge_utils.py`, which now only handles export.

### 2026-09-26: RMM removal, security and bug fixes

Before this release run `alembic upgrade head`, then `npm install --legacy-peer-deps && npm run build`, and restart `servicedesk-api`, `servicedesk-worker` and `servicedesk-beat`.

### Removed
- **RMM module removed completely**, by owner decision: it was insecure and unfinished. Removed:
  - `rmm_agent/`;
  - backend routers `rmm.py` and `rmm_ws.py` (`/api/rmm/*`, `/api/ws/*`), `models/rmm.py`, `utils/rmm_tokens.py`, `utils/mtls_ca.py`;
  - `app/rmm_ca/` (CA key), `app/static/rmm_template/` and the `/rmm-bin` mount;
  - frontend `components/Rmm/`, the `/portfolio/:id/rmm` tab, the module toggle, the RBAC node and the `xterm` deps.
- Migration `e9e815634f18` drops `rmm_devices` and `rmm_system_metrics`, and strips the `rmm` key from `system_settings.module_settings` and `user_groups.permissions`.
- DB backup taken before removal: `backend/data/backups/pre_rmm_removal_20260926_074932.dump`.
- Debug endpoint `POST /api/topology/company/{id}/upload_raw`.
- Dead Celery task `send_new_ticket_notification`.
- Unused `TopologyUploader.tsx`.

### Security
- Git remote no longer embeds a GitHub token. **The old token must be revoked on GitHub.**
- Added authorization to endpoints that had none:
  - `/api/smtp/global*` and `/api/companies/{id}/smtp[/test]`: `management` (GET read, PUT/test write);
  - `GET /api/companies[/{id}]`: read on `management`, `portfolio` or `open_ticket`; company create/update/delete/import: `management` write;
  - `/api/companies/{id}/employees/*` incl. export: `portfolio.employees` (read/write);
  - all of `/api/topology/*`: `portfolio.network_map`, via the new router-level `require_module_access` (GET read, mutations write);
  - `GET /api/backup/health`: authenticated;
  - `POST /api/tickets/`: `open_ticket` write. Frontend `/` and `/new-ticket` now require login; anonymous submission never worked, because the form schema already required auth.
- `get_current_user` rejects deactivated users (`is_active=False`) immediately.
- Ticket Excel export filename is reduced to a basename inside `data/exports` (path traversal).

### Fixed
- **Celery beat**: `worker.py` overwrote `beat_schedule`, so only the domain check ever ran. Auto-backup, audit-log cleanup and KMS trash purge now run as well; the schedule lives only in `celery_app.py`.
- Celery tasks use `app.tasks.async_runner.run_async` (one event loop per process) instead of `asyncio.run`, which breaks the shared asyncpg pool on the second run.
- Auto-backup hour check and backup filenames use UTC, matching the UI.
- `DELETE /api/domains/{id}` actually deletes (it previously only printed); returns 404 for an unknown id.
- Ticket Excel export crashed on every ticket (`ensure_dir` → `ensure_export_dir`).
- `POST /api/users/change-password` was blocked by the RBAC middleware for users without `users:write`, which broke forced password change.
- KB tree endpoints (`/companies/{id}/kb`, `/folders`) were mapped to `management` in the RBAC middleware; they are now `portfolio.kb`.
- PDF export renders Hebrew on Linux, using bundled DejaVu Sans (`backend/app/assets/fonts`) via `@font-face` instead of `C:/Windows/Fonts/arial.ttf`.
- KMS attachment download used `window.open` without a token (401); it now downloads a blob through the API client.
- Topology UI used bare `axios` without the auth header; it now uses the exported `apiClient`.
- `GET /api/smtp/global` returned 500 when not configured (empty placeholder failed `EmailStr`); it now returns 404 and the UI shows an empty form.
- Old migrations `91a0ab03ea57` and `cc89c87cbca5` no longer require TimescaleDB.

### Changed
- RBAC access-tree resolution is unified in `dependencies.resolve_access` (it was copy-pasted in three places). Added `check_any_permission` and `require_module_access`.

### Docs
- Added `docs/PROJECT_STATE.md` (as-built description, kept up to date with every change) and `CLAUDE.md`.

## [1.2.0] - 2026-03-06

### Added
- **Production Deployment Plan**: Detailed step-by-step guide for non-Docker deployment on dedicated VM (ESXi 8)
- **GitHub Integration**: Successful sync with GitHub repository and version tagging
- **System Readiness**: Optimized for running with Google Antigravity assistance

## [1.1.0] - 2026-02-03

### Added
- **Notes Board Feature**:
  - Google Keep-style interactive notes board for each company
  - Accessible from Portfolio → Company → Home tab
  - Masonry grid layout (4/2/1 columns for desktop/tablet/mobile)
  - 8 color themes for note organization
  - Inline editing with double-click activation
  - Auto-save functionality with 500ms debounce
  - Smooth animations using Framer Motion
  - FAB button for quick note creation
  - Color picker menu with visual swatches
  - Company-specific notes isolation
- **Backend Notes API**:
  - New `CompanyNote` model with full CRUD support
  - Async database operations using `AsyncSession`
  - Database migration for `company_notes` table
  - REST API endpoints: GET, POST, PATCH, DELETE
- **Knowledge Base Enhancements**:
  - One-click code copy button in code blocks
  - Visual feedback (icon changes to checkmark)
  - Minimalist design with glassmorphism effects
  - Improved inline event handlers for React compatibility

### Changed
- **UI Spacing Optimization**:
  - Reduced global padding from `p: 3` to `p: 1`
  - Reduced margin-top from `mt: 4` to `mt: 1`
  - Better content density across all pages
- **Backend Architecture**:
  - Removed blocking startup event that caused server hangs
  - All database operations use async/await pattern
  - Improved error handling in API routes

### Fixed
- **Backend Startup Issues**:
  - Fixed server hanging on `engine.begin()` in startup event
  - Removed blocking database connection check
- **Import Path Corrections**:
  - Fixed `get_db` import path: `app.db.session` (was `app.core.database`)
  - Fixed `get_current_user` import path: `app.dependencies` (was `app.core.security`)
- **Async/Sync Mismatch**:
  - Converted all `company_notes` endpoints to async
  - Fixed `Session` vs `AsyncSession` conflicts
  - Proper use of `await` for all database operations
- **Login Functionality**:
  - Resolved backend startup blocking that prevented login
  - Fixed authentication flow after async migration

### Technical Improvements
- Consistent use of `AsyncSession` throughout backend
- Proper async/await patterns in all database queries
- Optimized database connection handling
- Better code organization in routers

## [1.0.0] - 2026-01-31

### Added
- **Role-Based Access Control (RBAC)**:
    - Three user roles: Admin, Technician, Helpdesk
    - Admin: Full system access
    - Technician: Read/write access except user and company management
    - Helpdesk: Read-only access with restricted UI
- **UI Restrictions for Helpdesk Role**:
    - Hidden "Management" (Companies) tab in header
    - Hidden "Edit Details" button on Company Home page
    - Hidden "Field Settings" button on Employees page
- **User Deactivation**:
    - Soft delete functionality - users can be set as inactive
    - Inactive users cannot log in
    - Active/Inactive toggle in user management dialog
    - User data preserved when deactivated
- **User Management Page**:
    - Create, edit, and delete users (Admin only)
    - Role assignment
    - Password management
    - User status display

### Changed
- **Companies Page UI**: Removed employees icon from action buttons for cleaner interface
- **Authentication**: Enhanced login validation to check user active status

### Fixed
- **PostgreSQL Connectivity**: 
    - Fixed database connection issues by using 127.0.0.1 instead of localhost
    - Resolved IPv6 resolution problems on Windows
- **Login System**:
    - Fixed password hash validation
    - Implemented proper Argon2 password hashing
    - Resolved hanging/failing login attempts
- **Database Models**: Reverted all models from JSON to JSONB for PostgreSQL compatibility

## [0.9.0] - 2026-01-28

### Added
- **Company Home Tab**:
    - Dedicated dashboard for each company
    - Customizable fields for General Info, Services Location, and Used Services
    - Data isolation per company
- **Knowledge Base Tables**:
    - Added table support to the article editor (`quill-better-table`)
    - Support for copying and pasting tables from Excel
    - Added "Table" button to the toolbar

### Fixed
- **Editor**: Fixed "Cannot register format" errors in `KnowledgeBasePage`
- **UI**: Improved layout stability in `CompanyHome` by replacing `Grid` with `Box`

## [0.7.0] - 2026-01-28

### Added
- **Customer Portfolio Module**:
    - **Employees Management**: View, add, edit, and delete company employees
    - **Knowledge Base**: Create, read, update, and delete rich-text articles with image support
- **Rich Text Editor**: Integrated `react-quill-new` for article editing
- **File Uploads**: Backend support for uploading images to `data/uploads`

### Fixed
- **Routing**: Flattened Portfolio module routes to resolve white page errors
- **Performance**: Implemented lazy loading for `react-quill-new` to prevent bundle load failures
- **Backend Stability**:
    - Fixed `IndentationError` and `ModuleNotFoundError` in `knowledge.py`
    - Fixed async/sync session mismatch in database queries
    - Fixed `created_at` validation errors by generating defaults on save
- **Static Files**: Configured Vite proxy to correctly serve uploaded images from `/static`
