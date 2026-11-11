# Задание агенту АТС: helper v5, шаг C1 — чтение ограничений (`restrictions.get`, `change.list`)

Контекст: этап C (`STAGE_C_DESIGN.md`) — настройка ограничений из портала. Это первый шаг: **только чтение** + заготовка журнала изменений. Записывающих операций пока нет (шаг C2 — отдельным заданием). Запускать после того, как владелец подтвердил, что helper v4 (`security.status`) принят порталом.

## Жёсткие правила
1. Только чтение: ничего не менять в FreePBX, Asterisk, fail2ban, SSH, файлах и пакетах. Ничего не перезагружать.
2. Без секретов в ответах и логах: ни паролей, ни хешей паролей, ни ключей, ни **значений PIN** (только их число).
3. Файлы/отчёт — вне рабочей копии портала (`/root/pbx-security/`). Контракт `pbx-portal/1` не меняется (вход `{"op","args"}`, ответ `{"ok":true,"data"}` / `{"ok":false,"error","message"}`), права и sudoers прежние (`portalprov`), новых пользователей и прав не создавать.
4. Бэкап helper v4, `sha256sum -c`, атомарная замена, самопроверка: `status` → `helper_version: 5`, все прежние операции (включая `security.status`) дают те же ответы.

## Операция `restrictions.get` (без аргументов; не чаще 1 раза в 5 с — иначе `rate_limited`)
```json
{
  "routes": [{"id": 2, "name": "Bezeq_Outbound", "order": 1, "emergency": false, "patterns": ["0[2-9]X.", "+972X."], "trunks": ["Bezeq", "Bezeq_JLM"], "pinset": null}],
  "trunks": [{"id": 1, "name": "Bezeq", "tech": "pjsip", "maxchans": 8, "disabled": false}],
  "pinsets": [{"id": 2, "description": "International", "pins": 1}],
  "extensions": [{"ext": "201", "name": "…", "max_contacts": 2, "desk_phone": true}],
  "lockdown": {"on": false}
}
```
- `routes[].patterns` — **как хранит FreePBX** (`match_pattern_pass`; если используются prefix/prepend/CID — добавить поля `prefix`, `prepend`, `cid` в каждый элемент шаблона; тогда `patterns` — массив объектов `{"pattern","prefix","prepend","cid"}`; если везде пусто — строки). Маршрут Emergency помечать `emergency: true`, его шаблоны **не отдавать** (`patterns: []`).
- `pinsets[].pins` — только число.
- `extensions[].max_contacts` — настройка PJSIP номера; `desk_phone` — есть ли номер в `phones.csv`.
- `lockdown.on` — всегда `false` на этом шаге.
- Списки ≤ 200 элементов; ответ ≤ 64 КБ.

## Операция `change.list` (без аргументов)
Возвращает `{"changes": []}` (журнал `/var/lib/pbx-portal-helper/changes/` появится в шаге C2). Создайте каталог (0700, root) и убедитесь, что `change.list` читает его индекс; пока пусто.

## Фикстуры
`helper-fixtures/`: `restrictions.get.json` (реальный ответ), `change.list.json`, `err.restrictions.get.rate_limited.json`; обновлённый `status.json` (v5). Проверьте поиск `secret|password|BEGIN|token` по фикстурам (допустимы только имена полей). Положите в отчёт **контракт** (текст выше с реальными значениями).

## Отчёт
`/root/pbx-security/PBX_REPORT_<дата>_helper-v5-c1.md`: что установлено (sha256), образец ответа без секретов, самопроверка прежних операций, команды отката (возврат v4), вопросы владельцу. Без секретов и полных номеров телефонов. Копию папки с фикстурами и helper положите рядом **вместе с подпапками** (`helper-fixtures/`, `helper-v5/`).
