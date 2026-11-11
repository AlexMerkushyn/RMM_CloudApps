# АТС: helper v3 — безопасная смена пароля номера с настольным телефоном (11.11.2026)

> Отчёт агента АТС для агента портала и владельца. Секретов нет: пароли SIP не выводились и сюда не записаны, адреса в фикстурах заменены на 192.0.2.x.
> Задание: «Задание агенту АТС: безопасная смена пароля номера с настольным телефоном (helper v3)». Предыдущий отчёт: `PBX_REPORT_2026-11-09.md` §7 (helper v2) и сбой 11.11.
> Файлы этой папки — для переноса в `docs/asterisc/` на DEV. В рабочую копию репозитория на продакшене не клались.

## 1. Итог

| Что | Результат |
|---|---|
| Защита адреса от fail2ban на время смены | работает: 14 отказов старого пароля с адреса офиса — бана нет; исключение снимается само |
| SIP NOTIFY `check-sync` | **M7 (fw 2.14.26) понимает:** файл забран через 1–2 с после NOTIFY, перерегистрация с новым паролем, без перезагрузки и без нажатий |
| Ошибка `status` (пустой `user_agent`, `expires_in: 0`) | исправлена |
| `helper_version` | **3** |

**Важно:** даже с `check-sync` телефон успевает отправить ≈5 запросов со старым паролем (между reload и получением файла) — это ровно `maxretry=5`. Без защиты адреса бан возможен и при check-sync, поэтому нужны оба механизма.

## 2. Контракт `ext.rotate_secret`

- `{"ext": "201"}` — как в v2, ответ `{"ext","rotated","devices"}`.
- `{"ext": "201", "protect": true}` — ответ `{"ext","rotated","devices","protected_s","resync_sent"}`.
  - `protect` — только `true`; `false`, `"yes"`, число → `bad_request` («protect must be true»). Лишние ключи → `bad_request`.
  - `protected_s` = 1800, если у номера были зарегистрированные контакты; `0`, если не было (тогда защита и NOTIFY не делаются, пароль меняется как обычно).
  - `resync_sent` — сколько контактов получили NOTIFY `check-sync` (`0`, если NOTIFY не настроен или контактов нет; это не ошибка — портал просит нажать «Auto Provision Now»).
- Коды `unknown_ext`, `locked`, `gen_failed`, `rate_limited` (10 в час), `bad_request` — как в v2. Если защиту поставить не удалось → `internal` «could not protect the phone address; nothing changed» (пароль не меняется).

Порядок при `protect: true`:
1. адреса — только из **текущих регистраций номера** (astdb `registrar/contact`, хост `uri` = адрес-источник пакетов при `rewrite_contact=yes`; это тот же адрес, который видит fail2ban — сверено с баном 11.11). От портала адрес не приходит;
2. `fail2ban-client set asterisk-iptables addignoreip <ip>` (если адрес в бане — `unbanip`), проверка, что адрес в списке, запуск таймера — **до** смены пароля;
3. смена пароля как в v2 (BMO, `fwconsole reload`, `prov.generate`); при любом сбое — откат секрета как в v2 и **немедленное** снятие исключения;
4. снимок `expiration_time` контактов («arm»), затем `pjsip send notify ale-check-sync endpoint <ext>`;
5. снятие исключения: как только **все** контакты с этих адресов перерегистрировались (их `expiration_time` вырос после смены), или через **30 мин**, или если защита не была «взведена» за 5 мин (helper упал посередине).

## 3. Что добавлено на АТС

| Файл | Что |
|---|---|
| `/usr/local/sbin/pbx-portal-helper` | v3: `protect`, NOTIFY, `status` из astdb, уборка осиротевших защит при каждом запуске (`sweep`) |
| `/usr/local/sbin/pbx-portal-unprotect` (новый, root 700, **не** в sudoers портала) | `add` / `arm` / `check` / `remove` / `sweep`. Состояние — `/var/lib/pbx-portal-helper/protect/<ext>.json` (600), блокировка `/run/lock/pbx-portal-protect.lock` |
| Таймер `pbx-portal-protect-<ext>.timer` | `systemd-run --on-active=30s --on-unit-active=30s` → `pbx-portal-unprotect check <ext>`. Временный юнит; после перезагрузки его нет — состояние без таймера убирается `sweep` при следующем вызове helper'а |
| `/etc/asterisk/sip_notify_custom.conf` | `[ale-check-sync]` / `Event=>check-sync;reboot=false`. FreePBX этот файл не перезаписывает, `pjsip_notify.conf` подключает его через `#include` |

Правила снятия: адрес, который был в `ignoreip` до нас (например `127.0.0.1`), не снимается никогда; адрес, защищённый для другого номера, снимается только вместе с последней защитой. Одна активная защита на номер (повторная смена заменяет предыдущую, причина `replaced`).

`addignoreip` действует только в памяти fail2ban (в `jail.local` не пишется): перезапуск fail2ban сам снимает исключения.

