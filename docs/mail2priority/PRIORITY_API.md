# Priority OData API — reference for mail2prio

> **In the serviceSupport portal** this module runs at `/mail2priority` (see `docs/PROJECT_STATE.md` §5.15). The business rules below apply unchanged; the infrastructure differs: PostgreSQL instead of SQLite, Celery instead of APScheduler, the portal's `ENCRYPTION_KEY` instead of `FERNET_KEY`, a React UI, permissions `mail2priority.*`.

> Compiled on 2026-09-24 from two sources:
> 1. Logs of a third-party project (`Log_learn/`) — only as a sample of the requests.
> 2. Live requests to the **test** company (metadata, reads, test writes).
>
> Everything marked ✅ was verified on test first-hand. Items marked 📄 are seen only in the logs.

---

## 1. Connection

| Parameter | Value |
|---|---|
| Base URL (test) | `https://pr.compu-center.co.il/ODATA/Priority/tabula.ini/test/` |
| Base URL (prod, from logs) | `https://pr.compu-center.co.il/ODATA/Priority/tabula.ini/compuc/` |
| Authentication | HTTP Basic (`ApiUser` / password stored in settings/`.env`, not in code) |
| Headers | `Content-Type: application/json; charset=utf-8`, `Accept: application/json` |
| Body encoding | **strictly UTF-8**. Otherwise Hebrew → `500 Unable to translate bytes [..] from specified code page` ✅ |
| Response time | usually 0.1–0.5 s; requests with `$orderby`/without `$select` on DOCUMENTS_Q — up to 5–6 s ✅. The logs 📄 show 30 s timeouts and `Couldn't connect` → a timeout + retry with backoff is needed |
| User on whose behalf records are created | `ODATA` (field `SUSERLOGIN`, `TECHNICIANLOGIN` by default) ✅ |
| Service root `GET /` | list of EntitySets (≈ thousands of forms) ✅ |
| `GET /$metadata` | EDMX XML ≈ 8 MB, ~20+ s — do not call at runtime ✅ |

---

## 2. Summary table of requests

