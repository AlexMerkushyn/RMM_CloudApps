# Отчёт агента АТС: helper v7 — шаги C3 + C4 (PIN, fail2ban, «красная кнопка»), 12.11.2026

Задание: `PROMPT_PBX_AGENT_HELPER_V7_C3C4.md`. Разрешения владельца:
- «приступай к C3 C4 вместе»;
- 12.11 «тестируй сейчас разрешаю блокировку».

Реальные тесты прошли 07:20–07:22. Активных звонков не было, блокировка была включена около 1 секунды.

Секретов в отчёте и фикстурах нет: ни значений PIN, ни паролей, ни ключей.

## 1. Установка

| | |
|---|---|
| helper v7 | `/usr/local/sbin/pbx-portal-helper`, root:root 750, sha256 `702cc1b892af2fcfb604fd648c594ea1cd4218e1dcb9a56569e07a2929202a56` |
| прежний v6 | sha256 `2d83d2c43072a7f0b73592102e0df4784007e1ef18e3091c5cad4c52b7663b79` → `/root/pbx-security/backup-helper-v7-2026-11-12/pbx-portal-helper.v6` |
| копия v7 | `/root/pbx-security/helper-v7/` (+ `SHA256SUMS`), здесь `helper-v7/pbx-portal-helper.py` |
| для блокировки | `/etc/asterisk/extensions_custom.conf` дописаны 2 строки (комментарий + `#tryinclude pbx-portal-lockdown.conf`; прежний файл — в бэкапе); создан `/etc/asterisk/pbx-portal-lockdown.conf` (root 644, только комментарий = блокировка выключена) |

Порядок установки:
1. `sha256sum -c` и `py_compile`.
2. Атомарная замена файла helper'а.
3. До и после подключения файла блокировки проверена маршрутизация 27 номеров из `from-internal` (`dialplan show`): тестовые внешние, 100/101/102/112, все внутренние, коды `*97 *56 *98 *43`. Она не изменилась (`routing-before.txt` и `routing-after-include.txt` в бэкапе).
4. `need_reload` до и после — `false`.

**Моя ошибка в первой сборке v7** (sha256 `0a52c715…`, сохранена как `pbx-portal-helper.v7-first-set-json-bug`):
- снимок jail'а держал список цепочек iptables как множество Python, и первая реальная запись `fail2ban.set` упала с `internal` при записи `before.json`;
- это случилось до того, как что-либо было изменено: drop-in, значения jail'а, журнал и лимит записей остались прежними;
- осталась только пустая папка изменения, её убрала очистка журнала при следующей записи;
- тестовый скрипт остановился на этой ошибке;
- исправлено одной строкой (список вместо множества), установлено в 07:21, и тесты продолжены.

## 2. Самопроверка v6 = v7

Ответы v6 (из бэкапа) и v7 сравнивались на одних и тех же запросах. Поля `helper_version`, `expires_in` и `helper` при сравнении не учитывались. Ответы совпали:
- `status`, `ext.list`, `phones.get`, `template.get`;
- `cert.status`, `admin.password.status`;
- `change.list`, `change.get`;
- `change.rollback` для отката отката (ответ `conflict`);
- предпросмотр `ext.max_contacts.set`;
- `route.patterns.set` для Emergency (ответ `emergency_route`);
- `restrictions.get`, при выключенной блокировке `lockdown: {"on": false}`, как в v6;
- `security.status`.

Отличаются только `status.helper_version: 7` и `security.status.versions.helper: 7`.

## 3. Контракт (реальные ответы — в `helper-fixtures/`)

Общие правила те же, что в C2:
- `dry_run` по умолчанию `true` и принимается только булевым значением;
- `by` — до 64 символов;
- `reason` обязателен при `dry_run:false`;
- замок: если идёт другая запись, ответ `locked`;
- формат ответа `{"change_id","applied","diff","reloaded"}`, иногда с `note`;
- журнал хранится 90 дней или 200 записей.

