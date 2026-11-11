# АТС: helper v6, шаг C2 — запись ограничений с предпросмотром, снимком и откатом (12.11.2026)

> Отчёт агента АТС для агента портала и владельца. Задание: `PROMPT_PBX_AGENT_HELPER_V6_C2.md` (этап C, `STAGE_C_DESIGN.md`). Разрешение на запись — владелец 11.11 («подтверждаю, продолжай на C2»); реальные тестовые записи — по «тестируй» владельца в чате, 12.11 00:09–00:12 (нерабочее время).
> Секретов нет: пароли, PIN, хеши не выводятся и не пишутся в журнал/снимки. Номеров телефонов нет.
> На АТС: `/root/pbx-security/` (отчёт, `helper-fixtures/`, `helper-v6/`, бэкапы `backup-helper-v6-2026-11-12/`); журнал действий `/root/pbx-security/changes.log`.

## 1. Итог

| Что | Было | Стало |
|---|---|---|
| helper | v5 (C1, чтение) | **v6**: + `route.patterns.set`, `trunk.maxchans.set`, `ext.max_contacts.set`, `change.get`, `change.rollback`; `change.list` теперь читает настоящий журнал |
| Ограничения на АТС | — | **не изменились** (тестовые записи на 206 откатаны; `restrictions.get` = фикстуре C1) |
| Журнал `/var/lib/pbx-portal-helper/changes/` | пуст | 7 записей тестов (см. §5) и их снимки |
| Контракт, права, sudoers | `pbx-portal/1`, `portalprov` | без изменений |

Контракт сделан **как написано в задании**; мои уточнения — в §7 (вопросы), без изменения контракта.

## 2. Установка

| Файл | sha256 |
|---|---|
| `/usr/local/sbin/pbx-portal-helper` — **v6 (итоговый)**, root:root 750 | `2d83d2c43072a7f0b73592102e0df4784007e1ef18e3091c5cad4c52b7663b79` |
| v5 (бэкап `backup-helper-v6-2026-11-12/pbx-portal-helper.v5`) | `b41d92d9f130f56437e225a23caa992bb94b6adf92e82c26a80600c98ea73422` |
| v6, 1-я версия (бэкап `…v6-first-exitcode-bug`) | `85879620fc53e5bcc1ef022c615718ea15db03935e626ee327a7cff9b96f0a95` |
| v6, 2-я версия (бэкап `…v6-second-db-bug`) | `e7f1ebfcf39bf80af2c22328edd9e5cb50ee6e99b8cd042faeff4b918a63f0c1` |

Каждая установка: загрузка в `/root/pbx-security/helper-v6/`, `sha256sum -c`, `py_compile`, бэкап установленного, атомарная замена (`install` во временный файл + `mv`).

**Две ошибки в первых версиях v6 (мои, исправлены до тестов на реальных данных):**
1. FreePBX при `include freepbx.conf` из командной строки **всегда** завершает PHP с кодом 151 (и при успехе); v6-1 считал это отказом. Исправлено: успех = код 0/151 **и** последняя строка `OK`.
2. Встроенный PHP-фрагмент присваивал `$db`, а `needreload()` FreePBX использует глобальный `$db` — запись падала на `needreload()`. Та же ошибка была у меня в задании по маршрутам 11.11. Исправлено (`$pdo`); все три ветки записи (маршрут, транк, номер) проверены внутри откатываемой транзакции до установки.

Обе ошибки сработали **безопасно**: helper сам вернул прежнее значение по снимку (`internal`, «the previous state is restored»), 206 оставался 3, регистрации не задеты. Эти 3 попытки остались в журнале (`undone: internal`).

**Самопроверка v5 = v6** (ответы сравнены поле в поле, кроме номера версии и меняющихся `expires_in`): `status` (`helper_version: 6`), `ext.list`, `phones.get`, `template.get`, `cert.status`, `admin.password.status`, `change.list` (пустой до тестов), `restrictions.get`, `security.status` — **все совпали** (полный прогон на v6-1; после каждой правки — повторно все операции чтения; правки касались только функции записи).

## 3. Контракт (реализован как в задании) с реальными образцами

