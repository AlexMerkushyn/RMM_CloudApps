# PBX_REPORT_2026-11-18 — задание `PROMPT_PBX_AGENT_2026-11-18.md`

Агент АТС, АТС 176.88.15.10 (FreePBX 17 / Asterisk 22.10.1). Секретов в отчёте нет.

Итог по пунктам:
- **п.1** — диагностика готова, правка ждёт «начинай» владельца;
- **п.2–3** — helper v8 установлен и проверен;
- **п.4** — сделано ещё 2026-11-16.

Файлы:
- на АТС: `/root/pbx-2026-11-18/` (бэкап, журнал `changes.log`, откат);
- копия отчёта и v8: `/home/compu/pbx-agent-docs-2026-11-18/` на сервере портала.

## 1. История звонков M7 показывает CID вместо набранного номера

### Настройки сейчас

| endpoint | send_connected_line | trust_connected_line | send_rpid | send_pai | trust_id_inbound | trust_id_outbound |
|---|---|---|---|---|---|---|
| 201, 203 (M7) | yes | yes | false | true | true | false |
| Bezeq, Bezeq_JLM (транки) | no | yes | false | true | true | false |

- Outbound CID обоих транков — `+97226772300`.
- `connected_line_method` везде — `invite`.

### Кто подменяет номер: наш диалплан

Источник — `macro-dialout-trunk` в `extensions_additional.conf`, этот код генерирует FreePBX core:
```
ExecIf(... cidname != "" ...?Set(CONNECTEDLINE(num,i)=${DIAL_NUMBER}))                         ; OUTBOUND_DIAL_UPDATE
ExecIf(... CALLERID(name)!="hidden" ...?Set(CONNECTEDLINE(name,i)=CID:${CALLERID(number)}))    ; OUTBOUND_CID_UPDATE
```

Что видно в журнале:
- Исходящий звонок 203 → мобильный, 2026-11-18 17:46: `macro-outbound-callerid` ставит `CALLERID(all)=+97226772300`, затем Dial через `Bezeq`.
- Телефон получает собеседника так: номер — набранный (`+972527194921`), имя — `CID:+97226772300`.
- То же видно в AMI-фикстуре `06-out-bezeq-answered`: `ConnectedLineNum` = набранный номер, `ConnectedLineName` = `CID:<наш номер>`.
- M7 показывает имя второй строкой и записывает его в историю.

Две настройки FreePBX (Advanced Settings), обе сейчас `1`:
- `OUTBOUND_CID_UPDATE` («Display CallerID on Calling Phone»);
- `OUTBOUND_DIAL_UPDATE` («Display Dialed Number on Calling Phone»).

Чего не видно:
- SIP-трассы (`pjsip set logger`) исходящего звонка нет — нужен живой звонок.
- Поэтому не исключено, что после ответа транк ещё раз меняет собеседника: у транков `trust_connected_line=yes`. Но номер в истории приходит из нашего диалплана.

Повторный набор: номер в истории будет в формате `+9725…`. Маршрут `Bezeq_Outbound` его пропускает (шаблон `+972X.`).

### Предлагаемое исправление (ждёт «начинай»)

Самое узкое: `fwconsole setting OUTBOUND_CID_UPDATE 0`, затем `fwconsole reload`.
- Из connected line исчезает только имя `CID:<наш номер>`; номер (набранный) остаётся.
- Транки, номера, `send_connected_line`, `send_rpid` / `send_pai` не меняются.
- Входящие и внутренние звонки не затрагиваются: эти строки есть только в `macro-dialout-trunk`.

Проверка после правки (нужен человек у телефона):
1. Исходящий 201 → мобильный. На экране и в истории M7 должен быть набранный номер; повторный набор из истории должен работать. При этом снять SIP-трассу.
2. Входящий снаружи: номер звонящего на M7 и в журнале портала прежний.
3. Внутренний 201 → 202: имя и номер видны.

Если трасса покажет, что транк после ответа ещё раз меняет номер, второй шаг — `trust_connected_line=no` у транков.

Откат: `fwconsole setting OUTBOUND_CID_UPDATE 1`, затем `fwconsole reload`.