| # | Purpose (in the pipeline) | Method | URL (relative to the Base URL) | Request body | Success | Typical errors |
|---|---|---|---|---|---|---|
| 1 | **Customer lookup by email** (step 3) | GET | `PHONEBOOK?$select=PHONE,NAME,EMAIL,CUSTNAME,CUSTDES,INACTIVEFLAG,STATDES&$filter=EMAIL eq '{email}'` | — | `200`, `{"value":[...]}` — 0, 1 or **several** contacts ✅ | `200` + empty `value` = not found. The comparison is **case-sensitive** ✅ |
| 2 | Download of the whole PHONEBOOK (cache for lookup by email and phone) | GET | `PHONEBOOK?$select=PHONE,NAME,EMAIL,PHONENUM,CELLPHONE,OFFICEPHONE,HOMEPHONE,CUSTNAME,CUSTDES,INACTIVEFLAG&$orderby=PHONE&$top=1000&$skip={N}` — **paged** | — | `200`; on test 2072 rows (3 pages), ~3–4 s ✅ | Without `$top` — silently only 2000 rows ✅ |
| 3 | **Ticket creation** (step 3B) | POST | `DOCUMENTS_Q` | see §3.3 | `201` + the full ticket record, including `DOCNO` (`SC26000040`), `DOC` (int ID), `TYPE`="Q" ✅ | `400` InterfaceErrors (no customer, etc.) ✅ |
| 4 | **Adding reply text to a ticket** (step 2) | PATCH | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')/DOCTEXT_Q_2_SUBFORM` | `{"TEXT":"<html>","APPEND":true}` | `200` + the whole subform text ✅ | `400 A record with the specified key was not found` (no ticket) ✅ |
| 4a | Same via the parent (deep update) | PATCH | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')` | `{"DOCTEXT_Q_2_SUBFORM":{"TEXT":"...","APPEND":true}}` | `200` + the ticket record ✅ | as in #4 |
| 5 | Reading a ticket by number (existence/status check) | GET | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')?$select=DOCNO,DOC,TYPE,CUSTNAME,CALLSTATUSCODE,ACTIVEFLAG` | — | `200`, an object without `value` ✅ | `404 The specified entity was not found` ✅ |
| 6 | Reading the ticket text | GET | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')/DOCTEXT_Q_2_SUBFORM` | — | `200`, `{"TEXT":"...","APPEND":null,"SIGNATURE":null}` ✅ | `404` if there is no text ✅ |
| 7 | Attaching a file (email attachments) | POST | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')/EXTFILES_SUBFORM` | `{"EXTFILEDES":"name.pdf","EXTFILENAME":"data:<mime>;base64,<...>"}` | `201`, `EXTFILENUM`, `SUFFIX`, `FILESIZE` ✅ | — |
| 8 | List of attachments | GET | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')/EXTFILES_SUBFORM` | — | `200`, `value:[]` ✅ | — |
| 9 | Status change (reopening) | PATCH | `DOCUMENTS_Q(DOCNO='{docno}',TYPE='Q')` | `{"CALLSTATUSCODE":"החזרה לשיבוץ"}` | `200` 📄 | `400` InterfaceErrors: workflow restriction ✅ |
| 10 | Status reference | GET | `CALLSTATUSES?$select=CODE,INITSTATFLAG,ACTIVEFLAG,FINAL,CANCEL,CALLSTATUS` | — | `200` ✅ (§5) | — |
| 11 | Customer's ticket list | GET | `DOCUMENTS_Q?$filter=CUSTNAME eq '{c}' AND STARTDATE ge 2026-09-01T00:00:00Z&$orderby=STARTDATE desc&$select=...` | — | `200` 📄✅ | — |
| 12 | Customer contacts (for the portal) | GET | `PHONEBOOK?$select=...&$filter=CUSTNAME eq '{c}' AND EPIL_SITESERV eq 'Y'&$orderby=NAME` | — | `200` 📄 | — |
| 13 | Customer list (selection during import) | GET | `CUSTOMERS?$select=CUSTNAME,CUSTDES,STATDES&$orderby=CUSTNAME&$top=1000&$skip={N}` | — | `200` ✅ | — |
| 14 | Customer contacts (import) | GET | `CUSTOMERS('{c}')/CUSTPERSONNEL_SUBFORM?$select=NAME,FIRM,EMAIL,PHONE` | — | `200` ✅ (11599: 7 contacts) | — |
| 15 | Creating a customer contact | POST | `CUSTOMERS('{c}')/CUSTPERSONNEL_SUBFORM` | fields of the "אנשי קשר" form (`NAME`, `EMAIL`, `PHONENUM`, `CELLPHONE`, `POSITIONDES`, …) | `201` expected ⚠️ not verified | `400` InterfaceErrors ✅ (on `POST PHONEBOOK`): "חסר שם", "ללקוח מוגדר איש קשר אחר לשרות…", "ערך 'XXXX' לא קיים בעמודה 'קוד תפקיד'…" |
| 16 | Updating a customer contact | PATCH | `CUSTOMERS('{c}')/CUSTPERSONNEL_SUBFORM(NAME='{name}',FIRM='{firm}')` | fields being changed | `200` expected ⚠️ not verified | — |

The ticket key is composite: `DOCNO` + `TYPE` (always `'Q'` for service calls). The numeric `DOC` is an internal ID; it cannot be used for key addressing, only in `$filter=DOC eq 58768`.

---

## 3. Operation details

### 3.1 Contact lookup by email

