# C-Data — лицензии Microsoft (живой аккаунт закупок)

Статус: **реализовано 2026-10-22** (ветка `beta`).
- Разбор API и аккаунта — [API_REPORT.md](API_REPORT.md).
- Задача владельца (2026-10-22): «на портале должны присутствовать абсолютно все данные и функции которые даёт API… всё должно настраиваться… при наведении на любую функцию — подсказка… всё документируй… работай максимально аккуратно — это живой аккаунт… максимально защищённо».

## 1. Что делает
Портал работает с нашим аккаунтом реселлера в C-Data Marketplace (T.A Compucenter, `AccountId` 1582846, USD). Через него мы покупаем клиентам Microsoft 365 / NCE.

**Чтение (в Celery, в копию портала):**
- клиенты (87), их карточки (очищенные — без банковских данных), кредитные лимиты;
- все подписки: tenant Microsoft, лицензии (количество, тип оплаты, срок NCE, окно отмены, защита цены, что будет в конце срока), цены закупки / продажи / MSRP;
- счета: закрытый месяц, черновик текущего, история закрытых месяцев (`history_months`, по умолчанию 12);
- маркетплейсы и все цены (≈2 МБ), список отчётов (43), роли, наши пользователи, карточка реселлера, заказы на кредитном одобрении.

**Живое чтение по кнопке (только `READ_METHODS`):** действия подписки и их формы, форма продления, варианты апгрейда, special deal, add-ons, зависимые подписки tenant'а, пользователи и отделы клиента, что клиент может купить, форма покупки, значения из Microsoft (remote enums), проверка формы (`ValidateFields`), описание продукта, отчёты, «все аккаунты продукта», Invoice Aggregation.

**Изменения (только человек, только через `services/cdata/ops.py`, 31 операция):**
- подписки: количество, Renew / Terminate в конце срока, PO / номер контракта, настройки продления и их сброс, действия продукта (Change status, GDAP, Incoming transfer, Migrate to NCE, MCA), апгрейд, отмена, повтор поставки, **покупка**;
- клиенты: новый клиент, правка карточки, отделы, пользователи магазина, закрытие аккаунта;
- реселлер: кредитный лимит, одобрение / отказ заказа на кредите, special deal, маркетплейсы (создать / удалить / добавить / убрать продукты / цены / условия), пользователи ролей, карточка реселлера, новый суб-реселлер.

**Связь с порталом:**
- клиент C-Data ↔ компания портала — один к одному (`cdata_links`), связывает только человек; портал предлагает: тот же tenant Microsoft 365 («ודאי»), общий домен («סביר»), похожее имя («לבדוק»);
- «תיק לקוח» → «רישיונות» (`portfolio.licenses`): подписки, счета, оповещения и **сверка «куплено ↔ в tenant ↔ назначено»** с Microsoft 365 (на dev 2026-10-22 у одного клиента нашлись 3 купленные и не назначенные лицензии Exchange Online P1);
- колокольчик и ежедневное письмо: продления, окно отмены, неудачная поставка, кредит, конец защиты цены.

## 2. Правила, которые нельзя нарушать
- **Живой аккаунт.** Покупка, увеличение и отмена стоят денег и обязывают клиента на год (NCE).
- **Все вызовы — через `services/cdata/client.py`.** Другого HTTP-клиента к C-Data нет.
  - `READ_METHODS` и `WRITE_METHODS` не пересекаются (проверяет тест).
  - `read()` не принимает метод записи (`WriteRefused`).
  - `write()` требует `WriteGrant(operation_id, user)` — его создаёт только `ops.execute` после всех проверок. Повторный вход после 401 — только для чтения.
  - `NETWORK_ALLOWED = False` в тестах (`conftest.cdata_never_live`): без фейкового транспорта клиент ничего не отправляет.
