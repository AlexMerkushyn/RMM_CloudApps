# Задание агенту АТС: helper v6, шаг C2 — запись ограничений (маршруты, каналы, `max_contacts`) с предпросмотром, снимком и откатом

Контекст: этап C (`STAGE_C_DESIGN.md`). C1 принят (helper v5, чтение). Владелец **разрешил** (2026-11-11, «подтверждаю, продолжай на C2») запись **только** перечисленного ниже. Это **запись на АТС** — каждую операцию делать по правилам, с самопроверкой и откатом. Портал одновременно пишет свою сторону по этому же контракту (в тестах — fake с теми же правилами), поэтому **контракт ниже менять нельзя без согласования**: если считаете, что нужно иначе — опишите в «вопросах» и сделайте как написано.

## Жёсткие правила
1. Менять только то, что описано. **Emergency-маршрут и его шаблоны — не читать для записи, не менять.** Номера, транки (кроме поля Maximum Channels), PIN-наборы, fail2ban, SSH, пароли, админов FreePBX не трогать (PIN и fail2ban — шаги C3).
2. **`dry_run` по умолчанию `true`**: запись выполняется **только** при `"dry_run": false` (строго булево). Любое другое значение (`"false"`, `0`, `null`) → `bad_request`. Без `dry_run` — предпросмотр (ничего не пишется).
3. Без секретов: ни паролей, ни PIN, ни хешей в ответах, в журнале изменений и в логах.
4. Файлы и отчёт — вне рабочей копии портала (`/root/pbx-security/`). Контракт `pbx-portal/1`, вход `{"op","args"}`, ответ `{"ok":true,"data"}` / `{"ok":false,"error","message"}`, права/sudoers прежние (новых пользователей и прав не создавать).
5. Бэкап helper v5, `sha256sum -c`, атомарная замена. Самопроверка: `status` → `helper_version: 6`, все прежние операции (включая `security.status`, `restrictions.get`) дают те же ответы.
6. **Реальные записи для фикстур — только с разрешения владельца в чате («тестируй») и в нерабочее время, каждая сразу откатывается** (см. «Фикстуры»). Без разрешения — только `dry_run`.

## Общие аргументы записи
`dry_run` (bool, по умолчанию `true`), `by` (строка ≤ 64: имя пользователя портала; только для журнала; пусто → `"portal"`), `reason` (строка ≤ 200, **обязательна** при `dry_run:false`, иначе `bad_request`).

Ответ записи (`data`): `{"change_id": "<id или null>", "applied": bool, "diff": [{"object": "...", "field": "...", "before": ..., "after": ...}], "reloaded": bool}`.
- предпросмотр: `change_id: null, applied: false, reloaded: false`, `diff` — что изменится (пустой `diff` = «уже так», запись не выполняется, `change_id: null`, `applied: false`);
- запись: `applied: true`, `change_id` (формат `YYYYMMDD-HHMMSS-xxxx`, xxxx — 4 hex), `reloaded: true` после `fwconsole reload`.
`object`: `route:<имя>`, `trunk:<имя>`, `ext:<номер>`; `field`: `patterns` / `maxchans` / `max_contacts`; значения — как в `restrictions.get` (patterns — отсортированный список строк, maxchans — число или `null`, max_contacts — число или `null`).

## Операции

### `route.patterns.set` — `{"route": "<имя>", "patterns": ["..."], dry_run, by, reason}`
Заменяет **весь** список шаблонов маршрута (как `Outboundrouting::updatePatterns`; prefix/prepend/CID сохранять как были, если они есть у **неизменяемых** шаблонов; новые шаблоны — без prefix/prepend/CID). Валидация (любое нарушение → `bad_request` или код ниже, без записи):
- маршрут существует (иначе `unknown_route`) и **не Emergency** (иначе `emergency_route`);
- шаблон — строка 1–32 знака из `0-9 X Z N . + * [ ] -`; не более 40 шаблонов; дубликаты схлопнуть; пустой список — `bad_request`;
- **защита от опасного (`unsafe_pattern`)**: у маршрута **без PIN-набора** запрещены шаблоны, которые пропускают заграницу или платные номера: шаблон, начинающийся с `+` (кроме `+972…`), с `00` (кроме `00972…`), `0X.`, `0.`, `X.`, `Z.`, `N.`, `.`, `1X.`, `19…`, `*…` короче 3 знаков, и любой шаблон, под который подходит номер `00441234567`, `+441234567`, `1900123456` или `1919123456` (проверьте, подставив эти номера в шаблон по правилам Asterisk). У маршрута **с PIN-набором** ограничение `unsafe_pattern` не действует (кроме `.`, `X.`, `Z.`, `N.`, которые запрещены всегда);
- итоговый список не должен быть шире `0-9 X`-шаблона на пустую строку (`.` и т. п.) — см. выше.

### `trunk.maxchans.set` — `{"trunk": "<имя>", "maxchans": 0..50, dry_run, by, reason}`
Только поле «Maximum Channels» (`0` = без лимита → `null`). Не использовать `core_trunks_edit` (он переписывает всю настройку PJSIP-транка) — писать только это поле, как при установке лимита 8. Транк не существует → `unknown_trunk`.

