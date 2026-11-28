# Mail2Priority — automatic ticket creation from email

> **In the serviceSupport portal** this module runs at `/mail2priority` (see `docs/PROJECT_STATE.md` §5.15). The business rules below apply unchanged; the infrastructure differs: PostgreSQL instead of SQLite, Celery instead of APScheduler, the portal's `ENCRYPTION_KEY` instead of `FERNET_KEY`, a React UI, permissions `mail2priority.*`.

> Summary for presentations and reporting. Current as of 29.09.2026 (version 14).
> Detailed rules — [PLAN.md](PLAN.md), technical API description — [PRIORITY_API.md](PRIORITY_API.md).

## 1. The problem we solve

Customers submit support requests in two ways:
- **through the web portal** — the request goes straight into Priority;
- **by email to `support@cloudapps.co.il`** — previously someone had to read such an email manually, find the customer and open a ticket in Priority.

Manual handling takes time, emails get lost, and customer replies do not make it into the ticket history.

## 2. What the system does

Mail2Priority is a background service that checks the support mailbox **every minute** and on its own:

1. **Identifies the customer** by the sender's address (looks up the contact in Priority). For requests from the website form and from the "שידורית" call center — by the email in the form, and if it is missing or wrong — **by phone number**.
2. **Opens a ticket** in Priority on behalf of that contact — as if the customer had submitted it through the portal.
3. **Appends customer replies** to an already open ticket if the email subject contains its number.
4. **Attaches files** from the email (screenshots, documents) to the ticket. Images from the email itself (the logo in the signature, pictures in the text) are not attached — only real attachments. Optionally, only certain file types can be allowed (e.g. pdf, docx, jpg).
4a. **Replies to the customer** (if enabled): right after the ticket is opened, the customer receives an email saying "your request SC… has been received" — the text and file are configurable. If the customer replies to that email, the reply goes into the same ticket automatically.
5. **Sorts the mail**: processed emails go to the `Priority` folder with the ticket number in the subject, while emails that need human attention stay in the inbox with a clear marker.

The system checks **all** emails in the folder — including ones already read: if someone opened an email by accident earlier, the ticket will still be opened. Emails older than the start date (set in the settings) are left alone, so that tickets are not opened for long-closed issues.

### 2a. Ignored senders and replies from the portal (owner 2026-11-28)

- **«שולחים שהמערכת מתעלמת מהם»** (`m2p_settings.ignored_senders`, `services/mail2priority/ignore.py`): one address or `@domain` per line. An e-mail from them never opens a ticket and is left in the folder as it is (not moved, not flagged; logged `action=ignored`). A reply to an existing ticket still goes into it: by `SC…` in the subject, or — for these senders only — by In-Reply-To / References of an e-mail already logged with a ticket.
- **Replies sent from «קריאות שירות»** with «שליחה כמייל ללקוח» carry `[SC…]` in the subject and Reply-To = this mailbox, so the customer's answer is handled here like any reply. After a reply is appended the worker marks the ticket for the portal (`service_calls.sync.mark_due`, Redis) so the conversation shows it within minutes.

## 3. What the technician sees

**In the mailbox**

| What the technician sees | What it means |
|---|---|
| An email in the `Priority` folder with the subject `[SC26000044] מחשב לא נדלק` | The ticket was opened automatically; the number is in the subject |
| A customer reply `Re: [SC26000044] …` in the `Priority` folder | The reply has already been added to the ticket |
| In the inbox: `[No client] …` | The sender was not found in Priority — no ticket was opened; needs manual handling |
| In the inbox: `[Many Companies] …` | The sender's address is registered with several customers — the system does not guess: the technician picks the company in the panel with one click, and the ticket is opened automatically |
| In the inbox: `[Error] …` | The ticket number in the subject does not exist, or Priority returned an error |
| In the inbox: `[Shidurit] …` | A message from the "שידורית" call center for which a ticket could not be opened — needs to be opened manually |

Conversations are not broken up: mail programs keep showing the emails as a single thread.

**In the Priority ticket**

| Field | Filled with |
|---|---|
| Customer | the sender's company |
| איש קשר / טלפון | name and phone of **the person who wrote the email** (from the contact card) |
| Subject | the email subject (Priority allows up to 24 characters) |
| Technician | `מעבדה` |
| Text | an entry in the portal format — see below |
| Files | the email's attachments |

The ticket text looks the same as a portal entry:

```
------------------------- אלכס בודק 24/09/2026 21:55:58 -------------------------
המחשב לא נדלק מהבוקר.
אפשר טכנאי?
___________________________
```

