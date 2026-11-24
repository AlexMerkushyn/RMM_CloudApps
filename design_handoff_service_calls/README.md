# Handoff: Service Calls — v3 design review fixes (קריאות שירות)

## Overview
Second iteration on the Service Calls module in `AlexMerkushyn/RMM_CloudApps`. The v2 redesign is already in `main` (SvcModuleNav, STATE_STYLE, docked TicketPeek, bubble chat). v3 fixes what the design review found: tooltip noise, an overloaded side-panel header, the inline «עוד» row, native `confirm/prompt`, the reply box buried in the scroll, «פרטי הקריאה» as a dumping ground, inconsistent ticket opening, dashboard tiles that link to an unfiltered queue, duplicated team blocks, and the cramped queue next to the docked panel.

Reference: `Service Calls v3.dc.html` (open it in a browser; `support.js` sits next to it). Click any row to open the panel; try «עוד», «נסגרה…», «העברה…», the composer, and the dashboard tiles.

**Hard rules:** do not change backend endpoints, permissions (`checkPermission`), business logic or any `data-testid`. If an element moves (for example into a menu or a dialog), its testid moves with it. Stack: React 19 + MUI 7 + DataGrid; tokens come from `svcStyle.ts` (STATE_STYLE, SVC, cardSx). Add new tokens there, not inline.

The panel stays on the **right** of the queue, as it is now (RTL: the peek Paper is the first flex child; the Drawer keeps `anchor="left"`).

---

## 1. Tooltips — cut by ~90%
Files: `ServiceCallsPage.tsx`, `SvcTicketView.tsx`, `SvcTicketParts.tsx`, `SvcStateChip.tsx`, `ServiceCallsMyDayPage.tsx`, `ServiceCallsDashboardPage.tsx`, `SvcModuleNav.tsx`.
- **Keep** tooltips only on: the VIP star, the red «הלקוח השיב» dot, the SLA chip, the state chip (`StateChip`, short version), icon-only buttons (refresh, full page, close, dial, attach), and tiles with a non-obvious count («בלי תנועה»).
- **Remove** from: column headers (`description: sortTip(...)`), docno cells, subject/company/contact cells, dates, every quick-filter chip, the search field, the open/closed toggle, module tabs, the `GridField` labels, the stat cards, the «פרטי הקריאה» toggle, list rows in My Day / Dashboard, and every button with a visible text label.
- Move the long explanations into the help article. `StateTip` on the queue state tabs can stay, with one short line.

## 2. Side panel header (`SvcTicketPeek.tsx`)
- Row 1: docno (mono 13, `text.secondary`) · VIP badge · `StateChip` · spacer · three **32px IconButtons**: `Sync` (keep `PriorityRefreshButton` logic and testid `svc-prio-refresh`), `OpenInFull` (testid `svc-open-page`), `Close`.
- Remove the text «Priority: … · סוג קריאה» from the header (`TicketBadges` in peek mode); it moves to «פרטי הקריאה» as two fields.
- Row 2: subject 18/600. Row 3: company link · contact · phone + a small round green dial button (`DialButton`).
- Header padding `12px 16px`.

