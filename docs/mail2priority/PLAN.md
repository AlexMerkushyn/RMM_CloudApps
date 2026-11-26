# mail2prio — approved plan and business logic

> **In the serviceSupport portal** this module runs at `/mail2priority` (see `docs/PROJECT_STATE.md` §5.15). The business rules below apply unchanged; the infrastructure differs: PostgreSQL instead of SQLite, Celery instead of APScheduler, the portal's `ENCRYPTION_KEY` instead of `FERNET_KEY`, a React UI, permissions `mail2priority.*`.

> Version 14 (2026-09-29). Supersedes the logic of the original specification wherever they differ.
> API technical details are in [PRIORITY_API.md](PRIORITY_API.md). The management summary is in [OVERVIEW.md](OVERVIEW.md).
> **Maintenance rule:** any change to the logic is recorded here first (sections 1–3 + the changelog in section 5).

## 1. Email processing algorithm

The worker periodically checks the folder from the settings (default `INBOX`) and performs the steps below for each email.

### Step 0. Which emails are picked up
- **All** emails in the folder are scanned — both unread and read (an email may have been opened by accident before the service saw it).
- Only emails received **on or after the cutoff date** `scan_since` (the "לעבד מיילים החל מתאריך" setting) are taken. Without it the service would open tickets for the entire mailbox history (23,570 emails in the test mailbox). The default is the date of the first run of version 5; the value is persisted in the DB.
- Emails flagged `\Deleted` are skipped.
- Optimization so the mailbox is not iterated every minute:
  1. `UID SEARCH SINCE <date> NOT DELETED` — list of UIDs from the server (cheap).
  2. UIDs already fully processed (`processed_emails.status = done` for this folder and `UIDVALIDITY`) are discarded without contacting the server.
  3. For the remaining UIDs **only the headers** are downloaded. Skipped: emails whose `Message-ID` is already in the log with `status = done` (e.g. our own copy with `[No client]`), and emails with a service prefix (`[No client]`, `[Many Companies]`, `[Error]`, `[Shidurit]`) that have no log record (recorded as `skipped`).
  4. The full email is downloaded only for the remaining candidates.
- Emails that have already received `[No client]` / `[Many Companies]` / `[Error]` / `[Shidurit]` are **not reprocessed**. They can be retried manually with the "נסה שוב" button in the log (e.g. after fixing the contact in Priority); for `[Many Companies]`, instead of a retry, a company is chosen (step 3d). The old prefix is removed from the subject and a pass starts immediately.
- **Email disappeared from the folder.** Incomplete records (awaiting processing, retry or move) are reconciled with the folder on every pass: if an email with that `Message-ID` is no longer there (it was moved or deleted — e.g. after "נסה שוב"), the record gets the status **`not_found`** ("לא נמצא בתיקייה") with the note "המייל לא נמצא בתיקייה <folder> — הועבר או נמחק". If a ticket had already been created by then, the record is closed with the same note and the ticket is left untouched. The "נסה שוב" button is available for `not_found` (in case the email is returned to the folder).
- Email flags are not changed when reading (read via `BODY.PEEK`).

### Step 1. Duplicate protection
- The key is the `Message-ID` header. If it is missing — SHA-256 of `From + Date + Subject`.
- Table `processed_emails`. If the email has already been fully processed (`status = done`), it is skipped and its flags are not touched.
- If the Priority step is already done (ticket created or reply added) but the IMAP step is not finished (`status = priority_done`), **nothing is sent to Priority again**; only the email move is completed.

### Step 2. Reply to an existing ticket
The subject contains a ticket number (`SC` + 8 digits, regex `SC\d{8}`, case-insensitive):

| Situation | Priority | Email |
|---|---|---|
| Ticket found | `PATCH DOCUMENTS_Q(...)/DOCTEXT_Q_2_SUBFORM` with `APPEND:true` (entry in the step 4a format) + the email's attachments | Moved to the **`Priority`** folder (the subject already contains the number — the prefix is not duplicated), original `\Deleted` + `EXPUNGE` |
| Ticket **not found** | nothing | Prefix **`[Error]`**, stays in `INBOX`, `\Seen` |

The name in the entry is the `NAME` of the contact from PHONEBOOK matched by the sender's email; if no contact is found — the name from the `From` header.

### Step 3. New email — customer lookup
Contacts are looked up by the sender's email in `PHONEBOOK` **case-insensitively**: an exact `EMAIL eq` query + a cache of the whole PHONEBOOK (TTL 5 min). Inactive contacts (`INACTIVEFLAG='Y'`) are ignored.
**Customers not eligible for a service call are excluded from matches**: customer status `זמני` (temporary), `לא פעיל`, `מוגבל` or `INACTIVEFLAG='Y'` — Priority refuses to open a call for such customers (verified on test). Statuses are taken from `CUSTOMERS` (cached together with PHONEBOOK). If the only match is such a customer — `[No client]` with the reason "משויך רק ללקוח שלא ניתן לפתוח לו קריאה: T01816 (זמני)". An unknown status is not blocked: if Priority refuses, the email gets `[Error]` with the error text.
The cache is loaded **page by page** (`$top=1000`/`$skip`): Priority silently returns no more than 2000 rows per request (test has 2072 contacts — 72 would be invisible without paging).

| Situation | Priority | Email |
|---|---|---|
| Contact not found | ticket is **not** opened, log entry | Prefix **`[No client]`**, stays in `INBOX`, `\Seen` |
| Email linked to **several customers** (different `CUSTNAME`) | ticket is **not** opened, log entry | Prefix **`[Many Companies]`**, stays in `INBOX`, `\Seen` |
| Exactly one customer | ticket is created (see below) | Prefix **`[SCxxxxxxxx]`**, copy to the `Priority` folder, original `\Deleted` + `EXPUNGE` |

