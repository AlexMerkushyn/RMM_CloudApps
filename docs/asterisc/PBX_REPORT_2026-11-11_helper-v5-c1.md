# АТС: helper v5, шаг C1 — чтение ограничений (`restrictions.get`, `change.list`) (11.11.2026)

> Отчёт агента АТС для агента портала и владельца. Задание: `PROMPT_PBX_AGENT_HELPER_V5_C1.md` (этап C, `STAGE_C_DESIGN.md`). Запущено по слову владельца «выполни» (принято как подтверждение, что helper v4 / `security.status` принят порталом).
> Только чтение: FreePBX, Asterisk, fail2ban, SSH, пакеты не менялись, ничего не перезагружалось. Единственная запись — новый пустой каталог журнала (по заданию) и замена файла helper'а.
> Секретов нет: пароли, хеши, значения PIN не выводятся (только число PIN). Номеров телефонов нет.
> На АТС: `/root/pbx-security/` (отчёт, `helper-fixtures/`, `helper-v5/`, бэкап `backup-helper-v5-2026-11-11/`); журнал действий `/root/pbx-security/changes.log`.

## 1. Итог

| Что | Было | Стало |
|---|---|---|
| helper | v4 | **v5**: + `restrictions.get`, `change.list` (только чтение); прежние операции без изменений |
| `/var/lib/pbx-portal-helper/changes/` | нет | создан, root 0700, пуст (журнал изменений портала появится в шаге C2) |
| Контракт, права, sudoers | `pbx-portal/1`, `portalprov` | без изменений |

## 2. Установка

| Файл | sha256 |
|---|---|
| `/usr/local/sbin/pbx-portal-helper` (v5, root:root 750) | `b41d92d9f130f56437e225a23caa992bb94b6adf92e82c26a80600c98ea73422` |
| v4 (бэкап `/root/pbx-security/backup-helper-v5-2026-11-11/pbx-portal-helper.v4`) | `4d93b38a287521ea29b6d4d4303fc72278a35c67d93d7ce1a469ed3100616f3c` |

Порядок: v5 загружен в `/root/pbx-security/helper-v5/`, `sha256sum -c` OK, `py_compile` OK; установленный файл сверен с v4 (sha256), скопирован в бэкап; замена атомарная (`install` во временный файл + `mv`), права прежние.

**Самопроверка (ответы v4 и v5 сравнены поле в поле, кроме номера версии и меняющихся `expires_in`):**

| Операция | v4 = v5 |
|---|---|
| `status` | да (`helper_version: 5`) |
| `ext.list` | да |
| `phones.get` | да |
| `template.get` | да |
| `cert.status` | да |
| `admin.password.status` | да |
| `security.status` | да (`versions.helper: 5`) |

Новые операции: лишние `args` → `bad_request`; `restrictions.get` повторно раньше 5 с → `rate_limited`; запись в журнал helper'а одной строкой (`op=restrictions.get result=ok`).

## 3. Контракт

### `restrictions.get`
Запрос `{"op":"restrictions.get"}` (аргументов нет). Не чаще 1 раза в 5 с (общий для всех вызывающих), иначе `{"ok":false,"error":"rate_limited","message":"at most once per 5 s"}`. Тайм-аут helper'а 20 с. Списки ≤ 200, ответ ≤ 64 КБ (иначе `too_large`; сейчас 2 КБ).

Ответ (реальный, 11.11.2026, 23:35):
```json
{
  "routes": [
    {"id": 3, "name": "Emergency", "order": 0, "emergency": true, "patterns": [], "trunks": ["Bezeq", "Bezeq_JLM"], "pinset": null},
    {"id": 2, "name": "Bezeq_Outbound", "order": 1, "emergency": false,
     "patterns": ["+972X.", "0[2-9]X.", "1222X.", "1599X.", "1700X.", "1800X.", "1801X.", "972X."],
     "trunks": ["Bezeq", "Bezeq_JLM"], "pinset": null},
    {"id": 4, "name": "International", "order": 2, "emergency": false, "patterns": ["+X.", "00X."],
     "trunks": ["Bezeq", "Bezeq_JLM"], "pinset": 2}
  ],
  "trunks": [
    {"id": 1, "name": "Bezeq", "tech": "pjsip", "maxchans": 8, "disabled": false},
    {"id": 2, "name": "Bezeq_JLM", "tech": "pjsip", "maxchans": 8, "disabled": false}
  ],
  "pinsets": [{"id": 2, "description": "International", "pins": 1}],
  "extensions": [
    {"ext": "200", "name": "Secretary", "max_contacts": 3, "desk_phone": true},
    {"ext": "201", "name": "Arie", "max_contacts": 3, "desk_phone": true},
    {"ext": "202", "name": "Tomer", "max_contacts": 3, "desk_phone": true},
    {"ext": "203", "name": "Alex", "max_contacts": 3, "desk_phone": true},
    {"ext": "204", "name": "Avi", "max_contacts": 3, "desk_phone": true},
    {"ext": "205", "name": "Eyal", "max_contacts": 3, "desk_phone": false},
    {"ext": "206", "name": "Ron", "max_contacts": 3, "desk_phone": false},
    {"ext": "207", "name": "Dima", "max_contacts": 3, "desk_phone": true},
    {"ext": "208", "name": "Dudi", "max_contacts": 3, "desk_phone": true}
  ],
  "lockdown": {"on": false}
}
```

