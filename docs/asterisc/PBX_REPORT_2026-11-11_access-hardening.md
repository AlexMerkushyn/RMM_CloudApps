# АТС: доступы — админы FreePBX, SSH, fail2ban (11.11.2026)

> Отчёт агента АТС для владельца и агента портала. Задание: `PROMPT_PBX_AGENT_HARDEN_ACCESS.md` (основание — аудит `PBX_REPORT_2026-11-11_security-audit.md`, находки 2, 4–6; решения владельца `SECURITY_PLAN.md` §9).
> Выполнено после сдачи отчёта по исходящим (`PBX_REPORT_2026-11-11_outbound-hardening.md`); изменения не пересекаются.
> Секретов нет: пароли не выводились; хеши не печатались; номеров телефонов нет.
> Файлы на АТС: `/root/pbx-security/` (вне рабочей копии портала). Журнал действий: `/root/pbx-security/changes.log`.

## 1. Итог

| Что | Было | Стало |
|---|---|---|
| Админы FreePBX (`ampusers`) | `compu`, `tzvi` (оба полный доступ) | только `compu`, **пароль сменён** |
| Открытые веб-сессии | 2 файла PHP-сессий, 1 сессия UCP (номер 203, с 62.56.232.13, от 21.08) | сброшены |
| SSH: пароль | принимается с любого адреса | только из `172.18.100.0/24` |
| SSH: кто может войти | все пользователи системы | `compu`, `portalprov`, `portalami`; `root` — только с `172.18.100.53` |
| SSH: ключ root `assistant-servicedesk` | без ограничений | `from="172.18.100.53"` (не удалён) |
| SSH: X11Forwarding / MaxAuthTries | yes / 6 | no / 3 |
| fail2ban SIP (`asterisk-iptables`) | бан 30 мин, окно 10 мин, 5 попыток | бан **1 ч**, окно **1 ч**, 5 попыток |
| fail2ban `sshd` (пустой дубль) | запущен, без журнала и действий | выключен (`ssh-iptables` работает) |
| История банов (`dbpurgeage`) | 1 день | **30 дней** |
| Журналы Asterisk `full`, `fail2ban` | 7 дней | **30 дней** |
| Подбор пароля M7 (:8443) | не отслеживался | новый jail `ale-prov-auth`: 10 отказов за 10 мин → бан 1 ч на порт 8443 |

Офис `84.109.44.178` в `ignoreip` **не добавлен** (решение отложено). Маршруты, транки, номера, helper, `portalprov`/`portalami`, AMI, сертификаты не трогались.

## 2. Админы FreePBX

**Как устроен вход (важно для понимания):** `AUTHTYPE = usermanager`, но в FreePBX 17 этот путь срабатывает, только если класс Userman ещё не загружен; иначе (и всегда при ошибке) вход проверяется по таблице `ampusers`. У пользователей userman права `pbx_login`/`pbx_admin` нет ни у кого. Значит, в панель `/admin` входят **только** учётки `ampusers`. Запасной вход по учётке БД (`AMP_ACCESS_DB_CREDS`) выключен.

**Бэкап** — `/root/pbx-security/backup-access-2026-11-11/` (700/600): `ampusers.sql` (обе строки, с хешами — не печатались), `tzvi-row.sql` (строка `tzvi` отдельно), `ucp_sessions.sql`, `amportal.conf` (копия файла).

**Ход:**
1. **Пароль `compu`** — новый случайный, 24 символа (буквы, цифры, `-_.!@*`), записан в **`/root/pbx-security/admin-passwords.txt`** (root, 0600) — **задан**. Сменён штатно, как это делает страница Administrators: `core_ampusers_del` + `Core::addAMPUser` (те же права и e-mail) + `remove_user_sessions`. Порядок нарочно обратный заданию: сначала смена пароля `compu` и проверка входа, потом удаление `tzvi` — чтобы до проверки нового пароля оставался второй админ.
2. **`tzvi` удалён** штатной функцией `core_ampusers_del` (её вызывает и страница Administrators). Первая попытка: удаление прошло, но моя проверка упала (ошибка в скрипте) → скрипт вернул строку из дампа (сверено: побайтно та же); вторая попытка — успешно. Записано в `changes.log`.
3. **Сессии:** удалены все файлы `/var/lib/php/session` (2 — это сессии моих проверочных входов; до начала работ файлов не было) и все строки `ucp_sessions` (1: пользователь UCP номера 203, адрес 62.56.232.13, 21.08.2026).

