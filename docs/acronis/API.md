# Acronis Cyber Protect Cloud: справочник REST API (только чтение)

Собрано 2026-10-03 из официальных источников (список в §6):
- developer.acronis.com: Integration Guide и OpenAPI-спецификации каждого API (`/doc/<api>/<ver>/reference/openapi.json` и `llms.txt`);
- репозиторий `acronis/acronis-cyber-platform-python-examples`;
- документация партнёра Acronis Cyber Protect Cloud;
- блог Acronis.

Обозначения:
- **[подтверждено]** — есть в спецификации или руководстве;
- **[не подтверждено]** — не нашли в официальной документации, или документация противоречит сама себе. Такое нужно проверить на реальном аккаунте через «חוקר API».
- **НЕ ИСПОЛЬЗУЕМ — изменяет данные** — метод, который что-то создаёт или меняет в Acronis. Портал такие вызовы не делает (см. [README.md](README.md)).

> Правило портала: наружу уходят только `GET` и запрос токена `POST /api/2/idp/token`.
>
> **Обратите внимание:** `GET /api/2/search` — это обычный GET, он ничего не создаёт. А вот `POST /api/2/reports` (создание отчёта) — запись, его не используем.

---

## 1. Обзор

### 1.1 Архитектура Cyber Platform

Официально платформа описана пятью слоями [подтверждено]:
- **Products** — продукты и правила лицензирования;
- **CyberApps** — расширения от Acronis и сторонних вендоров;
- **System Core** — ядро платформы;
- **Management Platform** — общие сервисы с публичными API: задачи, события, алерты, workflow;
- **Infrastructure** — хранилища и вычислительные ресурсы в каждом дата-центре.

Каждый сервис — отдельное REST API со своим префиксом пути на одном и том же хосте дата-центра:

| API | Базовый путь (от URL дата-центра) | Версия |
|---|---|---|
| Account Management | `/api/2` | v2 |
| Alert Manager | `/api/alert_manager/v1` | v1 |
| Task Manager (задачи и активности) | `/api/task_manager/v2` | v2 |
| Resource Management | `/api/resource_management/v4` | v4 |
| Policy Management | `/api/policy_management/v4` | v4 |
| Agent Manager | `/api/agent_manager/v2` | v2 |
| Vault Manager (хранилища, архивы, бэкапы) | `/api/vault_manager/v1` | v1 |
| Event Manager | `/api/event_manager/v1` | v1 |
| Endpoint Detection and Response (EDR/MDR) | `/api/mdr/v1` | v1 |
| Disaster Recovery | `/api/dr/v2` | v2 |
| Pricelist | `/api/price_sync/v1` | v1 |
| Acronis PSA (Advanced Automation) | `/api/advanced-automation/v1` | v1 |
| File Sync & Share | `/fc/api/v1` | v1 |
| Workload Management (для CyberApps) | `/api/workload_management/v5` | v5 [в руководстве для коннекторов CyberApp; для обычного API-клиента не подтверждено] |

Пути и версии взяты из поля `servers` в OpenAPI-спецификациях. Пример сервера в спецификациях — `https://dev-cloud.acronis.com` (песочница для разработчиков).

**Account Management API v1 (`/api/1/...`) снят с поддержки**, переход на v2 нужно было завершить до 30.06.2023 [подтверждено, guide «API location»]. При этом официальные python-примеры и блог до сих пор вызывают `GET /api/1/groups/{id}`, чтобы сопоставить числовой ID тенанта с UUID. Работает ли этот вызов сейчас — [не подтверждено]. Как обойтись без него — в §5.6.

### 1.2 Дата-центры и базовый URL

- Каждый партнёр живёт в одном дата-центре (DC). Все API вызываются на хосте этого DC: `<datacenter_url>/api/...` [подтверждено].
- **Как узнать URL:** он показывается при создании API-клиента (Management Portal → Settings → API clients). Его нужно сохранить вместе с client_id и secret [подтверждено].
- Ещё один способ: после входа в `https://cloud.acronis.com` адрес в браузере меняется на адрес DC [подтверждено, документация].
- Примеры URL из официальной документации:
  - `https://eu2-cloud.acronis.com` (guide Account Management);
  - `https://eu2.acronis.cloud`, `https://eu8.acronis.cloud` (Integration Guide);
  - песочница `https://dev-cloud.acronis.com`.
- Старая схема имён — `<dc>-cloud.acronis.com`, например `au1-`, `eu-`, `eu2-`, `eu4-`, `eu5-`, `jp-`, `sg-`, `us-`, `us3-`, `us4-`, `us5-cloud.acronis.com` (по KB Acronis). Новые DC — `<dc>.acronis.cloud`. Полный актуальный список DC в документации для разработчиков не нашли [не подтверждено]. Берите URL из диалога API-клиента — это надёжно.
- У каждого DC свой сервер авторизации. Токен, выданный в одном DC, не годится для другого (так следует из процедуры; явной фразы в документации нет).

### 1.3 API-клиент

Как создать: Management Portal → **Settings → API clients → Create API client** → имя → Next. Портал покажет [подтверждено]:
- **Client ID** (UUID);
- **Secret** — показывается **один раз**. Восстановить его нельзя, только сбросить (reset);
- **Data center URL**.

Новый клиент создаётся в статусе Active.

Свойства (документация партнёра «Managing API clients») [подтверждено]:
- API-клиент — служебная учётная запись. Она даёт доступ **к тенанту, в котором его создал администратор, и ко всем его под-тенантам**.
- **Клиент наследует сервисные роли администратора, который его создал. Изменить эти роли потом нельзя.** Если потом изменить роли самого администратора или отключить его, на клиента это не повлияет.
- Сам secret не истекает. Срок жизни токенов — **2 часа**.
- Клиентом нельзя войти в Management Portal или консоли. 2FA для клиента не включается.
- Все действия API-клиентов пишутся в audit log портала.

**Бывают ли клиенты «только для чтения»?** Отдельного флага read-only у API-клиента нет. Read-only получается через роль создателя [подтверждено, Integration Guide «Access model»]:
- клиент наследует access policies пользователя, который его создал;
- есть роль **read-only administrator** (`readonly_admin`, в UI — «Read-only administrator»). Она «только видит тенанты и их данные»;
- для сервиса Cyber Protection есть роль `protection_ro_admin`.

**Рекомендация.** Создать в партнёрском тенанте отдельного пользователя только с ролями Read-only administrator и Protection read-only administrator, войти им и уже от него создать API-клиента. Тогда защиту обеспечивают обе стороны: и портал, и сама Acronis.

Покроют ли роли read-only все GET, которые нам нужны (например, Alert Manager, EDR, Vault Manager), — [не подтверждено]. Проверить на реальном аккаунте.

Список ролей пользователя (enum `userRole` в спецификации Account Management):
`root_admin, partner_admin, company_admin, unit_admin, readonly_admin, protection_admin, protection_ro_admin, restore_operator, backup_user, sync_share_admin, sync_share_user, sync_share_guest, pds_operator, pds_support, notary_admin, notary_user, hci_admin, …`

Режимы управления тенантом [подтверждено]:
- **Managed by MSP** — `ancestral_access=true`;
- **Self-service** — родительские администраторы не видят тенант. Его данные не попадут и в ответы API (поиск, агенты, алерты в «barrier mode»).

---

## 2. Аутентификация и общие соглашения

### 2.1 OAuth2 client credentials

```
POST {DC}/api/2/idp/token
Authorization: Basic base64(client_id:client_secret)
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
```

Ответ 200 [подтверждено, спецификация `POST /idp/token`]:

```json
{"access_token":"<JWT>","token_type":"bearer","expires_in":600,"expires_on":1562910964,"id_token":"<JWT>"}
```

- `expires_on` — Unix-время истечения (в секундах). `expires_in` — сколько секунд осталось. Ориентируйтесь на `expires_on`.
- **Срок жизни — 2 часа** («For security reasons, the token expiration time is set to two hours») [подтверждено]. Python-примеры Acronis перевыпускают токен, когда до истечения меньше 900 с. Советуем так же: обновлять за 10–15 минут до конца.
- Каждый запрос: `Authorization: Bearer <access_token>`.
- Вместо Basic-заголовка можно передать `client_id`/`client_secret` в теле, если клиент создан с `token_endpoint_auth_method=client_secret_post`. Клиенты из портала — `client_secret_basic`.
- Параметр `scope` для client_credentials необязателен.
- Ошибки токена: `400/401/403` с телом `{"error": "invalid_request|access_denied|…", "error_description": "…"}`.
- Устаревший путь `{DC}/bc/idp/token` встречается в руководстве для коннекторов CyberApp и в блоге. Для API-клиента используйте `/api/2/idp/token`.
- Discovery-документ: `GET {DC}/api/2/.well-known/openid-configuration` (есть в спецификации). Ответ выглядит как обычный OIDC discovery — по самой спецификации это [не подтверждено].

### 2.2 Токен на конкретный тенант (tenant-scoped)

Некоторые API работают только в контексте одного клиента. Например, Disaster Recovery: «works in the scope of a specific customer tenant» [подтверждено]. Для таких вызовов базовый токен обменивают на токен с ограниченным scope (RFC 7523, jwt-bearer):

```
POST {DC}/api/2/idp/token
Authorization: Bearer <базовый access_token>
Content-Type: application/x-www-form-urlencoded

grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer
&assertion=<базовый access_token>
&scope=urn:acronis.com:tenant-id:<UUID тенанта-клиента>
```

Источник: guide Disaster Recovery «Before you start» и пример `authorization/issue_access_customer_scoped_token_for_bc.py` [подтверждено].