Новые коды ошибок: `unknown_pinset`, `unknown_jail`.

| операция | аргументы | откат через `change.rollback` | лимит |
|---|---|---|---|
| `pin.add` | `pinset` (число), `pin` (строка 4–8 цифр; при `dry_run:true` не обязателен) | нет (`rollbackable:false`) | общий 10/ч |
| `pin.clear` | `pinset` | нет | общий 10/ч |
| `fail2ban.set` | `jail`, хотя бы одно из `bantime_s` 60..604800, `findtime_s` 60..86400, `maxretry` 1..50 | **да** | общий 10/ч |
| `fail2ban.unban` | `ip` (IPv4/IPv6) | нет | общий 10/ч |
| `lockdown` | `on` (true/false) | нет (обратная операция — `lockdown` с противоположным `on`) | **отдельный 20/ч** |

### 3.1 `pin.add` / `pin.clear`
- `diff` содержит только число PIN, значения не попадают никуда:
  `{"object":"pinset:2","field":"pins","before":1,"after":2}` (`pin.add.preview.json`).
- `pin.add` при `dry_run:true` проверяет формат PIN, если он передан. Слишком простые PIN (все цифры одинаковые или идут с постоянным шагом: 0000, 1234, 4321, 7890, 2468) отклоняются с ошибкой `bad_request` «PIN is too simple». Такой PIN нигде не сохраняется.
- Ошибки:
  - `unknown_pinset` «no such PIN set»;
  - `bad_request` «pin must be 4..8 digits»;
  - `bad_request` «pin is required when dry_run is false»;
  - `conflict` «this PIN is already in the set» — только при реальной записи, без значения;
  - `bad_request`, если в наборе уже 200 PIN.
- **Запись** — тот же `UPDATE pinsets SET passwords`, что делает форма «PIN Sets» (`pinsets_edit`), затем `needreload` и `fwconsole reload`.
- **Самопроверка:** число PIN в БД и число записей `PINSETS/<id>` в astdb (по ним Asterisk проверяет PIN) равны ожидаемому.
- **При сбое** прежний список PIN возвращается из памяти этого же вызова: на диск он не пишется. Ответ — `verify_failed` или `reload_failed`.
- Сводка в журнале: `pinset 3: +1 PIN` и `pinset 3: all 1 PINs removed`.
- `pin.clear` для пустого набора возвращает пустой `diff`. На International (id 2) снят только предпросмотр (`pin.clear.preview.json`).
- **`change.rollback` для PIN** отвечает `conflict` «PIN changes cannot be rolled back (PIN values are never stored); use pin.add / pin.clear».

### 3.2 `fail2ban.set` / `fail2ban.unban`
- **Допустимые jail'ы** — только запущенные, по `fail2ban-client status`: `ale-prov-auth, apache-badbots, apache-tcpwrapper, asterisk-iptables, pbx-gui, recidive, ssh-iptables, vsftpd-iptables`. Отключённый `sshd` получает `unknown_jail`.
- **Запись.** Меняются только ключи `bantime`, `findtime` и `maxretry` в секции этого jail'а файла `/etc/fail2ban/jail.d/zz-pbx-hardening.local`. Остальные строки и секции не трогаются; если секции нет, она дописывается в конец файла. Затем выполняется `fail2ban-client reload`.
- **Самопроверка:**
  - `fail2ban-client get` показывает ожидаемые значения;
  - запущены все прежние jail'ы;
  - ни одна цепочка `fail2ban-*` в iptables/ip6tables не пропала.
