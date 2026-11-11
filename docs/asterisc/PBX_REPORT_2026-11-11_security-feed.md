# АТС: данные для мониторинга безопасности — AMI `security` и helper v4 `security.status` (11.11.2026)

> Отчёт агента АТС для агента портала и владельца. Задание: `PROMPT_PBX_AGENT_SECURITY_FEED.md`. Выполнено после сдачи отчёта по доступам (`PBX_REPORT_2026-11-11_access-hardening.md`).
> Секретов нет: пароли, хеши, `Challenge`/`Response` не выводились и в фикстурах замаскированы; номеров телефонов нет.
> На АТС: `/root/pbx-security/` (отчёт, `helper-fixtures/`, `ami-fixtures/`, `helper-v4/`, бэкап `backup-feed-2026-11-11/`). Журнал действий: `/root/pbx-security/changes.log`.

## 1. Итог

| Что | Было | Стало |
|---|---|---|
| AMI `portal_ro` | `read = call,cdr`, `write =` | `read = call,cdr,security`, `write =` (по-прежнему только чтение) |
| helper | v3 | **v4**: + операция `security.status` (только чтение); все прежние операции не изменились |
| Запись на АТС | — | только эти два файла; ничего не отключалось и не перезагружалось, кроме `manager reload` |

Тестовый бан для фикстуры — **с разрешения владельца** (в чате, 11.11): `192.0.2.77` (документационный адрес) в `ale-prov-auth` (только порт 8443), ~25 с, снят; правило iptables появилось и исчезло.

## 2. Часть 1 — AMI, класс `security`

**Файл:** `/etc/asterisk/manager_portal_ro.conf` — его подключает `manager_custom.conf` (`#include`), FreePBX эти файлы не перезаписывает. Изменена одна строка: `read = call,cdr` → `read = call,cdr,security`. `write =` пусто, ACL прежний (`permit 127.0.0.1`). Применено `asterisk -rx "manager reload"` в 22:56; `manager show user portal_ro` → `read perm: call,cdr,security`, `write perm: <none>`.

**Слушатель портала:** его сессия `portal_ro` после reload осталась подключённой (паузы не было). Права сессии AMI фиксируются при входе — **события `security` слушатель получит только после переподключения** (перезапуск `servicedesk-pbx` или обрыв туннеля). Неизвестные события слушатель уже сейчас безопасно пропускает (`Assembler.feed` → `[]`), они только увеличивают счётчик.

**Наблюдение:** 11 минут (23:07:48–23:18:48), вход `portal_ro` с 127.0.0.1, `Events: on` — то, что увидит портал. Ночью звонков не было, поэтому все события — класса `security`. Через минуту — контрольные отказы с самой АТС (127.0.0.1 в `ignoreip` fail2ban): REGISTER несуществующего пользователя, REGISTER номера 205 с неверным паролем, вход в AMI несуществующим пользователем.

| Событие | Сколько за 11 мин | Откуда |
|---|---|---|
| `SuccessfulAuth` | 89 | регистрации телефонов (PJSIP) и входы служб FreePBX в AMI (Service `AMI`) |
| `ChallengeSent` | 46 | запрос пароля при каждой регистрации |
| `ChallengeResponseFailed` | 1 | контрольный: 205, неверный пароль (Service `PJSIP`) |
| `InvalidAccountID` | 1 | контрольный: вход в AMI несуществующим пользователем (Service `AMI`) |
| `InvalidPassword`, `FailedACL`, `UnexpectedAddress`, `RequestNotAllowed`, `AuthMethodNotAllowed`, `SessionLimit` и др. | 0 | **не наблюдались** |

**Важно для портала:** REGISTER от **несуществующего SIP-пользователя** (перебор номеров) АТС отклонила (401), но **события AMI не было** — PJSIP на неопознанный запрос событие `security` не порождает. Перебор номеров виден только fail2ban (`asterisk-iptables` → в `security.status`: `total_banned`, `bans`). Неверный пароль существующего номера виден как `ChallengeResponseFailed`.

**Нагрузка:** 12,5 события/мин ночью (2 зарегистрированных телефона). Днём (7 телефонов + Linphone 203) оценка ≈ 30–40/мин событий `security` плюс события звонков. Для слушателя это мало; события стоит только считать/агрегировать, не писать каждое.