- Ответ такой же, как в §2.1. Срок жизни — как у базового токена (блог: «Token lifetime matches base token»).
- Запрос токена ничего не меняет в Acronis. Он разрешён правилом портала («GET + запрос токена»).
- Если scope запрошен шире, чем у исходного токена: `403 access_denied` («Requested scope is not a subset of previously issued token's scope») [подтверждено].
- Шаблон `scope` в спецификации (`^[\w_]+(\s+[\w_]+)*$`) формально не допускает двоеточий. Но официальные примеры передают именно `urn:acronis.com:tenant-id:<uuid>`. Доверяем примерам.

### 2.3 Доступ к дочерним тенантам

- Базовый токен партнёра уже видит всё поддерево, кроме тенантов в режиме self-service.
- Большинство GET-методов принимают фильтр тенанта: `tenant_id`, `tenant`, `customer_id`, `subtree_root_id` (подробно по каждому API — в §3).
- Agent Manager: если `tenant_id` не передан, сервер берёт заголовок `X-Apigw-Tenant-Id`, а если нет и его — тенанты из scope токена [подтверждено, описание параметра]. Заголовок `X-Apigw-Tenant-Id` упомянут только здесь. Принимают ли его другие API — [не подтверждено].
- Токен на конкретный тенант (§2.2) нужен для DR. Для EDR он удобен: на партнёрском токене обязателен `customer_id`. Если какой-то API на партнёрском токене отдаёт пусто или 403, следующий шаг — токен на тенант клиента.

### 2.4 Отзыв токена

`POST /api/2/idp/revoke_token` (RFC 7009). Тело: `token`, `token_type_hint=access_token|refresh_token`; аутентификация через Basic [подтверждено].
- Отзыв меняет только состояние нашего же токена, данных клиентов не трогает. Но в текущей схеме портала разрешены только GET и `/idp/token`, поэтому отзыв не используем: токены и так живут 2 часа.

`POST /api/2/idp/introspect_token` — проверка токена. Нам не нужна.

### 2.5 Ограничение частоты запросов (rate limits)

- Общих лимитов и заголовков `X-RateLimit-*` в документации нет [не подтверждено].
- Код **429** описан явно только в трёх API:
  - **EDR** (`/api/mdr/v1`): «Results quota exceeded» / «Too many requests from the same IP». У `GET /incidents` квота считается по объёму результата;
  - **Disaster Recovery**: «service is overloaded and you must wait before the next request»;
  - **Event Manager** (`GET /events`): 429 с заголовком **`Retry-After`** — либо мы не лидер-потребитель, либо превышена частота.
- Для `50x` руководство советует: «повторить запрос дважды с интервалом 1–2 секунды» [подтверждено].
- **Политика портала:**
  - на 429 и 503 соблюдать `Retry-After`, если он есть; иначе — экспоненциальная пауза от 2 с;
  - не больше 2–4 одновременных запросов к одному DC;
  - не дёргать API из пользовательских запросов: всё через кэш и Celery (§5).

### 2.6 Постраничная выдача

Общий механизм — курсоры (Integration Guide «Pagination») [подтверждено]:
- параметр `limit` задаёт размер страницы. В ответе приходит `{"items":[…], "paging":{"cursors":{"after":"…","before":"…"}}}`;
- следующая страница: `?limit=N&after=<курсор>`, предыдущая: `?before=<курсор>`. Курсор нужно URL-кодировать (`--data-urlencode`);
- **курсор хранит все фильтры и сортировку.** Документация многих API требует передавать с ним только `limit`;
- когда `after` в ответе нет — это последняя страница. Некоторые API умеют листать только вперёд.

Особенности по API:

| API | Параметры | Где курсор / итог в ответе | Лимиты |
|---|---|---|---|
| Account Mgmt `GET /tenants`, `/users`, `/tenants/offering_items` | `limit`, `after` | `paging.cursors.after`, `timestamp` | `limit` по умолчанию: tenants и offering_items — 5000, users — 2000 |
| Account Mgmt `GET /tenants/{id}/children` | `after` (+`order`) | см. ответ | — |
| Alert Manager `GET /alerts` | `limit` (+`after`/`before` в официальном примере) | `paging.cursors.{after,before}` | в спецификации параметров `after`/`before` нет, но официальный пример `alerts_pagination.py` их передаёт [работает по примеру; формально не подтверждено] |
| Task Manager `GET /tasks`, `/activities` | `limit`, `after` (вместе с `after` — только `limit`) | в схеме `cursors` лежит на верхнем уровне, а пример читает `paging.cursors` [противоречие — поддерживать оба варианта] | — |
| Resource/Policy Mgmt v4 | `limit`, `after`, `before` | `paging.cursors.{after,before,total}` | — |
| Agent Manager `GET /agents` | `limit`, `after`, `before` (вместе с курсором — только `limit`) | `paging` | без `limit` или с `limit=0` возвращает **всех** агентов |
| Vault Manager | `limit` (≤1000, по умолч. 100), `offset`, `after`, `before`, `count=true` | `paging.cursors`, `paging.total_count` | — |
| EDR `GET /incidents` | `limit` (1–1000, по умолч. 100), `cursor` | `cursor` на верхнем уровне. Нет поля — нет и следующей страницы | остальные фильтры между страницами менять нельзя |
| DR `GET /servers`, `/sites` | `limit` (1–50, по умолч. 10), `after`, `before` | `paging.{count,total,cursors}` | `limit` и курсор взаимоисключающие; при курсоре остальные параметры игнорируются |
| Event Manager `GET /events` | `offset`, `limit` (по умолч. 100), `timeout` (long poll, по умолч. `PT30S`) | `offset` для следующего запроса | — |

### 2.7 Формат ошибок

Account Management [подтверждено, guide «Status and error codes»]:

```json
{"error":{"code":1006,"message":"…","details":{…},"context":{…},"domain":"PlatformAccountServer"}}
```

Основные коды: `1000` — внутренняя ошибка, `1002` — Access denied, `1005` — Tenant not found, `1018` — The user is disabled и т. д.

Остальные сервисы (Alert/Task/Vault/Resource/Policy) используют общий объект `Error`/`domainError` [подтверждено, схемы]:

```json
{"domain":"PolicyManager|VaultManager|Licensing|Access|…","code":"…","reason":"(устар.)","context":{…},"kbLink":{…},"debug":{…}}
```

Иногда он обёрнут в `{"error": {…}}`.

HTTP-коды [подтверждено]:

| Код | Значение |
|---|---|
| `400` | ошибка в запросе |
| `401` | токен истёк или неверен |
| `403` | нет прав или чужой тенант |
| `404` | — |
| `405` | метод не поддерживается |
| `409` | конфликт |
| `415` | неверный Content-Type |
| `414` | Alert Manager `/status`: слишком много значений scope |
| `429` | см. §2.5 |
| `50x` | сбой сервиса, повторить |

### 2.8 Синтаксис фильтров

У каждого API свой синтаксис операторов:
- **Alert Manager:**
  - `severity=eq(warning)`, `or(warning,critical)`, `ge(warning)`;
  - время — **Unix-метка в наносекундах**: `updated_at=gt(1696300000000000000)`;
  - несколько значений — повтором параметра (`type=A&type=B`) или через `or(A,B)`.
- **Task Manager:** время задаётся как `completedAt=gt(2020-04-22T11:00:00Z)`. Формат даты — RFC3339, RFC1123, RFC850, ANSI, Unix-секунды или Unix-наносекунды с суффиксом `ns` [подтверждено]. Для имён — `like(value)`.
- **Resource/Policy:**
  - несколько типов — `type=or(resource.machine,resource.mssql_server)`;
  - сортировка — `order=desc(updated_at)`;
  - `search` — SQL-подобные выражения динамических групп.
- **Vault Manager:** время — RFC3339 с операторами `lt`/`gt`/… Сортировка — `order=asc(created)` / `desc(...)`.
- **EDR:** `created_at=range(from,to)` или `ge(from)`. Для клиентов — `customer_id=descendants(<partner_uuid>)` или `direct_children(<uuid>)`.
- **Account Management:** UUID-ы через запятую в одном параметре (`uuids=a,b,c`, максимум 100). `updated_since` — RFC3339 UTC.

---

## 3. API по семействам

Принятое ниже обозначение «Запись» = **НЕ ИСПОЛЬЗУЕМ — изменяет данные**.

### 3.1 Account Management API (`/api/2`)

Отвечает за тенанты (иерархию), пользователей, API-клиентов, сервисы (applications), offering items (лицензии и квоты), usage (потребление), цены, инфраструктуру и хранилища, поиск, usage-отчёты, брендинг и MFA.

Scopes, полезные для понимания ролей: `account-server::readonly_admin`, `tenant_viewer`, `accounts::usage_reporter`, `backup::protection_admin` и др.

#### Модель тенантов

`kind` ∈ `root | partner | folder | customer | unit` [подтверждено]:
- **partner** — сервис-провайдер или дистрибьютор;
- **folder** — логическая группа под-партнёров и клиентов внутри партнёра;
- **customer** — конечная организация;
- **unit** — подразделение внутри клиента. Personal tenant (личный тенант пользователя) — тоже `unit` с заполненным `owner_id`.

#### Основные GET

| Метод и путь | Назначение | Ключевые параметры |
|---|---|---|
| `GET /clients/{client_id}` | наш API-клиент; **`tenant_id` = корневой тенант доступа** | — |
| `GET /clients` | пакет клиентов | `uuids`, `origin_id`, `allow_deleted` |
| `GET /tenants/{tenant_id}` | один тенант | `embed_path`, `allow_deleted` |
| `GET /tenants` | пакет тенантов. **Главный метод навигации** | `uuids` (≤100) **или** `parent_id` **или** `subtree_root_id` (всё поддерево по уровням); `updated_since`, `limit` (5000), `after`, `lod=stamps\|basic\|full`, `with_contacts`, `expand_offering_items`, `include_relative_path`, `allow_deleted` |
| `GET /tenants/{tenant_id}/children` | UUID-ы прямых детей | `order=as_is\|name\|status\|usage.<name>`, `-` для обратного порядка; `allow_deleted`, `after` |
| `GET /tenants/{tenant_id}/users` | UUID-ы пользователей тенанта | `include_grand_children`, `include_hidden`, `order`, `allow_deleted` |
| `GET /users` | пакет пользователей | `uuids` / `subtree_root_tenant_id` / `tenant_id`+`external_ids`; `updated_since`, `limit` (2000), `after`, `lod`, `with_access_policies`, `allow_deleted` |
| `GET /users/{user_id}` | пользователь | `allow_deleted` |
| `GET /users/{user_id}/access_policies` | роли пользователя | `includeUserGroupPolicies` |
| `GET /users/me` | текущий пользователь. Для API-клиента смысла нет [не подтверждено] | — |
| `GET /applications`, `GET /applications/{id}` | сервисы платформы (Backup/Cyber Protection, File Sync & Share, Notary, Physical Data Shipping, Management Portal, …) и их usage-имена | — |
| `GET /tenants/{tenant_id}/applications` | UUID-ы сервисов, включённых у тенанта | `for_ui` |
| `GET /tenants/applications?tenants=a,b` | то же пакетом | `tenants` (обяз.) |
| `GET /applications/{app_id}/settings/tenants/{tenant_id}/{setting_name}` | настройка сервиса у тенанта (`own`/`effective`) | — |
| `GET /tenants/{tenant_id}/offering_items` | offering items тенанта: что включено, квоты | `edition` (по умолч. `standard`, `*` — все), `usage_names`, `type=count\|feature\|infra`, `status=0\|1`, `infra_uuid`, `available_only`, `for_ui`, `include_secondary` |
| `GET /tenants/offering_items?subtree_root_tenant_id=` | offering items по всему поддереву | `usage_names`, `editions`, `offering_items`, `updated_since`, `limit` (5000), `after`, `allow_deleted` |
| `GET /tenants/{tenant_id}/offering_items/available_for_child` | что можно включить ребёнку | `kind`, `edition` |
| `GET /tenants/{tenant_id}/usages` | текущее потребление тенанта | `usage_names`, `editions` |
| `GET /tenants/usages?tenants=a,b` | потребление пакетом | `tenants` (обяз.), `usage_names`, `editions` |
| `GET /tenants/{tenant_id}/pricing` | режим цен: `mode=trial\|production\|suspended`, `currency`, `production_start_date` | — |
| `GET /tenants/{tenant_id}/offering_items/pricing` | цены offering items (`name`, `price`, `infra_id`, `application_id`) | — |
| `GET /tenants/{tenant_id}/edition?target_edition=&application_id=` | **только проверка**: можно ли сменить редакцию. Сама смена — `PUT` | обязательны оба параметра |
| `GET /tenants/{tenant_id}/locations` | UUID-ы локаций инфраструктуры | — |
| `GET /locations?uuids=`, `GET /locations/{id}`, `GET /locations/{id}/infra` | локации и их инфраструктура | — |
| `GET /infra?uuids=`, `GET /infra/{id}` | компоненты хранилищ: `name`, `url`, `capabilities` (`backup`, `disaster_recovery`, `files_cloud`, `vcd`), `backend_type`, `platform_owned`, `readonly` | — |
| `GET /search?tenant=<uuid>&text=<≥3 символа>` | поиск тенантов и пользователей в поддереве | `limit` 1–300 (по умолч. 10), `allow_deleted` |
| `GET /tenants/{tenant_id}/reports` | UUID-ы настроенных usage-отчётов | — |
| `GET /reports/{report_id}` | настройка отчёта | — |
| `GET /reports/{report_id}/stored` | готовые файлы отчёта | — |
| `GET /reports/{report_id}/stored/{stored_report_id}` | скачать файл (`application/octet-stream`) | — |
| `GET /tenants/{tenant_id}/brand` | брендинг | `effective` |
| `GET /tenants/{tenant_id}/mfa/status` | MFA тенанта: `mfa_status`, `users`, `users_with_totp_enabled` | — |
| `GET /tenants/{tenant_id}/registration_tokens`, `GET /registration_tokens` | токены регистрации агентов. **Секреты — не показывать на портале** | — |

Поиск в `GET /search` идёт по полям [подтверждено]:
- у тенантов — `name`, `customer_id`, `firstname`/`lastname`/`email` контакта;
- у пользователей — `login`, имя, фамилия, email.

#### Поля тенанта (`GET /tenants/{id}`, `lod=full`)

- `id` — UUID; `version`;
- `name`, `kind`, `parent_id` — у root `parent_id == id`;
- `enabled`, `has_children`;
- `customer_type`: `default | enterprise | consumer | small_office | ti_unified`;
- `customer_id` — внешний ID для отчётов;
- `internal_tag`, `language`;
- `owner_id` — не null у personal tenant;
- `ancestral_access` — режим управления (§1.3);
- `brand_id` — v1, `brand_uuid`, `brand_enabled`;
- `mfa_status`: `disabled | forcibly_disabled | setup_required | enabled`;
- `pricing_mode`: `trial | production | suspended`;
- `production_start_date`;
- `contact` — объект с полями `email`, `phone`, `address1`, `city`, `country`, `firstname`, `lastname`, `types[legal|primary|billing|technical|management]`, `aan`, …;
- `contacts[]` — при `with_contacts=true`;
- `update_lock`, `barrier`;
- `external_operation_status`: `no_operation | deleting | recovering`;
- `created_at`, `updated_at`, `deleted_at`.

#### Поля пользователя

- `id`, `tenant_id`, `login`, `activated`, `enabled`;
- `contact` — `email`, имя, телефон;
- `language`;
- `mfa_status`, `session_mfa_status`;
- `personal_tenant_id`, `external_id`, `idp_id`;
- **`notifications[]`** — подписки на e-mail уведомления. Значения: `maintenance`, `quota`, `reports`, `backup_error`, `backup_warning`, `backup_info`, `backup_daily_report`, `backup_critical`, `device_control_warning`, `certificate_management_error|warning|info`;
- `business_types`;
- `access_policies[]` — при `with_access_policies`. Каждая запись: `role_id`, `tenant_id`, `trustee_id`, `resource_namespace`;
- `created_at`, `updated_at`, `deleted_at`.

#### Поля offering item

- `name` — с префиксом редакции, например `pw_base_workstations`, `pg_base_storage`;
- `usage_name`, `edition`, `application_id`;
- `type` = `count | feature | infra`;
- `status` — `1` включён;
- `locked`;
- `measurement_unit` = `bytes | quantity | n/a`. Байты двоичные: 1 GB = 1024³;
- `quota{value` (мягкая), `overage` (жёсткая), `version}`;
- `infra_id` — для `infra`;
- `updated_at`, `deleted_at`.

Префиксы редакций [подтверждено]:
- `pck_per_gigabyte` → `pg_base_`;
- `pck_per_workload` → `pw_base_`;
- устаревшие: `standard`, `advanced` (`adv_`), `disaster_recovery` (`dre_`), `cyber_protect_*` (`p_…`), `per_workload` (`pw_…`), `per_gigabyte` (`pg_`).

#### Поля usage

- `tenant_uuid`;
- `tenant_id` — **числовой ID v1**;
- `application_id`, `edition`;
- `name` — с префиксом, `usage_name` — без;
- `type`, `measurement_unit`;
- `value` — текущее значение, `absolute_value` — накопленное;
- `range_start` — начало периода сбора, по умолчанию 1-е число месяца;
- `offering_item{quota,status}`;
- `infra_id`.

**Данные usage обновляются в среднем раз в 5–6 часов. Для биллинга документация велит брать отчёты, а не `/usages`** [подтверждено].

#### Usage-отчёты

Как устроены отчёты [подтверждено]:

| Что | Значения |
|---|---|
| Виды (`kind`) | `usage_daily`, `usage_summary`, `usage_current` — текущее на предыдущий день, `usage_breakdown` |
| Уровни (`level`) | `direct_partners`, `all_partners`, `all_customers`, `accounts` |
| Форматы | `csv`, `html`, `json_v1`, `csv_v2_0`, `json_v2_0` |
| Расписание | `once` или `monthly` — в 23:59:59 UTC 1-го числа, письмо уходит 2-го администраторам с подпиской `reports` |
| `result_action` | `save` или `send` |

Хранилище в отчётах измеряется в GiB.

Что можно на портале:
- **Только чтение уже настроенных отчётов:** `GET /tenants/{id}/reports` → `GET /reports/{id}` → `GET /reports/{id}/stored` → `GET /reports/{id}/stored/{sid}`.
- У сохранённого файла есть поля `id`, `report_format`, `size`, `status` (`saved` = готово), `created_at`.
- `json_v2_0` содержит `params{kind, gen_date, begin_date, end_date, group_id (v1 ID), name, report_level, report_type}` и `tenants[]` с полями `application`, `infra`, `quota`, `usage`, `pricing`, `sku`, `tenant`, `date`, `is_range`.
- Попадают ли в `/tenants/{id}/reports` отчёты, настроенные в UI портала («Reports → Usage»), — [не подтверждено].
- **Создать отчёт (`POST /reports`)** — с 2026-10-07 разрешено владельцем, только разовый отчёт потребления с `result_action: save` (`AcronisClient.create_usage_report`, docs/acronis/BILLING.md). Тело запроса: `{parameters: {kind, tenant_id, level, period: {start, end}, formats, show_skus, hide_zero_usage}, schedule: {type: once}, result_action: save}`. Готовый файл появляется в `/reports/{id}/stored` за секунды. Отчёт «Summary for period» содержит SKU каждой метрики.

#### Запись — НЕ ИСПОЛЬЗУЕМ

| Область | Методы |
|---|---|
| Клиенты | `POST /clients`, `PUT/DELETE /clients/{id}` |
| Тенанты | `POST /tenants`, `PUT/DELETE /tenants/{id}`, `POST /tenants/{id}/restore` |
| Пользователи | `POST /users`, `PUT/DELETE /users/{id}`, `PUT /users/{id}/access_policies`, `POST /users/{id}/password`, `POST /users/{id}/send-activation-email`, `POST /users/{id}/restore`, `PUT /users/{id}/mfa/status`, `POST /users/check_password` |
| Сервисы и лицензии | `POST/DELETE /applications/{id}/bindings/tenants/{tid}`, `PUT/DELETE …/settings/…`, `PUT /tenants/{id}/offering_items`, `PUT …/offering_items/pricing`, `PUT /tenants/{id}/pricing`, `PUT /tenants/{id}/edition`, `PUT /tenants/usages` |
| Отчёты | `PUT/DELETE /reports/{id}`; `POST /reports` — только разовый отчёт потребления с сохранением (исключение, 2026-10-07) |
| Инфраструктура | `POST/PUT/DELETE /infra…`, `/locations…` |
| Брендинг и прочее | `POST/PUT/DELETE /tenants/{id}/brand…`, `PUT /tenants/{id}/mfa/status`, `PUT /tenants/{id}/default_idp` |
| Токены регистрации | `POST /registration_tokens`, `POST /tenants/{id}/registration_tokens`, `DELETE /registration_tokens/{id}` |
| Авторизация пользователей | `POST /idp/ott`, `POST /idp/ott/login`, `/idp/device_authorization*` |

### 3.2 Alert Manager API (`/api/alert_manager/v1`)

Алерты (уведомления) всех сервисов: бэкап, DR, мониторинг, защита, e-mail security, CyberApps.

Scopes: `urn:acronis.com::alert_manager::viewer` и `::admin`.

| Метод и путь | Назначение |
|---|---|
| `GET /alerts` | список алертов с фильтрами |
| `GET /alerts/{id}` | один алерт (`show_deleted`) |
| `GET /types` | зарегистрированные типы. **`os_type` обязателен** (`ios\|linux\|macos\|windows`, можно повторять); ещё `category`, `order=id\|severity\|category` с `asc`/`desc` |
| `GET /types/{id}` | тип алерта |
| `GET /categories` | категории (`include_disabled`) |
| `GET /count` | счётчики «живых» алертов: `embed_tenants`, `embed_types`, `embed_severities`, `embed_categories`. `embed_categories` нельзя сочетать с `embed_types` и `embed_severities` |
| `GET /stats` | `{count, modifiedAt}` — число активных алертов и время последнего изменения. **Дешёвый способ понять, есть ли что-то новое** |
| `GET /status?scope_key=<ключ>&scope_value=…` | последний самый критичный алерт по группам. Например, `scope_key=resourceId` — статус каждого устройства |
| `GET /resource_status?id=…&embed_alert=true` | самая высокая тяжесть по ресурсам. Ресурс без активных алертов считается `ok` |
| `GET /customer_alerts_count` | число алертов по клиентам: `customer_id`, `customer_name`, `parents[]` — имена родителей, `alerts_count`. Клиенты без алертов не возвращаются; «extended barrier mode» по умолчанию |
| `GET /customer_alerts?customer_id=…` | алерты сгруппированно по клиентам. `customer_id` обязателен |

Фильтры `GET /alerts`. Почти все они есть и у `/customer_alerts*`:
- `limit`;
- `skip` — исключить ID; `id`;
- `query` — подстрока в `planName`/`resourceName`;
- `severity` — с операторами;
- `show_deleted`, `show_deleted_only` — закрытые (dismissed) алерты;
- `source`, `source_time_stamp`;
- `type` (массив), `category` (массив);
- `created_at`, `updated_at`, `deleted_at` — **Unix-время в наносекундах** с операторами `eq|lt|gt|le|ge`. `updated_at` — время создания или закрытия алерта;
- `planId`, `resourceId`, `planName`, `resourceName` — точное совпадение, `eq()`, `or()`; без оператора для имён — подстрока;
- `tenant` (массив) — фильтр по тенанту. Руководство для коннекторов показывает UUID и `or(uuid1,uuid2)`. Старые примеры содержат числовой `tenant.id`. Какой формат ID принимается — проверить на аккаунте [не подтверждено];
- `order` — поле (`created_at`, `type`, `severity`, `source`, `updated_at`, `deleted_at`, `category`, `planId`, `planName`, `resourceId`, `resourceName`, …) плюс `asc`/`desc`. Точный синтаксис, видимо, `order=desc(created_at)` [не подтверждено].

Объект алерта:
- `id` — UUID;
- `type` — например `BackupFailed`, `NoBackupForXDays`, `BackupDidNotStart`, `BackupStatusUnknown`, `OfferingItemIsNotSufficient`, `DrInternetTrafficUnblocked`, `MaliciousUrlBlocked`. У CyberApps — CTI-имена `cti.a.p.am.alert.v1.0~…`;
- `category` — например `Backup`, `Disaster recovery`, `Monitoring`, `Protection` или CTI;
- `severity` = `ok | information | warning | error | critical`;
- `details` — зависит от типа: `planName`, `planId`, `resourceId`, `resourceName`, `errorMessage`, `activityId`, `daysPassed`, `title`, `description`, `fields`, …;
- `createdAt` — время у источника, `receivedAt` — время на сервере;
- `updatedAt` — время активации или закрытия; `deletedAt` — время закрытия;
- `tenant{id` — числовой, `uuid` — в новых ответах, `locator` — путь вида `/1/281/282/286/`};
- `_source`, `_sourceTimeStamp`, `affinity`;
- `falsePositive`.

