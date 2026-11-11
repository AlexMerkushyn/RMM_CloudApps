# Отчёт агента АТС — 09.11.2026

Звонки (AMI): включён пользователь `portal_ro`, создана учётка туннеля `portalami`, записаны реальные события AMI. Плюс разбор неработающего M7. Предыдущий отчёт — `PBX_REPORT_2026-11-08.md` (helper).

## 1. M7 не получал настройки

- **Симптом:** «Auto Provision Now» показывал «OK», но настроек и звонков не было.
- **Что было в журналах:** ни одного запроса от M7 на :8443 — ни 404, ни 401/403, ни 200. Захват пакетов (`tcpdump` на :8443) за 10 минут, включая две попытки владельца по IP и по имени, тоже не увидел ни одного пакета. Сам захват при этом работает: тестовый запрос с портала он увидел.
- **Причина (нашёл владелец):** телефоны получали по DHCP неверный шлюз. После ручного ввода шлюза M7 `3c:28:a6:20:dc:4a` получил настройки и зарегистрировался как 204.
- **Что сделать:** исправить шлюз в DHCP на FortiGate офиса, иначе следующие M7 упрутся в то же самое.
- Зелёное «OK» у M7 означает «настройка сохранена», а не «файл получен».
- Сертификат на :8443 исправен. Цепочка после продления 08.11 того же типа, что и раньше (ECDSA, `YE1` → `Root YE` → `ISRG Root X2` → `X1`). С этим сертификатом M7 получил настройки — открытый вопрос из отчёта 07.11 «работает ли M7 по IP с сертификатом на имя» закрыт.
- Файлы захвата: `/root/pbx-portal-watch/m7-8443-*.pcap` (root, 600).

## 2. AMI-пользователь `portal_ro` включён

- По решению владельца 09.11. Файл `/etc/asterisk/manager_portal_ro.conf` (root:asterisk 640) подключён строкой `#include manager_portal_ro.conf` в `manager_custom.conf`. FreePBX этот файл не перезаписывает.
- Права: `read = call,cdr`, `write` пусто, `deny 0.0.0.0/0`, `permit 127.0.0.1/255.255.255.255`. AMI по-прежнему слушает только `127.0.0.1:5038`.
- **Проверено:** `Ping` проходит. `Command`, `CoreShowChannels`, `Originate`, `GetConfig` получают «Permission denied».
- **Пароль** в репозиторий и в чат не попадал. Владелец берёт его на АТС: `sudo grep secret /etc/asterisk/manager_portal_ro.conf` (48 символов).
- Бэкап: `/root/backup-portal-ami-enable-20261109-133431/`.
- **Откат:** убрать строку `#include` из `manager_custom.conf`, затем `asterisk -rx "manager reload"`.

## 3. Учётка туннеля `portalami`

- Пользователь `portalami`: uid 993, пароль `*`, shell `/usr/sbin/nologin`, домашний каталог `/home/portalami` (root 755). Каталог `.ssh` — root:portalami 750, `authorized_keys` — root:portalami 640.
- sshd: `/etc/ssh/sshd_config.d/51-portalami.conf`:
  - с любого адреса, кроме 172.18.100.53, все способы входа выключены;
  - с портала: только `publickey`, `AllowTcpForwarding local`, `PermitOpen 127.0.0.1:5038`, `PermitListen none`, `ForceCommand /bin/false`, без TTY, агента, X11 и туннелей.
  
  Блок заканчивается `Match all`. У `portalprov` и `compu` ничего не изменилось (сверено `sshd -T`).
- **Ключа портала пока нет**: в `authorized_keys` только комментарий с шаблоном. Ключ портал создаст отдельной кнопкой; вставляет его агент АТС или владелец строкой такого вида:
  ```
  from="172.18.100.53",restrict,port-forwarding,permitopen="127.0.0.1:5038",command="/bin/false" ssh-ed25519 AAAA… servicedesk-portal-ami
  ```
  Портал открывает туннель так: `ssh -N -L <локальный порт>:127.0.0.1:5038 portalami@176.88.15.10`. Отпечаток ключа хоста АТС прежний: `SHA256:5aeHvkizSh/tTKwhF7zHMr/gnvJTaDJckIXX4IZ/sf8`.