Several contacts of the same customer with this email count as one customer: the first contact is used.

### Step 3a. Website web-form emails (Wix)
The "טופס פתיחת קריאת שירות" form does not come from the customer (`From: service@cloudapps.co.il`, `Sender: *@wixemails.com`), so the customer cannot be found by the sender.
- Detection: the email contains "A site visitor just submitted your form" / "Submission summary".
- Form fields are parsed as "label: value" pairs: `שם`, `שם החברה`, `דוא"ל`, `טלפון`, `תיאור מדויק של הבעיה`.
- **The customer is looked up by the email from the `דוא"ל` field** (if the field is missing — by the `Reply-To` header); after that the same step 3 rules apply (`[No client]`, `[Many Companies]`, ticket).
- Ticket subject (`DETAILS`) — the first line of the problem description (up to 24 characters).
- Ticket text — the problem description + the line `פרטים מהטופס: שם: … | חברה: … | טלפון: … | דוא"ל: …` (the data the customer entered in the form; the phone in the form may differ from the contact card).
- The ticket's contact and phone come from PHONEBOOK, as for a regular email.
- In the log such emails are marked with the "טופס" badge.
- If the email from the form is not found in Priority — lookup by the phone from the `טלפון` field (see step 3c).

### Step 3b. "שידורית" call-center form
The message from the "שידורית מענה אנושי לעסקים" call center (`From: message@shidurit.com`) is another kind of form. The email in it is often empty or wrong, but there is almost always a phone number.
- Detection: sender `*shidurit*`, or the text contains "שידורית" and the fields "טלפון לחזרה" / "מהות התקלה" (also works for a forwarded email).
- Fields (labels without a colon): `שם המתקשר`, `שם החברה`, `טלפון לחזרה`, `מהות התקלה`, `מייל - חובה`, `הערות`, `שיחה מזוהה`, `מספר פנייה`, `נציג שידורית`. "הודעת סיום" is ignored.
- Phones used for lookup: `טלפון לחזרה` + all numbers from `שיחה מזוהה` and `הערות`.
- **Customer lookup** (step 3c): email → phone.
- Ticket subject — the first line of `מהות התקלה`. Text — `מהות התקלה`, `הערות` and the line `פרטים משידורית: שם המתקשר | חברה | טלפון לחזרה | מייל | מספר פנייה | נציג`.
- If the matched customer has several contacts with this phone (a shared office number), the contact whose name matches `שם המתקשר` is used, otherwise the first one.
- **Any rejection** of this form (customer not found, several customers, Priority error, attempts exhausted) — prefix **`[Shidurit]`**, the email stays in `INBOX`. In the log — the "שידורית" badge; the "נסה שוב" button works.

### Step 3c. Customer lookup for forms: email → phone
1. By the email from the form. If it yields exactly one customer — use it.
2. Otherwise — by the phones from the form. If the email yielded several customers and the phone points to one of them — use that one.
3. Otherwise, if the phone found contacts — use them (one customer → ticket, several → "several customers" rejection).
4. Nothing found — "customer not found" rejection.

**Phone normalization** (both in the form and in Priority): only digits are kept; `+972`/`00972`/`972` → `0`; a number without a leading 0 (8–9 digits) gets a `0` prepended. A single Priority field may contain several numbers (`02-5550100/5550101` → `025550100`, `025550101`) and an extension (`03-5550123- 123`). Numbers shorter than 9 digits are ignored. The contact fields `PHONENUM`, `CELLPHONE`, `OFFICEPHONE`, `HOMEPHONE` are compared. Phone lookup runs against the PHONEBOOK cache; if nothing is found, a cache older than 60 s is reloaded.