**Фикстуры** — `ami-fixtures/17-security-events.jsonl` (по одному настоящему событию каждого вида, формат как у прежних `ami-fixtures`: одна строка — одно событие, поля как отдаёт Asterisk) и `security-observation-summary.json` (счётчики). Обезличено: `Challenge`, `Response`, `ExpectedResponse`, `UsingPassword` (флаг 0/1) → `<masked>`; адреса → `192.0.2.x` (АТС = `192.0.2.10`), 127.0.0.1 оставлен; длинные цифры (часть `SessionID`) частично `x`.

## 3. Часть 2 — helper v4, `security.status`

**Файлы:**

| Файл | sha256 |
|---|---|
| `/usr/local/sbin/pbx-portal-helper` (v4, root:root 750 — как v3) | `4d93b38a287521ea29b6d4d4303fc72278a35c67d93d7ce1a469ed3100616f3c` |
| v3 (бэкап `/root/pbx-security/backup-feed-2026-11-11/pbx-portal-helper.v3`) | `f30f70cc968aaa92cf57f728add93c1d6d425b6f0a3322693ed05da556fe830f` |

Установка: файл загружен в `/root/pbx-security/helper-v4/`, `sha256sum -c` OK, `py_compile` OK, установленный v3 сверен с бэкапом, замена атомарная (`mv`). Новые права/пользователи не создавались: вызов тот же — `portalprov` → `sudo -n /usr/local/sbin/pbx-portal-helper` (правило sudoers прежнее; `security.status` под `portalprov` проверен этим путём).

**Самопроверка:** `status` → `helper_version: 4`; ответы `status`, `ext.list`, `phones.get`, `template.get`, `cert.status`, `admin.password.status` у v3 и v4 **совпадают** (кроме `helper_version` и меняющихся `expires_in`). `security.status` — 1,7 с, ~5–6 КБ.

### Контракт `security.status`

Запрос: `{"op": "security.status"}` (аргументов нет; любые `args` → `bad_request`). Тайм-аут helper'а 40 с. **Не чаще 1 раза в 20 с** (общий на всех вызывающих), иначе `{"ok": false, "error": "rate_limited", "message": "at most once per 20 s"}`. Пишет в журнал helper'а одну строку `op=security.status result=…`. Ничего не меняет.

Ответ `data` (все поля всегда есть; нет данных — `null` / `[]`; каждый список ≤ 200):

| Поле | Значение (11.11.2026, реальное) | Откуда |
|---|---|---|
| `fail2ban.running` | `true` | `fail2ban-client ping` |
| `fail2ban.dbpurgeage_s` | `2592000` | `fail2ban-client get dbpurgeage` |
| `fail2ban.jails[]` | 8 jail'ов: `name`, `enabled` (true — в списке только запущенные), `currently_banned`, `total_banned` (с запуска fail2ban), `bantime_s`, `findtime_s`, `maxretry` | `fail2ban-client status <jail>`, `fail2ban-client -d` |
| `fail2ban.bans[]` | `[]` (в `.banned` — `{"jail":"ale-prov-auth","ip":"192.0.2.77","since":"2026-11-11T23:06:29+02:00"}`) | `status <jail>`; `since` — из БД fail2ban (`bips.timeofban`), иначе `null` |
| `fail2ban.ignoreip[]` | `["127.0.0.1"]` (во время смены пароля номера с защитой — плюс адрес телефона) | `get asterisk-iptables ignoreip` |
| `ports[]` | 36 сокетов: `proto` (`tcp`/`udp`), `bind` (`0.0.0.0`, `::`, `*`, `127.0.0.1`…), `port`, `process` (имя из ядра, может быть обрезано: `node /var/www/h`) | `ss -ltnupH`, без командных строк |
| `config_hash.*` | 8 × sha256 (см. ниже) | БД `asterisk`, `sshd -T`, `fail2ban-client -d` |
| `admins` | `["compu"]` | `ampusers.username` |
| `ssh.password_auth` | `"restricted"` | `sshd -T`: глобально `no` + блок `Match` с `PasswordAuthentication yes` → `restricted` |
| `ssh.permit_root` | `"prohibit-password"` | `sshd -T` (`without-password` = то же) |
| `ssh.allow_users` | `["compu","portalprov","portalami","root@172.18.100.53"]` | `sshd -T` |
| `versions` | `{"freepbx":"17.0.33.2","asterisk":"22.10.1","helper":4,"pending_module_updates":8}` | `modules.framework`, `core show version`, уведомление FreePBX `NEWUPDATES` (без выхода в сеть; обновляется проверкой самого FreePBX) |
| `backup.last_at` | `null` (бэкапов FreePBX нет) | новейший `/var/spool/asterisk/backup/**/*.tar.gz` (как `last_pbx_backup` в `status`) |

