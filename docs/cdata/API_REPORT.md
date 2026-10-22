# C-Data Marketplace — анализ API (2026-10-22)

C-Data — израильский дистрибьютор, у которого мы (реселлер «T.A Compucenter») покупаем лицензии Microsoft 365 / Azure (CSP, NCE).

- **Магазин:** `https://mp.c-data-cloud.co.il/v/`.
- **API:** «Marketplace Simple API» платформы CCP, описание — [SwaggerHub `MarketplaceSimpleAPI/1.0.0`](https://app.swaggerhub.com/apis/MarketplaceSimpleAPI/MarketplaceSimpleAPI/1.0.0) (OpenAPI 3.0.1, 73 метода, 120 схем).

Анализ сделан по спецификации и по живому аккаунту.
- **Только чтение.** Вызывались исключительно методы чтения (вход, Get*/List*, закрытие своей сессии) — 46 вызовов в двух проходах; скрипт отказывался вызывать что-либо другое. В C-Data ничего не создано и не изменено.
- **Секреты.** Пароль API-пользователя в репозитории и документах не хранится.
- **Данные клиентов.** Здесь только структура и общие цифры, без имён клиентов.

## 1. Как устроен API

| | |
|---|---|
| Базовый адрес | `https://mp.c-data-cloud.co.il/SimpleAPI/SimpleAPIService.svc/rest/<Метод>` (в Swagger — заглушка SwaggerHub; настоящий адрес найден проверкой: без сессии отвечает 401 «Session expired!») |
| Метод HTTP | **все 73 метода — POST**, включая чтение; тело JSON (`Content-Type: application/json;charset=UTF8`), имена полей **чувствительны к регистру** |
| Вход | `POST /GetSessionToken {username, password}` → строка-токен; дальше заголовок `Authenticate: CCPSessionId <token>`; `PingPong` проверяет сессию, `TerminateSessionToken` закрывает |
| MFA | **не поддерживается**: API-пользователь должен быть без MFA (C-Data прямо пишет об этом) |
| Ошибки | XML (WCF `<Fault>`), текст в `<Reason><Text>`; 401 — сессия, 500 — и ошибки данных («Forbidden to get credit limit for own company»), и сбои («Sorry, something went wrong» — например, апгрейд/продление на подписке-tenant) |
| Иерархия | всё — «аккаунты» с `AccountId`: Reseller (мы) → Company (клиент) → Department / User / подписки (Product); подписки Microsoft висят на подписке «Microsoft Organization tenant» (`DependencyAccountId`) |
| Скорость, объём | 0.2–1 с на вызов; большие ответы: цены маркетплейса ~2 МБ (6.6 с), доступные клиенту сервисы ~0.7 МБ, каталог ~0.3 МБ — их надо кешировать и читать в фоне |
| Валюта | USD (у нас и у всех 87 клиентов) |

## 2. Что в нашем аккаунте (на 2026-10-22)

- **Реселлер:** «T.A Compucenter», `AccountId` 1582846, MPN ID есть, 7 маркетплейсов в карточке, 2 своих: «Default marketplace» (1129 сервисов, назначен 87 клиентам) и «MSRP-1%» (1047).
- **Клиенты:** 87, все активные. Заполнены название, домен(ы), адрес, город, индекс, e-mail, `NumericId`; ח.פ (`VATID`) — у 85; `ContractId` — у 3.
- **Каталог:** 1047 сервисов, из них 1040 — Microsoft (NCE, Azure, Dynamics…), 7 — служебные; 4042 ценовые позиции, все USD.
- **Счета:**
  - последний закрытый месяц (09/2026) — 56 клиентов, 166 строк, ~13 164 $ продажи;
  - предварительный текущий (10/2026, обновляется по пятницам) — 53 клиента, 140 строк, ~12 439 $.
- **Отчёты:** 43 готовых (раздел 3.7).
- **API-пользователь:** назначены **все 10 ролей**, включая «Reseller Admin (Advanced)», «Credit Reviewers», «Customer Admin (Advanced)» — то есть полные права покупки, отмены, изменения цен и кредитных лимитов (см. раздел 6).

## 3. Все методы — что отправить и что получить

Легенда: 📖 — только чтение (можно вызывать), ✏️ — изменяет что-то в C-Data / у Microsoft (покупка, деньги, клиенты).

### 3.1 Сессия
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetSessionToken` | `username`, `password` | токен (строка) |
| 📖 `PingPong` | `{}` | пусто, если сессия жива; иначе ошибка |
| 📖 `TerminateSessionToken` | `{}` | закрывает свою сессию |

### 3.2 Реселлеры, клиенты, отделы
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetReseller` | `accountId` (пусто = свой) | карточка: название, ח.פ, домены, адрес, e-mail, валюта, маркетплейсы, MPN ID, банковские данные, менеджер продаж, электронные счета, `BillingStartDate`… |
| 📖 `GetResellers` | `parentAccountId` | суб-реселлеры (у нас 0) |
| 📖 `GetResellerByVatId` | `vatId` | реселлер по ח.פ |
| 📖 `GetCompany` | `accountId` | карточка клиента — те же поля + отрасль, договор, контактные лица, тех. контакт, `CompanyContractEndDate` |
| 📖 `GetCompanies` | `parentAccountId` (наш) | все клиенты первого уровня (87) |
| 📖 `GetCompanyByVatId` | `vatId` | клиент по ח.פ |
| 📖 `GetDepartment(s)` | `accountId` / `parentAccountId` | отделы клиента (для разбивки счёта; у проверенных — нет) |
| ✏️ `CreateReseller`, `UpdateReseller` | карточка | — |
| ✏️ `CreateCompany` | карточка (+ `CreateDefaultAdminUser`, отрасль) | новый клиент с `AccountId` |
| ✏️ `UpdateCompany` | карточка | договор, название, e-mail, домен, адрес, `CustomerId` |
| ✏️ `CreateDepartment`, `UpdateDepartment` | карточка отдела | — |

### 3.3 Пользователи и роли (пользователи портала C-Data, не Microsoft 365)
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetUser` | `accountId` (пусто = я) | имя, e-mail, логин, последний вход |
| 📖 `GetUsers` | `companyAccountId` | пользователи магазина у клиента (у проверенных — нет) |
| 📖 `GetSecurityRoles` | `accountId` | роли и кому назначены |
| ✏️ `CreateUser`, `UpdateUser`, `UpdateSecurityRolesUsers` | — | — |

### 3.4 Подписки (лицензии) — главное
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetSubscriptions` | `parentAccountId` (клиент), `excludeUserLevel` | все подписки клиента |
| 📖 `GetSubscription` | `accountId` подписки | одна подписка — полный набор полей (ниже) |
| 📖 `GetSubscriptionWithAddons` | `accountId` | + дополнения (add-ons) |
| 📖 `GetSubscriptionDependencies` | `accountId` tenant'а | все подписки, висящие на tenant'е |
| 📖 `GetAllProductAccountsWithFieldsReport` | `productName`, `createdBefore` | все аккаунты продукта у всех клиентов с полями (для «Microsoft Organization tenant» — tenant ID у 86 из 87 клиентов) |

**Подписка содержит:**
- **Идентификация:** `AccountId`, `CompanyAccountId`, `ServiceName` / `ServiceDisplayName` (например, «(NCE) Microsoft 365 F1»), `VendorDisplayName`, `AccountState` (Active / Terminated), `ProvisioningStatus` (Completed / ошибка + `ErrorDetails`).
- **Сроки:**
  - `BillingStartDate` — начало;
  - `ContractEndDate` — конец срока NCE;
  - `PriceProtectionEndDate` — до когда цена зафиксирована;
  - `GracePeriodEndDate` и `FullRefundEndDate` — окно отмены NCE с возвратом;
  - `ScheduledTerminationDate`, `AdvancePeriodEndAction` (Renew / Terminate — что будет в конце срока), `HasRenewActionValuesConfigured`.
- **Поля (`Fields`):**
  - **Microsoft:** `Quantity` (кол-во лицензий), `BillingType` («Monthly (with 1-year commitment) - P1Y», «Prepaid…»), `OfferId` (SKU Microsoft, напр. `CFQ7TTC0MBMD:0002:Commercial`), `Segment`, **`MicrosoftTenantId`**, `OcpSubscriptionId` (ID подписки у Microsoft), `OrderId`, `Producttype`, `MPNIDReseller`.
  - **У tenant'а:** `Primarydomainname` (xxx.onmicrosoft.com), `ExistingOffice365customer`, поля GDAP / переносов / MCA.
- **Цена (`PriceableItems`):** закупочная (`PurchasePrice`), продажная (`SalesPrice`), рекомендованная (`SuggestedRetailPrice`), валюта, период обязательства (`CommitementPeriodInMonths`), предоплаты, SKU, тип начисления.

### 3.5 Покупка и изменение подписок
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetPossibleServicesForParent` | `parentAccountId` (клиент) | что этот клиент может купить (с описанием, иконкой, зависимостями, вариантами оплаты, SKU) |
| 📖 `GetFieldsForService` | клиент, `productName`, (`secondaryParentId` — tenant) | поля формы покупки: тип, обязательность, варианты, значения по умолчанию, проверка (regex), min / max |
| 📖 `GetRemoteEnums` | поле, клиент, tenant | значения, которые C-Data берёт у Microsoft (напр. доступные tenant'ы) |
| 📖 `GetServiceInformation` | `serviceName` | описание и условия продукта (HTML) |
| 📖 `GetSpecialProductTermsForService` | `productName` | условия использования продукта |
| 📖 `ValidateFields` | будущая подписка | проверка без создания (результат, поле, ошибка) |
| ✏️ `CreateSubscription` | клиент, `ServiceName`, поля, (`ScheduledDate`, `PurchaseOrderNumber`, `QuoteId`) | **покупка** — новая подписка |
| ✏️ `UpdateSubscription` | `AccountId`, `ServiceName`, поля (`Quantity`…), `AdvancePeriodEndAction` | **изменение количества**, Renew / Terminate в конце срока |
| ✏️ `TerminateAccount` | `accountId`, причина | **отмена** подписки (или удаление клиента / пользователя) |
| ✏️ `RetryLastFailedProvisioning` | `accountId` | повтор неудавшейся поставки |

### 3.6 Действия над подпиской, продление, апгрейд
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetAccountCustomActionsWithFields` | `accountId` | доступные действия с полями формы. **Tenant:** «Create GDAP invitation», «Incoming Transfer», «Migrate to NCE», «Initiate MCA attestation». **Подписка NCE:** «Change status» (приостановить / возобновить) |
| 📖 `GetRemoteEnumValuesForCustomAction` | действие, поле | варианты значений |
| ✏️ `ExecuteAccountCustomAction` | действие + поля | выполнение действия |
| 📖 `GetPossibleServicesForUpgrade` | `accountId` подписки | на что можно перейти (F1 → Business Basic / Premium / с Copilot…) |
| 📖 `GetSubscriptionFieldsForUpgrade` | подписка, целевой продукт | поля формы апгрейда |
| ✏️ `ExecuteSubscriptionUpgrade` | подписка, цель, поля | GUID запроса апгрейда |
| 📖 `GetSubscriptionFieldsForRenew` | `accountId` | что будет при продлении: количество, тип оплаты (варианты Monthly / Prepaid / P1Y / P3Y…) |
| ✏️ `ConfigureSubscriptionRenew`, `ResetDefaultRenewValues` | подписка, поля | заранее задать / сбросить условия продления |

### 3.7 Счета и отчёты
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetLatestInvoices` | (`groupByDepartments`) | счёт последнего закрытого месяца — по клиенту: строки с продуктом, количеством (`UDRCValue`), периодом начисления, закупочной и продажной ценой (за единицу и всего), SKU, `VendorReference` (ID подписки у Microsoft), номером счёта SAP |
| 📖 `GetLatestInvoicesForPeriod` | `year`, `month` | то же за любой месяц |
| 📖 `GetPreviewInvoices` | — | предварительный счёт текущего месяца (обновляется по пятницам) |
| 📖 `GetInvoiceAggregationReport` | `year`, `month` (пусто — текущий) | плоские строки: клиент, ח.פ, продукт, `DaysBilled`, затраты / продажа, номер счёта и строки, PO, отдел |
| 📖 `GetReports` | — | 43 отчёта с параметрами |
| 📖 `ExecuteReport` | имя, параметры (даты…), колонки | таблица (`Columns`, `Rows`). Не вызывался — только список |

**Полезные отчёты:**
- **Microsoft:** «MSCSPSeats / SeatChanges / SeatDelta» (места Microsoft по дням и изменения), «MSCSPSoftware», «MSCSPStorage», «Microsoft Security Report», «Azure Forecast Report», «Azure plan insights».
- **Сроки и продления:** «Renewal Overview», «Scheduled Terminations», «Prepaid billing end date», «Price Protected Services».
- **Поставка:** «Failed provisioning details / statistics», «Waiting provisioning requests».
- **Покупатели и продукты:** «Top products per customer», «Latest customers», «Purchase Order Details».
- **Аудит:** «Audit Log» (по клиенту), «LastLogins», «MFA Users».
- **Деньги:** «Credit Limits», «Discounts», «SpecialDealDiscounts», «Sales Price Changes», «Invoice Aggregation».

### 3.8 Маркетплейсы и цены (что видят наши клиенты в магазине)
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetMarketplaces` | — | наши маркетплейсы (кол-во сервисов, клиентов, режим цен) |
| 📖 `ListMarketplaceServices` | `marketplaceId` | сервисы маркетплейса |
| 📖 `GetAvailableServicesForMarketplace` | `marketplaceId`, фильтры | что можно добавить |
| 📖 `GetMarketplaceServiceCharges` | `marketplaceId`, фильтры | цены: закупка, MSRP, наша цена (`CustomPrice`), прошлая наша цена |
| ✏️ `CreateMarketplace`, `DeleteMarketplace`, `Add/Delete/UpdateMarketplaceServices`, `UpdateMarketplaceServiceCharges`, `AcceptTermsForMarketplaceService` | — | управление магазином и ценами |

### 3.9 Кредит и скидки
| Метод | Отправить | Получить |
|---|---|---|
| 📖 `GetCreditLimit` | клиент | лимит, остаток, валюта, кто и когда поставил, заблокирован ли (для своей компании — запрещено) |
| 📖 `ListCreditCheckOrdersForApproval` | — | заказы, ждущие кредитного одобрения (сейчас 0) |
| ✏️ `SetCreditLimit`, `Approve/DeclineCreditCheckOrder` | — | — |
| 📖 `GetSpecialDeal` | `accountId` подписки | скидка клиента на позицию (базовая цена, % / своя цена, до какого месяца) |
| ✏️ `SetSpecialDeal`, `DeleteSpecialDeal` | — | — |

## 4. Что можно сделать в портале

### Этап 1 — только чтение (безопасно, без риска для денег)
1. **Подключение** — «ניהול» → «מודולים ואינטגרציות» → «C-Data»:
   - адрес, пользователь, пароль (Fernet, никогда не возвращается), «בדיקת חיבור» (`GetSessionToken` + `PingPong`);
   - журнал вызовов, как у Acronis / ScreenConnect;
   - клиент API с белым списком методов — только 📖, как `READ_METHODS` у ScreenConnect.
2. **Синхронизация в фоне (Celery)** в нашу копию `cdata_*`:
   - клиенты и подписки — раз в час;
   - счета — раз в день;
   - каталог и цены — раз в неделю.
   Экраны читают копию, а не C-Data.
3. **Клиент C-Data ↔ компания портала** — один к одному, как Acronis / ScreenConnect.
   - **Предложения:** по **tenant ID** (из модуля Microsoft 365 — самый надёжный ключ: он есть у 86 из 87 клиентов), по доменам, по ח.פ, по названию.
   - **Подтверждает человек.** На dev уже совпадают 2 по tenant и 1 по названию.
4. **Вкладка «רישיונות» в «תיק לקוח»:**
   - **подписки:** продукт, количество, тип оплаты, дата окончания, окно отмены с возвратом, защита цены, закупочная / продажная цена и маржа, статус поставки;
   - **история счетов** клиента по месяцам.
5. **Сверка с Microsoft 365 — самая ценная функция.** У нас уже есть, сколько лицензий **назначено** в tenant'е (модуль M365); C-Data даёт, сколько **куплено**. По `OfferId` / SKU они сопоставляются. Это даёт:
   - «куплено 20, используется 14» — лишние лицензии, деньги, которые клиент или мы платим зря;
   - «используется больше, чем куплено» — пробная или чужая лицензия;
   - лицензия в tenant'е, которой нет в C-Data, — куплена не через нас.
6. **Модуль «C-Data»:**
   - **все подписки всех клиентов** с фильтрами: продукт, клиент, дата окончания, тип оплаты;
   - **маржа** по клиентам и продуктам (продажа − закупка);
   - **счета:** прошлые месяцы и предварительный текущий, Excel;
   - **прайс-лист** с поиском: закупка, MSRP, наша цена.
7. **Напоминания (колокольчик и письма через системный SMTP):**
   - продление NCE через 30 и 7 дней — решить, продлевать ли и сколько;
   - **окно отмены 7 дней** после покупки или увеличения (`FullRefundEndDate`) — проверить, что купили правильно;
   - неудавшаяся поставка (`ProvisioningStatus`);
   - кредитный лимит клиента почти исчерпан;
   - конец защиты цены.
8. **Счета → Priority** (в будущем, только по решению владельца): по счёту C-Data за месяц готовить строки счёта клиенту в Priority — продукт, количество, цена продажи. В первом этапе — только отчёт для бухгалтерии.

### Этап 2 — изменения (только по отдельному решению владельца, каждое — по нажатию человека, с подтверждением и аудитом)
- **Изменить количество лицензий:** `UpdateSubscription` → `Quantity`. Для NCE уменьшение возможно только в окне возврата, увеличение — всегда.
- **Купить продукт клиенту:** `GetPossibleServicesForParent` → `GetFieldsForService` → `ValidateFields` → `CreateSubscription`. Форма строится автоматически по полям C-Data.
- **Продление:** что будет в конце срока — `ConfigureSubscriptionRenew` (количество, тип оплаты) или `AdvancePeriodEndAction` = Terminate (не продлевать).
- **Апгрейд:** F1 → Business Premium и т. п.
- **Приостановить или возобновить** подписку («Change status»).
- **Новый клиент + tenant:** `CreateCompany` + подписка «Microsoft Organization tenant»; **GDAP-приглашение**, перенос от другого партнёра, MCA.
- **Кредитные лимиты, скидки, цены в магазине** — администрирование реселлера.

## 5. Технические заметки для реализации
- **Клиент API.** Один модуль `services/cdata/client.py`: сессия (токен на сессию, повторный вход при 401), белый список методов, журнал `cdata_requests`, тайм-ауты, XML-ошибки → понятный текст.
- **Нагрузка.** Тяжёлые ответы (цены 2 МБ, «что можно купить» 0.7 МБ) — только в Celery и в кеш.
- **Связи.** Подписки Microsoft — дочерние у tenant'а (`DependencyAccountId`); `MicrosoftTenantId` связывает с `m365_tenants.tenant_id`, `OcpSubscriptionId` — с подпиской у Microsoft.
- **Чувствительные поля:**
  - `InitialPassword` — первоначальный пароль администратора tenant'а: никогда не сохранять и не показывать;
  - банковские данные из карточек;
  - `ValidationCode`.
- **Ошибки.** 500 бывает и на допустимом методе для неподходящего типа аккаунта (апгрейд / продление на tenant'е, кредитный лимит своей компании) — показывать как «недоступно для этого аккаунта», а не как сбой.
- **Даты и валюта.** Даты ISO без зоны; валюта — USD.

## 6. Риски и рекомендации
1. **API-пользователь с полными правами и без MFA.** Сейчас у него все роли, включая «Reseller Admin (Advanced)» и «Credit Reviewers». Утечка пароля = возможность покупать, отменять и менять цены для 87 клиентов.
   - Для этапа 1 — отдельный пользователь с минимальной ролью только на чтение (или попросить C-Data создать такую роль).
   - Ограничить вход по IP нашего сервера, если C-Data это поддерживает.
   - Пароль хранить только в портале (Fernet); сменить его после настройки — сейчас он передан в чате.
2. **Покупки и отмены** (этап 2) — деньги и обязательства NCE на год / три года: только по нажатию человека, с понятным подтверждением («это купит 5 лицензий × 12 мес. = …»), отдельным правом и записью в аудит.
3. **Данные клиентов** (ח.פ, адреса, банковские данные, цены) — только в нашей базе, не в git и не в логах.
