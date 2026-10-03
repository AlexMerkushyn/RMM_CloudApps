# Модуль Acronis Cyber Protect Cloud (только чтение)

Справочник API — [API.md](API.md).

## Главное правило

Портал **ничего не создаёт, не меняет и не удаляет** в Acronis: это рабочая среда владельца.

Правило обеспечено конструкцией клиента (`backend/app/services/acronis/client.py`):
- наружу уходят только `GET` и запрос OAuth2-токена (`POST /api/2/idp/token`, который ничего не меняет);
- `request()` с любым другим методом выбрасывает `ReadOnlyViolation` до отправки;
- путь — только относительный `/api/...`, без `..` и без полного URL;
- **каждый** вызов пишется в `acronis_requests` и виден на портале («יומן בקשות ל-Acronis»).

Тест `tests/test_acronis.py` проверяет, что наружу не уходит ничего, кроме GET и токена.

Даже «безобидные» POST **не используем**, если они создают объекты в Acronis. Пример — `POST /api/2/reports` (создание отчёта) или `POST /subscriptions` в Event Manager. Поиск `GET /api/2/search` — обычный GET, его можно.

**Второй уровень защиты — на стороне Acronis.** Отдельного флага read-only у API client нет: клиент навсегда получает роли пользователя, который его создал. Поэтому создавайте его под пользователем с ролями **Read-only administrator** (`readonly_admin`) и `protection_ro_admin` — тогда Acronis сама отклонит любую запись. Видны ли этой роли Alert, EDR и Vault Manager, проверим на этапе 2.

**Токен для одного тенанта:** базовый токен обменивается на ограниченный — `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`, `assertion=<базовый>`, `scope=urn:acronis.com:tenant-id:<uuid>`. Кэш до `expires_on` − 15 минут (API.md §2).

## Этап 1 (сделан 2026-10-03): подключение

**Страница `/acronis`, вкладка «חיבור והגדרות»** (`acronis.settings`):
- адрес дата-центра, Client ID и secret (Fernet, не возвращается);
- проверка подключения:
  1. токен;
  2. `GET /api/2/clients/{client_id}` → тенант клиента;
  3. `GET /api/2/tenants/{id}`;
  4. число детей;
- дерево тенантов с ленивой подгрузкой: `GET /api/2/tenants/{id}/children` + `GET /api/2/tenants?uuids=…`;
- журнал запросов.

**Вкладка «חוקר API»** (только Creator): `GET` на любой `/api/...` с необязательным токеном для конкретного тенанта — для изучения API.

**Остальное:**
- права `acronis.view` (чтение данных), `acronis.settings`; флаг модуля `acronis`;
- таблицы `acronis_settings`, `acronis_requests`, миграция `a6b8c0d2e4f6`;
- API: `GET/PUT /api/acronis/settings`, `POST /api/acronis/test`, `GET /api/acronis/tenants`, `GET /api/acronis/explorer` (Creator), `GET /api/acronis/requests`.

## Этап 2 (сделан 2026-10-03): мониторинг и отчёты

### Что показало изучение реального аккаунта (партнёр «T.A Comucenter Ltd.», ДЦ il01)

- **Тенанты.** 347 штук: 4 партнёра, 165 клиентов, 178 юнитов. Устройства часто принадлежат юнитам («… (Neeman)» — юнит клиента Neeman).
- **Токен партнёра** видит: `resource_statuses` (1664 ресурса за 2 с), агентов, все алерты (~18,5 тыс.), планы.
- **Архивы и хранилища** (`/vault_manager`) на уровне партнёра пусты — нужен токен клиента (jwt-bearer). Клиент, закрывший доступ партнёру (`ancestral_access=false`), отвечает `403 hierarchy access not allowed`; его пропускаем и показываем «нет доступа».
- **Связь числового ID с UUID** — через `GET /api/2/tenants/usages`. В одном запросе можно передавать только тенантов **с общим родителем**, иначе 400 «have more then one parent». Поэтому запросы группируются по родителю, при 404 повторяются по одному.
- **Время** приходит с наносекундами (`…35.013580294Z`). Разбор: берём только ведущие цифры дробной части.
- **Атрибуты устройства:**
  - `agent` — `os_name`, `is_online`, `memory_size`, `version`, `residental_addresses`;
  - `hwi` — `cpu`, `cores`, `disk_size`, `used_disk_size`, `domain`, `serial_number`;
  - `cyberfit` — `cyberfit_score_value`;
  - `default` — `ip_addresses`, `operating_system`.