**Ticket from the website form.** The form email comes from the website's address, not the customer's. The system takes the email from the form's "דוא"ל" field, finds the customer by it and opens a ticket; the ticket text contains the problem description and the details the customer entered in the form (name, company, phone).

**Ticket from the "שידורית" call center.** When a customer calls, the call-center operator sends an email with the call details. The email address there is often missing or mistyped, so the system looks for the customer first by email and then by phone — the "call back" number and the number the call came from. Phones are compared by digits only: `050-1234567`, `050 123 4567` and `+972-50-1234567` are the same number. If the customer has this number recorded for several employees (a shared office phone), the employee whose name matches the caller is chosen. The ticket receives the substance of the request, the notes and the call details (who called, the request number, the operator). If a ticket could not be opened, the email stays in the inbox marked `[Shidurit]`.

**Only the customer's own text** goes into the ticket. The signature (`בברכה, …`, phone numbers, logos), the quote of the previous correspondence and the email's formatting are discarded. New replies are added **at the top**; the history is preserved.

## 4. Workflow diagram

```
New email to support@
        │
        ├─ Does the subject contain a ticket number SC########?
        │     ├─ ticket exists  → text + files into the ticket → Priority folder
        │     └─ no such ticket → [Error], stays in the inbox
        │
        └─ No number → look up the sender in Priority
              (for website forms and "שידורית" — the email from the form; if not found — the phone)
              ├─ not found               → [No client], stays in the inbox
              ├─ found at 2+ companies   → [Many Companies], stays in the inbox
              └─ found at one            → new ticket + files → [SC########] → Priority folder
              (any rejection for "שידורית" → [Shidurit])
```

## 5. Reliability

- **No email gets lost.** All emails in the folder are checked, not only unread ones.
- **No unnecessary load.** The system remembers which emails it has already checked and every minute looks only at new ones — even in a mailbox with tens of thousands of emails, a repeat check takes a fraction of a second.
- **Auto-reply without "ping-pong".** The system does not reply to automatic emails, mailing lists or no-reply addresses, and marks its own reply as automatic — customers' mail programs will not answer it with an auto-reply. Each email gets at most one auto-reply.
- **No duplicates.** Each email is processed once: the system keeps an email log. Even if a failure happens in the middle of processing, a retry will not open a second ticket or add the text twice.
- **Temporary failures.** If Priority or the network is unavailable, the email is not lost: it stays in the mailbox and is processed in the next cycle (up to 5 attempts, then the `[Error]` marker).
- **Only customers a ticket can be opened for.** Temporary, inactive and restricted Priority customers are not included in the lookup — otherwise Priority would refuse to open the ticket.
- **Nothing gets "stuck".** If an email waiting to be processed was moved or deleted from the mailbox, the log marks it "not found in folder" instead of leaving it waiting forever.
- **Complete contact directory.** Priority returns at most 2000 records at a time — the system loads the directory in parts, so it sees all customers, however many there are.
- **Case-insensitive lookup.** `Dana@Company.co.il` and `dana@company.co.il` are treated as the same address (Priority cannot search this way by itself — the system compensates for it).
- **Languages.** Hebrew and English are kept as is; Russian text and emoji are preserved too (without special handling Priority would replace them with `?`).

## 6. Management and monitoring

An administrator web panel (in Hebrew) consisting of two pages.