- **Проверено временным ключом** (удалён сразу после проверки, в журнале sshd он виден как 4 входа `portalami` в 13:35–13:36):
  - туннель на 5038 → баннер `Asterisk Call Manager/11.0.0`, неверный пароль AMI отклонён;
  - проброс на `127.0.0.1:22` и `:3306` → «administratively prohibited»;
  - команда → «This account is currently not available»;
  - `-R` → отказ, `-tt` → «PTY allocation request failed»;
  - вход по паролю → «Permission denied (publickey)».
  
  fail2ban ничего не заблокировал.
- Бэкап: `/root/backup-portalami-20261109-133511/` (passwd/group/shadow/gshadow, sshd_config*).
- **Откат:** удалить `51-portalami.conf`, выполнить `systemctl reload ssh` и `userdel -r portalami`.

## 4. Записанные события AMI

- **Запись:** 13:34–14:00 временным скриптом на АТС под `portal_ro` (те же права, что у портала). Сырой файл оставлен на АТС: `/root/pbx-ami-capture/raw-20261109-133431.jsonl` (root, 600, с настоящими номерами). Запись остановлена.
- **Фикстуры:** в репозитории обезличенные `docs/asterisc/ami-fixtures/*.jsonl`: 15 настоящих звонков, 1 синтетический (экстренный) и `device-state.jsonl`. Описание каждого звонка и выводы для слушателя — в `ami-fixtures/README.md`.
- **Что записано:** днём ответ в 601; нет ответа → Шидурит; пропущенные; входящий через Bezeq_JLM; исходящий через Bezeq; Smart Return (нажата 1 и без нажатия); перевод `##` (`BlindTransfer`) и с консультацией (`AttendedTransfer`, кнопка Transfer); удержание; вторая линия вместо «занято»; сервисный код `*271`.
- **Что не записано:** ночной режим (владелец проверит позже), исходящий через Bezeq_JLM (только при отказе Bezeq), несколько устройств на номере, шаг секретаря 200 (был не в сети), настоящий BUSY, настоящий экстренный звонок.

## 5. Замечено попутно (не менял)

- **Шаблон `*X.` в маршруте `Bezeq_Outbound` отправляет в Bezeq любой набор со звёздочкой**, включая ошибочный `*2203` (фикстура 13). Можно убрать шаблон `*X.` или сузить его до нужных кодов Bezeq. Это изменение маршрута — только по решению владельца.
- **Перевод `*2` с M7 работает, только если набрать код во время разговора.** Если сначала поставить звонок на удержание, телефон наберёт код как новый звонок. Кнопка «Transfer» на M7 работает правильно.
- **На M7 и Linphone включена вторая линия**, поэтому звонящий на занятый номер слышит не «занято», а второй звонок.
- **Номер Шидурит использовался в тесте как «внешний».** Был один настоящий разговор с Шидурит (13:55, 41 с).

## 6. Журнал изменений на АТС 09.11

| Время | Что |
|---|---|
| 12:55–13:35 | Захват пакетов на :8443 (диагностика M7), только чтение |
| 13:34 | `portal_ro` включён (бэкап `backup-portal-ami-enable-20261109-133431`) |
| 13:34–14:00 | Запись событий AMI |
| 13:35 | Создана учётка `portalami`, добавлен `51-portalami.conf`, `systemctl reload ssh` (бэкап `backup-portalami-20261109-133511`) |
| 13:35–13:36 | Временный тестовый ключ `portalami` добавлен и удалён |
| 17:10 | Ключ портала вставлен в `authorized_keys` у `portalami` (бэкап `backup-portalami-authkeys-20261109-171021`). Портал подключился к AMI в 17:16 |
| 18:06 | **FreePBX, по решению владельца:** `maximum_expiration` 7200 → 120 у номеров 200–208, затем `fwconsole reload`. Причина — NAT/SIP ALG на FortiGate офиса: телефон регистрировался раз в час, UDP-пинхол закрывался, и номер становился Unreachable. Бэкап `backup-maxexp-20261109-180628` |
| вечер | Номер Шидурит в Misc Destination исправил **владелец вручную** на прежний (073-…; с 23.08 стоял неверный). SIP ALG на FortiGate офиса выключает владелец |
| 23:18–23:21 | Helper v2: `ext.rotate_secret`, `admin.password.*`, см. §7 |