**Проверка (локально, `curl` к `http://127.0.0.1/admin/config.php`, cookie во временной папке, удалена):**
- `compu` с новым паролем → страница панели (формы входа нет);
- `tzvi` → форма входа (вход невозможен); в `ampusers` только `compu`.

`fwconsole reload` не делался (не нужен).

**Перечень (п. 1.5, без значений):**

| Что | Найдено |
|---|---|
| API-приложения (Admin → API, `api_applications`) | **0** |
| Токены доступа / обновления / коды авторизации API | 0 / 0 / 0 |
| Админы панели (`ampusers`) | только `compu` |
| Пользователи userman с правом входа в панель (`pbx_login`/`pbx_admin`) | **нет** |
| Пользователи userman | 9 (по номерам 200–208); группа «All Users» разрешает им вход в **UCP** (портал пользователя, не админка) |
| Remote Unlock (`REMOTEUNLOCK`) | выключен |
| Модули с удалённым доступом | установлены и включены `api`, `restapps`, `sangomaconnect`, `sangomartapi`, `ucp`, `pbxmfa` (MFA без лицензии); их настроек «Remote Access» в БД не найдено |

Неопознанного не удалял (удалять было нечего, кроме `tzvi` по решению владельца).

## 3. SSH

**Бэкап:** `backup-access-2026-11-11/ssh/` — `sshd_config`, папка `sshd_config.d`, `root_authorized_keys`, `sshd-T-before.txt` / `sshd-T-after.txt`, `restore-ssh.sh` (скрипт страховки).

**Изменение** — новый файл `/etc/ssh/sshd_config.d/90-pbx-hardening.conf` (прежние файлы не правились):
```
X11Forwarding no
MaxAuthTries 3
PermitRootLogin prohibit-password
AllowUsers compu portalprov portalami root@172.18.100.53
PasswordAuthentication no
Match Address 172.18.100.0/24
	PasswordAuthentication yes
Match all
```
`/root/.ssh/authorized_keys`: к единственному ключу (`assistant-servicedesk`, тот же, что `~/.ssh/id_ed25519` на сервере портала — отпечаток сверен) добавлено `from="172.18.100.53"`.

Существующие ограничения `portalprov`/`portalami` (`50-portalprov.conf`, `51-portalami.conf`: только ключ, только с `172.18.100.53`, без TTY, `portalami` — только туннель на 127.0.0.1:5038) остались в силе и стоят раньше нового файла.

**Страховка:** перед `systemctl reload ssh` — открытая вторая сессия `compu` и задание `at now + 10 minutes` (возврат файлов + reload). После успешной проверки задание отменено (`atq` пуст).

**Проверка конфигурации (`sshd -T -C`, без реальных попыток):**

| Кто / откуда | Результат |
|---|---|
| `compu` с 172.18.100.53 | пароль **разрешён** |
| `compu` с 8.8.8.8 и с офиса 84.109.44.178 | пароль **запрещён** (у `compu` нет ключей → вход снаружи невозможен) |
| `root` с 172.18.100.53 | только ключ (`without-password`) |
| `root` с любого другого адреса | запрещён (`AllowUsers root@172.18.100.53` + `from=` у ключа) |
| `portalprov` с 172.18.100.53 | только `publickey`, пароль запрещён |
| `portalami` с 172.18.100.53 | только ключ, `PermitOpen 127.0.0.1:5038`, `ForceCommand /bin/false` |
| `portalami` с 8.8.8.8 | `PubkeyAuthentication no` |
| все | `MaxAuthTries 3`, `X11Forwarding no` |