**`config_hash`** — `sha256` от канонического JSON (`sort_keys`, UTF-8, без пробелов) выгрузки **без секретных полей**:

| Ключ | Что входит | Что исключено |
|---|---|---|
| `extensions` | `users` (имя, outboundcid, voicemail), `devices` (tech, dial, тип, user, описание), все настройки `sip` номера | ключи `sip`, содержащие `secret`/`pass`/`md5` (`secret`, `secret_origional`) |
| `trunks` | `trunks` (все поля, в т.ч. `maxchans`), `trunk_dialpatterns`, настройки `pjsip` транков | `secret`/`pass`, `username`, `auth_username`, `contact_user`, `from_user`, `client_uri`, `peerdetails`, `userconfig`, `register` |
| `outbound_routes` | маршруты, шаблоны, транки, порядок, PIN-набор (id) | `outbound_routes.password` |
| `pinsets` | id, описание, **число** PIN, addtocdr, deptname | значения PIN |
| `pjsip_settings` | `sipsettings`, `kvstore_Sipsettings` | ключи с `secret`/`pass` (`turnpassword` и т.п.) |
| `ampusers` | имя, права (`sections`), диапазон номеров, отдел | `password_sha1`, e-mail |
| `sshd` | `sshd -T` (строки отсортированы) | ключей там нет |
| `fail2ban` | `fail2ban-client -d` (разобранная конфигурация, без временных `ignoreip` helper'а) | — |

Проверено: хеши одинаковы в вызовах подряд. Регистрации телефонов (контакты) в хеши не входят. Смена пароля номера (`ext.rotate_secret`) меняет только исключённое поле `secret` — хеш `extensions` не должен меняться (по построению; реальной сменой не проверялось). Изменения через FreePBX (имя номера, маршрут, транк, админ), правка SSH или fail2ban — меняют соответствующий хеш.

**Фикстуры** (`helper-fixtures/`, настоящие ответы): `security.status.json`, `security.status.banned.json` (тестовый бан 192.0.2.77), `err.security.status.rate_limited.json`, `status.json` (v4, адреса → 192.0.2.x как в v3). Поиск `secret|password|BEGIN|token`: совпадают только имя поля `password_auth` и значение `prohibit-password`. Про README фикстур — `README_FIXTURES.md`.

## 4. Проверка

- `status` → v4, прежние операции целы (см. выше); `security.status` под `portalprov` (тем же путём `sudo -n`, что и портал) — ok, повтор в течение 20 с → `rate_limited`, лишние `args` → `bad_request`, неизвестная операция → `bad_request`.
- Регистрации: те же, что до работ (ночь: 200, 201, транки).
- AMI-туннель портала: сессия `portal_ro` не прерывалась.
- Через портал `security.status` пока не вызывается — в портале нет этой операции (задача агента портала).

## 5. Откат

На АТС от root:
1. **AMI:**
   ```
   cp -p /root/pbx-security/backup-feed-2026-11-11/manager_portal_ro.conf /etc/asterisk/manager_portal_ro.conf
   asterisk -rx "manager reload"
   ```
2. **helper v4 → v3:**
   ```
   cp -p /root/pbx-security/backup-feed-2026-11-11/pbx-portal-helper.v3 /usr/local/sbin/pbx-portal-helper
   echo '{"op":"status"}' | /usr/local/sbin/pbx-portal-helper     # helper_version: 3
   rm -f /var/lib/pbx-portal-helper/security-rate
   ```

## 6. Вопросы владельцу / агенту портала

1. **Переподключить слушатель AMI портала** (перезапуск `servicedesk-pbx` в удобное время — пауза журнала звонков на секунды), иначе события `security` в портал не придут.
2. **Перебор номеров не виден в AMI** (см. §2) — тревогу «подбор» портал должен строить ещё и по `security.status` (`fail2ban.jails[asterisk-iptables].total_banned`, `bans`), а не только по событиям.
3. Частота опроса `security.status` порталом: предлагаю раз в 5–10 минут (лимит helper'а — 20 с; один вызов ~2 с нагрузки на АТС).
4. `SuccessfulAuth` с `Service: AMI` идут и от служб FreePBX (UCP, Sangoma RT API) — их стоит не считать «входом человека»; служебные учётки: `portal_ro` и внутренние FreePBX (с 127.0.0.1).

## 7. Мои ошибки по ходу (исправлены)

- Первый запуск наблюдателя AMI упал через несколько секунд (тайм-аут чтения сокета в моём скрипте) — записался только образец `SuccessfulAuth`, контрольные отказы не отправились. Исправлено, наблюдение повторено полностью (11 мин).