- **Политики в `resource_statuses`** используют поля `last_run`, `last_success_run`, `next_run`.
- **Категория алертов:** у бэкапа — `Backup`, у Email Security — `cti…`, а имя лежит в `details.category`. Фильтр `updated_at=gt(<ns>)` и `order=asc(updated_at)` работают.

### Архитектура

Celery периодически читает Acronis (только GET) в локальные таблицы. Экраны и отчёты работают с локальной копией и не нагружают API.

| Часть | Где |
|---|---|
| Таблицы | `acr_tenants` (дерево, `numeric_id`, ближайший клиент, путь), `acr_devices` (статус, планы, последний / успешный / следующий бэкап, CyberFit, ОС, железо, IP, онлайн, агент), `acr_vaults`, `acr_archives` (размеры, число точек, первый и последний бэкап, шифрование), `acr_alerts` (инкрементально, хранятся 90 дней), `acr_usages`, `acr_sync_runs`, `acr_report_templates`. Миграция `b7c9d1e3f5a7` (таблицы описаны явно) |
| Синхронизация | `services/acronis/sync.py`: tenants → usages (+ числовые ID) → устройства и агенты → хранилища по клиентам (токен клиента, 4 параллельно) → алерты. Полный проход ~70 с |
| Расписание | `tasks/acronis_tasks.py`: `acronis_tick` каждую минуту. Полная синхронизация раз в `options.sync_minutes` (по умолч. 60), алерты раз в `options.alerts_minutes` (10). Блокировка в Redis. Журнал запросов чистится через 14 дней. `acronis_sync_now` — кнопка «סנכרון עכשיו» |
| Живые запросы | Только точки восстановления устройства: `GET /api/vault_manager/v1/archives/{id}/backups` токеном клиента, по кнопке |
| API портала | `routers/acronis_data.py`: `/acronis/overview`, `/customers`, `/customers/{uuid}`, `/devices`, `/devices/{id}`, `/devices/{id}/recovery-points`, `/archives`, `/alerts`, `/alerts/{id}`, `/sync/status`, `POST /sync`, `PUT /sync/options`, `/reports/catalog`, `POST /reports/run`, `POST /reports/export?fmt=xlsx|csv`, `/reports/templates` (CRUD — шаблоны портала, не Acronis) |
| Отчёты | `services/acronis/reports.py`. Уровни: устройство, архив, клиент. Каталог колонок `COLUMNS`. Фильтры: клиенты, типы workload, статус, «без успешного бэкапа N дней», онлайн, план, ОС, наличие плана, вид хранилища, размер, шифрование, поиск. Сортировка, группировка по клиенту, итоги. Excel (RTL, раскраска по статусу, автофильтр, итоговая строка) и CSV (BOM) |
| UI | `/acronis` — вкладки: סקירה, לקוחות (таблица → страница клиента `/acronis/customers/{uuid}` с переключателем: מכשירים, גיבויים, כספות ושימוש, התראות, פרטים), מכשירים (`?status=`), התראות, דוחות, חיבור והגדרות (синхронизация + подключение), חוקר API. Карточка устройства — `DeviceDrawer` |
| Права | `acronis.view` (данные), `acronis.reports` (чтение — формировать и выгружать, запись — сохранять шаблоны), `acronis.settings` |

**Тесты:**
- `tests/test_acronis.py`:
  - клиент только читает;
  - разбор времени с наносекундами и атрибутов;
  - отчёты трёх уровней с фильтрами, итогами и экспортом;
  - нашли два бага — потерю часового пояса и то, что порог «без бэкапа» отбрасывал архивы в отчёте по клиентам.
- `e2e/acronis.e2e.cjs`: 10 проверок, только чтение.

**Производительность:** список алертов не загружает `raw` (большой JSON) — `defer`. Было 16,6 с, стало 0,5 с.

## Следующие этапы (план)

1. Тренды: история статусов и объёма по дням (снимок после каждой синхронизации) и графики.
2. Отчёты по расписанию на e-mail (через системный SMTP) и отчёт по биллингу и потреблению за месяц.
3. Activities (последние ошибки задач), агенты (устаревшие версии), антивирус и EDR, если доступно роли клиента.
4. Связь клиентов Acronis с компаниями портала (вкладка в «תיק לקוח»).