```http
GET PHONEBOOK?$select=PHONE,NAME,EMAIL,CUSTNAME,CUSTDES,INACTIVEFLAG,STATDES&$filter=EMAIL eq 'test22@example.com'
```
```json
{"@odata.context":".../$metadata#PHONEBOOK(PHONE,NAME,EMAIL,CUSTNAME,CUSTDES,INACTIVEFLAG,STATDES)",
 "value":[{"PHONE":83156,"NAME":"test 22","EMAIL":"test22@example.com","CUSTNAME":"11152",
           "CUSTDES":"חברת דוגמה בע\"מ...","INACTIVEFLAG":null,"STATDES":"פעיל"}]}
```

Verified on test ✅:
- `EMAIL eq 'TEST22@EXAMPLE.COM'` → empty. **The lookup is case-sensitive.** In the database, 72 of 1025 addresses are stored in mixed case (`office@EXAMPLE.NET`).
- `tolower()`, `contains()`, `startswith()` → `501 Function "..." is not supported`.
- `eq` with an asterisk works like LIKE: `EMAIL eq '*@gmail.com'` ✅, but it is also case-sensitive.
- A single quote is escaped by doubling it: `'o''brien@x.com'` ✅.
- **One email → several customers**: 73 active addresses on test are linked to >1 `CUSTNAME`. For example, `user6@example.net` → `10002` and `11410`.
- `INACTIVEFLAG = 'Y'` / `STATDES = 'לא פעיל'` — inactive contact.
- **Always specify `$select`.** Without it PHONEBOOK returns `EPIL_SITEPASS` — the customer's portal password in plain text.

### 3.2 Key PHONEBOOK fields

| Field | Type | Meaning |
|---|---|---|
| `PHONE` | int | Contact ID |
| `NAME` | str(37) | Contact name |
| `EMAIL` | str(68) | Email (case as entered) |
| `CUSTNAME` | str(16) | **Customer (company) number** — required for the ticket POST |
| `CUSTDES` | str(48) | Customer name |
| `INACTIVEFLAG` | 'Y'/null | Inactive contact |
| `STATDES` | str | Status (`פעיל` / `לא פעיל`) |
| `EPIL_SITESERV` | 'Y'/null | Portal access (custom field) |
| `PHONENUM`, `CELLPHONE` | str(20) | Phones |

### 3.3 Ticket creation

```http
POST DOCUMENTS_Q
Content-Type: application/json; charset=utf-8

{
  "CUSTNAME": "11599",
  "NAME": "ישראל ישראלי",              // contact (optional; defaults to the customer's main contact)
  "DETAILS": "Subject ≤ 24 characters", // short description
  "TECHNICIANLOGIN": "מעבדה",           // optional, defaults to ODATA
  "PRIORITY": 5,                         // optional, defaults to 0
  "DOCTEXT_Q_2_SUBFORM": { "TEXT": "<p>email body (HTML)</p>" }
}
```
Response `201` (abridged) ✅:
```json
{"@odata.context":".../$metadata#DOCUMENTS_Q(DOCTEXT_Q_2_SUBFORM())/$entity",
 "CUSTNAME":"11599","CDES":"...","DOCNO":"SC26000040","DOC":58769,"TYPE":"Q",
 "CALLSTATUSCODE":"שיבוץ לטכנאי","STARTDATE":"2026-09-24T18:00:00+03:00",
 "NAME":"ישראל ישראלי","TECHNICIANLOGIN":"ODATA","PRIORITY":0,"DETAILS":"mail2prio API test",
 "DOCTEXT_Q_2_SUBFORM":{"TEXT":"<style>...</style><p dir=rtl>...</p>"}}
```
Verified ✅:
- `CUSTNAME` (+ `DETAILS`) is the minimum required. Without `NAME` Priority fills in the customer's main contact.
- **`DETAILS` is silently truncated to 24 characters** (`MaxLength=24`): "mail2prio this subject is definitely…" → "mail2prio this subject i". No error.
- The initial status is `שיבוץ לטכנאי` (the `INITSTATFLAG` flag).
- Priority wraps TEXT in its own `<style>…</style><p dir=rtl>…`.
- Number format `SC` + 2 digits of the year + 6 digits: `SC26000040` → regex `\[?(SC\d{8})\]?`.
- Non-existent customer → `400`:
  ```json
  {"FORM":{"@TYPE":"DOCUMENTS_Q","InterfaceErrors":{"text":"שורה 1- מס. לקוח NO_SUCH_CUST: ערך 'NO_SUCH_CUST' לא קיים בעמודה 'מס. לקוח' בטבלת 'לקוחות'."}}}
  ```