Объект типа (`GET /types/{id}`):
- `id`, `severity` по умолчанию, `enabled`, `category`;
- `contextKeys`, `searchableDetails`, `supportedOS`;
- `notificationType`, `notificationExtraRecipients` (`SIBLINGS`, `DIRECT_PARENT`, `ALL_PARENTS`) — кому уходит e-mail;
- `cti_name`, `alias`.

Запись — **НЕ ИСПОЛЬЗУЕМ**:
- `POST /alerts` — создать алерт;
- `DELETE /alerts` и `DELETE /alerts/{id}` — **dismiss**, то есть закрыть алерт в Acronis;
- `PATCH /alerts/{id}/false_positive`;
- `POST /types`, `DELETE /types/{id}`.

Отметки «просмотрено» и «закрыто» портал хранит только у себя.

### 3.3 Task Manager API: задачи и активности (`/api/task_manager/v2`)

**Задача (task)** — единица работы для агента или облака. **Активность (activity)** — действие для цели пользователя: бэкап, восстановление, экспорт. Задача порождает одну или несколько активностей, а они могут поднять алерты (блог Acronis).

Scopes: `urn:acronis.com::task_manager::viewer` и др. Все эндпоинты — GET:

| Метод и путь | Фильтры |
|---|---|
| `GET /tasks` | `lod=tiny\|short\|long\|full\|debug\|count`; `limit`+`after`; `order=asc(field)\|desc(field)`, где field — `id`, `uuid`, `type`, `priority`, `startedByUser`, `state`, `enqueuedAt`, `assignedAt`, `startedAt`, `updatedAt`, `completedAt`; `id`, `uuid`, `type`, `queue`, `priority`, `startedBy` (`like()`), `policyId`, `policyName`, `policyType`, `resourceId`, `resourceName`, `resourceType`, `workflowId`, `state`, `resultCode`, `enqueuedAt`, `assignedAt`, `startedAt`, `updatedAt`, `completedAt` — время одной записью с оператором; `tag`, `affinityAgentId`, `affinityClusterId`, `executorId`, `allow_deleted` |
| `GET /tasks/{task-id}` | `lod`, `allow_deleted` |
| `GET /activities` | как у задач, плюс `taskId`, `parentActivityId`, `createdAt`, `sustainable` |
| `GET /activities/{activity-id}` | `lod`, `allow_deleted` |