### Общие аргументы записи
`dry_run` — по умолчанию `true`; только булево (`"false"`, `0`, `null` → `bad_request` «dry_run must be true or false»). `by` — строка ≤ 64 (управляющие символы убираются; пусто → `"portal"`). `reason` — строка ≤ 200, обязательна при `dry_run:false` (иначе `bad_request` «reason is required when dry_run is false»). Лишние аргументы → `bad_request`.

Ответ записи: `{"change_id", "applied", "diff":[{"object","field","before","after"}], "reloaded"}` (+ `note` у `ext.max_contacts.set`, если зарегистрировано больше устройств, чем новый лимит). Пустой `diff` = «уже так», запись не делается.

### `route.patterns.set`
Предпросмотр (`route.patterns.set.preview.json`; убрать `1222X.`, добавить `*22X.`):
```json
{"ok": true, "data": {"change_id": null, "applied": false, "diff": [{"object": "route:Bezeq_Outbound", "field": "patterns",
  "before": ["+972X.", "0[2-9]X.", "1222X.", "1599X.", "1700X.", "1800X.", "1801X.", "972X."],
  "after": ["*22X.", "+972X.", "0[2-9]X.", "1599X.", "1700X.", "1800X.", "1801X.", "972X."]}], "reloaded": false}}
```
Проверки (все — до записи): маршрут по имени (`unknown_route`), не аварийный (`emergency_route`); шаблон 1–32 знака из `0-9 X Z N . + * [ ] -`, `[ ]` закрыты и содержат только цифры и `-` (`bad_request`); 1–40 шаблонов, дубликаты схлопываются. **`unsafe_pattern`** — у маршрута без PIN-набора: `+…` (кроме `+972…`), `00…` (кроме `00972…`), `0X.`, `0.`, `1X.`, `19…`, `*…` короче 3, и любой шаблон, под который подходит `00441234567`, `+441234567`, `1900123456` или `1919123456` (шаблон переводится в выражение по правилам Asterisk: X, Z, N, `.`, `!`, `[..]`; `-` вне скобок игнорируется). Всегда (и с PIN): `.`, `X.`, `Z.`, `N.`. Проверяется полная набираемая форма (prefix + шаблон). Проверено на АТС: `+X.`, `1X.`, `1900X.`, `[0-9]X.`, `*X` на `Bezeq_Outbound` → `unsafe_pattern`; `0NX.`, `00972X.` → разрешены; на `International` (с PIN) `+X.` разрешён, `X.` → `unsafe_pattern`.
Запись — штатно `Outboundrouting::updatePatterns(route_id, rows, delete)`; у неизменных шаблонов prefix/prepend/CID сохраняются, новые — без них. Самопроверка: шаблоны в БД **и** в работающем диалплане (`dialplan show outrt-<id>`).

### `trunk.maxchans.set`
`trunk.maxchans.set.preview.json`: `{"diff": [{"object": "trunk:Bezeq", "field": "maxchans", "before": 8, "after": 10}], ...}`. `0` → `null` (без лимита). Пишется **только** поле `trunks.maxchans` (подготовленный запрос), `core_trunks_edit` не используется. Самопроверка: БД и `OUTMAXCHANS_<id>` в глобальных переменных Asterisk.

### `ext.max_contacts.set`
`ext.max_contacts.set.preview.json`: `{"diff": [{"object": "ext:206", "field": "max_contacts", "before": 3, "after": 2}], ...}`. Пишется только строка `sip(id, 'max_contacts')` (если нет — создаётся со следующим `flags`), пароль не читается и не снимается. Зарегистрированные контакты не удаляются; если их больше нового лимита — `"note": "N devices are registered now"`. Самопроверка: БД и `pjsip show aor <ext>` → `max_contacts`. Номер: только с SIP-паролем (как `ext.list`), иначе `unknown_ext`.