### `ext.max_contacts.set` — `{"ext": "201", "max_contacts": 1..5, dry_run, by, reason}`
Только параметр `max_contacts` PJSIP номера (там, где его хранит FreePBX; если у номера не задан — создать). Номер не существует → `unknown_ext`. Уже зарегистрированные контакты сверх нового лимита **не удалять** (пусть истекут сами); о таком случае — поле `note` в ответе (`"note": "2 devices are registered now"`).

### `change.list` (чтение) — формат записи теперь определён
`{"changes": [{"change_id","at","op","by","reason","summary","rollbackable","rolled_back"}]}` — `at` ISO-8601 с часовым поясом, `op` — имя операции, `summary` — одна строка («route Bezeq_Outbound: patterns +1 −0»), без секретов, новые первыми, ≤ 200.

### `change.get` (чтение) — `{"change_id": "..."}`
Ответ `{"change_id","at","op","by","reason","summary","rollbackable","rolled_back","diff":[...]}`. Нет такого → `not_found`.

### `change.rollback` — `{"change_id": "...", dry_run, by, reason}`
Возвращает объекты к состоянию **до** этой записи (по снимку). Если с тех пор **те же объекты** менял другой change (новее) — `conflict` (откатывать надо в обратном порядке; в `message` — id блокирующего change). Откат сам записывается как новый change (`op: "change.rollback"`, ссылка на исходный в `summary`), у исходного `rolled_back: true`. Откат отката не нужен. Тот же ответ записи: `change_id` нового, `diff`, `reloaded`. Уже откатан → `conflict`.

## Снимок, журнал, самопроверка (обязательно)
1. Перед каждой реальной записью — снимок затрагиваемых объектов в `/var/lib/pbx-portal-helper/changes/<change_id>/before.json` (root, 0700/0600): то, что нужно для отката (строки таблиц/значения полей), **без секретов** (в `ext.max_contacts` не снимать пароль; снимать только нужную настройку).
2. Запись в `index.jsonl` (создаётся при первой записи; одна строка — один change, дополняется, не переписывается; признак `rolled_back` — отдельной записью-событием или перезаписью индекса атомарно).
3. Применение через штатные функции FreePBX (как делали: `Outboundrouting`, поле `trunks.maxchans`, настройки PJSIP номера) + `fwconsole reload`.
4. **Самопроверка:** после reload прочитать то же через логику `restrictions.get`; если фактическое состояние ≠ ожидаемому (`after`) — **автоматически откатить** по снимку, reload, и вернуть `{"ok": false, "error": "verify_failed", "message": "..."}` (change остаётся в журнале с пометкой `rolled_back`).
5. Хранение: снимки/журнал — 90 дней, но не более 200 записей (старые удалять при записи).
6. Блокировка: одна запись за раз (общий замок с прочими записями helper'а), иначе `locked`.
7. Лимит: **не более 10 реальных записей в час** (общий на все операции записи; `dry_run` не считается) → `rate_limited`.
8. Журнал helper'а: одна строка на вызов (`op=… dry_run=… result=…`), без значений секретов.

## Коды ошибок (новые): `unknown_route`, `unknown_trunk`, `emergency_route`, `unsafe_pattern`, `conflict`, `not_found`, `verify_failed`. Прежние: `bad_request`, `unknown_ext`, `locked`, `rate_limited`, `reload_failed`, `internal`.

## Фикстуры (`helper-fixtures/`)
Настоящие ответы (по каждому: dry_run и, где разрешено, реальная запись):
- `route.patterns.set.preview.json` (добавить и убрать шаблон у `Bezeq_Outbound`, **dry_run**), `err.route.patterns.set.unsafe_pattern.json` (`+X.` на `Bezeq_Outbound`), `err.route.patterns.set.emergency_route.json`, `err.route.patterns.set.unknown_route.json`, `err.route.patterns.set.bad_request_dry_run.json` (`dry_run: "false"`), `err.route.patterns.set.bad_request_reason.json` (запись без `reason`);
- `trunk.maxchans.set.preview.json`, `err.trunk.maxchans.set.unknown_trunk.json`; `ext.max_contacts.set.preview.json`, `err.ext.max_contacts.set.unknown_ext.json`;
- **реальные записи — только после «тестируй» владельца и сразу откат:** `ext.max_contacts.set.applied.json` (номер **206**: 3→2), `change.list.after_write.json`, `change.get.json`, `change.rollback.preview.json`, `change.rollback.applied.json` (206 обратно 2→3; **после теста оставить как было**, окончательное 2 владелец включит из портала), `err.change.rollback.conflict.json` (если получится показать без вреда; иначе описать);
- `change.list.json` обновить (пустой журнал до тестов), `restrictions.get.json` — без изменений; `status.json` — v6; `err.*.rate_limited.json` для записи (имитировать нельзя без 10 записей — опишите словами).
Поиск `secret|password|BEGIN|token` по фикстурам: только имена полей.

## Отчёт
`/root/pbx-security/PBX_REPORT_<дата>_helper-v6-c2.md`: установка (sha256 нового и старого helper'а), контракт с реальными образцами ответов, результаты самопроверки (прежние операции v5 = v6), протокол реальных тестовых записей (если были) с `change_id`, команды отката helper'а (v6 → v5; снимки `changes/` оставить), вопросы владельцу. Копию папки вместе с подпапками (`helper-fixtures/`, `helper-v6/`) положите рядом.
