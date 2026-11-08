# АТС: helper провижининга для портала (`pbx-portal-helper`, контракт `pbx-portal/1`), 08.11.2026

> Отчёт агента АТС для агента портала и владельца. Секретов нет: пароли SIP, ссылки Linphone, токены, закрытые ключи не выводились и сюда не записаны.
> Предыдущие отчёты: `PBX_REPORT_2026-11-07.md` (провижининг ALE / Linphone, сертификат), `PBX_REPORT_2026-11-02.md` (АТС целиком).

## 1. Что создано на АТС (176.88.15.10)

| Что | Где | Права |
|---|---|---|
| Пользователь `portalprov` (uid 994, системный) | пароль `*` (входа по паролю нет), shell `/bin/sh`*, домашний каталог `/home/portalprov` (root) | — |
| Ключи SSH | `/home/portalprov/.ssh/authorized_keys`: **шаблон** в виде комментария, ключа портала пока нет | root:portalprov 640, каталог `.ssh` 750 |
| sudoers | `/etc/sudoers.d/portalprov`: `portalprov ALL=(root) NOPASSWD: /usr/local/sbin/pbx-portal-helper`, больше ничего | 440 |
| sshd | `/etc/ssh/sshd_config.d/50-portalprov.conf` | 644 |
| Helper | `/usr/local/sbin/pbx-portal-helper` (Python 3.11, `-I`), копия исходника — `docs/asterisc/pbx-portal-helper.py` | root:root 750 |
| Журнал helper'а | `/var/log/pbx-portal-helper.log`, ротация `/etc/logrotate.d/pbx-portal-helper` (раз в месяц, 24 файла) | 600 |
| Состояние | `/var/lib/pbx-portal-helper/linphone-rate.json` (времена выдачи ссылок для лимита) | 700 |
| Блокировка | `/run/lock/pbx-portal-helper.lock` (`flock`) | 600 |
| AMI `portal_ro` (**не включён**) | `/etc/asterisk/manager_portal_ro.conf.disabled` | root:asterisk 640 |

\* `nologin` поставить нельзя: sshd запускает команду из `command=` через оболочку пользователя, и с `nologin` helper не стартовал бы. Интерактивного входа нет из-за `restrict` и `command=` в ключе, а также `PermitTTY no`. Проверено: `ssh -tt` → «PTY allocation request failed», команда клиента игнорируется и выполняется helper.

### sshd для `portalprov`
- Не с 172.18.100.53: отключены все методы входа (`Match User portalprov Address *,!172.18.100.53`).
- С 172.18.100.53: только `publickey`, файл ключей только `/home/portalprov/.ssh/authorized_keys`. Запрещены `AllowTcpForwarding`, `AllowAgentForwarding`, `AllowStreamLocalForwarding`, `X11Forwarding`, `PermitTTY`, `PermitTunnel`.
- Файл заканчивается `Match all`, поэтому основной `sshd_config` после него применяется ко всем, как раньше. Для `compu` и `root` эффективная конфигурация (`sshd -T`) до и после **побайтно одинакова**.

### Ключ хоста АТС (закрепить в портале)
```
176.88.15.10 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPzprJ7SAmOCoUFFdhxy30IyVyq2DqrpvUp63cSsvkjw
```
Отпечаток: `SHA256:5aeHvkizSh/tTKwhF7zHMr/gnvJTaDJckIXX4IZ/sf8` (ED25519).

### Как добавить ключ портала (владелец или агент АТС)
В `/home/portalprov/.ssh/authorized_keys` должна остаться ровно одна строка без `#`:
```
from="172.18.100.53",restrict,command="sudo -n /usr/local/sbin/pbx-portal-helper" ssh-ed25519 AAAA… servicedesk-portal
```
Права файла не менять (root:portalprov 640). Перезапускать sshd не нужно.

## 2. Контракт (как реализовано)