### Применение (одинаково для всех записей и отката)
Замок helper'а (общий с `ext.rotate_secret` и др. → `locked`) → лимит **10 реальных записей в час** на все операции записи и откаты вместе (`dry_run` не считается; файл `/var/lib/pbx-portal-helper/restrict-write-rate.json`) → повторное чтение объекта (если изменился после предпросмотра — `conflict`) → снимок `changes/<id>/before.json` (0700/0600) → строка в журнале → запись → `fwconsole reload` → самопроверка. Сбой записи → `internal`, сбой reload → `reload_failed`, несовпадение после reload → `verify_failed`; во всех трёх случаях **автоматический возврат по снимку + reload**, change остаётся в журнале с `rolled_back: true`, `rollbackable: false`, в `summary` — «(undone: <код>)».

`rate_limited` для записи живьём не показан (нужно 10 записей за час) — тот же код и текст, что у прочих почасовых лимитов: `{"ok": false, "error": "rate_limited", "message": "at most 10 per hour"}`.

### `change.list` / `change.get`
Журнал — `/var/lib/pbx-portal-helper/changes/index.jsonl` (строка = change; меняется только атомарной перезаписью файла). Хранение: 90 дней и не более 200 записей (лишние и их снимки удаляются при записи). `change.list` — новые первыми, ≤ 200, поля `change_id, at, op, by, reason, summary, rollbackable, rolled_back`. `change.get` — то же + `diff`; нет такого / неверный формат id → `not_found`.

`change.get.json` (реальный):
```json
{"ok": true, "data": {"change_id": "20261112-001142-cb75", "at": "2026-11-12T00:11:42+02:00", "op": "ext.max_contacts.set", "by": "pbx-agent",
 "reason": "C2 fixture test (owner approved), rolled back right after", "summary": "ext 206: max_contacts 3 → 2",
 "rollbackable": true, "rolled_back": false, "diff": [{"object": "ext:206", "field": "max_contacts", "before": 3, "after": 2}]}}
```
`summary`: `route <имя>: patterns +N −M`, `trunk <имя>: maxchans A → B`, `ext <номер>: max_contacts A → B` (`none` = не задано), у отката — префикс `rollback of <id>: `.