**לוח בקרה (home page)**
- **Agent status** — refreshes by itself, without reloading: whether it is running right now, when the last pass was, how many seconds until the next one, how many emails have been processed; a manual run button.
- **Last pass log** — in Hebrew, opened with a button in a popup so as not to clutter the screen: which emails there were and what was done with each (ticket opened, reply added, how the customer was identified, reason for rejection).
- **Email log for the last week**: who wrote, subject, result, ticket number, customer, rejection reason, the "טופס" (website form) and "שידורית" (call center) badges. Counter filters: all / tickets opened / replies added / **need attention** / in progress; search by sender, subject, ticket number.
- The **"נסה שוב"** button — reprocess a rejected email (e.g. after the customer's contact was added to Priority); processing starts immediately.
- The **"בחר לקוח"** button for `[Many Companies]` emails — a dialog with the list of matching companies; the technician picks the right one and the ticket is opened there immediately. The choice applies only to this email: for the next such email the system will ask again.

**הגדרות**
- connection to Priority and to the mailbox (passwords are stored encrypted);
- check interval and the date from which emails are processed;
- **auto-reply to the customer**: on/off, sender name, email subject and text with the ticket number, name and customer filled in; a file attached to every reply; a "send test email" button;
- **which files to attach to the ticket**: maximum size of a single file (5 MB by default), a "restrict file types" toggle and a list of allowed extensions; a file over the limit or of another type is not attached, and this is visible in the email log;
- **MOCK** mode — a "rehearsal" without real tickets, for safe testing;
- short "how the system works" help and the meaning of the markers in email subjects.

**ייבוא אנשי קשר** — uploading a customer's employees from Excel straight into Priority
- The technician selects the customer and uploads a file (an "אנשי קשר" export from Priority or any spreadsheet with the same headers; no columns are mandatory).
- **Check first:** the system shows who will be added, who already exists and will be updated, whose address is also registered with another customer — and writes to Priority only after confirmation.
- **No duplicates:** if a person with this email already exists at the customer, their details are updated rather than a second contact being created.
- **Final report** for every row (added / updated / partially saved / error with the reason), with export to Excel (CSV).
- New contacts take part in email recognition right away — an email from a just-added employee will open a ticket without manual work.

## 7. Testing

- **86 automated tests** covering all scenarios: new ticket, reply, unknown sender, several companies, non-existent ticket, connection failures, reprocessing, signature and quote cleanup for Gmail and Outlook, the website form and the "שידורית" message (on real emails), phone lookup, selection of emails to process, company choice, contact import from Excel, attachments (signature not attached, file type filter).
- **Testing on the Priority test company** (`test`): tickets `SC26000042`, `SC26000044`, `SC26000048` (from the website form), `SC26000051` ("שידורית", customer found by phone) were opened with the correct contact, phone, technician, text and files.
- **Tests on the real mailbox**:
  - 24.09.2026 → improved email text cleanup, portal-style entry format, moving replies to the `Priority` folder (version 4);
  - 25.09.2026 → added checking of all emails (not only unread) and tickets from the website form (version 5). Test on a mailbox with 23,570 emails: repeat pass — 0.1 seconds;
  - 25.09.2026 → added "שידורית" call-center messages and customer lookup by phone (version 6);
  - 25.09.2026 → reworked web panel: separate settings page, one-week log with filters, live status updates (version 7);
  - 26.09.2026 → company choice by the technician when there are several matches, "not found in folder" status, exclusion of temporary customers (version 8);
  - 26.09.2026 → wider panel on large screens, pass log in Hebrew (version 9);
  - 26.09.2026 → import of customer contacts from Excel (version 10);
  - 29.09.2026 → signature images are no longer attached to the ticket, file type restriction (version 11);
  - 29.09.2026 → configurable file size limit, 5 MB by default (version 12);
  - 29.09.2026 → auto-reply to the customer after the ticket is opened (version 13); sending via the company's Exchange verified, test email delivered (version 13.1);
  - 29.09.2026 → source code stored in a private GitHub repository with automatic test runs on every change (version 14).

## 8. Known limitations

- The ticket subject is truncated to 24 characters (Priority limitation); the full email text is in the description.
- The signature is recognized by typical markers (Gmail/Outlook signature blocks, "בברכה", "Best regards", "Sent from my iPhone", etc.). A non-standard signature without such markers may partially end up in the ticket.
- Attachments larger than the set limit (5 MB by default, changeable in the settings) are not attached (noted in the log). Small images inside the email (up to 15 KB — usually signature logos) are not attached.
- Forms are recognized by the standard text of Wix and "שידורית" notifications; if the format changes, an update will be required.
- Phone lookup searches the number in contact cards (the customer's employees). If the number is recorded only on the company's own card and not on a contact, the customer will not be found by it.
- In very long Russian words Priority may insert a space (a peculiarity of how Priority stores text).
- Priority does not accept all file types: a file of a type unknown to Priority (e.g. `.vmx` — a virtual machine settings file) is not attached; the reason is visible in the email log.
- Contact import: a customer can have only one "איש קשר לשרות" — if another one is marked in the file, the contact is saved without this flag (visible in the report). Codes (position, agent, site) must already exist in Priority.

## 9. Next steps

1. Testing of the contact import (version 10) on the Priority test company, then on the production one.
2. Testing of attachments (versions 11–12) on the real mailbox: an email with an image signature, file type and size restrictions.
3. Auto-reply (version 13): a test email to our own address, then enabling it for customers.
4. Switching to the production Priority company (`compuc`) and the `support@cloudapps.co.il` mailbox.
5. Observation period: daily review of the email log and of marked emails in the inbox.
