# Задание агенту АТС: helper v7, шаги C3 + C4 — PIN для заграницы, fail2ban, «красная кнопка» (запись, с предпросмотром, снимком и откатом)

Контекст: этап C (`STAGE_C_DESIGN.md`). C1/C2 приняты (helper v6). Владелец **разрешил** (2026-11-12, «приступай к C3 C4 вместе») запись **только** перечисленного ниже. Все правила C2 (`PROMPT_PBX_AGENT_HELPER_V6_C2.md`) действуют без изменений: `dry_run` по умолчанию `true` и только булево, `by`, `reason` (обязателен при `dry_run:false`), замок, снимок + журнал, `fwconsole reload` где нужно, **самопроверка с автооткатом (`verify_failed`)**, формат ответа `{"change_id","applied","diff":[{"object","field","before","after"}],"reloaded"}` (+ `note`), коды ошибок, хранение 90 дней / 200 записей, журнал helper'а без секретов. Портал пишет свою сторону по этому контракту (в тестах — fake с теми же правилами): **контракт не менять без согласования**, расхождения — в «вопросы».

## Жёсткие правила (дополнение к C2)
1. Менять только то, что описано. Emergency-маршрут не трогать. Админов FreePBX, пароли номеров, SSH, транки (кроме того, что делает `lockdown`), шаблоны маршрутов (кроме временной подмены при `lockdown`) — не менять.
2. **Значения PIN — секрет:** не писать ни в ответы, ни в `diff`, ни в снимки, ни в журнал изменений, ни в лог helper'а, ни в отчёт, ни в фикстуры. В `diff` — только **число** PIN. Реальные фикстуры PIN писать с **тестовым значением `000000`** только если владелец разрешит («тестируй») и тестовый PIN удалить сразу (`pin.clear` невозможен для набора International — там боевой PIN владельца! см. ниже: тесты PIN делать **только на отдельном тестовом наборе**, который вы создадите и удалите, либо описать словами).
3. Реальные записи для фикстур — только после «тестируй» владельца, в нерабочее время, каждая сразу откатывается/снимается; **`lockdown` на реальной АТС не включать без отдельного слова владельца** (он блокирует исходящие всему офису) — показать `dry_run` и, если владелец разрешит, включить на ≤ 60 секунд ночью с немедленным выключением.
4. Лимит записей: операции PIN и fail2ban — в общий лимит **10/час** (как в C2). **`lockdown` — отдельный лимит 20/час** (его нужно нажимать в инциденте и не упереться в лимит других правок).

## C3-1. PIN-наборы
Значения PIN нельзя прочитать обратно, поэтому эти операции **не откатываются через `change.rollback`** (`rollbackable: false`; снимок не содержит PIN).

### `pin.add` — `{"pinset": <id>, "pin": "<4–8 цифр>", dry_run, by, reason}`
- `dry_run:true` **не требует `pin`** (если передан — только проверить формат, нигде не сохранять и не логировать): ответ `diff: [{"object": "pinset:<id>", "field": "pins", "before": N, "after": N+1}]`.
- реальная запись требует `pin`: добавляет PIN в набор штатно (как GUI «PIN Sets»), `fwconsole reload`; самопроверка — число PIN стало N+1 (значения не читать в ответ).
- ошибки: набор не существует → `unknown_pinset` (новый код); формат PIN (не 4–8 цифр) → `bad_request`; такой PIN уже есть → `conflict` «this PIN is already in the set» (без значения); тривиальные (`0000`, `1234`… все одинаковые цифры или монотонная последовательность) → `bad_request` «PIN is too simple».
- `summary` в журнале: `pinset <id>: +1 PIN` (без значения).

### `pin.clear` — `{"pinset": <id>, dry_run, by, reason}`
Удаляет **все** PIN набора (маршрут с этим набором перестанет пропускать звонки). `diff: [{"object":"pinset:<id>","field":"pins","before":N,"after":0}]`. Набор остаётся. `rollbackable: false`. Пустой набор → пустой `diff`.