Field length limits (from `$metadata`): `NAME` 37, `PHONENUM` 20, `BOOKNUM` 16, `DETAILS` 24, `TECHNICIANLOGIN` 20, `CUSTNAME` 16.

### 3.4 Adding text to an existing ticket (customer reply)

Text subforms (`DOCTEXT_Q_2`, `DOCTEXT_Q`, `INTERNALDIALOGTEXT`) have the fields `TEXT`, `APPEND` (bool), `SIGNATURE` (bool).

```http
PATCH DOCUMENTS_Q(DOCNO='SC26000040',TYPE='Q')/DOCTEXT_Q_2_SUBFORM
{"TEXT":"<p>customer reply</p>","APPEND":true}
```
Verified ✅:
- `APPEND:true` → the new fragment is **added at the top** (newest first); the old text is preserved.
- **Without `APPEND` the text is replaced entirely.** That is why the third-party project (📄) first did a GET, concatenated the text and sent the whole thing in a PATCH. With `APPEND:true` this is unnecessary: one request, no race.
- Works both via the parent (#4a) and directly via the subform URL (#4).
- Appending also works on a ticket that the workflow does not allow to be closed, i.e. the ticket status does not block the text. For tickets in a FINAL status this could not be verified on test: moving a ticket into it via the API is forbidden.
- Non-existent ticket → `400 {"error":{"code":"400","message":"A record with the specified key was not found"}}` (not 404!).

`DOCTEXT_Q_2_SUBFORM` is the visible call text (used by the portal and in the logs 📄). `DOCTEXT_Q_SUBFORM` and `INTERNALDIALOGTEXT_SUBFORM` are empty on test (404); their purpose should be confirmed with the Priority admin. Possibly the technicians' internal dialog.

### 3.5 Attachments

```http
POST DOCUMENTS_Q(DOCNO='SC26000040',TYPE='Q')/EXTFILES_SUBFORM
{"EXTFILEDES":"test.txt","EXTFILENAME":"data:text/plain;base64,bWFpbDJwcmlv..."}
```
Response `201` ✅: `{"EXTFILENUM":1,"SUFFIX":"txt","FILESIZE":25,"USERLOGIN":"ODATA",...}`. The size limit was not tested.

### 3.6 Status change

```http
PATCH DOCUMENTS_Q(DOCNO='SC26000364',TYPE='Q')
{"CALLSTATUSCODE":"החזרה לשיבוץ"}
```
Verified ✅: transitions are restricted by the Priority workflow:
- to `סופית` / `נסגרה` → `400 "לא ניתן להעביר את התעודה לסטטוס …, עקב מגבלות שהוגדרו בתהליך העבודה"`;
- to `מבוטלת` → `400 "לקריאה זו שובצו טכנאים ולכן יש לבטל את השיבוץ לפני ביטול הקריאה"`;
- non-existent status → `400 "ערך 'NOSTATUS' לא קיים בעמודה 'סטטוס קריאה'"`.

---

## 4. Error formats

Priority returns **two different formats** — the API client must parse both.

| HTTP | Body format | When | Example |
|---|---|---|---|
| 400 | `{"error":{"code","message",...}}` (OData) | Invalid `$filter`/field, no record on PATCH | `Could not find a property named 'NOFIELD'...`, `A record with the specified key was not found` |
| 400 | `{"?xml":{...},"FORM":{"@TYPE":"DOCUMENTS_Q","InterfaceErrors":{"text":"שורה 1- ..."}}}` | Priority **business errors**: no customer, workflow restriction, invalid reference value | see §3.3, §3.6 |
| 401 | empty | Wrong login/password | — |
| 404 | OData error | GET by key — no record; empty subform | `The specified entity was not found` |
| 404 | **empty body** | Non-existent EntitySet | — |
| 500 | OData error | Body not in UTF-8 | `Unable to translate bytes [F1]...` |
| 500 | OData error | 📄 In the logs: `$expand` of several text subforms | `The 'DOCUMENTS_Q' start tag ... does not match the end tag of 'FORM'` |
| 501 | OData error | Unsupported function | `Function "tolower" is not supported` |
| **200** | **truncated JSON** | `$select` without `TYPE` + `$expand` | see §6 |
| — | timeout / connect error | 📄 Network/server instability | `cURL error 28 ... 30002 ms` |

---

## 5. Status reference (`CALLSTATUSES`, test) ✅

| CALLSTATUS | CODE | Flags | Meaning |
|---|---|---|---|
| -1 | שיבוץ לטכנאי | init, active | **Initial** (new ticket) |
| -2 | לביצוע | active | To be done |
| 2 | תחילת טיפול | active | In progress |
| 4 | הקפאה | active | Frozen |
| 5 | החזרה לשיבוץ | active | Returned for assignment (reopening) |
| 8 | שירות VIP | active | VIP |
| -5 | FAQ | — | FAQ |
| 6 | נסגרה | — | Closed |
| 7 | ביטול מהלקוח | — | Cancelled by the customer |
| 1 | מאושר לחיוב | FINAL | Approved for billing |
| 3 | ללא חיוב | FINAL | No charge |
| -3 | סופית | FINAL | Final |
| -4 | מבוטלת | CANCEL | Cancelled |

The ticket's `ACTIVEFLAG` field = `Y` while it is in an active status.

---

## 6. Pitfalls (must be handled in the client)

1. **`$select` + `$expand` without the `TYPE` field in `$select` → HTTP 200 with truncated (invalid) JSON** ✅. Rule: with `$expand` always include the keys `DOCNO,TYPE` in `$select` (or do not use `$select`). Check every response for valid JSON, even on 200.
2. **Email is case-sensitive, there are no string functions** (§3.1). Solution — see §7.
3. **One email → several customers** (73 cases on test).
4. **`DETAILS` is truncated to 24 characters** without an error.
5. **Business errors do not come in the OData format**, but in `FORM.InterfaceErrors.text` in Hebrew.
6. **PATCH of a non-existent key → 400, not 404.**
7. **Without `APPEND:true` the ticket text is overwritten.**
8. PHONEBOOK without `$select` returns customer passwords (`EPIL_SITEPASS`). Do not log whole responses.
9. **2000-row limit per request** ✅ (found 25.09.2026): without `$top` Priority silently returns the first 2000 rows, without `@odata.nextLink`. On test PHONEBOOK has 2072 contacts. Large result sets — page by page: `$orderby=<key>&$top=1000&$skip=N`, until a page is shorter than `$top`.
10. **Phones in PHONEBOOK** are stored in free form ✅: `050-1234567`, `0501234567`, `02-555-0100`, `02-5550100/5550101`, `(050) 123-4567`, with an extension `03-5550123- 123`. There are no string functions in `$filter` → phone lookup is only possible against a local cache with normalization (digits, `972`→`0`).
11. **Customer status restricts opening a call** ✅ (found 26.09.2026): `POST DOCUMENTS_Q` for a customer with the status (`CUSTOMERS.STATDES`) `זמני` → `400 "הלקוח T01816 הינו לקוח זמני"`; `לא פעיל` / `מוגבל` → `400 "... בסטטוס '…' שאינו מאפשר פתיחת קריאת שרות"`. Statuses on test: `פעיל` 1764, `זמני` 137 (almost all with a `CUSTNAME` starting with `T`), `לא פעיל` 12 (`INACTIVEFLAG='Y'`), `מוגבל` 1. The status reference (`CUSTSTATS`) is not accessible via OData (400).
12. **Customer contacts** (found 26.09.2026): the customer's `CUSTPERSONNEL_SUBFORM` form is the same one that is exported to Excel as "אנשי קשר" (the columns match the fields in order). The subform key is `NAME` + `FIRM`; `PHONEBOOK`'s key is `FIRMA` + `NAMEA`; the numeric `PHONE` is not a key. Write restrictions ✅: `NAME` is required ("חסר שם"); `SERVCALLFLAG='Y'` (איש קשר לשרות) is allowed for only one contact of a customer; codes (`POSITIONCODE`, etc.) are validated against reference tables. In the Excel export an "empty" date is `01/01/1988`, an empty language code is `0`. `$select` is mandatory — otherwise the response includes the `EPIL_SITEPASS` password.
13. All dates are `DateTimeOffset` with `+03:00`. In `$filter` write the date without quotes: `STARTDATE ge 2026-09-16T21:00:00Z`.
14. Hebrew in JSON responses comes as `\uXXXX`. This is normal JSON.
15. The third-party project got a 500 on `$expand=DOCTEXT_Q_2_SUBFORM,DOCTEXT_Q_SUBFORM,EXTFILES_SUBFORM` (📄). Expand only the subforms you need, or read them with separate GETs.
16. **Attachment type** ✅ (found 29.09.2026, `SC26000056`): for a file whose type Priority does not know (`W7-sample.vmx`, `data:application/octet-stream;base64,…`), `POST …/EXTFILES_SUBFORM` → `400 "שורה 2- המערכת לא זיהתה את סוג הקובץ. יש לספק mime type או סיומת לקובץ."`. The type is determined from the MIME in the data URI — for `octet-stream` substitute the type based on the extension.

---

## 7. Conclusions for the mail2prio implementation

| Spec step | API call | Clarification based on the research |
|---|---|---|
| 2. Reply in a thread (`[SCxxxxxxxx]` in the subject) | #4: `PATCH …/DOCTEXT_Q_2_SUBFORM` with `APPEND:true` | Not a PATCH of the ticket fields, but a PATCH of the text subform. If the ticket does not exist (400 "key was not found") — treat it as a new email or reject (**your decision**). |
| 3. Customer lookup | #1 `PHONEBOOK … EMAIL eq` | Because of case sensitivity I recommend a **local PHONEBOOK cache** in PostgreSQL (#2 every N minutes, ~1 s) and lookup by `lower(email)`. Keep the live request #1 as a fallback. |
| 3. Several customers per email | — | **A business rule is needed**: take the active contact; if there are >1 active customers — reject with `[Not open]`/a separate prefix, or take the first one, or the latest by contact date. |
| 3B. Ticket creation | #3 `POST DOCUMENTS_Q` | Send `CUSTNAME`, `NAME` (contact name from PHONEBOOK), `DETAILS` = subject truncated to 24 characters, full Subject + body → `DOCTEXT_Q_2_SUBFORM.TEXT`. The ticket number is `DOCNO` from the 201 response. Decide whether `TECHNICIANLOGIN`/`PRIORITY` are needed (the portal sets `מעבדה` / 5). |
| 3B. Attachments | #7 `POST …/EXTFILES_SUBFORM` | Optional. A separate request for each file after the ticket is created. |
| Errors | — | Retry only on timeout/5xx/network errors. 4xx (InterfaceErrors) — do not retry; log + `[Not open]`. |

---

## 8. Testing traces in the test company

Tickets were created for testing at customer `11599` (the earlier test tickets "Testtest api" are there as well):

| DOCNO | What was done |
|---|---|
| `SC26000040` | POST; APPEND ×3; attachment `test.txt` |
| `SC26000041` | POST with a long DETAILS; PATCH of the text without APPEND / with APPEND |

They cannot be closed/cancelled via the API (workflow restriction, technician `ODATA` assigned). If necessary, cancel them manually in Priority.