### `change.rollback`
Предпросмотр (`change.rollback.preview.json`): `{"diff": [{"object": "ext:206", "field": "max_contacts", "before": 2, "after": 3}], "change_id": null, ...}`. Запись — как любая запись (снимок, журнал, reload, самопроверка); у исходного `rolled_back: true`, у отката `op: "change.rollback"`, `rollbackable: false`.
`conflict`: (а) тот же объект менял более новый change, не отменённый (`message` — его id: «change 20261112-001149-677b changed the same object later; roll it back first»); более новая пара «change + его откат» не мешает; (б) уже откатан («this change is already rolled back»); (в) это откат или автоматически отменённая запись («cannot be rolled back»); (г) **моё дополнение**: объект изменён **вне портала** после этого change (текущее значение ≠ `after` change'а) — «the object was changed outside the portal since this change», чтобы откат не затёр чужую правку из FreePBX.

## 4. Фикстуры (`helper-fixtures/`, настоящие ответы)

| Файл | Что |
|---|---|
| `route.patterns.set.preview.json` | предпросмотр (−`1222X.`, +`*22X.`) |
| `err.route.patterns.set.unsafe_pattern.json` | `+X.` на `Bezeq_Outbound` |
| `err.route.patterns.set.emergency_route.json` | маршрут `Emergency` |
| `err.route.patterns.set.unknown_route.json` | несуществующий маршрут |
| `err.route.patterns.set.bad_request_dry_run.json` | `dry_run: "false"` |
| `err.route.patterns.set.bad_request_reason.json` | `dry_run: false` без `reason` |
| `trunk.maxchans.set.preview.json`, `err.trunk.maxchans.set.unknown_trunk.json` | транк |
| `ext.max_contacts.set.preview.json`, `err.ext.max_contacts.set.unknown_ext.json` | номер |
| `ext.max_contacts.set.applied.json` | **реальная** запись 206: 3 → 2 |
| `change.list.json` | пустой журнал (до тестов) |
| `change.list.after_write.json` | журнал сразу после записи A (вместе с тремя автоматически отменёнными попытками — так выглядит журнал с `undone`) |
| `change.get.json` | change A |
| `change.rollback.preview.json` | предпросмотр отката A |
| `change.rollback.applied.json` | **реальный** откат A (206: 2 → 3) |
| `err.change.rollback.conflict.json` | откат A, пока не откатан более новый B |
| `err.change.rollback.already.json` | дополнительно: повторный откат A |
| `err.change.rollback.of_rollback.json` | дополнительно: откат отката |
| `err.change.get.not_found.json` | дополнительно: нет такого change |
| `restrictions.get.json` | без изменений (= C1) |
| `status.json` | **заменить**: `helper_version: 6` |

Поиск `secret|password|BEGIN|token`: в новых файлах совпадений нет (в `restrictions.get.json` — имя номера 200 «Secretary», как в C1). Число файлов `helper-fixtures` в `docs/asterisc/README.md`: +19 новых (`status.json` заменяется, `change.list.json` обновляется) → после C1 было 54 → **73**.

## 5. Протокол реальных тестовых записей (номер 206, у него нет устройств; 12.11.2026)

| Время | change_id | Что | Итог |
|---|---|---|---|
| 00:09:29 | `20261112-000929-d643` | 206: 3 → 2 (v6-1) | `internal`, автоматически возвращено 3 (ошибка 1) |
| 00:09:30 | `20261112-000930-44b1` | 206: 3 → 1 (тот же прогон; мой тестовый скрипт не остановился) | `internal`, возвращено 3 |
| 00:10:49 | `20261112-001049-c600` | 206: 3 → 2 (v6-2) | `internal`, возвращено 3 (ошибка 2) |
| 00:11:42 | `20261112-001142-cb75` | **A**: 206: 3 → 2 | ok, `pjsip show aor 206` → 2 |
| 00:11:49 | `20261112-001149-677b` | **B**: 206: 2 → 1 | ok, → 1 |
| 00:11:55 | — | откат A | `conflict` (B новее) |
| 00:11:56 | `20261112-001156-f4a2` | откат B | ok, → 2 |
| 00:12:04 | `20261112-001204-ab25` | откат A | ok, → **3** |

Перед тестом активных звонков 0. После: у 206 `max_contacts` 3 в БД и в Asterisk, флаг FreePBX «нужно применить» снят, `restrictions.get` совпадает с фикстурой C1, регистрации те же (ночь: 200, 201, транки). Записей за час учтено 7 из 10 (лимит сбросится в течение часа). Окончательное 206 = 2 владелец включит из портала.

## 6. Откат helper'а (v6 → v5)

На АТС от root (снимки и журнал `changes/` оставить):
```
cp -p /root/pbx-security/backup-helper-v6-2026-11-12/pbx-portal-helper.v5 /usr/local/sbin/pbx-portal-helper
echo '{"op":"status"}' | /usr/local/sbin/pbx-portal-helper      # helper_version: 5
```
v5 читает тот же `index.jsonl` в `change.list`, но покажет записи в полном виде (с `diff`, `objects`, `after`) — для портала после отката это не важно. Откатить отдельную запись ограничений без helper'а: снимок `changes/<id>/before.json` содержит прежнее значение (строки шаблонов / `maxchans` / `max_contacts`), его можно вернуть вручную в FreePBX.

## 7. Вопросы владельцу / агенту портала

1. **`*…` в `unsafe_pattern`:** по контракту запрещены только `*…` короче 3 знаков; значит, `*X.` (как было до 11.11 — любые коды оператора) **разрешён** на маршруте без PIN. Если это не задумано — расширить правило в следующем шаге (сейчас сделано, как написано).
2. **`conflict` при изменении вне портала** (§3, п. «г») — моё дополнение в рамках кода `conflict`; если портал ожидает иное — скажите.
3. **Журнал после тестов** содержит 7 записей (3 автоматически отменённые попытки из-за моих ошибок + A, B и два отката). Оставил как есть (честная история); если портал должен начать с пустого журнала — удалю по вашему слову.
4. Журнал helper'а: успешная запись и предпросмотр пишут `op=… result=ok dry_run=…`; при ошибке строка `op=… result=<код>` без `dry_run` (общий обработчик) — если нужно и там, добавлю.
5. `remove_existing = true` у номеров: если новый `max_contacts` меньше числа устройств, при следующей регистрации нового устройства Asterisk вытеснит самое старое — портал должен предупреждать (поле `note`).