- `state` = `enqueued | assigned | started | paused | completed`.
- `resultCode` = `ok | error | warning | cancelled | abandoned | timedout`.
- `priority` = `low | belowNormal | normal | aboveNormal | high`.

Поля задачи и активности:
- `id` — **int64, надёжнее брать `idString`**, `uuid`;
- `type` — для старых задач это GUID, у M365/Google — `UserMailboxBackup`, `SPBackup`, `ODBackup`, `GSBackupGMail`, … ;
- `state`, `result{code, error{domain,code,…}, warnings[], payload}`;
- `progress{current,total,bytesProcessed,processingSpeed,leftTime,bytesSaved}`;
- `tenant{id` — числовой, `uuid`, `name`, `locator}`;
- `resource{id,name,type}`, `policy{id,name,type}`;
- `startedByUser`, `context` — в старых задачах `title`;
- `enqueuedAt`, `startedAt`, `updatedAt`, `completedAt` — RFC3339 с наносекундами;
- `queue`, `priority`, `cancellable`, `blockers[]`, `tags[]`, `workflowId`, `executor`;
- у активности ещё `taskId`, `parentActivityId`.

Фильтра по тенанту в спецификации **нет**. Область видимости задаёт токен, поэтому для одного клиента берите токен на этот тенант (§2.2). Можно и фильтровать по `tenant.uuid` у себя после выборки [вывод из спецификации].

Записи в публичной спецификации нет. Упомянутый в описании `PUT /activities/{id}/started` — служебный, не используем.

### 3.4 Resource Management API (`/api/resource_management/v4`)

Ресурсы (workloads): машины, ВМ, БД, почтовые ящики, сайты, группы — и **агрегированный статус защиты**.

Scopes: `urn:acronis.com::resource_management::read`.

| Метод и путь | Назначение |
|---|---|
| `GET /resources` | список ресурсов |
| `GET /resources/count` | число ресурсов (те же фильтры) |
| `GET /resources/{id или external_id}` | один ресурс (`include_attributes`, `links_and_issues=embed_brief\|embed_detailed`) |
| `GET /resources/{id}/attributes` | атрибуты ресурса |
| `GET /resource_statuses` | **статус защиты**: ресурс, агрегированный статус, политики с последним и следующим запуском |

Общие фильтры:
- `tenant_id` — **ID или UUID**, до 100;
- `agent_id`, `parent_id`, `has_member_id`, `resource_id` — до 100;
- `type` — до 10, например `resource.machine`, `resource.virtual_machine.mshyperv`, `resource.mssql_server`; несколько — через `or(...)`;
- `search` — SQL-подобный синтаксис динамических групп;
- `include_deleted`, `include_attributes` / `include_attribute_namespaces`, `updated_at`, `is_group`;
- `applied_only`, `not_applied_only`, `applied_to_policy_id`, `applicable_to_policy_id`, `allowed_actions`;
- `limit`/`after`/`before`;
- у `resource_statuses` ещё `selection_id` и `order=asc(updated_at)|is_group`.

Поля ресурса:
- `id` — UUID; `external_id` — например `<uuid>@<числовой tenant_id>`;
- `name`, `user_defined_name`, `type`;
- `cti` — новый тип workload, `cti.a.p.wm.workload.v1.0~…`;
- `tenant_id` — **числовой** в облаке;
- `agent_id`, `parent_group_ids[]`, `is_static`, `group_condition`, `tag`;
- `attributes[]` — пространства имён с `kvs`;
- `aggregate_id`, `aggregation_status`;
- `_issues[]`, `_links[]`;
- `created_at`, `updated_at`, `deleted_at`.

Поля `resource_statuses.items[]`:
- `context` — объект ресурса;
- `aggregate.status` ∈ `warning | error | critical | no_policies_applied | scheduled | interaction_required | running | cancelling | idle`. В примере руководства встречается ещё `not_protected` — значит, перечень неполный;
- `aggregate.names` — имена планов защиты;
- `aggregate.running{state, progress, activities, blockers}`;
- `policies[]` — по каждому модулю плана:
  - `type`, например `policy.backup.machine`, `policy.security.antimalware_protection`, `policy.security.patch_management`, `policy.security.vulnerability_assessment`;
  - время: в схеме `last_run_time`, `last_success_run_time`, `next_run_time`, `next_enable_time`. В примерах руководства — `last_run` и `last_success_run`, в блоге — `next_run` [противоречие: читать оба варианта];
  - `run_events`, `enable_events`;
- `licensing{current_offering_item, previous_offering_item}`;
- `paging.cursors.total`.

**#CyberFit score** — `GET /resource_statuses?type=resource.machine&include_attributes=true`. Score лежит в атрибутах. Точное пространство имён и ключ — [не подтверждено], посмотреть на аккаунте.

Запись — **НЕ ИСПОЛЬЗУЕМ**: `POST /resources`, `POST /resources/batch`, `DELETE /resources`.

### 3.5 Policy Management API (`/api/policy_management/v4`)

Планы защиты (композитные политики), их привязка к ресурсам (applications) и статусы.

| Метод и путь | Назначение и ключевые параметры |
|---|---|
| `GET /policies` | планы и политики: `tenant_id` (ID или UUID), `types`, `enabled`, `policy_id`, `parent_ids` (пустое значение — только корневые = планы), `search`, `applicable_to_context_id`, `os_type`, `include_settings`, `include_applied_context`, `templates_only`/`include_templates`, `include_temporaries`, `favorite`, `default`, `limit`/`after`/`before` |
| `GET /policies/{policy_id}` | `full_composite`, `include_settings`, `include_applied_context`, `links_and_issues` |
| `GET /applications` | привязки план↔ресурс со статусами: `tenant_id`, `agent_id`, `context_id` (ресурс), `policy_id`, `policy_type`, `context_type`, `deployment_state` (`deploying\|deployed\|error\|not_available`), `execution_state` (`running\|idle\|cancelling\|interaction_required`), `status` (как `ExecutionStatus` в §3.4), `issue_types`, `enabled_only`, `direct_only`, `include_deployment_errors`, `include_running_blockers`, `include_status_events`, `include_validation_issues`, `include_deleted`, `limit`/`after`/`before` |
| `GET /applications/issues/statistics` | число привязок по типам проблем (`policy_id` до 30, `context_id` до 10) |
| `GET /policy_statuses` | статусы по планам: `context_id`, `tenant_id`, `status`, `policy_type`, `policy_id`, `parent_id`, `join_not_applied` (по умолч. true), `include_aggregate_status`, `order`, `created_at`, `updated_at`, пагинация |
| `GET /drafts/{draft_id}` | черновик. Для нас бесполезен |