Всё записано также в `/root/pbx-portal-watch/journal.log` на АТС. Изменения phones.csv 09.11 в 12:49 и 12:50 сделал портал (`phones.put`, бэкапы `backup-portal-phones.put-*`).

## 7. Helper v2: смена пароля номера и единый пароль администратора M7

По заданию `PROMPT_PBX_AGENT_ROTATE_ADMIN.md`; запись во FreePBX для этих двух операций владелец разрешил 09.11. `helper_version` = **2**, контракт тот же (`pbx-portal/1`), старые операции не менялись. Исходники: `docs/asterisc/pbx-portal-helper.py`, `docs/asterisc/pbx-portal-setsecret.php` (совпадают с установленными, sha256 сверен). Фикстуры — в `helper-fixtures/` (портал забрал их в 2.33.1).

### Что изменилось на АТС
| Файл | Что |
|---|---|
| `/usr/local/sbin/pbx-portal-helper` | v2: `ext.rotate_secret`, `admin.password.set`, `admin.password.status` |
| `/usr/local/sbin/pbx-portal-setsecret` (новый, root 700) | PHP, штатный BMO FreePBX: `Core->getDevice` → `delDevice(ext, edit)` → `addDevice(ext, 'pjsip', …, edit)`. Так же сохраняет форма расширения и `changeDeviceTech` в самом FreePBX. Остальные настройки номера сохраняются (`maximum_expiration`, `max_contacts`, `context` — проверено). Если `addDevice` упал — номер тут же восстанавливается из прежних настроек. Секрет — только через stdin. `secret_origional` тоже получает новый секрет |
| `/usr/local/sbin/ale-prov-gen` | Если есть `/etc/ale-prov/admin.pwd` (строго `[A-Za-z0-9]{12,32}`), в файл **каждого телефона** добавляются `SipAdminPwd` и `DeviceSecurityAdminPwd`; в общий `config.xml` — нет. Без `admin.pwd` вывод побайтно прежний (сверено на 8 файлах) |
| `/etc/ale-prov/admin.pwd` | Создаётся первым `admin.password.set` (root 600). **Сейчас его нет** — пароль задаст портал |
| `/var/lib/pbx-portal-helper/rotate-rate.json` | Лимит `rotate_secret` |

Почему не GraphQL `updateExtension`: он удаляет пользователя и запись в User Manager и создаёт номер заново через `processQuickCreate` — настройки, которых нет во входе (например `maximum_expiration=120`), вернулись бы к значениям по умолчанию.

### Операции
| op | Поведение |
|---|---|
| `ext.rotate_secret {ext}` | `ext` не строка/число → `bad_request`; не `^[0-9]{2,6}$` или номера нет → `unknown_ext`; лишние args → `bad_request`. Лимит **10 в час** на все номера → `rate_limited`. Под `flock` (`locked`). Бэкап `/root/backup-portal-ext.rotate_secret-*/`: `sip-<ext>.sql`, `devices-<ext>.sql` (**там старый секрет**, root 700/600) и `www/`. Новый секрет — 32 символа `[A-Za-z0-9]`, затем `fwconsole reload` (≈5 с) и `prov.generate`. Упал reload или генерация → старый секрет возвращается, ответ `gen_failed` / `internal` с текстом «the old secret is restored» (или «rollback failed: restore from the backup»). На время записи общий таймер выключен, SIGHUP/SIGPIPE игнорируются. Ответ `{"ext","rotated":true,"devices":N}`. Журнал без секрета |
| `admin.password.set {password}` | Строго `^[A-Za-z0-9]{12,32}$`, иначе `bad_request`. Бэкап прежнего `admin.pwd` и `www/`, запись 600, `prov.generate`; упала генерация → прежний файл восстановлен (или удалён), `gen_failed`. Ответ `{"set":true,"phones":N}` |
| `admin.password.status` | Только чтение: `{"set":true\|false,"updated_at":ISO\|null}` (mtime файла) |

`template.put` не менялся: оба ключа содержат `Pwd` и выбрасываются из шаблона.