**Реальные входы после reload (с 172.18.100.53):** новая сессия `compu` по паролю — да; `root` по ключу — да. Туннель AMI портала (`portalami`, открыт с 13:47) пережил reload. **`portalprov` после изменения ещё не входил** — нужна кнопка в портале (вопрос 1). Ключи портала я не использовал.

**Порт 22 снаружи:** в журнале sshd (с 22.10) все входы — только с 172.18.100.53; неудачных попыток с внешних адресов нет ни одной. Это согласуется с тем, что 22 на FortiGate закрыт; подтвердить на FortiGate — владельцу. Даже если откроется — пароль снаружи не примут, root снаружи не войдёт.

## 4. fail2ban и журналы

**Почему отдельные файлы:** `/etc/fail2ban/jail.local` и `fail2ban.local` генерирует модуль FreePBX sysadmin («DO NOT HAND EDIT») — правки в них затёрлись бы. Переопределения положены в файлы, которые fail2ban читает **после** `jail.local`:
- `/etc/fail2ban/jail.d/zz-pbx-hardening.local` — `asterisk-iptables` (3600/3600/5), `[sshd] enabled = false`, новый jail `ale-prov-auth`;
- `/etc/fail2ban/fail2ban.d/zz-pbx-hardening.local` — `dbpurgeage = 30d`;
- `/etc/fail2ban/filter.d/ale-prov-auth.conf` — фильтр 401 для журнала M7.

Пустой `sshd` включал пакетный файл `jail.d/defaults-debian.conf` — он не тронут, jail выключен переопределением.

**Бэкап:** `backup-access-2026-11-11/fail2ban/` — `etc-fail2ban.tgz` (вся папка), `logrotate-asterisk`, `jails-before.txt`.

**`fail2ban-regex` на реальном журнале M7** (`/var/log/apache2/ale-prov-access.log*`, всё, что есть — с 02.11):

| Файл | Ответов 401 (подсчёт по журналу) | Совпадений фильтра |
|---|---|---|
| текущий (с 11.11 09:47, последние сутки) | 0 | 0 |
| за 10.11 | 0 | 0 |
| за 09.11 | 0 | 0 |
| до 08.11 | 2 (07.11, сервер портала — мои тесты) | 2 |
| до 04.11 | 6 (02.11 — сервер портала, 03.11 — 4 с 62.56.232.13) | 6 |

Телефоны M7 в офисе получают файлы по `Require ip` без пароля → при нормальной работе 401 **не порождают** (0 за сутки) → jail включён. Первая версия фильтра не находила ничего (fail2ban вырезает дату из строки до сравнения) — исправлено в ту же минуту, проверено, jail перезапущен; записано в `changes.log`.

**После `fail2ban-client reload`:**
- jail'ы: `ale-prov-auth`, `apache-badbots`, `apache-tcpwrapper`, `asterisk-iptables`, `pbx-gui`, `recidive`, `ssh-iptables`, `vsftpd-iptables` (было то же + `sshd`);
- `asterisk-iptables`: bantime 3600, findtime 3600, maxretry 5, действие то же (`iptables-allports-SIP`);
- `ale-prov-auth`: 3600 / 600 / 10, журнал `ale-prov-access.log`, цепочка `fail2ban-ALE-PROV` на tcp/8443;
- `dbpurgeage` = 2592000 с (30 дней);
- iptables: все цепочки `fail2ban-*` (SIP, PBX-GUI, SSH, apache-auth, BadBots, FTP, recidive, ALE-PROV) на месте в INPUT; ip6tables fail2ban здесь не использует (и до работ не использовал);
- защита helper'а: `fail2ban-client get asterisk-iptables ignoreip` читается (`127.0.0.1`), `pbx-portal-unprotect sweep` — без ошибок. Перед reload проверено, что активных защит helper'а нет (reload сбрасывает добавленные на лету `ignoreip`).

**Журналы (`/etc/logrotate.d/asterisk`):** у блока `messages`, `event_log`, `full`, `dtmf`, `fail2ban` — `rotate 7` → `rotate 30` (ежедневно, без сжатия, как было). `logrotate -d` без ошибок. Файл принадлежит пакету `asterisk22-core` — при обновлении пакета dpkg спросит, оставить ли локальную версию (оставить). `/var/log/fail2ban.log` не менял: он и так хранится 4 недели (еженедельно, `rotate 4`).