Типы политик, по разделам руководства «Protection policy settings»:
- `policy.protection.total` — корень плана;
- `policy.backup.machine`;
- `policy.security.active_protection`;
- `policy.security.antimalware_protection`;
- `policy.security.edr`;
- `policy.security.backups_scanning`;
- `policy.security.data_protection_map`;
- `policy.security.microsoft_security_essentials`;
- `policy.security.windows_defender`;
- `policy.security.patch_management`;
- `policy.security.url_filtering`;
- `policy.security.vulnerability_assessment`.

Запись — **НЕ ИСПОЛЬЗУЕМ**:
- `POST/DELETE /policies`, `PATCH /policies/{id}`, `PATCH /policies/favorite`;
- `POST /drafts` и все `PUT/POST/DELETE /drafts/...`;
- `POST/DELETE /applications` — применить или отозвать план;
- **`PUT /applications/run`** — запуск плана.

### 3.6 Agent Manager API (`/api/agent_manager/v2`)

Scopes: `urn:acronis.com::agent_manager::agent_viewer` и др.

| Метод и путь | Назначение |
|---|---|
| `GET /agents` | агенты поддерева. Фильтры: `tenant_id` — корень поддерева; без него берётся `X-Apigw-Tenant-Id`, затем scope токена. Ещё `online` (true/false), `up_to_date`, `os_family=WINDOWS\|LINUX\|MACOSX\|SOLARIS\|UNKNOWN`, `hostname` (`hlike()`, `like()`, `tlike()`), `unit`, `order=asc(hostname)`, `limit`, `after`/`before` |
| `GET /agents/{agent_id}` | агент |
| `GET /agent_update_references?update_channel=CURRENT\|STABLE&os_family=&os_arch=X86\|X64\|ARM\|ARM64` | последняя версия пакета в канале. Нужна, чтобы показать «устарел» |
| `GET /agent_update_settings/{id}?master=` | настройки автообновления агента, а при `master=true` — тенанта |
| `GET /hardware_nodes`, `GET /hardware_nodes/{id}` | аппаратные узлы (appliance): `cpu`, `ram`, `storage`, `model`, `serial_number`, `tenant_id` |

Результат включает агентов тенанта и всех детей, кроме закрытых барьером видимости [подтверждено].

Поля агента:
- `id` — UUID;
- `hostname`, `name`, `host_id`, `comment`;
- **`online`** — флаг доступности, **`enabled`**;
- `platform{family, arch, name, version_major/minor, …}`;
- `core_version{current{release_id,build}, latest{…}}`;
- `units[]` — компоненты с версиями: `mms`, `atp-agent`, `active_protection`, `cyber-protect-service`, …;
- `meta.atp.components[]` — версии движков `ANTIVIRUS_ENGINE`, `ACTIVE_PROTECTION`, `VULNERABILITY_ASSESSMENT` с `update_time`;
- `installer_version{current,latest}`;
- `unattended_update{automatic, update_channel, maintenance_window, status}`, `auto_update` (устаревшее);
- `network{network_interfaces[{mac_address, cidr_notations}], gateway, dns_server_ip_addresses}`;
- `tenant{id` — **числовой**, `name}`;
- `registration_date` — **RFC 1123**, например `Tue, 04 Jun 2019 18:32:26 +0300`;
- `timezone` — например `+0300`;
- `distribution_type`, `registration_id`.

Запись — **НЕ ИСПОЛЬЗУЕМ**:
- `DELETE /agents`, `DELETE /agents/{id}`;
- `POST /agents/update:force`;
- `PUT/DELETE /agent_update_settings…`.

### 3.7 Vault Manager API: хранилища, архивы, бэкапы (`/api/vault_manager/v1`)

Scopes: `vault_manager::read`, `protection::readonly`.

| Метод и путь | Назначение |
|---|---|
| `GET /vaults` | хранилища (vaults) |
| `GET /vaults/{id}` | хранилище (`includeStats`, …) |
| `GET /vaults/{id}/stats`, `/config`, `/agents` | статистика, конфиг, агенты хранилища |
| `GET /archives` | архивы — цепочки бэкапов |
| `GET /vaults/{id}/archives` | архивы хранилища |
| `GET /archives/{archiveID}/backups`, `GET /vaults/{v}/archives/{a}/backups` | точки восстановления архива |
| `GET /vaults/{v}/archives/{a}/backups/{b}` | точка восстановления (`embed`) |
| `GET /vaults/{v}/archives/{a}/backup_timestamps` | метки времени бэкапов (`granularity`, `tzOffset`) |
| `GET /vaults/{v}/archives/{a}/replication_status` | статус гео-репликации |
| `GET /backups` | **все бэкапы с фильтрами** |
| `GET /backed_up_resources` | какие ресурсы забэкаплены |
| `GET /stats?resourceID=&storageType=` | `occupied_data_size`, `search_index_size` |
| `GET /storage_usage_stats` | использование хранилищ **по тенантам** |
| `GET /antimalware_scan_stats?created=&archive_type=` | число чистых и заражённых точек восстановления |
| `GET /search_index_size_stats/{tenantID}` | размер поисковых индексов |
| `GET /storage_nodes`, `GET /storage_dirs/{storageID}[/{path}]` | узлы хранения и каталоги |
| `GET …/validation_status/screenshot_full\|screenshot_preview` | скриншоты проверки бэкапа — картинка |
| `GET /sync/archives\|backups\|vaults` | синхронизация для агентов. Нам не нужно |
| `GET /healthcheck` | — |

Фильтры `GET /vaults`:
- `id[]`, `name`, `hostname`, `uri`, `query`, `type[]`, `storageId`, `resourceId`;
- `tenantId` — только этот тенант, без детей;
- `managed`, `includeStats`, `includeStorageStats`, `includeLastBackupTime`, `includeDeleted`;
- `limit` ≤1000, `offset`, `after`/`before`, `count`, `order`.

В спецификации `hostname` помечен как Required. Похоже на ошибку документации [не подтверждено].

Фильтры `GET /archives`:
- `archiveId[]`, `agentId`, `resourceId[]`, `name` + `wildcard`;
- `storageType[]`, `type[]` (`file`, `image`, `mssql`, `msexchange`, …), `format`;
- `backupPlanId`, `centralizedPlanId`;
- `fromDate`/`toDate` — по `updated`;
- `includeStats`, `includeStorageStats`, `includeMalwareFound`, `malwareFound`, `includeOrphanage`, `orphanage.status`, `includeCatalogInfo`;
- `showDeleted`, `forensic`, `prePatchManagementOnly`;
- пагинация как выше.

Фильтры `GET /backups`:
- `vaultId`, `agentId`, `resourceId[]`, `type`;
- `created`, `updated`, `regtime` — RFC3339 с операторами;
- `backupType[]` = `full | incremental | differential | cdp | unknown`;
- `storageType[]`, `storageId`;
- `malwareAssessmentStatus[]` = `notScanned | clean | malware`;
- `vulnerabilityAssessmentStatus[]` = `notScanned | clean | vulnerable`;
- `avScanningDate`, `triggeredBy=patch_management`, `protectedByPassword`, `forensic`;
- `embed[]` = `archive`, `vault`, …;
- `showDeleted`, `limit`/`offset`/`after`/`before`, `count`, `order`.

Поля архива:
- `id`, `name`, `display_name`, `vault_id`;
- `resource_id`, `resource_ids[]`, `resource_name`, `resource_type`;
- `agent_id`, `agent_name`;
- `backup_plan_id`, `backup_plan_name`, `centralized_plan_id`;
- `type`, `format`;
- `created`, `updated`, **`last_backup_created`**;
- `size`, `data_size`, `original_data_size`, `compressed_data_size`, `logical_size`, `immutable_size`;
- `stats{first_backup, last_backup_size, backup_count}` — при `includeStats`;
- `protected_by_password`, `encryption_algorithm`;
- `malware_found`, `orphanage.status` (`NONE | NO_POLICY | NO_RESOURCE`), `cataloged_status`;
- `deleted`;
- `tenant_id` — **числовой в облаке**, `tenant_locator`.

Поля бэкапа:
- `backup_id`, `archive_id`, `vault_id`, `created`, `type`;
- `size`, `deduplicated_size`, `backed_up_data_size`, `original_data_size`;
- `item_counters{items_added, items_changed, items_removed}`;
- `notarized`, `catalog_status`, `resource_ids[]`;
- `tenant_id`, `tenant_locator`;
- `vault{…}`, `archive{…}` — при `embed`.

Поля хранилища:
- `id`, `name`, `uri`, `storage_type` (`online`, `local_folder`, `network_share`, `amazon_s3`, `microsoft_azure`, `s3_compatible`, …);
- `archive_count`, `backups_count`;
- `backed_up_data_size`, `original_data_size`, `occupied_data_size`, `immutable_size`;
- `free_space`, `total_space`;
- `last_backup_time` — при `includeLastBackupTime`;
- `organizational`, `tenant_id`, `tenant_locator`, `status`.

`GET /storage_usage_stats.items[]`:
- `tenant`;
- `cloud_storage_usage`, `cloud_archive_count`;
- `local_storage_usage`, `local_storage_size`, `local_archive_count`;
- `amazon_s3_*`, `microsoft_azure_*`, `s3_compatible_*`.

**Фильтра по тенанту у `/archives` и `/backups` в спецификации нет.** Область видимости задаёт токен; для одного клиента — токен на тенант (§2.2) [вывод]. Можно отбирать и по `tenant_locator` у себя.

Запись — **НЕ ИСПОЛЬЗУЕМ**:
- `POST /vaults`, `DELETE /vaults/{id}`;
- `POST /vaults/refresh`, `POST /vaults/{id}/archives/refresh` — запускает пересканирование;
- `DELETE /archives`, `DELETE /backups`, `DELETE …/backups`, `POST …/backups/delete`;
- `PUT …/validation_status`, `PATCH /vaults/{id}/config`, `POST /vaults/{id}/stats`;
- `POST /vaults/{id}/change_password|change_credentials|replace_vault_password`;
- все `POST/PUT/PATCH/DELETE /sync/...`;
- `POST /storage_nodes…`, `DELETE /abgw_storages/{id}`.

### 3.8 Event Manager API (`/api/event_manager/v1`) — события и аудит

Поток событий платформы (Kafka-подобный). Топики, типы событий (CTI), подписки, чтение со смещения (offset).