### Id настроек M7
- `SipAdminPwd` — есть в настоящем экспорте 201.
- `DeviceSecurityAdminPwd` — пароль `admin` веб-интерфейса (*Maintenance → Change Password*). В экспорте 201 его нет; id взят из руководства администратора ALE M3/M5/M7/M8 (`DeviceSecurityAdminName`, `DeviceSecurityAdminPwd`, `DeviceSecurityUserPwd`). **Подтверждено 11.11:** пароль задан из портала в 12:07:41 (`admin.password.set ok phones=7`, бэкап `backup-portal-admin.password.set-20261111-120740`), 201 забрал файл в 12:09:02, владелец вошёл в веб-интерфейс 201 с новым паролем.

### Когда телефон получит изменения
`POLL_SECONDS=86400`: M7 перечитывает настройки раз в сутки и при загрузке. Linphone — только новый QR. См. сбой 11.11 ниже.

### Проверка 09.11
| Проверка | Итог |
|---|---|
| Холостой прогон BMO на 205 тем же секретом | `sip`/`devices`/astdb — значения те же (только нумерация `flags`); `pjsip.*.conf` — те же секции с тем же содержимым |
| `rotate_secret 205` (без устройств) | ok за 6 с; **REGISTER новым секретом → 200, старым → 401** |
| `gen_failed` у `rotate_secret` (падающий генератор, настоящий FreePBX, 205) | секрет вернулся, REGISTER → 200 |
| `admin.password.*` | в песочнице (копии файлов, удалена): оба ключа в 7 файлах телефонов, в `config.xml` нет; при `gen_failed` прежний пароль сохранён. Настоящий `admin.pwd` не создавался |
| Коды ошибок, секреты в журнале и фикстурах | как в задании; 0 вхождений |
| `rate_limited` | не прогонялся (заблокировал бы настоящие смены на час) |

### Откат
| Что | Как |
|---|---|
| Helper и генератор | `cp /root/backup-helper-v2-20261109-231843/{pbx-portal-helper,ale-prov-gen} /usr/local/sbin/ && rm /usr/local/sbin/pbx-portal-setsecret && /usr/local/sbin/ale-prov-gen` |
| Секрет номера | старый секрет из `/root/backup-portal-ext.rotate_secret-<время>/sip-<ext>.sql` → `pbx-portal-setsecret` (stdin `{"ext","secret"}`), `fwconsole reload`, `ale-prov-gen` |
| Пароль администратора | вернуть `admin.pwd` из бэкапа (или удалить), `ale-prov-gen`. Телефон, уже забравший пароль, сам его не сбросит |

### 11.11: проверка на 201 — сбой и откат
- 10:19:11 `rotate_secret 201` (ok, `devices=1`). Телефон новый файл не забрал («Auto Provision Now» не нажали) и продолжил слать запросы со старым паролем.
- 10:19:42 — 5 отказов авторизации от M7 (OPTIONS) → **fail2ban `asterisk-iptables` (`maxretry=5`) забанил адрес офиса** 84.109.44.178. В бане оказались все телефоны офиса: 200 и 201 были Unreachable 10:20–10:35. 203 и 204 к этому моменту уже были не в сети, их это не задело.
- 10:35 откат: старый секрет 201 из `backup-portal-ext.rotate_secret-20261111-101904` (через `pbx-portal-setsecret`, `fwconsole reload`, `ale-prov-gen`), затем `unbanip` для офиса. 200 и 201 снова Reachable в 10:35:39. Записано в журнал helper'а (`manual_rollback`) и в `journal.log`.
- **Вывод:** в нынешнем виде `rotate_secret` на номере с включённым M7 почти сразу банит весь офис. Причины две: старый пароль у телефона живёт до его следующего чтения настроек (раз в сутки), а fail2ban не прощает 5 отказов. Пока одно из решений ниже не принято, **кнопку в портале использовать нельзя** (или только для номеров без телефонов):
  1. офисный адрес в `ignoreip` fail2ban (решение владельца);
  2. сразу после смены отправлять телефону SIP NOTIFY `check-sync`, чтобы он перечитал настройки (поддержку M7 нужно проверить);
  3. портал перед сменой предупреждает и требует перезагрузить телефон в течение минуты. Это не спасает: бан наступает за секунды.