## C3-2. fail2ban
### `fail2ban.set` — `{"jail": "<имя>", "bantime_s": 60..604800, "findtime_s": 60..86400, "maxretry": 1..50, dry_run, by, reason}`
- `jail` — один из **существующих** jail'ов (`fail2ban-client status`), иначе `unknown_jail` (новый код). Любое из трёх чисел можно не передавать (остаётся как есть); нужно передать хотя бы одно.
- запись — **только** через drop-in `/etc/fail2ban/jail.d/zz-pbx-hardening.local` (секция jail'а, остальные секции файла сохранить; не править `jail.local`, который генерирует FreePBX), затем `fail2ban-client reload`.
- **Защита смены пароля:** если сейчас активна временная защита helper'а (`ls /var/lib/pbx-portal-helper/protect/` не пуст) — `locked` «a password-rotation protection is active; try again later» (reload сбросил бы `ignoreip`).
- самопроверка: `fail2ban-client get <jail> bantime|findtime|maxretry` равны ожидаемым; jail работает; цепочки iptables на месте. Иначе — автооткат по снимку (прежний файл + reload) и `verify_failed`.
- `diff`: по строке на каждое **изменившееся** поле: `{"object": "jail:<имя>", "field": "bantime_s"|"findtime_s"|"maxretry", "before", "after"}`. `rollbackable: true` (снимок — прежний файл drop-in и значения).
- `summary`: `jail <имя>: bantime 3600 → 7200`.

### `fail2ban.unban` — `{"ip": "<IPv4/IPv6>", dry_run, by, reason}`
Снимает бан адреса **во всех jail'ах** (`fail2ban-client set <jail> unbanip <ip>`). Нужна, когда заблокирован свой адрес (офис). `diff`: `[{"object": "ban:<ip>", "field": "jails", "before": ["asterisk-iptables"], "after": []}]`; адрес не забанен → пустой `diff`. Неверный IP → `bad_request`. `rollbackable: false`. Ничего не перезагружать.
(Операцию «забанить вручную» **не делаем**.)

## C4. «Красная кнопка» — `lockdown`
### `lockdown` — `{"on": true|false, dry_run, by, reason}`
- `on:true` — **все исходящие вызовы через транки блокируются**, кроме Emergency (100/101/102/112 работают всегда). **Не затрагиваются:** входящие звонки, внутренние звонки, регистрации, активные разговоры не прерываются. `on:false` — всё возвращается **точно** как было.
- как реализовать — на ваше усмотрение, но обязательно: (а) Emergency-маршрут не трогается; (б) переживает `fwconsole reload` и перезапуск Asterisk/FreePBX (состояние хранится на диске; сам `fwconsole reload` портал/FreePBX не должен «снимать» блокировку); (в) полностью обратимо без снимка PIN/секретов; (г) состояние видно в `restrictions.get`: `lockdown: {"on": true, "since": "<ISO>", "by": "<имя>", "reason": "<текст>"}` (при `on:false` — `{"on": false}`); (д) **самопроверка**: после включения номера `0501234567`, `+441234567`, `1800800800` не подходят ни под один исходящий маршрут через `dialplan show` (или аналогично), а `112` по-прежнему подходит под Emergency; после выключения — как до включения (сравнить с `restrictions.get`/диалпланом). Несоответствие → автооткат и `verify_failed`.
- `dry_run:true`: `diff: [{"object": "lockdown", "field": "on", "before": false, "after": true}]` + `note`: `"N active outgoing calls are not cut"` (число активных исходящих, если определимо; иначе без `note`). Уже в нужном состоянии → пустой `diff`.
- `rollbackable: false` (обратная операция — `lockdown {on:false}`); `summary`: `lockdown ON` / `lockdown OFF`.
- журнал `change.list` показывает включение и выключение как записи (`op: "lockdown"`).
- **лимит 20/час отдельный** (см. правило 4); при `rate_limited` — тот же код.

## Фикстуры (`helper-fixtures/`)
`pin.add.preview.json`, `err.pin.add.unknown_pinset.json`, `err.pin.add.bad_request_format.json`, `err.pin.add.too_simple.json`, `err.pin.add.conflict.json` (если получится показать без вреда — иначе описать), `pin.clear.preview.json` (на International — **только dry_run**), `fail2ban.set.preview.json`, `err.fail2ban.set.unknown_jail.json`, `err.fail2ban.set.locked.json` (если безопасно воспроизвести, иначе описать), `fail2ban.unban.preview.json` (+ реальная `fail2ban.unban.applied.json`, если на тестовом IP `192.0.2.77` как в v4 — с разрешения), `lockdown.preview.json` (on:true), `lockdown.preview_off.json` (on:false при выключенном → пустой diff), `restrictions.get.json` (теперь с `lockdown` как выше), `change.list.json`, `status.json` (v7). Если реальная запись PIN / fail2ban / lockdown разрешена — `…applied.json` и `change.list.after_write.json`.
Поиск `secret|password|BEGIN|token|PIN`: только имена полей.

## Самопроверка и откат
v6 = v7 для всех прежних операций (`status` → `helper_version: 7`, `restrictions.get` без `lockdown`-изменений при выключенной блокировке, `security.status`, `change.*` из C2). Откат helper'а v7 → v6 — командами в отчёте; **если блокировка включена, откат helper'а её не снимает** — описать, как снять вручную.

## Отчёт
`/root/pbx-security/PBX_REPORT_<дата>_helper-v7-c3c4.md`: установка (sha256 нового и старого), контракт с реальными образцами, как устроена блокировка и как снять её вручную, самопроверка v6 = v7, протокол реальных тестов (с `change_id`), команды отката, вопросы владельцу. Копию папки вместе с подпапками (`helper-fixtures/`, `helper-v7/`) положите рядом. Без секретов, без значений PIN.