| Метод и путь | Назначение |
|---|---|
| `GET /topics[?topic_id=]` | топики |
| `GET /topics/offsets?topic_id=&position=EARLIEST\|CURRENT\|TIMESTAMP[&timestamp=]` | смещение для старта |
| `GET /types?topic_id=&type_id=&include_schema=` | типы событий |
| `GET /subscriptions/offset?subscription_id=` | сохранённое смещение подписки |
| `GET /events?subscription_id=&consumer_id=&offset=&limit=&timeout=PT30S` | **long-poll** чтение событий. Отвечает `{offset, events[]}`. 429 + `Retry-After`, если мы не лидер-потребитель |

Документированный топик — `cti.a.p.em.topic.v1.0~a.p.tenant.v1.0`. Это события тенантов, хранятся бессрочно: `tenant.enabled`, `disabled`, `created`, `updated`, `auth_consent.updated`, `unlocked`, `barrier_updated`.

**Ограничение для read-only.** Читать `GET /events` можно только по подписке. Подписка создаётся вызовом `POST /subscriptions` с полями `subscription_id`, `topic_id`, `types[]`, `tenant_id`, `tenant_depth=CURRENT|DIRECT|ALL`, `cel`, `auto_commit`, `session_timeout`. Это **запись (НЕ ИСПОЛЬЗУЕМ)**, хотя она создаёт лишь служебный объект подписки и не трогает данные клиентов. Если владелец когда-нибудь разрешит именно это исключение — получим push-подобную ленту изменений тенантов без опроса. Пока Event Manager **не используем**.

В spec есть scope `urn:acronis.com:audit:{role|permissions}` — похоже, аудит тоже идёт через Event Manager. Публичного документированного топика аудита нет [не подтверждено].

**Audit log Management Portal.** Публичного REST API для него в документации для разработчиков **не нашли** [не подтверждено]. В портале он хранится 180 дней.

**Audit log File Sync & Share** — есть отдельный GET: `GET /fc/api/v1/audit_log`. Фильтры: `filter_user`, `filter_share`, `filter_node_uuid`, `filter_severity`, `filter_text`, `filter_from`, `filter_to`, `per_page`, `page`, `tenant_id`. Это только для сервиса FSS.

### 3.9 Отчёты (Reporting)

- **Usage-отчёты** — Account Management, §3.1. Готовые читаем; разовые отчёты потребления за прошлые месяцы создаём через `create_usage_report` (исключение, 2026-10-07).
- **Отчёты Cyber Protection** — «Reports» в консоли защиты (защита, алерты, активности). Публичного REST API для них не нашли [не подтверждено]. Строим такие отчёты на портале сами из Alert, Task, Resource и Vault Manager (§4).
- **CyberApp reports** — расширение для вендоров CyberApps, к нам не относится.

### 3.10 Уведомления и настройки e-mail

- Отдельного публичного API для настроек уведомлений (SMTP, шаблоны) **не нашли** [не подтверждено].
- Читать можно:
  - кто какие уведомления получает — `GET /api/2/users/{id}` и `GET /api/2/users?…&lod=full`, поле `notifications[]` (§3.1);
  - кому уходят уведомления по типу алерта — `notificationType` и `notificationExtraRecipients` в `GET /api/alert_manager/v1/types/{id}`.
- Менять подписку — `PUT /users/{id}`. **НЕ ИСПОЛЬЗУЕМ.**

### 3.11 Лицензии и квоты

Всё в Account Management, только чтение:
- что включено и квоты — `GET /tenants/{id}/offering_items` (`quota.value` — мягкая, `quota.overage` — жёсткая, `status`, `locked`) или `GET /tenants/offering_items?subtree_root_tenant_id=` для всего дерева сразу;
- потребление — `GET /tenants/{id}/usages` или `GET /tenants/usages?tenants=` (value против quota.value);
- редакция — поле `edition` у offering items и usage;
- режим — `GET /tenants/{id}/pricing` (`trial`/`production`/`suspended`, `production_start_date`).
- Лицензия конкретного ресурса — `resource_statuses.items[].licensing.current_offering_item` (§3.4).
- Алерт нехватки лицензии — тип `OfferingItemIsNotSufficient` (блог). Уведомления о квоте приходят пользователям с подпиской `quota`.

### 3.12 Статус защиты устройства (protection status, last/next backup)

Официальный сценарий RMM «Monitoring» [подтверждено]:

| Данные | Откуда |
|---|---|
| Версия агента | `GET /api/agent_manager/v2/agents` |
| План защиты и его статус | `GET /api/resource_management/v4/resource_statuses?type=resource.machine` (`aggregate.names`, `aggregate.status`) |
| Последний успешный бэкап, следующий бэкап | там же, `policies[]` с `type=policy.backup.machine`: `last_success_run[_time]`, `next_run[_time]` |
| Последний и следующий антивирусный скан | там же, `policies[]` с `type=policy.security.antimalware_protection` |
| #CyberFit score | там же с `include_attributes=true` |
| Размер бэкапа | `GET /api/vault_manager/v1/archives` (`size`, `last_backup_size` при `includeStats`) или `GET /api/vault_manager/v1/backups` |
| Онлайн или нет | `GET /agents` (`online`) |
| Ошибки и предупреждения | алерты `GET /api/alert_manager/v1/resource_status` и `/alerts?resourceId=` |
| Подробности привязки плана | `GET /api/policy_management/v4/applications?context_id=<resource_id>&include_deployment_errors=true&include_running_blockers=true&include_status_events=true` (блог) |

### 3.13 Antimalware и EDR (`/api/mdr/v1`)

- **Antimalware:**
  - алерты с категорией защиты: обнаружения, блокировки URL (`MaliciousUrlBlocked`), …;
  - `resource_statuses` по политикам `policy.security.antimalware_protection` и `active_protection`;
  - `GET /api/vault_manager/v1/antimalware_scan_stats` и фильтр `malwareAssessmentStatus` у бэкапов — сканирование бэкапов;
  - версии движков — `agents.meta.atp`.
- **EDR — инциденты** (scope `edr_mgmtsvc::incidents_viewer`):
  - `GET /incidents` — фильтры:
    - `customer_id` — UUID клиента, `or(...)`, `direct_children(<partner>)` или `descendants(<partner>)`. **Обязателен на партнёрском токене**;
    - `incident_id`, `state` (`NOT_STARTED | INVESTIGATING | TRIAGED | FALSE_POSITIVE | CLOSED`), `severity` (`LOW | MEDIUM | HIGH | CRITICAL`);
    - `is_mitigated`, `mitigation_state` (`NOT_MITIGATED | MITIGATED | AUTO_MITIGATED`), `verdict` (`SUSPICIOUS | MALICIOUS`), `positivity` (`range(0,10)`);
    - `incident_category` (`MALWARE_DETECTED`, `PROCESS_DETECTED`, `URL_BLOCKED`, `MS_DEFENDER`, …), `workload_id`;
    - `created_at`/`updated_at` — `range()`/`ge()`;
    - `with_multi_workload`, `with_transferred`;
    - `order=asc(customer_id),asc(created_at)`, `cursor`, `limit` ≤1000.

    Спецификация прямо говорит: метод **предназначен для выгрузки на бэкенд, а не для построения UI**, квота зависит от объёма результата. Значит, только фоновой задачей с инкрементом по `updated_at`.
  - Поля инцидента:
    - `incident_id`, `incident_short_id`, `customer_id`;
    - `host_name`, `host_domain`, `host_address`, `resource_id`, `agent_version`;
    - `severity`, `state`, `verdict`, `positivity`, `mitigation_state`;
    - `incident_categories[]`, `incident_link`;
    - `created_at`, `updated_at`;
    - `assignee`, `ticket_id`, `priority`;
    - `workloads[]` — у инцидентов с несколькими устройствами.
  - `GET /incidents/{incident_id}` — подробно: `detections[]`, `activities[]`, `incident_actions[]`. Поддерживает `If-Modified-Since` (ответ 304) и `updated_since`. `customer_id` обязателен на партнёрском токене.
  - `GET /incidents/{id}/response_action?activity_id=` — статус ответного действия.
  - Запись — **НЕ ИСПОЛЬЗУЕМ**: `POST /incidents/{id}/response_action` (изоляция, убийство процесса, откат и т. п.), `POST /incidents/{id}/investigation_state`, `POST /incidents/investigation_state`.

### 3.14 Patch management и Vulnerability assessment

Отдельного публичного API со списком патчей и уязвимостей **не нашли** [не подтверждено]. Что доступно:
- статус и время запусков политик `policy.security.patch_management` и `policy.security.vulnerability_assessment` — в `resource_statuses.policies[]`;
- алерты соответствующих категорий в Alert Manager. Конкретные типы смотреть в `GET /types?os_type=windows`;
- у бэкапов — `vulnerabilityAssessmentStatus` и `triggeredBy=patch_management`, у архивов — `includePrePatchManagement`;
- версия движка VA — `agents.meta.atp.components[VULNERABILITY_ASSESSMENT]`.

Сценарий SIEM упоминает «Patch status / Update status / Vulnerabilities» как доступные данные, но конкретного эндпоинта не называет [не подтверждено].

### 3.15 Data Loss Prevention (DLP)

Публичного API для DLP в документации для разработчиков **нет** [не подтверждено]. Возможны только алерты DLP или Device Control через Alert Manager (подписка пользователя `device_control_warning` намекает на Device Control). Типы смотреть в `GET /types`.

### 3.16 Disaster Recovery (`/api/dr/v2`)

Работает **только с токеном на тенант клиента** (§2.2) [подтверждено].

| Метод и путь | Назначение |
|---|---|
| `GET /servers` | облачные серверы: `type=PRIMARY\|RECOVERY`, `recovery.resource_id`, пагинация (`limit` ≤50) |
| `GET /servers/{uuid}` | сервер |
| `GET /sites[?allow_deleted]`, `GET /sites/{uuid}` | DR-площадки: `status` (`PROVISIONING\|PROVISIONED\|DEPROVISIONING`), `failover_readiness` (`OK\|WARNING\|ERROR`), `default`, `tenant_uuid`, `_issues` — по ним видна связность |

Поля сервера:
- `uuid`, `name`, `type`;
- `status` — `CREATING`, `FAILOVER_TEST`, `FAILOVER_PROD`, `FAILING_BACK`, …;
- `vm{cpu, ram_mb, os, status: NOT_READY|STARTED|STOPPED|SUSPENDED, storage[]}`;
- `public_ip`;
- **`rpo{status: OK|WARNING|ERROR|CRITICAL, ratio, threshold_seconds}`**;
- `site_uuid`, `created_at`.

Точки восстановления сервера — по ссылке `recovery_points_link` из ответа; это URL Vault Manager [подтверждено, guide].

Запись — **НЕ ИСПОЛЬЗУЕМ**: `POST /servers/{uuid}:start_failover_prod`, `:start_failover_test`, `:stop_failover`.

### 3.17 Биллинг, цены и потребление по месяцам

- **Потребление по offering items за месяц:**
  - текущий период — `GET /api/2/tenants/{id}/usages` (`range_start` = начало периода, `value`);
  - для точного биллинга документация велит брать отчёты (§3.1): готовые месячные `usage_summary`/`usage_current` через `GET /reports/.../stored/...`.