- **При сбое** восстанавливаются прежние ключи и выполняется reload. Ответ — `verify_failed`.
- **`diff`** содержит строку на каждое изменившееся поле. Если ничего не меняется, `diff` пустой (`fail2ban.set.preview_nochange.json`).
- **Сводка:** `jail asterisk-iptables: bantime 3600 → 7200`.
- **Защита смены пароля.** Если в `/var/lib/pbx-portal-helper/protect/` есть записи `*.json`, то реальная запись и откат возвращают `locked` «a password-rotation protection is active; try again later». Фикстура этой ошибки получена так: запущен установленный код, но вместо папки защиты подставлена временная папка с одной записью. На настоящую защиту и fail2ban это не повлияло.
- **`fail2ban.unban`:**
  - снимает бан во всех jail'ах, ничего не перезагружая;
  - `diff` — `{"object":"ban:192.0.2.77","field":"jails","before":["asterisk-iptables"],"after":[]}`;
  - если адрес не забанен, `diff` пустой;
  - неверный IP — `bad_request`.
- **Если адрес после `unban` всё ещё в бане**, ответ — `verify_failed`. Автоотката нет: повторный бан мы не делаем.

### 3.3 `lockdown`
- **Предпросмотр включения:**
  `diff [{"object":"lockdown","field":"on","before":false,"after":true}]`, `note` `"0 active outgoing calls are not cut"`. Число — это исходящие плечи на транках (каналы `PJSIP/<транк>-…` с приложением `AppDial`). Если его не удаётся определить, `note` в ответе нет.
- **Уже в нужном состоянии** — пустой `diff` (`lockdown.preview_off.json`).
- **Если идёт другая запись,** `lockdown` ждёт замок до 60 секунд и только потом отвечает `locked`: в инциденте лучше подождать, чем получить отказ.
- **`restrictions.get` при включённой блокировке:**
  `"lockdown": {"on": true, "since": "2026-11-12T07:21:41+02:00", "by": "pbx-agent", "reason": "C4 test, owner approved, at most 60 s"}`.
  `routes[].patterns` при этом не меняются, потому что блокировка не трогает маршруты (см. §4).
- **Журнал:** записи `op: "lockdown"`, `summary` «lockdown ON» или «lockdown OFF», `rollbackable: false`. `change.rollback` для них отвечает `conflict` «a lockdown change cannot be rolled back; call lockdown with the opposite "on"».

## 4. Как устроена блокировка и как снять её вручную

FreePBX сам подключает пустой контекст `outbound-allroutes-custom` **первым** в `outbound-allroutes`, раньше всех `outrt-N`.

**При включении** helper записывает в `/etc/asterisk/pbx-portal-lockdown.conf`:
```
[outbound-allroutes-custom]
include => outrt-3              ; каждый маршрут с emergency_route=YES — первым
include => portal-lockdown
[portal-lockdown]
exten => _X.,1,…   _+X.   + шаблоны всех остальных маршрутов на момент включения
  → Progress, Playback(ss-noservice,noanswer), Congestion(5), Hangup(21)
```
Затем выполняется `asterisk -rx 'dialplan reload'`. Метаданные (когда, кто, причина, исходная маршрутизация тестовых номеров) хранятся в `/var/lib/pbx-portal-helper/lockdown.json`.

**При выключении** в файл возвращается текст-комментарий и снова выполняется `dialplan reload`.

Свойства:
- **Emergency-маршрут не меняется.** Номера 100/101/102/112 находят `outrt-3` раньше блокирующего контекста.
- **Входящие, внутренние звонки и регистрации не затрагиваются.** Внутренние номера и коды `*` находятся раньше `outbound-allroutes`, это проверено. Активные разговоры не обрываются: `dialplan reload` каналы не трогает.
- **Переживает `fwconsole reload` и перезапуск.** Файл не генерирует FreePBX, а `extensions_custom.conf` — пользовательский файл.
- **Полностью обратима.** Маршруты, транки, PIN и секреты в БД не меняются, снимок не нужен.
- **Самопроверка при включении** (иначе файл возвращается и ответ — `verify_failed`):
  - номера `0501234567`, `+441234567` и `1800800800` из `from-internal` первыми находят `portal-lockdown`, а не `outrt-*`;
  - `112` находит Emergency;
  - 100/101/102, а также первый внутренний номер — как до включения.