- **Изменения — только `POST /cdata/ops/{kind}/execute`.** Шаги `ops.execute`, каждый отказывает до следующего:
  1. **предохранитель** `cdata_settings.writes_enabled` (по умолчанию выключен; включает только Creator, вводом «מאשר»; на dev — выключен);
  2. право операции (`cdata.orders` / `cdata.customers` / `cdata.admin`, проверяется ещё раз в `ops`, не только в роутере);
  3. причина ≥ 3 символов;
  4. не больше `RATE_PER_HOUR` (30) изменений в час на пользователя (Redis; без Redis — отказ);
  5. план операции (`plan`) — то, что показывает предпросмотр; подтверждение: галочка, а для необратимого (отмена подписки, «не продлевать», закрытие клиента / пользователя / отдела, удаление маркетплейса, Change status / Outgoing transfer) — **точное имя**;
  6. состояние «до» → строка `cdata_operations` (pending) → `client.write` → done / failed с текстом C-Data → обновление копии → аудит `CDATA_<KIND>` → письмо получателям оповещений (иначе Creator'ам).
- **Карточки обновляются наложением:** `customer_update`, `reseller_update`, `department_update`, `user_update` читают полную карточку и меняют только выбранные поля — C-Data не обнуляет то, что не прислали.
- **`end_action` («не продлевать» / «продлевать») отправляет только действие** (`Fields: []`) — повторная отправка даже того же количества может открыть заказ на изменение у Microsoft.
- **Апгрейд и действия продукта** проверяются перед планом: цель должна быть в `GetPossibleServicesForUpgrade`, действие — в `GetAccountCustomActionsWithFields` этой подписки.
- **Что подтверждают — берётся не из запроса.** Имя для ввода — из копии или из C-Data: подписка и клиент — из копии портала, пользователь и отдел — `GetUser` / `GetDepartment` (заодно проверяется, что это действительно пользователь / отдел — так нельзя закрыть подписку или чужой аккаунт под видом пользователя), маркетплейс — `GetMarketplaces`. Кредитный лимит — только клиенту из копии.
- **Отчёты** запускаются и выгружаются только из списка C-Data (`cdata_cache.reports`); имя файла выгрузки — только `[A-Za-z0-9_-]`, `period` выгрузки счетов — `YYYY-MM`; запуск и выгрузка пишутся в аудит (`CDATA_REPORT`).
- **Секреты не хранятся.** `sanitize.clean` убирает ключи `password|secret|token|validationcode|verification|bankdetails|iban|swift|accountnumber|initialpass` и пары Name / Value с такими именами — из копии, журналов операций, ответов API. Начальный пароль администратора tenant'а и банковские данные портал не хранит и не показывает.
- **Пароль API** — только `cdata_settings.password_enc` (Fernet), не возвращается. Журнал `cdata_requests` хранит метод, запись ли это, статус, время, размер, ошибку — **без тела**. Хранится 30 дней.
- **Тесты — только фейк** (`tests/test_cdata.py`, `httpx.MockTransport`). Таблицы `cdata_*` сервера тест откладывает в сторону и возвращает как были (`_stash` / `_restore`). 2026-10-22 первая версия теста стёрла копию dev — исправлено, данные пересинхронизированы.
- **Синхронизация — только в Celery** (`cdata_tick` раз в минуту → `due`; `cdata_sync_now`) под Redis-блокировкой `cdata:sync`. Клиент, пропавший из списка, помечается `removed_at`, не удаляется. Список намного короче прежнего (`SHRINK_GUARD` 0,5) ничего не помечает, пока тот же короткий список не придёт дважды подряд (`cdata_cache.customers_short`).
- **Выключенный модуль** останавливает синхронизацию, оповещения, вкладку и пункты колокольчика (права несут `module: "cdata"`, задачи проверяют `module_enabled`).
- **Связь клиента с компанией** — только человек, один к одному (409 «בטלו את השיוך קודם»).

## 3. Как устроено
| Файл | Что |
|---|---|
| `models/cdata.py` | `cdata_settings` (id=1), `cdata_customers`, `cdata_links`, `cdata_subscriptions`, `cdata_invoices` (период YYYY-MM, closed / preview), `cdata_catalog`, `cdata_cache` (key → JSON), `cdata_operations`, `cdata_requests`, `cdata_alert_log`. Миграция `q6s8u0w2y4a6` (+ `m365_subscriptions.commerce_id`) |
| `services/cdata/client.py` | `CdClient`: POST JSON на `…/SimpleAPIService.svc/rest/<Метод>`, сессия `GetSessionToken` → заголовок `Authenticate: CCPSessionId <token>`, ошибки — XML `<Fault>…<Text>`; только https |
| `services/cdata/sanitize.py` | `clean`, `fields_dict` |
| `services/cdata/store.py` | Настройки и `normalize` (интервалы, оповещения), `build_client` с журналом вызовов |
| `services/cdata/sync.py` | `sync_customers` (GetReseller → GetCompanies → GetSubscriptions по клиенту; tenant id — из подписки tenant'а), `sync_invoices` (closed, preview, история, кредиты, заказы на кредите), `sync_catalog` (маркетплейсы, цены, отчёты, роли, наши пользователи); `apply_subscription` (поля, даты, цена из `PriceableItems`, очищенная полная карточка в `data.raw`), `apply_customer`, `refresh_marketplaces` |
| `services/cdata/links.py` | Подсказки и связь один к одному |
| `services/cdata/reconcile.py` | Сверка с M365. Подписка C-Data ищется среди подписок tenant'а (`m365_subscriptions`): 1) `OcpSubscriptionId` = id / `commerceSubscriptionId` Graph — **на наших tenant'ах (проверено 2026-10-22) не совпадает ни разу**, оставлено на случай, если где-то совпадёт; 2) тот же продукт (имя без «(NCE)»; «содержит» — только вместе с датой) и **тот же день покупки** (`createdDateTime` Graph = `BillingStartDate` C-Data — совпал во всех 11 парах); 3) тот же продукт и количество, если подходит ровно одна подписка. Каждая подписка tenant'а — одной подписке C-Data. По SKU: куплено в C-Data, в tenant'е, назначено, свободно, из других источников; у каждой подписки — как найдена |
| `services/cdata/alerts.py` | `compute` (из копии), `send_new` (раз на пункт, `cdata_alert_log`), `recipients` |
| `services/cdata/ops.py` | Все изменения (раздел 2) и обновление копии после них (`_refresh`: подписка, подписки клиента, карточка клиента, маркетплейс, кредит, заказы на кредите, роли, реселлер) |
| `tasks/cdata_tasks.py` | `cdata_tick` (60 с), `cdata_sync_now(part)`, `cdata_alerts_daily` (05:00) |
| `routers/cdata.py` | API (раздел 5) |