Поля:
- `routes[]` — все исходящие маршруты по порядку FreePBX (`order` = `outbound_route_sequence.seq`, меньше — раньше; `null`, если маршрута нет в порядке). `emergency` = `emergency_route = YES`; у аварийного `patterns: []` (по заданию не отдаются). `trunks` — имена в порядке перебора. `pinset` — id PIN-набора или `null`.
- `routes[].patterns` — как хранит FreePBX (`match_pattern_pass`). Сейчас prefix / prepend / CID нигде не используются → **строки**. Как только они появятся хоть у одного неаварийного маршрута, **все** `patterns` станут объектами `{"pattern","prefix","prepend","cid"}` (тип одинаков во всём ответе). Порядок шаблонов внутри маршрута — по алфавиту (у FreePBX порядка нет).
- `trunks[]` — `maxchans`: число или `null` (без лимита); `disabled`: `trunks.disabled = on`.
- `pinsets[]` — только число PIN (`pins`), значения никогда.
- `extensions[]` — номера с SIP-паролем (те же, что `ext.list`); `name` — описание устройства в FreePBX; `max_contacts` — настройка PJSIP номера (`null`, если не задана); `desk_phone` — номер есть в `phones.csv` (настольный M7). У 203 `true`: в `phones.csv` есть M7 203 (Linphone — отдельно, не учитывается).
- `lockdown.on` — на шаге C1 всегда `false`.

### `change.list`
Запрос `{"op":"change.list"}` (аргументов нет), без лимита частоты. Ответ сейчас: `{"changes": []}`.
Читает индекс `/var/lib/pbx-portal-helper/changes/index.jsonl` (одна запись JSON на строку, старые сверху; файл появится в C2; нет файла — пустой список). Отдаёт ≤ 200 последних записей, **новые первыми**; повреждённые строки пропускает. Формат записи определит шаг C2.

## 4. Фикстуры (`helper-fixtures/`, настоящие ответы)

| Файл | Что |
|---|---|
| `restrictions.get.json` | ответ выше |
| `change.list.json` | `{"ok": true, "data": {"changes": []}}` |
| `err.restrictions.get.rate_limited.json` | повтор раньше 5 с |
| `status.json` | **заменить**: `helper_version: 5` (адреса → 192.0.2.x, как раньше) |

Поиск `secret|password|BEGIN|token`: одно совпадение — имя номера 200 «Secretary». Секретов нет.
Число файлов `helper-fixtures` в `docs/asterisc/README.md`: +3 новых (`status.json` заменяется) к числу после переноса v3/v4 (по `README_FIXTURES.md` из пакета v4 — 51 → **54**).

## 5. Откат (v5 → v4)

На АТС от root:
```
cp -p /root/pbx-security/backup-helper-v5-2026-11-11/pbx-portal-helper.v4 /usr/local/sbin/pbx-portal-helper
echo '{"op":"status"}' | /usr/local/sbin/pbx-portal-helper      # helper_version: 4
rm -f /var/lib/pbx-portal-helper/restrictions-rate
rmdir /var/lib/pbx-portal-helper/changes                          # только если пуст
```

## 6. Вопросы владельцу / агенту портала

1. **Тип `patterns`** зависит от данных (строки сейчас, объекты при появлении prefix/prepend/CID). Портал должен принимать оба варианта; если удобнее всегда объекты — скажите, поменяю в C2.
2. **Имена номеров** (`name`) — из описания устройства FreePBX (те же, что `ext.list`), это имена сотрудников. Если в портале они не нужны в этом ответе — уберу.
3. **`desk_phone`** у 202 `true`, хотя 202 не регистрируется (аудит): M7 записан в `phones.csv`, но не подключён. Это вопрос к списку телефонов, не к helper'у.
4. Формат записей журнала `change.list` (поля, кто/когда/что/откат) — определить в задании C2.