### Step 3d. Many Companies — company chosen by a technician
- On a `[Many Companies]` rejection, the list of matched companies is saved in the log (`candidates`: customer number, name, contact).
- In the panel such an email shows a **"בחר לקוח"** button instead of "נסה שוב": a dialog with the list of companies; the technician picks one → `POST /api/emails/{id}/choose` → a pass starts immediately → the ticket is opened for the chosen company and the email goes to `Priority` with the ticket number.
- **The choice applies only to this email** (`chosen_custname` in this email's record). The next email from the same address/phone will again get `[Many Companies]` and require a choice.
- If by processing time the chosen company no longer matches (the contact was changed) — `[Many Companies]` again with the current list.
- If the email disappeared from the folder — `not_found` (see step 0).
- For `[Many Companies]` records created before v8 (without a list), the "נסה שוב" button is available — the list is saved after the retry.

### Step 4. Fields of the created ticket (`POST DOCUMENTS_Q`)

| Priority field | Value |
|---|---|
| `CUSTNAME` | `CUSTNAME` of the matched contact |
| `NAME` (איש קשר) | `NAME` of the contact from PHONEBOOK — **the person who sent the email** |
| `PHONENUM` (טלפון) | contact phone: `PHONENUM` → `CELLPHONE` → `OFFICEPHONE` (first non-empty) |
| `DETAILS` (subject) | email subject, **truncated to 24 characters** |
| `TECHNICIANLOGIN` | **`מעבדה`** |
| `DOCTEXT_Q_2_SUBFORM.TEXT` | entry in the step 4a format |
| Attachments | email attachments → `EXTFILES_SUBFORM` (a separate POST per file). **Nothing from the email body is attached**: parts referenced by the HTML via `cid:` (signature images, inline images in the text), inline parts (`Content-Disposition: inline` with `Content-ID`, e.g. an Outlook signature `image001.jpg`), unnamed `text/*` parts (the email body with a Content-ID), inline images < 15 KB. Also not attached: files larger than the size limit (default 5 MB, step 4b) and — when the restriction is enabled — files with an extension not in the list (step 4b). For a file of type `application/octet-stream` the type is derived from the extension (otherwise Priority refuses: "המערכת לא זיהתה את סוג הקובץ"). Skipped and rejected files are listed in the log note |

Example: email from `alex.tester@example.com` → contact `אלכס בודק`, customer `11599`, phone `050-1234567`.

### Step 4b. Attachment restrictions (settings → "קבצים מצורפים")
- **Size of a single file** — the "גודל מרבי לכל קובץ (MB)" field, default **5 MB**, allowed 1–100. Always in effect. A file over the limit is not sent to Priority; the ticket is opened as usual; the pass log shows "⚠️ הקובץ … לא צורף: גודלו 7.3 MB — מעל המותר (5 MB)", and the log gets the note "הקובץ … לא צורף — 7.3 MB, מעל 5 MB". The limit applies to each file separately, not to the total.
- The **"הגבלת סוגי קבצים"** toggle (off by default — all files are attached) and the **"סיומות מותרות"** list, comma/space-separated, without the dot (case and a leading `.`/`*.` are ignored).
- Default list: `pdf, doc, docx, xls, xlsx, csv, txt, ppt, pptx, jpg, jpeg, png, gif, bmp, tif, tiff, heic, zip, rar, 7z, eml, msg`.
- Enabled → only files with an extension from the list are attached; the rest are not sent to Priority; the pass log shows "🚫 הקובץ … לא צורף: הסיומת .xxx אינה ברשימת המותרות", and the log gets the note "הקובץ … לא צורף — סיומת לא מותרת". The ticket is opened as usual.
- The restriction cannot be enabled with an empty list (error on save).
- Applies both to new tickets and to replies to an existing ticket.

### Step 4a. Entry format in the ticket text (creation and reply)

```
------------------------- <contact name> <DD/MM/YYYY> <HH:MM:SS> -------------------------
<text from the email>
___________________________
```
- The format matches web-portal entries (red text, `<div style="color: #ff0000;">`).
- Date and time — when the email was **received** by our server (the topmost `Received` header), in Israel time; if the header is missing — the email's `Date`.
- **Only the email body goes into the ticket**:
  - the quote of the previous correspondence is cut off (Gmail `gmail_quote`, Outlook `divRplyFwdMsg`/`From:…Sent:` block, `blockquote`, `On … wrote:` lines, `בתאריך … כתב:`, `-----Original Message-----`, lines starting with `>`);
  - the signature is cut off: mail-client signature blocks (`gmail_signature`, `id/class *signature*`), the `-- ` line, `Sent from my iPhone`/`נשלח מ…`, as well as a closing phrase on its own line (`בברכה,`, `תודה`, `Best regards`, its Russian equivalent, etc.) and everything after it;
  - formatting (fonts, colors, tables, images) is discarded; only lines and paragraphs are kept.
- For forwarded emails (`FW:`/`Fwd:`/`הועבר:`) the quote is **not** cut off — it contains the substance of the request.
- Priority stores text in cp1255: characters outside it (Cyrillic, emoji, Arabic) are sent as HTML entities `&#NNNN;`, otherwise they turn into `?`. Known limitation: Priority wraps lines at ~57 characters, so a space may appear inside very long Cyrillic words (≈ 9+ letters).

### Step 5. IMAP Rewrite rules
- The email is copied in memory, the prefix is added to the beginning of the subject, the copy is uploaded via `mailbox.append(...)` with the `\Seen` flag, the original is first marked `\Seen` (its own STORE) and only then flagged `\Deleted`, and `EXPUNGE` runs at the end of the cycle. Owner 2026-11-26: an original deleted while still unread made Exchange send a sender who asked for a read receipt «Not read: … was deleted without being read» from support@ — read before deleted, no such notice.
- The `Message-ID`, `In-Reply-To`, `References` headers are preserved unchanged.
- If the prefix is already in the subject, it is not duplicated, but the email is still moved.
- Old service prefixes (`[No client]`, `[Many Companies]`, `[Error]`) at the start of the subject are removed before adding the new one (reprocessing).

### Step 6. Errors
| Error | Action |
|---|---|
| Network / timeout / Priority HTTP 5xx | The email is left untouched and retried in the next cycle. After 5 failed attempts — `[Error]` |
| Priority HTTP 4xx on ticket creation (business error, `InterfaceErrors`) | `[Error]`, `INBOX`, `\Seen`, error text in `processed_emails` |
| Attachment upload error | The ticket is considered created; the error is written to the log |
| IMAP error after the Priority step | Nothing is sent to Priority again; the email move is retried in the next cycle |

### Step 7. Web panel
| Page | Contents |
|---|---|
| `/` — לוח בקרה | **סוכן עיבוד דואר** card: status (auto-refreshes every 5 s, every 1.5 s during a pass), time of the last pass, countdown to the next check, counters since service start, buttons "הפעל כעת", "לוג הרצה אחרון" (opens the log in a popup; direct link `/#log`), "אפס סטטיסטיקה". **יומן מיילים שעובדו** card: all records for the last 7 days (`GET /api/emails?days=7`), counter filters (הכל / קריאה נפתחה / נוסף לקריאה / דורש טיפול / בתהליך), search by sender, subject, number, customer, note; "נסה שוב" button for rejections; refresh every 30 s and immediately after a pass finishes |
| `/contacts` — ייבוא אנשי קשר | Import of customer contacts from Excel (step 8) |
| `/settings` — הגדרות | Priority and IMAP settings (including the cutoff date), interval, MOCK mode; the MOCK warning is shown only when the toggle is on; unsaved-changes warning; "כיצד המערכת עובדת?" help and the prefix table |

The MOCK/LIVE badge in the header reflects the **saved** mode. Polling pauses on a hidden tab. Rejection reasons in the log and the **pass log are in Hebrew** (the log window is right-to-left).
Work area width: `max(1200px, 50vw + 600px)` — side margins are half of what they were with a fixed 1200px (on a 1920px screen: 180px instead of 360px on each side); the header is aligned to the same width.

### Step 8. Importing customer contacts from Excel (`/contacts`)
- **One file — one customer.** The technician finds the customer by number or name (`GET /api/contacts/customers?q=`) and uploads an `.xlsx` (up to 5 MB, up to 2000 rows).
- **File format** — an export of the customer's "אנשי קשר" form from Priority (example — `UsersContact.xlsx`, 47 columns) or any file with the same headers. Columns are matched by header (Hebrew) or by Priority field name; order does not matter. **There are no mandatory columns.** Unrecognized columns are listed in the check; columns computed by Priority (תאור תפקיד, שם סוכן, תאור האתר, שפה, תמונה, רשום ב Pri Connect) are not sent.
- **Check first, then write.** `POST /api/contacts/preview` parses the file and shows, for each row, what will be done (new / update / skip, warnings). Nothing is written to Priority at this step. The "ייבא ל-Priority" button with confirmation → `POST /api/contacts/import` (in the background, with progress) → per-row report, report export to CSV.
- **The email already exists among this customer's contacts** (case-insensitive) → the contact is not created; **the other fields are updated** (`PATCH CUSTOMERS('<customer>')/CUSTPERSONNEL_SUBFORM(NAME=…,FIRM=…)`). Empty cells do not erase anything. A row without an email is matched to a customer contact by exact name.
- **The email exists at another customer** → the contact **is still created** at the selected customer; the check and the report show the mark "הכתובת קיימת גם אצל: <customer>". (Emails from such an address will then get `[Many Companies]` and a company choice, step 3d.)
- The same email twice in the file → the second row is skipped.
- **Priority will not create a contact without a name** ("חסר שם"): the name is taken from "שם פרטי" + "שם משפחה", then "שם לועזי", then from the email (before the @), with a warning. A row with neither a name nor an email is skipped.
- **Values:** a phone number stored in Excel as a number gets its leading 0 back; the date 01/01/1988 and language code 0 (this is how Priority exports "empty") are not sent; flags ("איש קשר לשרות", etc.) — only "Y"; "N"/empty change nothing; long values are truncated to the field length with a warning.
- **Priority refused because of a code or flag** (a non-existent "קוד תפקיד", a second "איש קשר לשרות" for the customer) → retry with the core fields only (name, email, phones, position, department); the report shows "נשמר חלקית" with the refusal text and the list of unsaved fields. Network failures are not retried (to avoid creating a duplicate) — the row gets "שגיאה".
- **The portal password** ("סיסמה לאתר") is sent to Priority but is not shown in the panel (only the mark "כולל סיסמה לאתר"), not written to logs and not stored in the DB.
- After the import the PHONEBOOK cache is reset — emails from new contacts are recognized immediately.
- In MOCK mode nothing is written to Priority (the report is marked "מצב MOCK").

### Step 9. Auto-reply to the customer (settings → "מענה אוטומטי ללקוח")
- **Enabled/disabled** by the "שליחת מענה אוטומטי" toggle (off by default).
- **When it is sent:** only after a **new** ticket is opened (regular email, Wix/שידורית form, including after a technician chooses the company). **Not sent**: for a reply to an existing ticket, for rejections (`[No client]`, `[Many Companies]`, `[Error]`, `[Shidurit]`), or a second time for the same email (marked in the log).
- **To whom:** ONLY the e-mail of the Priority contact the sender was matched to (security audit 2026-11-06: never Reply-To/From/the form e-mail as typed — the sender is not authenticated). A contact without an e-mail — not sent. **Limit:** `autoreply_daily_limit` (default 3, 0 = none) per recipient per 24 h, a Redis counter `m2p:autoreply:<sha1>`; when Redis is down no auto-reply is sent.
- **Mail-loop protection:** we do not reply to emails with `Auto-Submitted` (other than `no`), `Precedence: bulk/junk/list/auto_reply`, `List-Id`/`List-Unsubscribe`, `X-Autoreply`/`X-Autorespond`/`X-Auto-Response-Suppress`; to no-reply / mailer-daemon / postmaster / bounce addresses; or to the mailbox's own address. The auto-reply itself is marked `Auto-Submitted: auto-replied` and `X-Auto-Response-Suppress: All`. A customer's reply to the auto-reply contains `[SCxxxxxxxx]` in the subject and goes into the ticket via step 2 — there will be no new ticket and no new auto-reply.
- **The text is configurable:** sender name, subject (default `Re: [{ticket}] {subject}`), body (default in Hebrew — ticket number, subject, "you can reply to this email"). Placeholders: `{ticket}` ticket number, `{name}` contact name, `{subject}` subject, `{customer}` customer name, `{email}` recipient address; inserted with buttons below the text. The email is sent in two variants — plain text and right-to-left HTML; `In-Reply-To`/`References` point to the original email (a single thread in the customer's mail client).
- **File:** one file up to 5 MB is attached to every auto-reply; it is uploaded and deleted in the settings immediately (`POST/DELETE /api/settings/autoreply/attachment`) and stored in the DB.
- **Sending:** SMTP of the same mailbox. By default the server, login and password are the same as IMAP, port 587; they can be set separately (the "שרת יוצא (SMTP)" section, the password is encrypted). The sign-in method is chosen by what the server offers: LOGIN/PLAIN (only with STARTTLS/SSL encryption — otherwise the password would be sent in clear text), **NTLM** (Exchange; the password is not sent over the network), no sign-in — if the server does not offer AUTH (relay). If STARTTLS is selected but the server does not support it — a clear error "בחר הצפנה ללא".
- **Our Exchange** (the company Exchange 2013+ server): port 587 — no STARTTLS, `AUTH GSSAPI NTLM`; port 465 SSL does not work. Working configuration: port 587, encryption "ללא", NTLM sign-in with the IMAP login/password.
- **Own auto-replies in the mailbox** (e.g. a test email to the system's address): an email from the mailbox's address with `Auto-Submitted: auto-replied` is not processed by the worker — record "skipped", the email is left untouched (no prefix, no move).
- **A sending error does not affect the ticket:** the ticket is opened, the email is moved to `Priority`; the log shows "✉️ שגיאה בשליחת מענה" with the reason. It is not resent automatically.
- **MOCK:** the auto-reply is not sent; the log shows "✉️ [MOCK] מענה אוטומטי היה נשלח אל …".
- **Test:** the "שלח מייל בדיקה" button sends a sample (number `SC00000000`) to the given address using the saved settings (`POST /api/settings/autoreply/test`); it works in MOCK mode too.
- **Log:** the "הערה" column shows "✉️ נשלח מענה אוטומטי" / "מענה לא נשלח" (with the reason) / "שגיאה בשליחת מענה"; fields `autoreply_status`, `autoreply_to`, `autoreply_at`, `autoreply_note`.
- A copy of the auto-reply is not saved to the "Sent" folder (Exchange SMTP does not do this) — the fact of sending is visible in the log.

## 2. Prefix summary

| Prefix | When | Folder |
|---|---|---|
| `[SCxxxxxxxx]` | ticket created | `Priority` |
| — (number already in the subject) | reply added to an existing ticket | `Priority` |
| `[No client]` | sender not found in Priority | `INBOX` |
| `[Many Companies]` | email belongs to several customers — awaiting a technician's choice in the panel | `INBOX` |
| `[Error]` | ticket number from the subject not found / Priority error | `INBOX` |
| `[Shidurit]` | "שידורית" form: any rejection (customer not found, several customers, error) | `INBOX` |

## 3. Changes relative to the original specification
1. `[Not open]` replaced by `[No client]`.
2. Added the `[Many Companies]` and `[Error]` scenarios.
3. A reply to a ticket is a PATCH of the text subform with `APPEND:true`, not a PATCH of the ticket fields.
4. Default technician — `מעבדה`; contact and phone — those of the email's sender.
5. Email attachments are attached to the ticket (both on creation and on reply).
6. The ticket subject is truncated to 24 characters (Priority limitation).
7. Only the email body (without signature, quotes and formatting) is written to the ticket, in the portal format.
8. Replies to existing tickets are also moved to the `Priority` folder.
9. All emails in the folder (not only unread) are scanned starting from the cutoff date.
10. Website web-form emails open a ticket using the customer's email from the form.
11. Manual retry of rejected emails from the log.
12. The "שידורית" call-center form, customer lookup by phone (email → phone), the `[Shidurit]` prefix.
13. The web panel is split into "לוח בקרה" and "הגדרות"; the log covers 7 days.
14. Many Companies: manual company choice in the panel (only for the specific email).
15. Emails that disappeared from the folder get the status "לא נמצא בתיקייה" instead of waiting forever.
16. Customers with the status "זמני" / "לא פעיל" / "מוגבל" are excluded from matches.
17. The pass log in the panel is in Hebrew.
18. New feature: importing customer contacts from Excel into Priority (step 8).
19. Nothing from the email body (signature, inline images) is attached; attachment restriction by extension in the settings (step 4b).
20. The size limit for a single attachment is configurable, 5 MB by default (was a hard-coded 10 MB).
21. New feature: auto-reply to the customer after a ticket is opened (step 9).

## 4. Work plan
- [x] API research, the `PRIORITY_API.md` reference
- [x] Approval of the business rules (this document)
- [x] `priority_client`: synchronous client — contact lookup (cache, case), ticket creation, reply APPEND, attachments, parsing of both error formats, retry
- [x] `processed_emails` table + idempotency (statuses `priority_done` → `done`)
- [x] `mail_worker`: new routing (`[No client]`, `[Many Companies]`, `[Error]`)
- [x] API/UI: log of processed emails
- [x] Tests: routing unit tests on a fake IMAP + client integration check on the test company
- [x] First run on the real mailbox (done by the user) → v4 feedback
- [x] v4: extracting only the email body (`body_extractor.py`), portal entry format, receipt time
- [x] v4: moving replies to the `Priority` folder
- [x] Second run on the real mailbox with version 4 (done by the user) → v5 feedback
- [x] v5: scanning all emails in the folder since the cutoff date (UID optimization)
- [x] v5: website web-form emails (Wix)
- [x] v5: "נסה שוב" button in the log, automatic DB migration
- [x] Run on the real mailbox with version 5 (done by the user) → v6 feedback
- [x] v6: "שידורית" form, phone lookup with normalization, `[Shidurit]`
- [x] v6: paged PHONEBOOK loading (Priority 2000-row limit)
- [x] Run on the real mailbox with version 6 (done by the user)
- [x] v7: web panel rework (two pages, log in a popup, one-week log, live refresh)
- [x] Check of the new panel by the user → v8 feedback
- [x] v8: "not found in folder" status, company choice for Many Companies, exclusion of temporary/inactive customers
- [x] Check of v8 on the real mailbox (done by the user) → v9 feedback
- [x] v9: panel side margins halved, pass log in Hebrew
- [x] Check of v9 by the user
- [x] v10: importing customer contacts from Excel (`/contacts` page, file check, import, report)
- [ ] v10: verify contact writes on test (create/update) — writing to Priority from the development session was blocked by the security policy; to be done by the user
- [ ] Check of v10 by the user
- [x] v11: signature and body images are not attached (SC26000056), attachment restriction by extension in the settings
- [ ] Check of v11 on the real mailbox
- [x] v12: configurable attachment size limit (5 MB by default)
- [ ] Check of v12 by the user
- [x] v13: auto-reply to the customer (text, file, on/off, SMTP, test send, mark in the log)
- [x] v13: verify sending via Exchange SMTP — error "STARTTLS not supported" → v13.1 (NTLM), test email delivered
- [ ] Enable the auto-reply and verify it on a real customer email

## 5. Changelog

### v14 — 2026-09-29 (GitHub repository)
- The project is stored in the private GitHub repository **Mail2Priority** (branch `main`).
- All text in the repository is in English: code comments, docstrings, server log messages, README and docs. Hebrew stays in the panel UI and the per-run log (product requirement). Russian mail-client markers used for signature/quote detection are kept as `\uXXXX` escapes.
- Russian versions of PLAN / OVERVIEW / PRIORITY_API are kept locally in `docs/ru/` (excluded from Git) and maintained together with the English ones.
- Test fixtures, tests and docs anonymized (example addresses, names, phone numbers, hosts).
- Added: `README.md`, `.gitignore` (secrets, databases, customer exports, third-party logs, `docs/ru/`), `.gitattributes`, `.editorconfig`, GitHub Actions workflow running pytest on every push/PR, Dependabot, pull request template.
- User-facing Russian leftovers in API responses translated to Hebrew (e.g. "ההגדרות לא נשמרו", "הסוכן הופעל").

### v13.1 — 2026-09-29 (Exchange SMTP)
- **Fixed:** the test email was not sent — "שגיאת SMTP: STARTTLS extension not supported by server". Exchange on 587 does not support STARTTLS and accepts sign-in only via NTLM/GSSAPI (standard `smtplib` cannot do either).
- Added AUTH NTLM sign-in (the `pyspnego` library), choice of sign-in method based on what the server offers, clear errors in Hebrew (no STARTTLS, password without encryption, unsupported sign-in method).
- In the service settings SMTP encryption was switched to "ללא" (port 587).
- The worker skips the system's own auto-replies that land in the mailbox.

### v13 — 2026-09-29 (auto-reply)
- New: auto-reply to the customer after a new ticket is opened (step 9). Module `app/services/auto_reply.py` (template, loop protection, message building, SMTP), called in `MessageProcessor._send_auto_reply`.
- Settings: `autoreply_enabled`, `autoreply_from_name`, `autoreply_subject`, `autoreply_body`, `autoreply_attachment_*`, `smtp_server`, `smtp_port`, `smtp_security`, `smtp_user`, `smtp_password` (encrypted). Log: `autoreply_status`, `autoreply_to`, `autoreply_at`, `autoreply_note`.
- Endpoints: `POST/DELETE /api/settings/autoreply/attachment`, `POST /api/settings/autoreply/test`.
- The automatic migration now fills new columns with the model's default values (previously done manually for each one).
- The scheduler and the API take settings from a single function `_build_settings_snapshot` (previously the code was duplicated in `main.py`).
- **Fixed:** on the settings page the MOCK warning was visible even when the mode was off (CSS overrode the `hidden` attribute).

### v12 — 2026-09-29 (attachment size)
- The size limit for a single attachment moved to the settings: `attachments_max_mb` (default 5, range 1–100; the automatic migration sets 5 on the existing record). Previously a constant of 10 MB.
- The pass log starts with the effective limit ("גודל מרבי לקובץ מצורף: 5 MB"); when a file is skipped — the actual file size and the limit; the log gets a note.

### v11 — 2026-09-29 (attachments)
- **Fixed:** the Outlook signature image (`image001.jpg`, 35 KB) was attached to the ticket (`SC26000056`): the filter only excluded inline images < 15 KB. Now nothing shown inside the email is attached: parts referenced by the HTML (`cid:`) and inline parts with a `Content-ID` — regardless of size (`is_body_part` in `mail_worker.py`).
- **Analysis:** the file `W7-sample.vmx` from the same email was not attached because Priority refused: "שורה 2- המערכת לא זיהתה את סוג הקובץ. יש לספק mime type או סיומת לקובץ" — Priority does not know the `.vmx` type (the email sent it as `application/octet-stream`). The reason was recorded in the log note. The ticket itself was opened normally.
- For `application/octet-stream` the file type is now derived from the extension (`pdf`, `docx`… from mail programs that do not specify the type will be attached).
- New: attachment restriction by extension (step 4b): settings `attachments_restrict_enabled`, `attachments_allowed_ext` (automatic migration), the "קבצים מצורפים" card on the settings page.
- Files skipped because of size or extension now also appear in the log note.

### v10 — 2026-09-26 (contact import)
- New page "👥 ייבוא אנשי קשר" (`/contacts`): customer selection, `.xlsx` upload, check without writing, background import with progress, per-row report and CSV export.
- New modules: `app/services/contact_import.py` (file parsing, plan, row execution), `app/routers/contacts.py` (API). In `priority_client.py`: `list_customers`, `get_customer`, `company_contacts`, `create_company_contact`, `update_company_contact`, `invalidate_contacts_cache`.
- Rules: email exists at the customer → update; exists at another customer → create + mark; one company per file (step 8).
- Dependency `openpyxl`.
- On a phone the header menu shows icons only (labels hidden) so that three items fit.

### v9 — 2026-09-26 (web panel)
- Side margins of the main area and the header reduced by 50% on each side (`max-width: max(1200px, calc(50vw + 600px))`, inner padding 2rem → 1rem).
- The pass log ("לוג הרצה אחרון") translated into Hebrew: all worker messages, the email rewrite result, Priority client errors; the pass start time is in Israel time. The log window is displayed right-to-left.

### v8 — 2026-09-26
- **Fixed:** an email moved or deleted from the folder got stuck forever in the "ממתין לעיבוד" status after "נסה שוב". Now such records get the status `not_found` with the note "המייל לא נמצא בתיקייה …" (`mark_missing` in `mail_worker.py`).
- Many Companies: the list of matched companies is saved (`candidates`), the panel has a "בחר לקוח" button with a selection dialog, `POST /api/emails/{id}/choose`; the choice is stored only in this email's record (`chosen_custname`).
- After "נסה שוב" and a company choice, a pass starts immediately (`start_worker_if_idle`), without waiting for the schedule.
- **Found during testing:** Priority does not open calls for customers with the status `זמני` / `לא פעיל` / `מוגבל` (400). Such customers are now excluded from matches (150 customers on test). Example: `avi@example.net` was "Many Companies" (11590 and the temporary T01816) — now the ticket is opened immediately at 11590.
- New log columns: `candidates`, `chosen_custname` (automatic migration).

### v7 — 2026-09-25 (web panel)
- Two pages instead of one: `/` (לוח בקרה) and `/settings` (הגדרות); a shared `base.html` template with navigation.
- JS split up: `common.js` (API, notifications, utilities), `dashboard.js`, `settings.js`; the old `app.js` was removed.
- The last-pass log is in a popup opened by the "לוג הרצה אחרון" button (and by the `/#log` link) and updates live while open.
- Log: all records for 7 days (`GET /api/emails?days=7`, up to 5000 rows) instead of the last 100; counter filters and search.
- New endpoint `GET /api/worker/schedule` — interval and time of the next check (countdown in the panel).
- Rejection reasons in the log are recorded in Hebrew (old records remain as they were).
- **Fixed:**
  - the agent status did not update without a page reload (polling ran only after a manual run) — now polling is continuous and the log refreshes itself after a pass finishes;
  - the "מצב MOCK פעיל" warning was always shown, even in LIVE mode;
  - the MOCK/LIVE badge in the header changed on clicking the toggle before saving;
  - the log was outside the main container (stretched to full width without margins);
  - on a narrow screen the log table stretched the page horizontally — now it scrolls inside the card;
  - server error text was inserted into notifications as HTML;
  - the policy banner showed an outdated version "v3".

### v6 — 2026-09-25 (following the third test on the real mailbox)
- The "שידורית" call-center form (`form_parser.py`): detection, parsing of fields without colons, ticket text with the call data.
- Customer lookup for forms: email → phone (`find_contacts_by_phone`), number normalization on both sides (`phone_keys`), narrowing down by phone when there are several customers, contact choice by caller name.
- The `[Shidurit]` prefix for any rejection of the "שידורית" form; taken into account during the scan and removed on retry.
- Phone lookup is also applied to the Wix form.
- **Fixed:** the PHONEBOOK cache loaded only the first 2000 contacts (hidden Priority limit) — now paged.
- Log: `form_source` column (`wix` / `shidurit`), "שידורית" badge in the panel.

### v5 — 2026-09-25 (following the second test on the real mailbox)
- **All** emails in the folder (including read ones) are scanned starting from the cutoff date `scan_since` (new field in the settings). Previously — only `UNSEEN`, and an accidentally read email was lost.
- Scan optimization: UIDs of processed emails are stored in the log (`uid`, `uidvalidity`, `folder`); each cycle only the headers of new UIDs are downloaded.
- Emails with `[No client]` / `[Many Companies]` / `[Error]` are not reprocessed; manual retry — the "נסה שוב" button in the log (`POST /api/emails/{id}/retry`), the old prefix is removed.
- New module `app/services/form_parser.py`: website web-form emails open a ticket using the `דוא"ל` field.
- Fixed: Outlook/Wix conditional HTML comments (`<!--[if mso]-->`) ended up in the ticket text.
- Fixed: the HTML body of an email with a Content-ID was attached to the ticket as a file; small inline images (signature logos) are no longer attached.
- Fixed: in the web panel the email log was refreshed by a redundant timer after every settings save.
- Automatic migration: on startup new columns are added to the existing DB.

### v4 — 2026-09-24 (following the test on the real mailbox)
- New module `app/services/body_extractor.py`: only the new text is taken from the email (without quotes, signature, formatting).
- The entry format in the ticket now matches the portal format: `---- name DD/MM/YYYY HH:MM:SS ---- / text / ____`. The email subject is no longer duplicated in the text.
- The time in the entry is the email receipt time (`Received` header), in Israel time, with seconds.
- Replies to existing tickets are moved to the `Priority` folder (previously they stayed in INBOX).
- The name in a reply entry is the contact from PHONEBOOK (as when creating a ticket).
- Cyrillic/emoji are sent as HTML entities — previously Priority replaced them with `?`.
- Fixed a double space in the subject after rewriting an email with a Hebrew subject.
- The `ticket_created` status in the log was renamed to `priority_done` (the old value is still supported).

### v3 — 2026-09-24
- Rules `[No client]`, `[Many Companies]`, `[Error]`; technician `מעבדה`; sender's contact and phone; attachments; subject truncated to 24 characters.
- The `processed_emails` log, retries on transient errors, protection against creating a ticket twice.

### Test results
**v14 (2026-09-29):** code pushed to the private repository `AlexMerkushyn/Mail2Priority`; the first CI run found `greenlet` missing from `requirements.txt` (installed locally by chance) — added, CI green (86 tests). Dependabot opened 7 update PRs (FastAPI, lxml, aiosqlite, pytest, lxml-html-clean, GitHub Actions) — to be reviewed one by one, not merged automatically.

**v13.1 (2026-09-29):** 86 automated tests passed (3 new: choice of sign-in method — NTLM for Exchange, LOGIN only with encryption, relay without sign-in; error when STARTTLS is missing, without sending; own auto-reply in the mailbox is skipped). On the real Exchange: EHLO on ports 587/25/2525/465 (465 is not SSL); NTLM sign-in with the mailbox account succeeded; a test email was sent and received in INBOX with `Auto-Submitted: auto-replied`; the worker marked it "skipped", the email was left untouched; the "שלח מייל בדיקה" button of the running service — "sent".

**v13 (2026-09-29):** 83 automated tests passed (11 new: placeholder substitution, skip reasons — no-reply, own mailbox, Auto-Submitted, Precedence, List-Id, forms; thread headers and auto-reply markers, file, right-to-left HTML with escaping; sending through a real SMTP socket (local test server); one auto-reply per new ticket; no auto-reply for a reply to a ticket or for a rejection; an SMTP error does not break the ticket; MOCK does not send; SMTP defaults taken from IMAP). On a copy of the DB: migration, file upload, the "שלח מייל בדיקה" button — the email was received by a local SMTP receiver (sender with a name, subject `[בדיקה] Re: [SC00000000] …`, Hebrew text, file, `Auto-Submitted: auto-replied`). Not tested via Exchange SMTP — needs verification by the user.

**v12 (2026-09-29):** 72 automated tests passed (2 new: default limit 5 MB — a 3 MB file is attached; with a 2 MB limit, a 1 MB file is attached and a large file is skipped with a note in the log; validation of the value in the settings). Migration (new field = 5) and saving the value were checked on a copy of the DB, the page — in headless Chrome.

**v11 (2026-09-29):** 70 automated tests passed (7 new: an Outlook-style email with a signature image via `cid:` — the image is not attached, `.vmx` and `.pdf` are attached; an inline image with a Content-ID and no reference — not attached, a regular photo — attached; extension filter and log note; type by extension for octet-stream; parsing of the extension list; settings validation). Analysis of `SC26000056` on test: the ticket has `image001.jpg` (35,375 bytes) and a PDF; the reason for `.vmx` — Priority's refusal, in the log. Settings migration and the page were checked on a copy of the DB. The headers of the email itself could not be inspected — the IMAP server is not reachable from the development environment.

**v10 (2026-09-26):** 63 automated tests passed (10 new: parsing a Priority export, leading 0 of a phone, "empty" dates/codes, the password does not reach the panel response, fallback name, create/update/skip plan, another customer, duplicates in the file, retry with core fields, refusal without retry on a network failure). Check of the `UsersContact.xlsx` file on test (read-only): for customer 11599 — 7 updates (the file was exported from it; a row without an email was matched by name); for 11590 — 7 new, 6 of them marked "קיים גם אצל 11599". Found on test: `POST PHONEBOOK` refuses on a second "איש קשר לשרות" for the customer, without a name, and with a non-existent position code (the contacts were not created). Successful creation/update of a contact was not verified — writing to Priority from the development session is blocked; verification by the user is required. The page was checked in headless Chrome (1600px and 390px).

**v9 (2026-09-26):** 53 automated tests passed. A sample Hebrew log was obtained by running real emails (a regular email, "שידורית", Many Companies, an unknown sender). The panel was checked in headless Chrome at a width of 1920px (margins 180px instead of 360px), as well as the log window.

**v8 (2026-09-26):** 53 automated tests passed (not_found, company choice in the worker and the API, the choice does not carry over to the next email, exclusion of temporary customers). On test Priority: `avi@example.net` — choosing the temporary customer T01816 returned the Priority error "לקוח זמני" → after excluding temporary customers, ticket `SC26000053` was opened immediately at 11590. Ambiguous addresses on test after the exclusion: 68 (was 73). The selection dialog was checked against a mockup in headless Chrome.

**v7 (2026-09-25):** 45 automated tests passed. The panel was checked on a test instance (a copy of the DB without IMAP, port 8765) in headless Chrome at widths of 1400 and 700 px: both pages, the log window, log filters (16 records for the week), countdown to the next check.

**v6 (2026-09-25):** 45 automated tests passed (including on real emails of both forms). Paged PHONEBOOK loading on test: 2072 contacts (previously 2000). End-to-end run on test Priority: a "שידורית" email with a wrong email and the phone `050 123 4567` → customer found by phone → ticket `SC26000051` (contact `אלכס בודק`, subject `קריאה פתוחה להתקנה לסגור`, the text contains `הערות` and the call data). The real contact from the example (`050-7654321`, `logistics@example.org`) is not in the test database — on test such an email would get `[Shidurit]`.

**v5 (2026-09-25):** 35 automated tests passed (including on a real form email). On the real mailbox (23,570 emails, read-only): candidate selection since 25/09 — 1 email, skipped (already has `[No client]`), first scan 12.6 s, repeat scan 0.1 s; email flags did not change. A real form email through test Priority → ticket `SC26000048`: customer `11599`, contact `אלכס בודק`, subject `בדיקה`, technician `מעבדה`, text = description + form data, email → `Priority`. Migration of the production DB was verified (a backup was made).

**v4 (2026-09-24):** 26 automated tests passed. End-to-end run on the test company (real Priority, fake IMAP):
- an Outlook email with the signature `בברכה, דנה כהן…`, a logo and a quote + Cyrillic → ticket `SC26000044`; the text contains only the 2 body lines, Cyrillic preserved as entities, portal format, receipt time `21:55:58`;
- a reply from Gmail with a quote → one line `עדיין יש בעיה בבקשה לחזור` added to the ticket, the email moved to `Priority`.

**v3 (2026-09-24):** 12 automated tests passed; ticket `SC26000042` — contact `אלכס בודק`, phone `050-1234567`, technician `מעבדה`, attachment; `[Error]` and `[Many Companies]` verified.