- **Цены партнёра** — `GET /api/2/tenants/{id}/offering_items/pricing` и `GET /api/2/tenants/{id}/pricing`.
- **Pricelist API** (`/api/price_sync/v1`):
  - `GET /effective_price_lists?tenant_id=<uuid>&months=YYYY-MM` — прайс-листы по месяцам: `currency`, `commitment`, `pricelist_code`, `prices[{sku, name, friendly_name, category, sub_category, list_price, effective_price, sku_discount, pricelist_discount}]`;
  - scope `service_plans_manager::price_list_reader`. Доступность для обычного партнёрского API-клиента — [не подтверждено].
- **Acronis PSA (Advanced Automation)** (`/api/advanced-automation/v1`) — только если у партнёра включён PSA. GET-методы:
  - `/Product`, `/Ledger`, `/Ledgers`, `/SalesItems`, `/Contracts`, `/ContractPart`;
  - `/Call`, `/SchedulerTickets`, `/UploadedFiles`, `/EmailUpdates`;
  - `/InvoiceOverview` (`Page`, `PageSize`), `/DownloadInvoice?id=`, `/DashboardData`;
  - `/Priorities`, `/Statuses`, `/SLA`, `/Taxes`.

  Запись — **НЕ ИСПОЛЬЗУЕМ**: все `PUT`/`POST`/`DELETE`, включая `POST /ExportInvoice` и `POST /InvoiceOverview`.

### 3.18 Прочее

- **File Sync & Share** (`/fc/api/v1`):
  - GET: `/audit_log`, `/devices`, `/sync_and_share_nodes/{uuid}[/contents|/revisions|/members]`, `/settings/*`, `/users/{uuid}`;
  - `…/download` скачивает файлы пользователей. **Не использовать** по соображениям приватности.
- **Integration Management** (активация CyberApp-интеграций) и **Application Management** (вход сервисного пользователя) — к нам не относятся.

---

## 4. Что можно показать на портале

Интервалы — **наша рекомендация** с учётом §2.5 и того, что usage обновляется раз в 5–6 часов. Это не требование Acronis.

| Данные на портале | Эндпоинт(ы) | Опрос |
|---|---|---|
| Дерево тенантов (партнёр → папка → клиент → unit), имена, статусы, вид | `GET /api/2/tenants?subtree_root_id=<root>&lod=basic` (курсор); дельта — `updated_since` | 6–12 ч полностью, дельта раз в час |
| Карточка клиента: контакты, режим цен, MFA, режим управления | `GET /api/2/tenants/{id}` (`lod=full`), `/pricing`, `/mfa/status` | 12–24 ч или при открытии (кэш 1 ч) |
| Пользователи клиента и их подписки на уведомления | `GET /api/2/users?subtree_root_tenant_id=&lod=full` | 24 ч |
| Лента алертов (тяжесть, тип, категория, тенант, период) | `GET /api/alert_manager/v1/alerts?updated_at=gt(<ns>)&limit=…` + курсор | 2–5 мин; сначала `GET /stats` — если `modifiedAt` не изменился, ленту не перечитывать |
| Счётчики алертов по клиентам и тяжести | `GET /alert_manager/v1/count?embed_tenants=true&embed_severities=true`, `/customer_alerts_count` | 5 мин |
| Самый тяжёлый алерт по устройству | `GET /alert_manager/v1/resource_status?embed_alert=true` | 5–10 мин |
| Справочник типов и категорий алертов | `GET /types?os_type=windows&os_type=linux&os_type=macos&os_type=ios`, `GET /categories` | 24 ч |
| Статус защиты устройств: план, статус, последний и следующий бэкап, AV-скан | `GET /api/resource_management/v4/resource_statuses?type=resource.machine` (+`tenant_id`) | 15–30 мин |
| #CyberFit | то же + `include_attributes=true` | 6–12 ч |
| Агенты: онлайн, версия, ОС, устаревшие | `GET /api/agent_manager/v2/agents?limit=…`, `GET /agent_update_references` | 10–15 мин (только `online`), полностью — 6 ч |
| Последние активности и ошибки бэкапа | `GET /api/task_manager/v2/activities?completedAt=gt(...)&resultCode=error…&lod=short` | 10–15 мин инкрементально |
| Выполняемые сейчас задачи | `GET /api/task_manager/v2/tasks?state=started&state=paused` | 5 мин (только если страница открыта) |
| Планы защиты и их применение | `GET /api/policy_management/v4/policies?parent_ids=` (корневые), `/policy_statuses`, `/applications?context_id=` | 6–12 ч; по устройству — при открытии |
| Размер бэкапов, архивы, хранилища | `GET /api/vault_manager/v1/archives?includeStats=true`, `/vaults?includeStats=true&includeLastBackupTime=true`, `/storage_usage_stats` | 6–12 ч |
| Точки восстановления устройства | `GET /api/vault_manager/v1/backups?resourceId=…&order=desc(created)` | по запросу (кэш 15 мин) |
| Сканы бэкапов на вредоносное ПО | `GET /api/vault_manager/v1/antimalware_scan_stats` | 24 ч |
| Лицензии и квоты против потребления | `GET /api/2/tenants/offering_items?subtree_root_tenant_id=`, `GET /api/2/tenants/usages?tenants=…` (до 100 в пакете — [не подтверждено]) | 6 ч |
| Месячное потребление и биллинг | готовые отчёты: `GET /api/2/tenants/{id}/reports` → `/reports/{id}/stored` → скачать | 24 ч, файлы кэшировать навсегда |
| Цены | `GET /api/2/tenants/{id}/offering_items/pricing`, `/api/price_sync/v1/effective_price_lists` | 24 ч |
| Инциденты EDR | `GET /api/mdr/v1/incidents?customer_id=descendants(<partner>)&updated_at=ge(<t>)` | 10–15 мин инкрементально, бережно к квоте |
| DR: серверы, RPO, площадки | `GET /api/dr/v2/servers`, `/sites` (токен на тенант клиента) | 30–60 мин, только по клиентам с DR |
| Хранилища инфраструктуры | `GET /api/2/tenants/{id}/locations`, `/locations/{id}/infra`, `/infra?uuids=` | 24 ч |

---

## 5. Практика

### 5.1 curl (только GET и токен)

```bash
DC=https://eu2-cloud.acronis.com            # из диалога API-клиента
TOKEN=$(curl -s -X POST "$DC/api/2/idp/token" \
  -u "$CLIENT_ID:$CLIENT_SECRET" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  -d 'grant_type=client_credentials' | jq -r .access_token)

# корневой тенант клиента
curl -s "$DC/api/2/clients/$CLIENT_ID" -H "Authorization: Bearer $TOKEN" | jq .tenant_id

# всё дерево тенантов
curl -s -G "$DC/api/2/tenants" -H "Authorization: Bearer $TOKEN" \
  --data-urlencode "subtree_root_id=$ROOT" --data "lod=basic" --data "limit=1000"

# алерты за последние сутки, warning и выше (время в НАНОсекундах)
SINCE=$(( ($(date +%s) - 86400) * 1000000000 ))
curl -s -G "$DC/api/alert_manager/v1/alerts" -H "Authorization: Bearer $TOKEN" \
  --data "updated_at=gt($SINCE)" --data "severity=ge(warning)" --data "limit=100"

# статус защиты машин
curl -s -G "$DC/api/resource_management/v4/resource_statuses" -H "Authorization: Bearer $TOKEN" \
  --data "type=resource.machine" --data "limit=200"
```

### 5.2 Python (httpx, async; соответствует правилу «только GET + токен»)

```python
import time, httpx

class AcronisRO:
    def __init__(self, dc: str, client_id: str, secret: str):
        self.dc, self.cid, self.secret = dc.rstrip('/'), client_id, secret
        self._tok, self._exp = None, 0
        self.http = httpx.AsyncClient(timeout=30)

    async def token(self) -> str:
        if not self._tok or self._exp - time.time() < 900:   # обновить за 15 мин до конца
            r = await self.http.post(f'{self.dc}/api/2/idp/token',
                                     auth=(self.cid, self.secret),
                                     data={'grant_type': 'client_credentials'})
            r.raise_for_status()
            j = r.json(); self._tok, self._exp = j['access_token'], j['expires_on']
        return self._tok

    async def scoped_token(self, tenant_uuid: str) -> dict:
        base = await self.token()
        r = await self.http.post(f'{self.dc}/api/2/idp/token',
            headers={'Authorization': f'Bearer {base}'},
            data={'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
                  'assertion': base,
                  'scope': f'urn:acronis.com:tenant-id:{tenant_uuid}'})
        r.raise_for_status(); return r.json()          # кэшировать до expires_on

    async def get(self, path: str, params=None, token: str | None = None):
        assert path.startswith('/api/') or path.startswith('/fc/')
        tok = token or await self.token()
        r = await self.http.get(f'{self.dc}{path}', params=params,
                                headers={'Authorization': f'Bearer {tok}'})
        if r.status_code == 429:
            ... # ждать Retry-After / backoff, затем повторить
        r.raise_for_status(); return r.json()

    async def iterate(self, path, params=None, cursor_key='after'):
        """Курсорная пагинация: paging.cursors.after | cursors.after | cursor."""
        params = dict(params or {})
        while True:
            j = await self.get(path, params)
            for item in j.get('items', []):
                yield item
            nxt = ((j.get('paging') or {}).get('cursors') or {}).get('after') \
                  or (j.get('cursors') or {}).get('after') or j.get('cursor')
            if not nxt: break
            # курсор хранит фильтры; оставляем только limit
            params = {k: v for k, v in params.items() if k == 'limit'}
            params['cursor' if 'cursor' in j else 'after'] = nxt
```

### 5.3 Кэш

- Кэшировать токен до `expires_on − 15 мин`. Токены на тенант хранить по ключу `tenant_uuid`.
- Справочники — типы и категории алертов, applications, редакции — держать сутки.
- Дерево тенантов — полное чтение 1–2 раза в сутки, плюс дельта по `updated_since` (поле ответа `timestamp` — опорная точка следующей дельты).
- Алерты, активности, инциденты EDR — **инкрементально**. Хранить «водяной знак»:
  - алерты — максимальный `updatedAt`, в фильтр передавать в наносекундах;
  - активности — `completedAt`/`updatedAt`;
  - EDR — `updated_at`.

  Окно брать с перекрытием 1–2 минуты, дубликаты убирать по `id`.
- Пользовательские экраны портала читают только наш кэш (PostgreSQL или Redis). В Acronis ходит только Celery. Исключение — «חוקר API» и точечные «обновить сейчас» с ограничением частоты.

### 5.4 Известные ловушки