Фронтенд: `pages/CdataPage.tsx` (`/cdata/*`), `components/Cdata/*`, типы `types/cdata.ts`, вызовы `api.cd*` в `api/client.ts`.
- `cdUtil.ts` — подписи, форматирование, **тексты подсказок `HELP` / `OP_HELP`** (подсказка у каждой кнопки, поля и колонки), поля карточек, `useCdPerms`.
- `cdParts.tsx` — `Tip` / `TipButton` / `Help` / `Stat`, чипы состояния и срока, `KV`, `AllFields`, `CdFieldInput` (поле формы C-Data по `DisplayTemplate`: TextBox, TextArea, Checkbox, Combobox, Numeric, URL, SIPControl, ListView_DL; `DisplayType`: Mandatory / Optional / ReadOnly / Hidden; проверка `Validator`, `MinValue` / `MaxValue`), `SimpleFormDialog`.
- `CdOpDialog.tsx` — **единственный путь к изменениям**: предпросмотр → причина → подтверждение → результат.
- `CdFormFields.tsx` — форма C-Data (покупка, действия, продление, апгрейд) с «טעינת ערכים» для remote enums.
- Вкладки: `CdOverview`, `CdCustomers` (+ `CdCustomerDrawer`), `CdSubscriptions` (+ `CdSubscriptionDrawer`), `CdPurchase`, `CdInvoices`, `CdCatalog`, `CdReports`, `CdAdmin`, `CdOperations`.
- Настройки в «ניהול» → «מודולים ואינטגרציות» → C-Data (`CdSettings.tsx`): «חיבור, סנכרון והתראות», «מתג בטיחות», «יומן קריאות».
- «תיק לקוח» → «רישיונות»: `CdCompanyView.tsx`.

## 4. Права (`app/core/permissions.py`, группа «C-Data — רישיונות Microsoft (חשבון חי!)»)
| Ключ | Уровни | Что |
|---|---|---|
| `cdata.view` | none / read | Все экраны модуля и живое чтение |
| `cdata.orders` | none / write | Операции над подписками и покупка |
| `cdata.customers` | none / write | Клиенты, отделы, пользователи магазина, закрытие аккаунтов |
| `cdata.admin` | none / write | Кредит, special deal, маркетплейсы и цены, роли, реселлер |
| `cdata.settings` | none / read / write | Подключение, синхронизация, оповещения, журнал вызовов, связь клиентов с компаниями |
| `portfolio.licenses` | none / read | Вкладка «רישיונות» в «תיק לקוח» |
Предохранитель `writes_enabled` — только Creator (`require_superuser`).