- Вход: один JSON `{"op", "args"}` на stdin, не больше 300 КБ. Лишние поля верхнего уровня или в `args` → `bad_request`.
- Выход: одна строка JSON на stdout. Код выхода 0 при успехе, 1 при ошибке.
- Таймауты: 20 с; для `phones.put`, `template.put` и `prov.generate` — 60 с.
- Изменяющие операции идут под `flock`. Если блокировка занята → `locked`, без ожидания.
- Бэкап делается перед изменением в `/root/backup-portal-<op>-<YYYYmmdd-HHMMSS>[-N]/`:
  - `phones.put`, `template.put`, `prov.generate`: файл плюс все `config*.xml` в `www/`;
  - `cert.install`: старая пара сертификат + ключ;
  - `cert.csr`: предыдущий `privkey.pem.new`, если был.
- Журнал: время, op, итог и подробности без секретов (число телефонов, удалённые MAC, номер для `linphone.link`, имя каталога бэкапа). Ссылок, токенов, XML и PEM в журнале нет: проверено grep'ом.
- `message` в ошибках не содержит путей и значений. Неожиданные исключения возвращаются как `internal` / «internal error», а в журнал пишется только имя класса исключения.

### Поведение, которое агенту портала стоит знать
| op | Детали реализации |
|---|---|
| `status` | `registrations` — все номера, у которых есть SIP-пароль (сейчас 200–208), каждый с массивом `contacts` (может быть пустым). `ip` берётся из Contact URI (с `rewrite_contact=yes` это публичный адрес). `phones[].last_fetch` — последний ответ 200/304 на `config.<mac>.xml` из журналов Apache за 15 дней (ротированные и `.gz` тоже). `unknown_macs` — ответы 404 за 24 ч для MAC, которых нет в `phones.csv`. `last_pbx_backup` — самый новый `*.tar.gz` в `/var/spool/asterisk/backup/` (бэкапов FreePBX нет, поэтому `null`). Если сертификат не читается, `cert` = `null`. |
| `ext.list` | Только номера, у которых в FreePBX есть SIP-пароль: тот же набор, что используют `ale-prov-gen` и `linphone-link`. Имя — `devices.description`. |
| `phones.get` / `phones.put` | MAC нормализуется в 12 hex lowercase. В файле MAC пишется с двоеточиями. Третье поле (комментарий) сохраняется, если MAC остался в списке. Проверки идут в таком порядке: пустой список → `empty_list`; больше 300 → `too_large`; неверный MAC → `bad_mac`, весь запрос отклоняется, в `message` есть номер позиции; повтор MAC или `ext` не из цифр → `bad_request`; неизвестный номер → `skipped` с причиной «unknown extension», в файл не пишется. Если после пропусков ничего не осталось → `empty_list` (стереть все телефоны одним запросом нельзя). Удаление больше 3 телефонов без `confirm_removals: true` → `too_many_removed`. Строки, которые пропустил сам генератор, тоже попадают в `skipped`. Если генератор упал, восстанавливается старый `phones.csv`, генерация повторяется и возвращается `gen_failed`. |
| `template.put` | XML разбирается и как экспорт с телефона (`<settings>…`), и как ответ `template.get` (строки без корневого элемента). `DOCTYPE`/`ENTITY` → `bad_request`. Выбрасываются, и возвращаются в `dropped`, ключи из задания, всё с `password`/`pwd` в имени, а также то, что пишет сам генератор: `DeviceProvision*`, `Account1Enable`, `Account1Server1Transport`, `Account1Auth*`. Повтор id тоже попадает в `dropped`. Каждой строке ставится `override="true"`. Иврит в значениях сохраняется как есть (в экспорте он уже развёрнут). |
| `linphone.link` | Лимит 10 успешных ссылок за скользящий час на все номера. Ссылка проверяется по шаблону `https://pbx.cloudapps.co.il:8443/l/?t=<64 hex>`. В журнал пишется только номер. |
| `cert.csr` | Ключ EC P-256 → `privkey.pem.new` (600). CSR: `CN` и `SAN` = `pbx.cloudapps.co.il`. Повторный вызов заменяет ожидающий ключ (предыдущий уходит в бэкап). |
| `cert.install` | Проверки по порядку: ожидающего ключа нет или публичный ключ не совпадает → `cert_mismatch`; в SAN нет `pbx.cloudapps.co.il` → `cert_name`; срок истёк → `cert_expired`; цепочка не проверяется по системным CA → `cert_mismatch` («certificate chain does not verify»). Закрытый ключ во входе → `bad_request`. Затем: бэкап, установка, `apachectl configtest` и `systemctl reload apache2`, проверка, что :8443 **реально отдаёт** новый `not_after`. Если что-то не так — откат и `reload_failed`; новый ключ остаётся `privkey.pem.new`, можно повторить. |