- **Самопроверка при выключении:**
  - `portal-lockdown` больше нигде не находится.
  - Отличия от маршрутизации до включения попадают в `note`, а не в ошибку: если в FreePBX за время блокировки меняли маршруты, это не повод не снимать блокировку.

**Снять вручную** (например, если helper откатили на v6, который о блокировке не знает):
```
cp /root/pbx-security/backup-helper-v7-2026-11-12/lockdown-off.conf /etc/asterisk/pbx-portal-lockdown.conf
chmod 644 /etc/asterisk/pbx-portal-lockdown.conf
asterisk -rx 'dialplan reload'
asterisk -rx 'dialplan show 0501234567@from-internal' | grep -m1 Context   # должно быть outrt-2
```
Можно и просто очистить файл: `: > /etc/asterisk/pbx-portal-lockdown.conf` и `dialplan reload`. После ручного снятия `lockdown.json` может по-прежнему говорить `on`, но `restrictions.get` смотрит на сам файл, поэтому покажет `on:false`.

## 5. Протокол реальных тестов (12.11, 07:20–07:22)

| время | шаг | `change_id` | результат |
|---|---|---|---|
| 07:20 | создан временный PIN-набор `portal-test` (id 3, ни к одному маршруту не привязан) | — | — |
| 07:20:24 | `pin.add` на набор 3: случайный 8-значный PIN, сгенерирован на АТС и нигде не показан | `20261112-072024-6889` | 0 → 1; в astdb 1 запись |
| 07:20:30 | тот же PIN ещё раз | — | `conflict` (`err.pin.add.conflict.json`) |
| 07:20:30 | `change.rollback` для `pin.add` | — | `conflict` (`err.change.rollback.not_rollbackable.json`) |
| 07:20:31 | `pin.clear` набора 3 | `20261112-072031-367b` | 1 → 0; в astdb 0 |
| 07:20:43 | набор 3 удалён (`pinsets_del` + `fwconsole reload`) | — | осталось: набор 2 (International) — 1 PIN в БД и в astdb, привязан к маршруту 4 |
| 07:20:44 | `fail2ban.set` первой сборкой v7 | — | `internal` до записи (см. §1); ничего не изменено |
| 07:21:33 | `fail2ban.set asterisk-iptables bantime 7200` | `20261112-072133-d7b4` | bantime 7200; все 8 jail'ов запущены |
| 07:21:36 | `change.rollback` этой записи | `20261112-072136-8b4c` | bantime 3600; drop-in байт в байт прежний (sha256 `c5de458a…`); 8 цепочек `fail2ban-*` |
| 07:21:36 | тестовый бан `192.0.2.77` в `asterisk-iptables` (вручную, `fail2ban-client`) | — | — |
| 07:21:39 | `fail2ban.unban 192.0.2.77` | `20261112-072139-6c77` | снят, ни в одном jail'е не значится |
| 07:21:41 | `lockdown on:true` | `20261112-072141-8d27` | `0501234567`, `+441234567`, `1800800800`, `00441234567` → `portal-lockdown`; `112`, `100`, `101`, `102` → `outrt-3`; `201` → `ext-findmefollow`; `*97` → `app-vmmain` |
| 07:21:42 | `restrictions.get` | — | `lockdown.on: true` + since/by/reason |
| 07:21:42 | `change.rollback` для блокировки | — | `conflict` |
| 07:21:42 | `lockdown on:false` | `20261112-072142-a562` | маршрутизация как до включения: `outrt-2`, `outrt-4`, `outrt-3`; файл равен тексту «выключено» |

Блокировка простояла около 1 секунды. Страховки во время теста:
- `trap` на выходе скрипта;
- отдельный таймер systemd на 120 секунд, который вернул бы пустой файл сам; после выключения таймер остановлен.