Журнал (`/var/log/pbx-portal-helper.log`), без секретов:
```
op=protect result=added ext=201 ips=<адрес> new=1 unbanned=- max_s=1800
op=protect result=removed ext=201 reason=reregistered ips=<адрес> held_s=34
op=ext.rotate_secret result=ok ext=201 devices=1 files=7 protect=yes protected_s=1800 resync_sent=1 backup=…
```
Причины снятия: `reregistered`, `timeout_30min`, `never_armed`, `orphan`, `rotate_failed`, `replaced`, `timer_failed`.

## 4. `status`: исправлено чтение контактов
v1/v2 брали id контакта из таблицы `pjsip show contacts`, где Asterisk обрезает длинные URI (у M7 за NAT — `;x-ast-orig-host=…`), поэтому `pjsip show contact` не находил контакт → пустой `user_agent`, `expires_in: 0`. v3 читает полные записи из astdb `registrar/contact`: `ip`, `user_agent` (до 200 символов), `expires_in` = `expiration_time − now`. Пример (фикстура `status.json`): `{"ip": "192.0.2.10", "user_agent": "ALE M7 2.14.26.000.2646 3c28a620dc74", "expires_in": 118}`.

## 5. Проверка (11.11.2026)

| Проверка | Итог |
|---|---|
| `status` | `helper_version: 3`; у 200/201 настоящий `user_agent` и `expires_in` 117–118 |
| `protect: "yes"`, `protect: false` | `bad_request` |
| `protect: true` на 205 (без устройств) | `protected_s: 0`, `resync_sent: 0`, пароль сменён (REGISTER новым → 200) |
| Механика на 200 **без смены пароля**: add → таймер убит → любой вызов helper'а | снято `orphan` |
| add → arm → `expires_at` в прошлом → check | снято `timeout_30min` |
| add → arm → ожидание | снято `reregistered` через 34 с (обычная перерегистрация) |
| **201, этап 1** (владелец у телефона, NOTIFY не настроен): `protect: true` | `resync_sent: 0`; 14 отказов старого пароля — **бана нет**; владелец нажал «Auto Provision Now» → файл 14:21:58, перерегистрация, исключение снято `reregistered` (101 с) |
| **201, этап 2** (добавлен `[ale-check-sync]`, владелец ничего не нажимал) | `resync_sent: 1`; **файл забран 14:22:48 (через ≈2 с)**, перерегистрация, исключение снято `reregistered` (34 с); бана нет; 5 отказов старого пароля за это время. **Владелец у телефона: M7 не перезагружался, на экране ничего заметного не происходило** — смена пароля для пользователя незаметна |
| После всех проверок | `ignoreip` = только `127.0.0.1`, банов нет, таймеров нет, 200/201 Avail |
| `rate_limited` | не проверялся (как и раньше) |

Номер 201 остался с новым паролем (сменён дважды, оба раза телефон его получил). Номер 205 — с новым паролем (устройств нет).

## 6. Фикстуры (`helper-fixtures/`)
- `ext.rotate_secret.protect.json` — успех с check-sync (201, этап 2)
- `ext.rotate_secret.protect_noresync.json` — успех без check-sync (201, этап 1; так ответит helper, если NOTIFY не настроен)
- `ext.rotate_secret.protect_nocontacts.json` — `protected_s: 0` (205)
- `err.bad_request.protect_type.json` (`"yes"`), `err.bad_request.protect_false.json` (`false`)
- `status.json` — `helper_version: 3`, контакты с `user_agent` / `expires_in` (адреса → 192.0.2.10)

## 7. Как проверить вручную (на АТС, root)
```
fail2ban-client get asterisk-iptables ignoreip                 # во время защиты — адрес телефона, потом только 127.0.0.1
ls /var/lib/pbx-portal-helper/protect/                          # активные защиты
systemctl list-timers 'pbx-portal-protect-*'                    # их таймеры
grep 'op=protect' /var/log/pbx-portal-helper.log | tail         # когда добавлено / снято / почему
asterisk -rx "pjsip send notify ale-check-sync endpoint 201"    # заставить M7 перечитать настройки (без перезагрузки)
```

## 8. Откат
| Что | Как |
|---|---|
| Снять активную защиту сейчас | `/usr/local/sbin/pbx-portal-unprotect remove <ext> manual` |
| check-sync | вернуть `sip_notify_custom.conf` из `/root/backup-notify-20261111-142239/` (там пустой файл), `asterisk -rx "module reload res_pjsip_notify.so"`; helper будет отвечать `resync_sent: 0` |
| helper v3 → v2 | `cp /root/backup-helper-v3-20261111-141103/pbx-portal-helper /usr/local/sbin/`; `pbx-portal-unprotect` можно оставить или удалить (`rm /usr/local/sbin/pbx-portal-unprotect`) после снятия всех защит |
| Пароль номера | как в v2: `/root/backup-portal-ext.rotate_secret-<время>/sip-<ext>.sql` → `pbx-portal-setsecret`, `fwconsole reload`, `ale-prov-gen` |

Бэкапы: `backup-helper-v3-20261111-141103` (helper v2, пустой `sip_notify_custom.conf`, `ignoreip` до), `backup-notify-20261111-142239`, `backup-portal-ext.rotate_secret-20261111-141114` (205), `…-142024`, `…-142239` (201).