## 3. Проверка (08.11.2026)

Изменяющие операции выполнялись только на тестовых MAC `02:00:00:00:00:01…04` (несуществующие телефоны), потом удалены. Результат:
- `config.<mac>.xml` для 201/202/203 и `config.xml` до и после тестов **совпадают по sha256**;
- данные `phones.csv` те же (поменялась только шапка-комментарий);
- тестовая ссылка Linphone удалена сразу после теста.

| Проверка | Итог |
|---|---|
| `status`, `ext.list`, `phones.get`, `template.get`, `cert.status` | ok |
| `phones.put`: успех; со `skipped`; добавить 4 → убрать без подтверждения (`too_many_removed`) → с подтверждением (`removed` 4) | ok |
| `bad_mac`, `unknown_ext`, `empty_list`, `too_large` (310 КБ), `locked` (параллельный `flock`), `rate_limited`, неизвестный op, лишние args, лишнее поле верхнего уровня, не-JSON | ожидаемые коды |
| `template.put` с ответом `template.get` | 57 настроек, `dropped` пусто, файлы не изменились |
| `template.put` с настоящим экспортом 201 (`201.xml`) | 57 настроек, `dropped` = 7 личных/секретных ключей, файлы не изменились: совпадает с ручной работой 03.11 |
| `cert.install`: текущий сертификат / не то имя / истёкший / недоверенный CA | `cert_mismatch` / `cert_name` / `cert_expired` / `cert_mismatch` |
| **Полная цепочка продления:** `cert.csr` на АТС → Let's Encrypt по CSR на сервере портала (`certbot certonly --csr`, DNS-01, токен Cloudflare портала во временном `cf.ini` 600, затем `shred`) → `cert.install` | ok: новый сертификат до **06.02.2027** (YE1), отдаётся на :8443, ALE по IP — 200, `/l/` по имени с проверкой TLS — 404 (как и должно). Старая пара — `/root/backup-portal-cert.install-20261108-164124/` |
| SSH с сервера портала (временный тестовый ключ, после теста удалён, шаблон восстановлен), ключ хоста закреплён | helper отвечает; команда клиента игнорируется; PTY — отказ; `-L` на 5038 → «administratively prohibited»; вход по паролю → отказ; тот же ключ с 127.0.0.1 и 176.88.15.10 → отказ |

Фикстуры (настоящие ответы, ссылка Linphone замазана как `t=<masked>`): `docs/asterisc/helper-fixtures/*.json`. Имена файлов: `<op>.json`, варианты — `phones.put.skipped.json`, `phones.put.add4.json`, `phones.put.ok.json`, `template.put.roundtrip.json`, ошибки — `err.<code>.json`.
- В `status.json` все `contacts` пустые: на момент теста ни одно устройство не было зарегистрировано (офисные телефоны выключены, §5 отчёта 07.11).
- Формат непустого контакта: `{"ip": "62.56.232.13", "user_agent": "Linphone-Android/6.2.9 …", "expires_in": 512}`.
- В `cert.status.json` / `status.json` — старый сертификат (до 05.02.2027), в `cert.install.json` — новый.