1. **Два формата ID тенанта.**
   - Account Management v2 оперирует **UUID**.
   - Alert, Task и Agent Manager, Resource Management (`tenant_id`, `external_id = <uuid>@<число>`) и Vault Manager (`tenant_id` «numeric in cloud») отдают **числовой ID API v1** и `locator` вида `/1/281/282/286/`.

   Сопоставление числового ID с UUID:
   - в новых ответах Alert и Task Manager есть оба поля: `tenant.id` и `tenant.uuid`;
   - у usage есть `tenant_uuid` и `tenant_id` (v1);
   - `json_v2_0`-отчёты содержат `group_id` (v1);
   - старый `GET /api/1/groups/{id}` — [не подтверждено, API v1 снят].

   Resource и Policy Management принимают в `tenant_id` «IDs or UUIDs».
2. **Время в разных форматах:**
   - фильтры Alert Manager — Unix-**наносекунды**;
   - ответы — RFC3339 с наносекундами (`2021-04-05T20:41:42.352636392Z`). `datetime.fromisoformat` в Python до 3.11 их не разбирает: обрезать до микросекунд;
   - `registration_date` агента — RFC 1123;
   - Account Management — RFC3339, иногда **без зоны** (`2016-06-22T18:25:16`, по факту UTC);
   - `generation_date` отчёта — `YYYY-MM-DD`;
   - `expires_on` — Unix-секунды;
   - фильтры времени Task Manager — RFC3339 / Unix / `…ns`.
3. **`id` задач и активностей — int64.** В JavaScript он теряет точность — использовать `idString`/`taskIdString`.
4. **`GET /api/alert_manager/v1/types` без `os_type` вернёт 400** (параметр обязательный).
5. **`GET /agents` без `limit` вернёт всех агентов сразу.** На больших деревьях всегда передавать `limit`.
6. **Курсор хранит фильтры.** Со вторым запросом передавать только `limit` и курсор. У EDR, наоборот, фильтры повторяются без изменений, а курсор передаётся параметром `cursor`.
7. **Self-service тенанты** (`ancestral_access=false`) и барьеры видимости «выпадают» из ответов партнёрского токена. Это нормально, не ошибка.
8. **Устаревшие имена полей.** `resource_statuses.policies[]` в схеме — `last_run_time`/`next_run_time`, в примерах — `last_run`/`next_run`. `agents.auto_update` устарел, вместо него `unattended_update`. `incident_time` у EDR устарел, вместо него `created_at`. Читать оба варианта.
9. **Usage обновляется раз в 5–6 часов.** Для денег — отчёты.
10. **Размеры** — двоичные байты (1 GB = 1024³).
11. **Удалённые объекты** по умолчанию скрыты. Флаги `allow_deleted`, `include_deleted`, `showDeleted`, `show_deleted` различаются по API.
12. **Режим «только чтение» на стороне Acronis.** Клиент наследует роли создателя навсегда. Если создать его под полным администратором, защита останется только в коде портала. Лучше пересоздать клиента под read-only администратором (§1.3).
13. **EDR `GET /incidents`** официально «не для UI» и с квотой. Только фоновая выгрузка.
14. **Справочники тенантов по `uuids`** — максимум 100 UUID в запросе. Большие списки делить на пачки.
15. **Руководство про `/tenants/{id}/children` и спецификация расходятся.** Руководство показывает параметр `include_details=true` и полные объекты. В спецификации такого параметра нет, а `items` — массив UUID. Надёжнее: дети → `GET /tenants?parent_id=<uuid>` или `?uuids=…`.

### 5.5 Форматы ID (сводка)

| Сущность | Формат |
|---|---|
| tenant (v2), user, client, application, report, infra, location | UUID (нижний регистр) |
| tenant в Alert/Task/Agent/Resource/Vault | числовая строка (v1) + `locator`. В новых ответах Alert и Task ещё и `uuid` |
| alert, agent, resource, policy, archive, backup, vault, incident | UUID. Alert ID приходит в ВЕРХНЕМ регистре; фильтры регистронезависимые |
| task, activity | int64 (`id`) + `idString` + `uuid` |
| типы алертов, событий, workload | короткое имя (`BackupFailed`) или CTI (`cti.a.p.am.alert.v1.0~…`) |
| resource `external_id` | `<uuid>@<числовой tenant_id>` |

### 5.6 Порядок первичной загрузки (рекомендация)

1. Получить токен; `GET /api/2/clients/{client_id}` → `tenant_id` (корень).
2. `GET /api/2/tenants?subtree_root_id=<root>&lod=full`, все страницы → дерево (partner / folder / customer / unit).
3. Сопоставить числовые ID с UUID: `GET /api/2/tenants/usages?tenants=<до 100 UUID>` даёт пары `tenant_uuid` ↔ `tenant_id` у тенантов, у которых есть usage. Остальные — по `tenant.uuid` из алертов и задач по мере появления.
4. Справочники алертов: `/types`, `/categories`.
5. Агенты, `resource_statuses`, архивы (`includeStats`) — по партнёру целиком, с пагинацией.
6. Алерты и активности за последние N дней, затем инкрементально.

---

## 6. Источники

Integration Guide (developer.acronis.com):
- https://developer.acronis.com/doc/outbound/apis/index.html — список API, версии, ссылки на спецификации
- https://developer.acronis.com/doc/outbound/apis/authentication/authentication.html
- https://developer.acronis.com/doc/outbound/apis/pagination.html
- https://developer.acronis.com/doc/outbound/apis/reqresp.html
- https://developer.acronis.com/doc/outbound/apis/status-http-codes.html
- https://developer.acronis.com/doc/introduction/access-model.html
- https://developer.acronis.com/doc/introduction/tenancy-model.html
- https://developer.acronis.com/doc/introduction/architecture.html
- https://developer.acronis.com/doc/connector/authentication/index.html
- https://developer.acronis.com/doc/connector/managing-alerts/fetching-alerts/index.html
- https://developer.acronis.com/doc/connector/managing-alerts/fetching-alerts/step-by-step.html
- https://developer.acronis.com/doc/connector/managing-workloads/fetching-workloads/step-by-step.html
- https://developer.acronis.com/doc/outbound/scenarios/rmm/monitoring.html
- https://developer.acronis.com/doc/outbound/scenarios/siem/index.html (и `alerts.html`, `protection.html`, `agents.html`, `selecting.html`)

Руководство по API-библиотеке:
- https://developer.acronis.com/doc/outbound/apis/api-library/account/usage-reporting/index.html
- https://developer.acronis.com/doc/outbound/apis/api-library/account/usage-reporting/reports/index.html
- https://developer.acronis.com/doc/outbound/apis/api-library/account/offering-items/obj-structures.html
- https://developer.acronis.com/doc/outbound/apis/api-library/account/tenants/obj-structures.html
- https://developer.acronis.com/doc/outbound/apis/api-library/account/searching/index.html
- https://developer.acronis.com/doc/outbound/apis/api-library/agents/managing-agents/fetch-agents.html
- https://developer.acronis.com/doc/outbound/apis/api-library/tasks/tasks/fetching-tasks-completedAt.html
- https://developer.acronis.com/doc/outbound/apis/api-library/resource-policy/index.html
- https://developer.acronis.com/doc/outbound/apis/api-library/resource-policy/resources/fetching-protection-status-of-resources.html
- https://developer.acronis.com/doc/outbound/apis/api-library/resource-policy/policies/policy-settings/index.html
- https://developer.acronis.com/doc/outbound/apis/api-library/events/index.html (и `topics-events.html`, `subscribing-to-events.html`, `listening-for-events.html`)
- https://developer.acronis.com/doc/outbound/apis/api-library/dr/before-you-start.html — токен на тенант
- https://developer.acronis.com/doc/outbound/apis/api-library/dr/cloud-servers/fetch-cloud-servers-list.html

Guide Account Management v2:
- https://developer.acronis.com/doc/account-management/v2/guide/overview/auth.html — токен на 2 часа
- https://developer.acronis.com/doc/account-management/v2/guide/overview/location.html — v1 снят с 30.06.2023
- https://developer.acronis.com/doc/account-management/v2/guide/overview/codes.html
- https://developer.acronis.com/doc/account-management/v2/guide/usage-reporting/tenants-usage.html
- https://developer.acronis.com/doc/account-management/v2/guide/usage-reporting/reports/fetching-stored-report.html
- https://developer.acronis.com/doc/account-management/v2/guide/usage-reporting/reports/reports-usage-v2.html

OpenAPI-спецификации (вместо `openapi.json` есть и `llms.txt`):
- https://developer.acronis.com/doc/account-management/v2/reference/openapi.json
- https://developer.acronis.com/doc/alerts/v1/reference/openapi.json
- https://developer.acronis.com/doc/tasks/v2/reference/openapi.json
- https://developer.acronis.com/doc/resource-policy-management/v4/reference/openapi.json
- https://developer.acronis.com/doc/agents/v2/reference/openapi.json
- https://developer.acronis.com/doc/vaultman/v1/reference/openapi.json
- https://developer.acronis.com/doc/events/v1/reference/openapi.json
- https://developer.acronis.com/doc/mdr/v1/reference/openapi.json
- https://developer.acronis.com/doc/disaster-recovery/v2/reference/openapi.json
- https://developer.acronis.com/doc/pricelist/v1/reference/openapi.json
- https://developer.acronis.com/doc/advanced-automation/v1/reference/openapi.json
- https://developer.acronis.com/doc/files/v1/reference/openapi.json

GitHub, примеры Acronis:
- https://github.com/acronis/acronis-cyber-platform-python-examples
  - `authorization/issue_access_token.py`
  - `authorization/issue_access_customer_scoped_token_for_bc.py`
  - `monitoring/alerts_pagination.py`, `activities_pagination.py`, `tasks_pagination.py`
  - `resources/get_all_resources_protection_statuses.py`
  - `agent/get_all_agents_info_for_customer.py`
  - `tenants/navigate_through_tenants.py`
  - `usage/get_tenant_usage.py`
  - `reports/create_report_retrieve.py`
  - `common/base_operations.py`

Документация партнёра Acronis и KB:
- https://www.acronis.com/en-us/support/documentation/AcronisCyberCloud/managing-api-clients.html
- https://www.acronis.com/en-us/support/documentation/AcronisCyberCloud/creating-api-client.html
- https://www.acronis.com/en-us/support/documentation/AcronisCyberCloud/user-roles-available-for-each-service.html
- https://www.acronis.com/en/support/documentation/AcronisCyberCloud/audit-log.html
- https://kb.acronis.com/content/47189 — хосты и порты DC
- https://care.acronis.com/s/article/67599-Acronis-Cyber-Platform-Usage-and-reporting-with-API

Блог Acronis (ссылки из Integration Guide):
- https://www.acronis.com/en-us/blog/posts/protection-status-report-for-acronis-cyber-cloud-protected-workloads/
- https://www.acronis.com/en-us/blog/posts/how-to-optimize-monitoring-automation-with-acronis-cyber-cloud/

Журнал изменений API:
- https://dl.acronis.com/u/baas/rn/API_change_log/en-US/AcronisCyberCloud_API_change_log.pdf