## 3. Work zone (`TicketWork` / `TicketActions`)
Order inside the zone (padding 14/16, border-bottom):
1. `SlaBars`: two columns, «תגובה» and «פתרון»: label + value + 5px bar (as now).
2. **Transfer to me**: amber card (`#FFF8E1` / `#FFD54F`, radius 10): «{from} העביר/ה אליך — ממתינה לקבלה», the reason in «», then `קבלה` (contained) and `דחייה…` (opens a dialog, see §4). **My outgoing transfer**: one light-blue line, «הועברה ל{to} — ממתינה לקבלה…» + text button «ביטול ההעברה» (testid `svc-transfer-cancel`).
3. **Active route** (visit / lab / quote from `RoutePanels`) is shown here as a compact card: 32px navy icon tile, title («יציאה ללקוח · היום 15:30»), sub-line (address · technician · visit n of m), and one action («ניווט» / «הגעתי» / «סיכום…»). The full `RoutePanels` editor opens from the menu.
4. «ממתינה: {reason}» line when waiting.
5. **Primary buttons**, height 36: the same logic as today (`!owner` → קח אליי + שיבוץ ל…; mine assigned → תחילת טיפול / המתנה… / נסגרה…; mine in_progress → המתנה… outlined + נסגרה… contained green; mine waiting → «חזרה לטיפול» contained + נסגרה…; other's → text «בטיפול של X»).
6. At the end of the same row: **`עוד` Button with MoreHoriz → MUI `Menu`** (anchor bottom-start, width 240, radius 10, shadow `0 8px 24px rgba(0,168,232,.16)`). Items with a `ListItemIcon`, groups split by `Divider`:
   - mine: העברה לעמית… (svc-transfer) · שחרור… (svc-release) | פעולה מוכנה… (`ActionButton` as a menu item) · שמירה למאגר הידע (`KmsButton`) | הגעה ללקוח… · מעבדה… · הצעת מחיר… (`RouteButtons`) 
   - not mine: שיבוץ מחדש… (if `can_assign`) · פעולה מוכנה… | הגעה ללקוח…
   - manager with an open required task: «סגירה למרות משימת חובה…» (svc-close-override)
   - Remove the `Collapse` row (`svc-more-row`); keep `svc-more-actions` on the button.
7. `OutboxList` one-line status (as now). When it failed, the line itself is the retry: red text + a «שוב» link.

## 4. Dialogs instead of inline forms and native dialogs
Create `SvcActionDialog.tsx`: an MUI `Dialog`, maxWidth 460, radius 12, title 17/600 with the docno in mono on the left, one line of description (13 `text.secondary`), fields, footer with «ביטול» (text) and a confirm button (contained; green for closing). The confirm button is disabled until the required fields are filled.
- **המתנה** — select «ממתינים» (`wait_reasons`) + datetime «חוזרים לטיפול עד (לא חובה)». Replaces `form === 'waiting'`.
- **סגירת הקריאה** — select «איך נסגרה» (`close_codes`), optional «סיכום קצר», override reason when an open required task exists (same rule as today). Replaces `form === 'closed'`.
- **העברה לעמית** — a people list (radio rows: name + presence line from `svcPresence`, on-shift first), «למה מעבירים» (required), «מה כבר נבדק», «הצעד הבא», «הובטח ללקוח עד». Replaces `form === 'transfer'`.
- **שיבוץ ל…** — the same people list + «הערה». Replaces `form === 'assign'`; also opened from the Dashboard «שיבוץ» button and the BulkBar.
- **שחרור הקריאה** — optional reason. Replaces `window.prompt` in release.
- **דחיית ההעברה** — required reason. Replaces `window.prompt` in the card and in My Day.
- **Reply send**: drop `window.confirm`; the hint line under the composer says what happens (§5). Keep the testids (`svc-reply-send`, etc.).

## 5. Sticky composer at the bottom of the panel
- `TicketPeek` becomes: header (fixed) / body (scroll) / **footer (fixed)**. The footer is shown when `t.mine && t.prio_active` (`can_work`).
- Footer: two text tabs «תשובה ללקוח» (blue underline) / «הערה פנימית» (amber underline); one framed box (radius 10; for a note `#FFD54F` border and `#FFFDF5` bg) with the textarea (min 60px, grows up to ~8 lines); the bottom bar: `✦ טיוטה` (the `DraftButton` as a small text button, reply only) · «תבנית ▾» (reply only) · attach icon · send button at the end («שליחה ללקוח» / «שמירת הערה», disabled when empty). Under the box an 11.5px hint: «תתווסף לטקסט הקריאה ב-Priority והלקוח יראה אותה» / «לא נשלחת ללקוח ולא ל-Priority · @ מזכיר עמית».
- After sending, switch to the matching tab and scroll the list to the end.
- When the user can't work: a grey footer line — «כדי לענות ללקוח — קח את הקריאה» + `קח אליי`, or «רק {owner} עונה ללקוח בקריאה הזו», or «הקריאה סגורה».
- On the full page (`ServiceCallPage`) keep the composer under the tab content, but use the same `Composer` with the two tabs.
- Remove the composers from inside the «התכתבות» and «פנימי» tab content in the peek.

## 6. «פרטי הקריאה» and the new tab «קשור»
- The «פרטי הקריאה» collapse (sub-caption «Priority, חוזה, תוויות») holds **only** the 2-column `TicketDetailsGrid` (plus `Priority` and `סוג קריאה` moved from the header) and one row of labels (`LabelsBar`, with «+ תווית») and followers (`FollowBar`).
- Add a fifth tab «קשור» (count = devices + calls + linked): `DevicesBlock` (device rows with a status dot and «התחברות»), `CallsBlock` (calls list), and «קריאות קודמות של הלקוח» (if the API has it; otherwise leave it out). `NoticePanel` and `AssistPanel` go to the «עוד» menu («עדכון ללקוח…», «Claude…»), which opens them in a dialog.
- Tabs: התכתבות (n) · פנימי (n) · קשור (n) · זמנים · ציר זמן. Tab padding `11px 9px`, so all five fit in 500px.

## 7. One way to open a ticket
- Everywhere a ticket is referenced (the Dashboard «דורש החלטה» rows and the journal, the My Day lists, the boards), a click opens the side panel (`?t=`), never `/service-calls/ticket/:docno`. «פתיחה» buttons are removed; the row is clickable.
- On the Dashboard and My Day use the same **docked** layout as the queue at ≥1200px (panel on the right, content narrows), `PeekDrawer` below that.
- The full page stays reachable via the header icon.

## 8. Dashboard tiles open a filtered queue
- `ServiceCallsPage` reads more URL params at start: `state`, `replied=1`, `followup=1`, `writes=failed`, `vip=1`, `no_tech=1` (alongside the existing `sla` and `tag`). The API already supports most of them; add `follow_up` and `writes_failed` filters on the server only if they are missing (read-only, no logic change).
- `ATTENTION` / `FLOW` links: vip_unassigned → `?vip=1&no_tech=1`; sla_breached → `?sla=breached`; writes_failed → `?writes=failed`; unassigned → `?state=unassigned`; in_progress → `?state=in_progress`; replied → `?replied=1`; follow_up_due → `?followup=1`; sla_risk → `?sla=risk`.
- Each tile shows a small caption «לתור, מסונן ←».
- In the queue, filters that came from the URL and live in the «+ מסננים» menu are shown as removable chips (navy-grey `#E8EDF4`, ✕) next to the filter bar, like the `tag` chip today.

## 9. Dashboard: one team table
- Merge `PresencePanel` into «הצוות»: one row per technician — presence dot · name · a sub-line (the running timer in amber `#B26A00`, otherwise «status · place») · open count · the stacked load bar · today `hm`. The manager actions from `PresencePanel` move to a small menu on the row.
- «לקוחות עם הכי הרבה קריאות פתוחות» becomes its own small card under the team: name · thin navy bar · count; a click searches the queue for that customer.
- `IncidentsPanel` is shown as a single red strip when an incident is active («תקלה כללית» badge · title · linked count · since · «פרטים»); the full panel opens from «פרטים».

## 10. The queue next to the docked panel
- When `open && docked`, switch the DataGrid to a compact set: hide `contact_name` and `started_at`; the `state` cell shows only the chip (no Priority line); SLA becomes a 66px column with a dot + short value (`-0:35` red / `0:22` amber / `3:30` green, the full text in a tooltip).
- Panel width 500 (lg) / 540 (xl). The queue no longer needs a horizontal scroll at 1280px.

## 11. Small things
- **New tickets**: the 30-second reload doesn't reorder rows silently. If new rows arrived above, show a 32px strip «N קריאות חדשות נכנסו · הצגה» (`#E8F7FD`, blue text) under the filter bar; a click applies the new data.
- **Tags in the subject cell**: plain purple text after the company («· מדפסות»), not chips. A click on the tag in the panel's labels row still filters.
- **My Day**: the time block title is just «הזמן שלי היום» (no duplicate total). Empty blocks collapse to one dashed line («אין יציאות מתוכננות היום · ל«היציאה שלי»»). Stat cards are clickable (open tickets → queue `?mine=1`).
- Empty texts: no bare «אין.»; write a short sentence, or hide the block.
- Bubbles: ours on the right (start), the customer's on the left (end), as now; the internal notes are amber bubbles with «פנימי בלבד».
- A snackbar after every action is already there; keep it short («הקריאה אצלך», «נסגרה»).

---

## Tokens (in addition to svcStyle.ts)
- Transfer card: bg `#FFF8E1`, border `#FFD54F`; outgoing transfer: bg `#E1F5FE`, border `#B3E5FC`.
- Route card: bg `#F7F9FC`, border `#D5DEEA`, icon tile `#1E3A5F`.
- Filter chip from URL: bg `#E8EDF4`, fg `#1E3A5F`.
- New-rows strip: bg `#E8F7FD`, border-top `#B3E5FC`, fg `#0277BD`.
- Note composer: border `#FFD54F`, bg `#FFFDF5`; note tab underline `#FFB300`, text `#8A5A00`.
- Disabled send: `#B3DDF0`.
- Incident strip: bg `#FFF5F5`, border `#FFCDD2`, badge `#D32F2F`.

## Files
- `Service Calls v3.dc.html` — the design (with `support.js` next to it).
- `frontend/src/assets/logo.png` — only used by the design file.

## Suggested order (one step per session, run the tests after each)
1. Tooltip cleanup (§1) + compact queue next to the panel (§10).
2. Side panel: header (§2), the «עוד» menu (§3), the sticky composer (§5).
3. `SvcActionDialog` (§4), replacing the inline forms and `window.prompt/confirm`.
4. «פרטי הקריאה» + the «קשור» tab (§6), the route card in the work zone (§3.3).
5. The URL filters + dashboard links (§8), one way to open a ticket (§7).
6. The merged team table + incident strip (§9), small things (§11).