## 4. Откат

| Что откатить | Как |
|---|---|
| Всё целиком | `rm /etc/sudoers.d/portalprov /etc/ssh/sshd_config.d/50-portalprov.conf /usr/local/sbin/pbx-portal-helper /etc/logrotate.d/pbx-portal-helper && systemctl reload ssh && userdel portalprov && rm -rf /home/portalprov /var/lib/pbx-portal-helper`. Исходные `passwd`/`group`/`shadow`, `sudoers.d`, `sshd_config*`, `/etc/ale-prov`, `/var/www/ale-prov` — в `/root/backup-portalhelper-20261108-163623/` |
| Отключить портал быстро | закомментировать строку в `authorized_keys` |
| Результат `phones.put` / `template.put` / `prov.generate` | скопировать файл из `/root/backup-portal-<op>-<время>/` обратно в `/etc/ale-prov/` (или `www/*` в `/var/www/ale-prov/`), затем `ale-prov-gen` |
| Сертификат | `cp /root/backup-portal-cert.install-<время>/{fullchain.pem,privkey.pem} /etc/ale-prov/tls/ && systemctl reload apache2` |
| AMI-заготовка | `rm /etc/asterisk/manager_portal_ro.conf.disabled` (бэкап `manager_custom.conf` — `/root/backup-portal-ami-20261108-164317/`) |

Каталоги `/root/backup-portal-*` сами не чистятся: каждый весит несколько КБ. При частых `phones.put` из портала имеет смысл раз в квартал удалять старше 90 дней.

## 5. Отклонения от задания и уточнения

1. **«אריה» у MAC `3c:28:a6:20:dc:41`:** такого комментария в `phones.csv` не было. Строка была `3c:28:a6:20:dc:41,202`; «אריה» владелец написал только в чате. Исправлять нечего: строка указывает на 202 (Tomer).
2. **shell `/bin/sh` вместо nologin** — см. сноску в §1.
3. **Бэкапа нет у `linphone.link`:** операция ничего не перезаписывает, только создаёт новый файл ссылки.
4. **AMI-туннель:** у `portalprov` проброс портов запрещён намеренно. Для туннеля к AMI нужен **отдельный** пользователь (например `portalami`) с ключом `restrict,port-forwarding,permitopen="127.0.0.1:5038",command="/bin/false"` и своим блоком `Match` (`AllowTcpForwarding local`, `PermitOpen 127.0.0.1:5038`). Не создан, ждёт этапа «звонки».
5. **AMI `portal_ro` подготовлен, не включён:**
   - файл `manager_portal_ro.conf.disabled`, `read = call,cdr`, `write` пусто, `permit 127.0.0.1/32`;
   - пароль сгенерирован (48 hex) и лежит только в этом файле;
   - передать его в портал вместе с включением, отдельным защищённым способом;
   - включение: переименовать файл, добавить `#include manager_portal_ro.conf` в `manager_custom.conf`, выполнить `asterisk -rx "manager reload"`.
   - ⚠ С `read=call,cdr` и пустым `write` портал **не сможет** вызывать действия (`CoreShowChannels`, `PJSIPShowContacts` и т.п.), только слушать события. Для начального состояния после переподключения понадобится `read` плюс `reporting` и `write = reporting`, это отдельное решение. Регистрации портал уже получает через `status` helper'а.
6. **Реальные последовательности AMI-событий** (день через 601, ночь → Шидурит, исходящий, Smart Return, перевод `##`/`*2`, занято, несколько устройств) **ещё не записаны:** для них нужны настоящие звонки. План: временный слушатель на самой АТС (локальный AMI, только чтение событий) пишет события во время контрольных звонков владельца. Номера телефонов заменяются на `05XXXXXXXX`, служебные поля с секретами вырезаются. Результат — `docs/asterisc/ami-sequences/`.