## 5. API (`/api/cdata`)
- Настройки: `GET|PUT /settings`, `POST /settings/check` (PingPong + GetReseller), `PUT /settings/writes` (Creator, «מאשר»), `POST /sync {part}`, `GET /sync/status`, `GET /requests`.
- Обзор и клиенты: `GET /overview`, `/alerts`, `/customers`, `/customers/{id}`, `/customers/{id}/live`; `PUT|DELETE /customers/{id}/link`, `POST /links/accept`.
- Подписки: `GET /subscriptions`, `/subscriptions/{id}?live_details=`, `/subscriptions/{id}/enum`, `/subscriptions/{id}/upgrade-fields`.
- Счета: `GET /invoices/periods`, `/invoices`, `/invoices/export.xlsx`, `/aggregation`.
- Каталог и покупка: `GET /catalog`, `/catalog/info`, `/marketplaces`, `/marketplaces/{id}/available|services`, `/purchase/products` (кэш сутки), `/purchase/form`, `POST /purchase/enum`, `/purchase/validate`.
- Отчёты и администрирование: `GET /reports`, `POST /reports/run`, `/reports/export.xlsx`, `GET /product-accounts`, `/admin/credit-orders`, `/admin/roles`, `/admin/users`, `/reseller`.
- Операции: `GET /operations`, `POST /ops/{kind}/preview`, `POST /ops/{kind}/execute`.
- «תיק לקוח»: `GET /company/{company_id}`.
Excel-выгрузки: ячейка, начинающаяся с `= + - @`, сохраняется как текст.

## 6. Настройки (`cdata_settings.options`, `store.normalize`)
| Ключ | По умолчанию | Что |
|---|---|---|
| `customers_minutes` | 60 (0 = вручную) | Клиенты и подписки (~90 вызовов за проход) |
| `invoices_hours` | 24 | Счета, кредиты, заказы на кредите |
| `catalog_hours` | 168 | Цены (≈2 МБ), отчёты, роли, наши пользователи |
| `history_months` | 12 (1–36) | Закрытые месяцы; каждый читается один раз |
| `alerts.enabled` | да | Ежедневное письмо (05:00) |
| `alerts.recipients` | пусто = Creator'ы | Получатели оповещений **и писем о каждой операции** |
| `alerts.renewal_days` | 30, 7 | За сколько дней до конца срока NCE |
| `alerts.renewal_monthly` | нет | Помесячные (P1M) подписки «продлеваются» каждый месяц — без оповещения |
| `alerts.refund_window` | да | Подписка в окне отмены с возвратом |
| `alerts.failed_provisioning` | да | Поставка не завершилась |
| `alerts.credit_percent` | 90 | Использован % кредитного лимита |
| `alerts.price_protection_days` | 30 | Конец защиты цены (если не совпадает с концом срока) |
`sync_enabled` — автоматическая синхронизация (выкл. = только «סנכרון עכשיו»).

## 7. Проверка
- `tests/test_cdata.py` — клиент (списки, `WriteGrant`, `NETWORK_ALLOWED`, повторный вход), очистка секретов, синхронизация, защита от короткого списка, связи, сверка, оповещения, колокольчик, письма, операции (предохранитель, право, причина, подтверждение, лимит, done / failed, обновление копии), права роутов.
- `tests/test_modules_hub.py` — ключ `cdata`; `tests/test_rbac_inventory.py` — все роуты защищены.
- `e2e/cdata.e2e.cjs` (`env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY node e2e/cdata.e2e.cjs`): тестовый клиент 9900101 / подписка 9900202 в копии портала, связь и её отмена, вкладка «רישיונות», предпросмотр операции при выключенном предохранителе (кнопка выполнения неактивна), живое чтение реальной подписки, форма покупки без покупки, остальные вкладки, настройки и предохранитель (диалог включения открывается и отменяется). В конце проверяет: предохранитель выключен, операций нет. Только чтение из C-Data.
- На dev (2026-10-22): подключение — только чтение, `writes_enabled` выключен; первая синхронизация — 203 вызова, ни одного метода записи.

## 8. Рекомендации владельцу
- После окончания разработки: **сменить пароль** пользователя API и **ограничить его IP** сервера портала в C-Data.
- Включать предохранитель только на время работы с изменениями; кто и когда включал — в аудите (`CDATA_WRITES_ON/OFF`) и в карточке настроек.