## 2–3. Helper v8 (только чтение)

| | |
|---|---|
| было | v7, sha256 `702cc1b8…2a56` |
| стало | v8, sha256 `971319ec…05cd`, `/usr/local/sbin/pbx-portal-helper`, root:root 750 |
| бэкап v7 | `/root/pbx-2026-11-18/backup/pbx-portal-helper.v7.bak-2026-11-18` |
| откат | `/root/pbx-2026-11-18/rollback-helper.sh` |
| diff | `helper-v7-to-v8.diff`, 149 строк |

Совместимость:
- `VERSION = 8`, `contract` по-прежнему `pbx-portal/1`.
- Старые ключи не изменились. Проверено: ответы v7 и v8 сравнены на АТС, `status` и `security.status`. Отличия: в `status` есть новые поля контактов; в `security.status` есть новый ключ `firewall`, а `versions.helper` стало 8.

### `security.status.firewall`

Источники:
- `iptables -w 5 -S` / `ip6tables -S` — только чтение;
- модуль Firewall FreePBX: строка в `modules`, ключ `status` в `kvstore_FreePBX_modules_Firewall`;
- признак работы модуля — цепочки `fpbx…`.

Что попадает в `blocked`:
- `iptables`: отдельные адреса (`/32`, `/128`) с DROP/REJECT вне цепочек fail2ban;
- `blacklist` / `responsive`: правила в цепочках `fpbx…`, плюс `/proc/net/xt_recent/ATTACKER|CLAMPED`, когда модуль работает.

Ограничения: общий лимит `security.status` (раз в 20 с), не больше 200 адресов, каждая команда с таймаутом.

Ответ сейчас:
```json
"firewall": {"input_policy": "ACCEPT", "input_policy6": "ACCEPT",
             "freepbx": {"installed": true, "enabled": false, "running": false}, "blocked": []}
```

Проверка разбора на искусственных правилах:
- в `blocked` попали `-s X/32 -j DROP` в INPUT (`iptables`), `fpbxblacklist` (`blacklist`), `fpbxattacker` (`responsive`) и IPv6 `/128`;
- не попали сеть `/8`, правило ACCEPT и бан fail2ban.

### `status.registrations[].contacts[]`

Новые поля:
- `port` — из URI контакта;
- `status` — `Avail` / `Unavail` / `Unknown`;
- `rtt_ms` — задержка qualify.

`status` и `rtt_ms` берутся из `pjsip show contacts` и сопоставляются по хешу контакта: колонка Hash — это первые 10 символов ключа astdb.

`registered_at` **не добавлено**: Asterisk не хранит время регистрации ни в astdb, ни в `pjsip show contacts`.

Пример ответа:
```json
{"ip": "84.109.44.178", "user_agent": "ALE M7 2.14.23.000.2608 …", "expires_in": 95, "port": 21859, "status": "Avail", "rtt_ms": 50.3}
```

### Замечание для портала

В журнале helper нет вызовов `security.status` от портала с 2026-11-12, только проверочные вызовы агента 2026-11-18. Значит, ежеминутный опрос, о котором говорит задание, на production пока не работает. Проверить, развёрнут ли выпуск портала с этим опросом.

## 4. Адрес офиса в ignoreip

Сделано 2026-11-16 по решению владельца:
- файл `/etc/fail2ban/jail.d/zz-office-ignore.local` с `[DEFAULT] ignoreip = 127.0.0.1 84.109.44.178` действует во всех jail;
- откат: `/root/pbx-f2b-office-2026-11-16/rollback.sh`.

## Инцидент во время работы (2026-11-18 23:00–23:11)

- Агент запустил одну команду SSH без пароля. 3 неудачные попытки вызвали бан адреса портала 172.18.100.53 в jail `ssh-iptables` (порог 3).
- Пока действовал бан, не работали AMI-туннель журнала звонков и вызовы helper. Звонки и телефоны это не затронуло.
- Владелец снял бан, AMI переподключился в 23:11. Звонки за 23:00–23:11 в журнал портала не попали.
- Предложение (решает владелец): добавить 172.18.100.53 в `ignoreip` так же, как офис.