Значение тестового PIN после теста не найдено нигде: 0 совпадений в логе helper'а, в журнале изменений, в фикстурах и в БД.

**Состояние после тестов:**
- `need_reload` false;
- `restrictions.get`: International — 1 PIN; транки по 8; `max_contacts` 200–202 = 2 (выставлено владельцем из портала в 00:33), у остальных 3; `lockdown {"on": false}`;
- банов нет;
- регистрации (200, 201) не менялись. Мобильные клиенты 203 и 204 отключились ещё 11.11, до тестов.

В журнале 7 записей тестов: `pin.add`, `pin.clear`, `fail2ban.set`, его откат, `fail2ban.unban`, `lockdown` ON и OFF. Сбойный вызов первой сборки в журнал и лимит не попал. Учтено в лимитах: 5 из 10 общих записей в час и 2 из 20 для блокировки.

## 6. Откат

**helper v7 → v6:**
```
B=/root/pbx-security/backup-helper-v7-2026-11-12
flock /run/lock/pbx-portal-helper.lock install -o root -g root -m 750 $B/pbx-portal-helper.v6 /usr/local/sbin/pbx-portal-helper
sha256sum /usr/local/sbin/pbx-portal-helper   # 2d83d2c4…
```
**Если блокировка включена,** откат helper'а её **не снимает**: снимите вручную по §4 до или после отката. v6 будет показывать `lockdown: {"on": false}` при любом состоянии.

После отката на v6 не откатывайте из портала записи `fail2ban.set`: v6 не знает тип `jail` и ответит `internal`. Записи PIN, `unban` и `lockdown` v6 откатывать отказывается, отвечая `conflict`.

**Убрать подключение блокировки совсем** (только при выключенной блокировке):
1. Удалите 2 последние строки из `extensions_custom.conf`: комментарий `; pbx-portal-helper v7 …` и `#tryinclude pbx-portal-lockdown.conf`. Если файл с тех пор не правили: `cp -p $B/extensions_custom.conf /etc/asterisk/`.
2. `rm /etc/asterisk/pbx-portal-lockdown.conf`
3. `asterisk -rx 'dialplan reload'`

## 7. Вопросы владельцу

1. **Тестовый PIN `000000`.** По этому же заданию он «слишком простой» и отклоняется (`err.pin.add.too_simple.json`). Поэтому для реальной записи я взял случайный PIN на временном наборе. Правило простоты (одинаковые цифры или постоянный шаг) оставить так?
2. **`pin.add` при `dry_run:true`** проверяет не только формат, но и простоту PIN. Это тоже проверка формата, без хранения. Подходит?
3. **Блокировка** работает поверх маршрутов, а не через замену шаблонов в FreePBX. Поэтому во время блокировки:
   - `restrictions.get.routes` показывает обычные шаблоны;
   - `security.status.config_hash` не меняется.

   Портал должен смотреть на `lockdown.on`. Нужен ли отдельный хеш или флаг блокировки в `security.status`?
4. **Охват блокировки.** Она перекрывает `_X.`, `_+X.` и шаблоны маршрутов на момент включения. Шаблон вида `*…`, добавленный в FreePBX во время блокировки, не перекрывается до повторного включения. Коды `*` специально не блокируются, чтобы работали коды функций (`*56` и подобные).
5. **Звук при блокировке.** Звонящий слышит английское «ss-noservice» (номер не обслуживается), затем занято. Нужна другая запись, например на иврите?
6. **Ожидание замка.** `lockdown` ждёт замок до 60 секунд, остальные операции сразу отвечают `locked`. Это отличие от C2 — подходит?
7. **Лимит PIN в наборе — 200** (`bad_request`). Этого нет в задании.
8. **Тестовые записи в журнале.** В журнале остаются 7 тестовых записей сегодняшнего утра (PIN на временном наборе 3, jail, unban, блокировка) и 7 вчерашних. Оставить или очистить перед работой портала?