**Место:** `/` — 77 ГБ, занято 14 ГБ (19 %), свободно 60 ГБ. `/var/log/asterisk` — 132 МБ. Суточные файлы: `full` до 3,5 МБ, `fail2ban` 2–5 МБ → за 30 дней дополнительно ≈ 150–250 МБ — запас большой.

## 5. Итоговая проверка

- Регистрации: те же, что до работ (вечер: 200, 201, транки Bezeq и Bezeq_JLM). Утром должно быть 7 телефонов — проверить `pjsip show contacts`.
- helper: не трогался; последняя операция портала (`status`, 17:34) — ok.
- Банов нет, активных защит helper'а нет.

## 6. Откат (не выполнялся)

Все команды — на АТС от root. B=`/root/pbx-security/backup-access-2026-11-11`

1. **Админы:**
   - вернуть `tzvi`: `mysql asterisk < $B/tzvi-row.sql`
   - вернуть всё как было (старый пароль `compu` + `tzvi`): `mysql asterisk < $B/ampusers.sql`
   - (сессии не восстанавливаются — не нужно)
2. **SSH:**
   ```
   rm /etc/ssh/sshd_config.d/90-pbx-hardening.conf
   cp -p $B/ssh/root_authorized_keys /root/.ssh/authorized_keys
   sshd -t && systemctl reload ssh
   ```
   (то же делает `sh $B/ssh/restore-ssh.sh`)
3. **fail2ban и журналы** (сначала убедиться, что `ls /var/lib/pbx-portal-helper/protect/` пуст):
   ```
   rm /etc/fail2ban/jail.d/zz-pbx-hardening.local /etc/fail2ban/fail2ban.d/zz-pbx-hardening.local /etc/fail2ban/filter.d/ale-prov-auth.conf
   cp -p $B/fail2ban/logrotate-asterisk /etc/logrotate.d/asterisk
   fail2ban-client reload
   ```
   (полная копия прежней `/etc/fail2ban` — `$B/fail2ban/etc-fail2ban.tgz`)

## 7. Вопросы владельцу

1. **Проверка `portalprov`:** нажмите в портале «בדיקת חיבור» / обновите статус АТС — это первый вход `portalprov` после изменения SSH. Если ошибка — откат п. 6.2 и сообщите мне. `portalami` проверится при следующем переподключении туннеля (сейчас открыт, работает).
2. **UCP:** вход в UCP (портал пользователя) разрешён всем 9 пользователям userman группой «All Users». Сброшенная сессия UCP номера 203 была с 62.56.232.13 (Gilat) — того же адреса, что вход в веб-админку и бан 03.11 и 401 на :8443 03.11. Это ваш адрес? UCP нужен кому-то? Если нет — выключить вход в UCP (отдельное решение).
3. **Новый пароль `compu`** — где ещё он может быть записан (менеджер паролей, документация, Sangoma Portal)? Обновите там. Linux-пароль `compu` (SSH/sudo) не менялся.
4. **Один админ:** в панели теперь одна учётка. Нужна ли вторая именная (ваша личная) и MFA (`pbxmfa` установлен, но без лицензии)?
5. **Офис в `ignoreip`** — по-прежнему не добавлен (ваше отложенное решение). Сейчас при смене пароля номера helper защищает адрес телефона сам.
6. **Jail M7** банит только порт 8443 и только при 10 отказах пароля за 10 минут. Офисные M7 ходят без пароля и под него не попадают; M7 вне офиса (по логину `ale-prov`) при ошибке пароля могут попасть на 1 час — тогда `fail2ban-client set ale-prov-auth unbanip <адрес>`.
7. **Порт 22 на FortiGate** — подтвердите, что снаружи закрыт (по журналу АТС внешних попыток нет).

## 8. Не делалось (по заданию — отдельные задачи)

Обновления FreePBX/apt (со снимком ВМ), FortiGate, ACL номеров, MFA, UCP, Backup & Restore, удалённые журналы.
