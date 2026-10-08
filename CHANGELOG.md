# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Новый модуль: синхронизация «עובדים» ↔ אנשי קשר ללקוח в Priority (docs/PRIORITY_SYNC.md)
- **Две стороны.** Сотрудники компании синхронизируются с контактами её клиента в Priority (номер клиента — из «דף הבית»), в обе стороны. Все 47 колонок контакта Priority по умолчанию стали полями «עובדים»: их названия меняются в каждой компании («שדות») и по умолчанию — в настройках. Пароль портала клиента не синхронизируется никогда.
- **Статус.** «עזב» на портале ↔ «לא פעיל» в Priority, в обе стороны.
- **Когда запускается.** Автоматически каждые 48 часов (настраивается) или кнопкой «סנכרון עכשיו». «בדיקה» показывает, что изменится, ничего не записывая.
- **Удаление сотрудника, связанного с Priority.** Он ждёт 7 дней (настраивается) в состоянии «יימחק». Группа Creator получает письмо: кто будет удалён, кто удалил, когда, ссылка для отмены. После срока контакт удаляется в Priority (если Priority отказал — помечается «לא פעיל»), а сотрудник — с портала.
- **Права в «קבוצות והרשאות»:** `priority_sync.run`, `priority_sync.settings`, `priority_sync.delete`, `priority_sync.cancel`.
- **Настройки — все правила**, раздел «ניהול» → «סנכרון עובדים ↔ Priority»:
  - направление и правило конфликта;
  - создание записей с каждой стороны;
  - что делать, когда контакт удалён в Priority;
  - срок ожидания, удаление или «לא פעיל», на кого распространяется ожидание;
  - письма и дополнительные получатели;
  - направление каждой колонки.

  По умолчанию синхронизация выключена.
- **Миграция `a1c3e5g7i9k1`.** Тесты — `tests/test_priority_sync.py` (Priority в памяти); e2e — `priority-sync.e2e.cjs`.

## [2.13.0] - 2026-10-07

### Права на вкладки Acronis и Microsoft 365 в «תיק לקוח»
- **Новые права в «משתמשים» → «קבוצות והרשאות» → «תיק לקוח»:** «Acronis של החברה» (`portfolio.acronis`) и «Microsoft 365 של החברה» (`portfolio.m365`), уровни אין / צפייה / עריכה — как у остальных вкладок. Вкладки и плитки на «דף הבית» показываются только по ним.
- **Что даёт уровень:**
  - **צפייה** — данные только этой компании: привязанного клиента Acronis или её тенанта M365. Обзоры, отчёты всех клиентов, биллинг и настройки модулей по-прежнему требуют прав самих модулей;
  - **עריכה** — привязка компании к клиенту Acronis; подключение, синхронизация и отключение тенанта M365.
- **Миграция `f9b1d3e5a7c9`.** Группы, которые уже видели эти вкладки, получили новые права автоматически.

## [2.12.1] - 2026-10-07

### Исправлено: «застывание» портала при переходах по верхнему меню
- **Причина.** Пока сканирование Mail2Priority на паузе, сервер отдавал прошедшее время «следующего запуска». Страница Mail2Priority запрашивала его снова и снова — около 45 запросов в секунду. Однопроцессный API и браузер забивались, и клики по разделам (ניהול, תיק לקוח, משתמשים…) не срабатывали примерно 30 секунд.
- **Что изменилось:**
  - на паузе `/worker/schedule` возвращает `paused` и не отдаёт «следующий запуск», на панели показывается «מושהה»;
  - прошедшее время перезапрашивается не чаще раза в 30 секунд;
  - опрос статуса не продолжается после ухода со страницы.

## [2.12.0] - 2026-10-07

### База знаний компании
- **Исправлено.** Создание статьи со связанными статьями («מאמרים קשורים») падало с ошибкой 500 (`MissingGreenlet`). Связывать теперь можно только статьи той же компании.
- **Файлы и диаграммы при создании статьи.** Их можно выбрать сразу, ещё до сохранения: блоки «קבצים מצורפים» и «דיאגרמות מקושרות» в новой статье. После сохранения файлы загружаются, а диаграммы привязываются автоматически.
- **Сообщение об ошибке сохранения** теперь показывает причину.
- **Тесты:** `test_create_article_with_related`, e2e `kb-create.e2e.cjs`.

### Acronis — тарифы и счета партнёрам, колонки отчёта Acronis
- **Колонки отчёта Acronis в «דוח שימוש לתקופה».** Location, Metric unit, Beginning of the billing period, Quota, Production usage, Trial usage, Total usage — включаются галочками; кнопка «כמו הדוח של Acronis». Колонки хранятся в истории (из CSV, отчётов Acronis и API) и выгружаются в Excel / CSV. Миграция `e8a0c2d4f6b8`.
- **Тарифы («תעריפים»).** Всё выбирается на портале:
  - валюта ILS / USD / EUR;
  - НДС добавлять / включён / без и его процент;
  - как брать количество за период;
  - округление количества и сумм;
  - скидка и минимум счёта;
  - строки по любой метрике: цена за ГБ или единицу, бесплатный объём, минимум строки;
  - постоянные платежи, заметки, курс $ для маржи.

  Можно задать тариф по умолчанию, у каждого партнёра — свой тариф или собственные настройки и имя в счёте.
- **Счета («חשבונות ללקוחות»).**
  - расчёт месяца без сохранения;
  - черновики, ручная правка строк, статусы טיוטה / מאושר / נשלח / בוטל;
  - себестоимость из счёта Acronis и маржа;
  - Excel (лист на счёт + сводка), CSV, печать / PDF.

  Ничего не отправляется наружу и не пишется в Priority.
- **Исправлено:**
  - с подключением второго аккаунта (06:06) синхронизация Acronis не завершалась: после ошибки части читался истёкший объект, и запуск оставался «running». Дневная история API тоже не записывалась — конфликт одинаковых имён корней IL и EU. Теперь снимок пишется по подключению, прерванные запуски помечаются, тенант без данных ищется делением пачки пополам;
  - загрузка из Acronis заменяет прежнюю по номеру подключения, даже если подключение переименовали.

### Acronis — потребление за прошлые месяцы прямо из Acronis
- **«טעינה מ-Acronis»** во вкладке «חיוב ושימוש» → «קבצים מ-Acronis»: выбираете диапазон месяцев и подключения, портал загружает данные в фоне. Статусы заданий видны на экране.
- **Как это работает:** для каждого месяца и подключения портал создаёт в Acronis разовый отчёт «Summary for period» (сохраняется только там, без писем), скачивает его и импортирует. Повторно за тот же месяц отчёт не создаётся.
- **Единственная запись в Acronis** — по разрешению владельца от 2026-10-07. Клиент проверяет её строго; любые другие изменения по-прежнему блокируются.
- **SKU из отчётов** пополняют каталог SKU — даже те, которых ещё нет в счетах.
- **История:** проверено, что доступна минимум с 01.2025.
- **Исправлено:**
  - собственный корневой аккаунт подключения больше не считается партнёром;
  - загрузки двух аккаунтов с одинаковым именем больше не затирают друг друга;
  - строка, пришедшая из двух источников за один день, больше не удваивается.
- **Миграция** `d7f9b1c3e5a7`. Тесты: защита записи, формат Summary, цикл загрузки; e2e Acronis — 22 проверки.

### Acronis — несколько подключений; «חיוב ושימוש» объединяет API и CSV
- **Можно подключить несколько аккаунтов или дата-центров Acronis** («חיבור והגדרות» → «+ הוספת חיבור ל-Acronis»):
  - у каждого подключения своё имя, URL, API-клиент, проверка, дерево тенантов и удаление (со своими данными на портале);
  - синхронизация обходит подключения, данные всех показываются вместе;
  - в журнале запросов и в истории синхронизаций видно подключение;
  - в проводнике API — выбор подключения.

  Миграция `c5e7a9b1d3f5`.
- **«חיוב ושימוש»:**
  - строки загруженного CSV привязываются к тенантам из API (один партнёр — одна строка; проверено на FreakControl);
  - Class 1 / Class 2 облачного хранилища вычисляются из API (Class 2 — то, за что Acronis выставляет счёт; сверено с CSV).
- **Тесты:** подключения, привязка CSV.

### Acronis — «חיוב ושימוש»: потребление за период для выставления счетов (docs/acronis/BILLING.md)
- **История потребления по дням:**
  - из API после каждой синхронизации (партнёры, клиенты, юниты, местоположения хранилищ);
  - из загруженных отчётов Acronis «Current usage» (CSV) — прошлые месяцы и аккаунты в других дата-центрах (DEBUG в UK, которого не видит API-клиент il01).
- **Отчёт как «Current usage» Acronis, но настраиваемый:**
  - любой период (месяц или диапазон);
  - расчёт: последний день / максимум / среднее;
  - партнёры (по умолчанию) или клиенты;
  - выбор и порядок метрик, по умолчанию Local Storage used total + Cloud Storage used - Total по каждому местоположению;
  - объединение местоположений, итог в GB, сохранённые представления, Excel/CSV.

  Проверено: DEBUG за июнь 2026 = 45 810,52 / 35 576,44 / 3 096,53 ГБ, как в файле.
- **Загрузка счёта Acronis (xlsx):**
  - каталог SKU (код, описание, единица, себестоимость, DC, заметка);
  - разбивка счёта по клиентам.

  SKU через наш API недоступны (Pricelist API — уровень дистрибьютора, 401).
- **Право** `acronis.billing`. Миграция `b4d6f8a0c2e4`.
- **Тесты:** `tests/test_acronis_billing.py`; e2e Acronis — 21 проверка.

### Новый модуль: Microsoft 365 клиентов (docs/m365/README.md)
- **Подключение клиента одним кликом:**
  - одно мультитенантное приложение Entra у CloudApps; администратор клиента подтверждает согласие (admin consent), возврат на `/m365/consent`;
  - одноразовый state, проверка тенанта и выданных прав;
  - запасной вариант — приложение, зарегистрированное у клиента;
  - демо-тенант для Creator;
  - пошаговая инструкция регистрации приложения прямо в настройках (адрес возврата и права с кнопкой копирования).
- **Только чтение в Microsoft 365:** клиент Graph пропускает только GET (+ токен и `$batch` только с GET); журнал всех запросов.
- **Ежедневная синхронизация** (Celery `m365_tick`, час настраивается) и кнопка «סנכרון עכשיו». Что читается:
  - пользователи со всеми полями и руководителем;
  - лицензии каждого пользователя;
  - купленные, используемые и свободные лицензии;
  - даты продления или окончания подписок (trial, grace);
  - 2FA: зарегистрированные методы, обязательна ли, MFA per-user;
  - администраторы;
  - Security defaults и Conditional Access;
  - последний вход и активность по сервисам, размер ящиков и OneDrive.

  Что не удалось прочитать (нет права / P1), показано отдельно.
- **Экраны** (обзор, компании, пользователи, лицензии и продления, безопасность и 2FA, отчёты, настройки):
  - KPI;
  - быстрые фильтры (без 2FA, неактивные 30 дней, админы, заблокированные с лицензией);
  - карточка пользователя;
  - карточки лицензий с подписками;
  - покрытие 2FA;
  - 10 готовых отчётов с Excel / CSV;
  - вкладка «Microsoft 365» в «תיק לקוח»;
  - плитка на «דף הבית».
- **Пользователи → «עובדים» компании** автоматически:
  - имя, email, телефоны в израильском формате, должность, отдел, руководитель;
  - ушедшие (заблокированы, удалены, без лицензии) помечаются уволенными, вернувшиеся восстанавливаются.
- **«עובדים» → контакты клиента в Priority** (`CUSTPERSONNEL_SUBFORM`):
  - номер клиента — из нового поля «מספר לקוח ב-Priority» на «דף הבית» (тип поля `priority`; добавлен в шаблоны и страницы);
  - предпросмотр по каждому сотруднику: создать / обновить (было → станет) / неактивен;
  - отправка только после одобрения;
  - ушедшие из M365 помечаются неактивными автоматически ночью (опция);
  - поля настраиваются (always / empty / never) — максимум полей контакта по `$metadata`;
  - пароль сайта и флаги не трогаются, контакты не удаляются;
  - история отправок.
- **Права:** `m365.view`, `m365.priority`, `m365.settings`; флаг модуля `m365`. Миграция `a3c5e7f9b1d3`.
- **Тесты:** `tests/test_m365.py`; e2e `m365.e2e.cjs` (16). Поле «מספר לקוח» распознаётся при импорте компаний.

## [2.11.0] - 2026-10-05

**Выпуск:**
- модуль Acronis (только чтение);
- новый «דף הבית» компании с именованными шаблонами;
- импорт компаний из Excel с сопоставлением колонок;
- переработанные отчёты Acronis.

**Production:** при деплое применяются 5 миграций (`a6b8c0d2e4f6` … `f2a4b6c8d0e2`). Acronis не работает, пока не подключён в «Acronis → חיבור והגדרות». Виджеты «דף הבית» во всех сохранённых страницах выключаются (кроме заметок); прежний шаблон становится «תבנית ברירת מחדל».

### «דף הבית»: шаблоны с именами, применение к компании, ширина «רבע», виджеты выключены по умолчанию
- **Виджеты по умолчанию:** «שורת נתונים», «מצב הגיבויים (Acronis)», «מאגר מידע» и «הסתרת שדות ריקים» выключены во всех компаниях (миграция выключила их и в уже сохранённых страницах); «לוח הערות» включён.
- **Несколько шаблонов с именами** (таблица `portfolio_home_templates`):
  - управление в «ניהול» → «חברות» → «תבניות דף הבית»: создание, редактирование структуры (разделы, поля, типы, ширина, виджеты), переименование, «по умолчанию», дублирование, удаление;
  - со страницы компании — «שמירת המבנה כתבנית…»: новый шаблон или вместо существующего.
- **«החלת תבנית» на странице компании.** Если есть дочерние компании, окно спрашивает, применять ли шаблон и к ним.
- **Применение без потери данных:**
  - заполненные поля не меняются;
  - недостающие поля и разделы появляются;
  - поля и разделы, которых нет в шаблоне, исчезают только если пустые;
  - контакты, текст, описание и теги сохраняются;
  - в уведомлении — сколько сохранено, добавлено и удалено.
- **Импорт из Excel:** выбор шаблона для новых компаний; новые поля добавляются в выбранный шаблон.
- **Новая ширина раздела** «רבע» (четверть).
- **Миграция** `f2a4b6c8d0e2`: прежний шаблон перенесён как «תבנית ברירת מחדל», колонка `system_settings.portfolio_home_template` удалена.
- **API:**
  - `/portfolio-home/templates` (CRUD);
  - `POST /portfolio-home/{id}/apply-template`;
  - `PUT /portfolio-home/template` удалён.
- **Тесты:** `test_portfolio_home.py` (CRUD, слияние, применение с дочерними), e2e `company-home.e2e.cjs` — 19 проверок.

### «תיק לקוח»: «הוסף חברה» — одна компания или импорт из Excel
- Кнопка открывает меню из двух пунктов: «חברה אחת» (прежняя форма) или «ייבוא מ-Excel» (тот же мастер с сопоставлением колонок, что в «ניהול»).
- Форма одной компании:
  - ошибки (например, занятый идентификатор) показываются, а не теряются в консоли;
  - пустой идентификатор создаётся автоматически;
  - после создания сразу открывается «דף הבית» новой компании.
- e2e `company-home.e2e.cjs` — 14 проверок.

### Импорт компаний из Excel с сопоставлением колонок (docs/PORTFOLIO_HOME.md § Импорт)
- **Мастер как у сотрудников:** файл → «מה נכנס לאן» → проверка без записи → импорт → отчёт. Одна строка — одна компания.
- **Куда может идти колонка:** имя, slug, родительская компания, активность, описание, теги, любое поле страницы «בית» (из шаблона), контакт (до 3 на строку) или новое поле с выбором типа и раздела. Значения сразу видны на странице «בית» компании.
- **Автоподсказки:** по прошлому импорту, названию колонки, известным синонимам и содержимому (телефоны, почта, IP, ссылки). Пустые колонки пропускаются.
- **Существующие компании:** пропустить или дополнить их страницу; пустые ячейки ничего не стирают.
- **Значения:** телефоны, сохранённые числом, получают ведущий 0; да/нет, даты и числа нормализуются.
- **Опции:** добавить новые поля в шаблон «דף הבית»; запомнить сопоставление.
- **Шаблон Excel** со всеми полями страницы «בית».
- **Удалено:** старый `/companies/import-excel`.
- **Миграция** `e1f3a5b7c9d1`.
- **Тесты:** `tests/test_company_import.py`; e2e `admin.e2e.cjs` проверяет сопоставление и значения на «בית».

### «דף הבית» компании переработана (docs/PORTFOLIO_HOME.md)
- **Сводка вверху:**
  - шапка: родитель и дочерние компании ссылками, короткое описание, теги;
  - плитки модулей: сотрудники, статьи, карты сети, диаграммы, заметки, состояние бэкапов Acronis. Каждая открывает свою вкладку и видна только при наличии права и включённом модуле.
- **Разделы настраиваются полностью:**
  - поля с типами: телефон и почта — ссылки, URL, IP, да/нет, дата, число, длинный текст; у значений есть кнопка копирования;
  - контакты (имя, роль, телефон, почта) и свободный текст;
  - ширина (треть / половина / вся), порядок, удаление;
  - 11 готовых разделов в «הוספת סעיף».
- **Настройки страницы:** что показывать (плитки, Acronis, база знаний, заметки) и «скрывать пустые поля».
- **Карточка базы знаний:** закреплённые и недавно изменённые статьи.
- **Редактирование черновиком:** «שמירה» / «ביטול» с подтверждением; при уходе со страницы с несохранёнными правками браузер предупреждает.
- **Шаблон для незаполненных страниц:**
  - сохраняется со страницы (`companies:write`);
  - просмотр и сброс — «ניהול» → «חברות» → «תבנית דף הבית»;
  - «הוספת סעיפים חסרים מהתבנית».
- **Данные:** `portfolio_data` версии 2; старые данные переводятся автоматически, тип поля угадывается.
- **Новый API:** `/portfolio-home/{id}` и `/portfolio-home/template`. Миграция `d9e1f3a5b7c9`.
- **Поиск компании** в боковой панели ищет по всем данным страницы.
- **Исправлено:**
  - тексты доски заметок были на русском;
  - кнопки правки и удаления были видны без права записи;
  - при быстрой правке заголовка и текста терялось одно из полей;
  - правки в последние полсекунды терялись при уходе со страницы;
  - удаление шло без подтверждения;
  - старая страница меняла данные компании до сохранения, и «отмена» не возвращала их;
  - двоеточие у латинских названий полей стояло не с той стороны («:Acronis»);
  - страница была фиксированной высоты, контент обрезался;
  - создание заметки для несуществующей компании давало 500;
  - у кнопки раскрытия списка компаний не было подписи для доступности.
- **Тесты:** `tests/test_portfolio_home.py`, e2e `company-home.e2e.cjs` (12).

### Acronis — «דוחות» переработаны (docs/acronis/README.md)
- **Галерея готовых отчётов.** 21 отчёт в 7 темах с описанием; по клику отчёт открывается и сразу формируется. Темы:
  - исправность — без успешного бэкапа, критичные, без плана, без расписания, отключённые;
  - сводка по клиентам и проблемные клиенты;
  - планы защиты;
  - объём — по клиенту, крупные и устаревшие архивы, облако против локального хранения;
  - потребление и облачное хранилище для счёта;
  - алерты — критичные за неделю, бэкап за месяц;
  - инвентарь, версии агентов, низкий CyberFit.
- **Сохранённые отчёты — карточки** со значком расписания; меню: расписание, копия, удаление; поиск по отчётам.
- **Пошаговый редактор** (5 шагов с пояснениями). Колонки упорядочиваются стрелками.
- **Результат:** карточки итогов, сортировка по клику на заголовок, поиск по строкам, печать / PDF.
- **Новые уровни:** «תוכניות הגנה» (план × клиент) и «התראות» (за период, по важности и категории).
- **Новые фильтры:** нет следующего бэкапа, CyberFit не выше N, только клиенты / планы с проблемами.
- **Кнопка «דוח ללקוח»** на странице клиента Acronis.
- **Тесты:** `test_report_alert_and_plan_levels_and_summary`; e2e Acronis — 18 проверок.

### Acronis — этап 3: тренды, потребление, рассылка, связь с компаниями
- **Тренды:**
  - ежедневные снимки `acr_daily` после полной синхронизации;
  - алерты по дням за 90 дней;
  - графики на SVG — статусы, объём, «без бэкапа» и отключённые, алерты; цвета проверены валидатором палитры;
  - раздел в обзоре и вкладка у клиента.
- **Отчёт «שימוש ומכסות»:** потребление, квоты и процент по каждому сервису, единицы, названия на иврите.
- **Рассылка отчётов по расписанию:** ежедневно, раз в неделю или раз в месяц, по израильскому времени, Excel или CSV, через системный SMTP; кнопка «שליחה עכשיו»; статус последней отправки.
- **Связь клиента Acronis с компанией портала** и вкладка Acronis в «תיק לקוח».
- **Task Manager (activities):** тяжёлый и ненадёжный на рабочем API — не синхронизируем, подробности в README. Пагинатор получил режим `cursor_only`.
- Миграция `c8d0e2f4a6b8`.
- Тесты: расписание рассылки, отчёт по потреблению; e2e Acronis — 13 проверок.

### Acronis — этап 2: мониторинг всех клиентов и конструктор отчётов (docs/acronis/README.md)
- Изучен реальный аккаунт: 347 тенантов, 1664 ресурса, 580 архивов, ~18,5 тыс. алертов. Находки записаны в README: токен клиента для хранилищ; `usages` только для тенантов одного родителя; клиенты, закрывшие доступ партнёру; наносекунды во времени; поля атрибутов.
- Локальная копия только для чтения (`acr_*`, миграция `b7c9d1e3f5a7`). Синхронизация в Celery: полная ~70 с раз в час, алерты раз в 10 минут, настраивается.
- `/acronis`:
  - **обзор** — KPI, статусы, объём по виду хранилища, проблемные клиенты, худшие устройства, крупнейшие по объёму;
  - **клиенты** — таблица и переключатель с поиском и последними; страница клиента: устройства, архивы, хранилища и потребление с квотами, алерты, контакты;
  - **устройства** — фильтры статуса и типа, «без бэкапа 2+ дней»;
  - **карточка устройства** — защита по модулям, архивы с объёмами, точки восстановления в реальном времени, алерты, железо;
  - **алерты** — фасеты, фильтры, подробности.
- **Конструктор отчётов по бэкапам:**
  - уровни: устройство, архив, клиент;
  - фильтры, выбор колонок, сортировка, группировка по клиенту, итоги;
  - 5 готовых отчётов, сохраняемые шаблоны;
  - экспорт в Excel (RTL, раскраска по статусу) и CSV.
- Права: новое `acronis.reports`.
- Тесты: `tests/test_acronis.py` (отчёты, разбор времени, атрибуты), `e2e/acronis.e2e.cjs` (10).

### Новый модуль Acronis Cyber Protect Cloud — этап 1, только чтение (docs/acronis/)
- Страница `/acronis`:
  - подключение (дата-центр, Client ID, secret — зашифрован);
  - проверка: токен → API client → его тенант → дети;
  - дерево тенантов (партнёры, папки, клиенты, юниты);
  - журнал всех запросов к Acronis;
  - вкладка «חוקר API» для Creator — GET на любой `/api/...`.
- Клиент `services/acronis/client.py` только читает: наружу уходят лишь GET и запрос токена, остальное блокируется локально (`ReadOnlyViolation`). Тест `tests/test_acronis.py`.
- Права `acronis.view` / `acronis.settings`, флаг модуля `acronis`, миграция `a6b8c0d2e4f6`.
- Справочник `docs/acronis/API.md` (около 1100 строк) по официальным OpenAPI-спецификациям 12 API. Учтено в клиенте:
  - токен для одного тенанта — обмен базового токена (`jwt-bearer` + `assertion` + `scope`);
  - кэш до `expires_on`.
- Рекомендация: API client создавать под Read-only administrator — вторая защита на стороне Acronis.

## [2.10.0] - 2026-10-03

### Шаги на production после выпуска
- `sudo bash scripts/install_tls_helper.sh`, затем «החל על האתר» в «ניהול» → «תעודת SSL». Шаблон nginx изменился: основной вход теперь удаляет `X-Portal-Ingress` и `Cf-*`.
- Удалённый доступ выключен по умолчанию. Включение — по `docs/REMOTE_ACCESS.md` (Cloudflare, `scripts/install_cloudflared.sh`, «ניהול» → «גישה מרחוק»).

### Удалённый доступ через Cloudflare Tunnel + Access (Duo) — опционально, по умолчанию выключено (docs/REMOTE_ACCESS.md)
- **Новый раздел «ניהול» → «גישה מרחוק» (Creator).** В нём:
  - включение функции, адреса прямого входа и туннеля, порт туннеля;
  - Team domain и теги AUD Cloudflare Access;
  - проверка на каждом запросе; бесшовный вход (email или username, разрешённые группы, доверие Duo Cloudflare, сессия только через туннель, срок, выход через Access, показ формы входа);
  - пути без Access, доверенные прокси;
  - проверки (cloudflared, JWKS, «моя проверка входа»), пошаговая инструкция, журнал удалённых входов;
  - карточка в «סקירה».
- **nginx** (`servicedesk-nginx`): основной вход всегда удаляет `X-Portal-Ingress` и `Cf-*`; при включённой функции открывается вход `127.0.0.1:<port>` для cloudflared. После обновления помощник нужно переустановить на каждом сервере.
- **Backend:**
  - `services/remote_access.py` — проверка подписанного `Cf-Access-Jwt-Assertion` (RS256, JWKS, `aud`, `iss`, `exp`), fail-closed;
  - `RemoteAccessMiddleware`;
  - сверка email пользователя портала с личностью Cloudflare;
  - `GET /auth/sso/status`, `POST /auth/sso/cloudflare` через `issue_session`, claim `ing=tunnel`;
  - Duo портала возвращает на адрес туннеля;
  - ссылки в письмах — по выбранному входу.
- **Frontend:**
  - автовход на `/login` через туннель и кнопка «כניסה כ-…»;
  - выход закрывает и сессию Access;
  - перезагрузка страницы, если сессия Access истекла.
- **`scripts/install_cloudflared.sh <token>`.**
- **Тесты:** `tests/test_remote_access.py` (5), расширены `test_tls.py` и `e2e/admin.e2e.cjs`.
- **Миграция** `f5a7b9c1d3e5`.

### Документация
- `docs/REMOTE_ACCESS_PLAN.md`: анализ и план удалённого доступа (Cloudflare Tunnel + Access с Duo, бесшовный вход по подписанному `Cf-Access-Jwt-Assertion`, разделение входов в nginx, webhook-и через туннель).

## [2.9.0] - 2026-10-02

### WhatsApp: исправления
- Документация: как получить диапазоны IP Meta (AS32934, RADb) для файрвола (docs/WHATSAPP_MODULE.md, «Подключение»).
- Meta: входящие сообщения не приходили — приложение не было подписано на события WhatsApp Business-аккаунта (webhook только подтверждался). «בדיקת חיבור» теперь проверяет `subscribed_apps`, новая кнопка «רישום האפליקציה לאירועים» (`POST /whatsapp/test/meta-subscribe`). WABA ID нужен для проверки.
- Пароль портала виден в журнале обращения и в симуляторе, а не «••••••». Настройка «להציג את הסיסמה ביומן הפניות» (`ticket.log_password`), по умолчанию включена. Если её выключить, пароль снова скрывается и не сохраняется.
- В сообщении об успехе не было логина и пароля портала. Бот искал «סיסמה לאתר» в `PHONEBOOK`, а она хранится в контактах клиента — `CUSTOMERS('…')/CUSTPERSONNEL_SUBFORM` (`EPIL_SITEPASS`). Теперь контакт ищется там по имени, при одноимённых — по email, затем по телефону. Сохранённые настройки переведены автоматически (`normalize_flow`).
- Из текста тикета убран блок «שם / טלפון / דוא"ל / חברה»: заголовок по умолчанию пуст, имя и время уже есть в строке записи. Сохранённый старый шаблон по умолчанию заменяется автоматически (`OLD_DEFAULTS`), изменённый вручную — остаётся.

### Новый модуль WhatsApp → Priority (docs/WHATSAPP_MODULE.md)
- Бот открывает тикеты в Priority из WhatsApp по ТЗ:
  - идентификация по телефону в PHONEBOOK; «не распознан» — отказ;
  - приветствие с данными клиента и инструкциями;
  - сбор текста и до N файлов по M МБ, команды «סיימתי» / «ביטול»; «קריאה חדשה» во время сбора — часть описания;
  - проверка, что описание есть;
  - один тикет: клиент, все тексты, файлы;
  - при ошибке — поиск созданного тикета по уникальному `{ref}`, сообщение «не удалось подтвердить» и статус «לבדיקה»;
  - итоговое сообщение: номер, ссылка на портал, логин и пароль из Priority, предупреждение о лишних файлах;
  - лимит: не больше 3 открытых сегодня тикетов в статусах «שיבוץ לטכנאי» / «קריאה חדשה».
- Всё настраивается на портале:
  - провайдер: Meta Cloud API, Green-API (webhook или опрос) или симулятор;
  - бренд: имя, номер, логотип, подпись;
  - Priority: подключение Mail2Priority или своё, MOCK;
  - слова команд, режим старта, выбор компании, тайм-аут;
  - файлы, лимит тикетов (статусы, контакт или клиент);
  - шаблоны тикета, поля для входа на портал;
  - каждое из 26 сообщений: вкл/выкл, текст, плейсхолдеры, предпросмотр;
  - письма команде.
- Кнопки проверки: соединение с провайдером, тестовое сообщение, Priority, проверка номера (контакты, открытые тикеты, наличие пароля).
- Полный журнал:
  - карточка каждого обращения: статус, клиент, тикет, файлы, хронология в виде чата со всеми шагами Priority, ошибками и статусами доставки;
  - панель: провайдер, последний webhook / опрос, очередь, обращения за сегодня и за 7 дней, ошибки за 24 ч;
  - фильтры и поиск;
  - действия: «ניסיון חוזר», «סימון כטופל», ручное сообщение клиенту.
- Симулятор чата на портале: проходит настоящий сценарий и Priority, ответы бота никуда не уходят.
- Права `whatsapp.journal` и `whatsapp.settings`, флаг модуля `whatsapp`. Миграция `e3f5a7b9c1d3`. Задачи `whatsapp_process` / `whatsapp_tick` / `whatsapp_retry`.
- Тесты: `tests/test_whatsapp.py` (12), `e2e/whatsapp.e2e.cjs` (15).

## [2.8.0] - 2026-10-01

### «ניהול» — единый модуль администрирования (docs/ADMIN_MODULE.md)
- Новая страница `/admin/:section` с разделами: סקירה, חברות, דואר יוצא, מודולים, גיבוי ושחזור, תעודת SSL, אבטחת כניסה (по правам). На телефоне разделы показываются вкладками. Старые адреса (`/companies`, `/global-smtp`, `/companies/:id/smtp`, `/ssl`) перенаправляют на новые.
- Настройка SSL портала перенесена из меню профиля в «ניהול» → «תעודת SSL».
- «סקירה»: `GET /system/overview` — версия, SMTP, последний бэкап, SSL, Duo, Redis и предупреждения.
- Исходящая почта: новый `services/system_mail.py`. Все сервисы без собственного SMTP шлют через системный SMTP из «ניהול»; fallback `resolve_any_smtp` на SMTP модуля доменов убран. Свой SMTP остался у «מעקב דומיינים» и Mail2Priority.
- SMTP: выбор безопасности (STARTTLS / SSL / без шифрования) и имя отправителя (миграция `d8f0b2c4e6a8`), relay без логина, «оставить сохранённый пароль», удаление пароля. Тест проверяет значения формы и шлёт на указанный адрес, а не на `recipients`. Таблица «кто через что шлёт». Для каждой компании — получатели и, при необходимости, свой сервер. `GET /smtp/global` больше не отвечает 404.
- Уведомления о тикетах — RTL HTML на иврите с названиями полей формы, вместо английского plain text. Удалён старый `email_service.py` (только STARTTLS, `print`).
- Компании:
  - убран `limit=100` (101-я компания пропадала);
  - slug генерируется и проверяется: дубликат даёт 409, а не 500;
  - запрет циклов родителя;
  - переключатель «פעילה»; неактивные скрыты из выбора компании;
  - поиск, счётчики сотрудников, статей и тикетов, локаль `heIL`;
  - удаление показывает, что будет удалено, и требует ввести имя;
  - импорт xlsx/xls/ods/csv по точным заголовкам (раньше «שם מלא» считался именем), с колонками «חברת אם» и «פעילה», отчётом по строкам и шаблоном;
  - аудит изменений.
- Тесты: `tests/test_admin.py`, `e2e/admin.e2e.cjs` (25 проверок). `e2e/ssl.e2e.cjs` переведён на `/admin/ssl`.

### Страница «תעודת SSL»: две минуты ожидания и ложные ошибки
- Очередь помощника nginx останавливалась навсегда (`servicedesk-nginx.path` → `unit-start-limit-hit`). Причина: юнит `.path` (`DirectoryNotEmpty`) срабатывал и на временный файл приложения, который ещё не переименован. Помощник выходил, оставив каталог непустым, systemd тут же перезапускал его, пока не сработал лимит запусков. После этого каждый `GET /tls/status` ждал ответа 120 с.
  - Исправление: `spool()` работает, пока inbox не опустеет; у сервиса `StartLimitIntervalSec=0`, у `.path` задан `TriggerLimit*`; при установке выполняется `reset-failed`.
  - Приложение теперь ждёт подхвата запроса не дольше 8 с, если помощник не запущен (`systemctl is-active`), и показывает команду для исправления.
- Живая проверка HTTPS проверяла имя `localhost` (первое в списке), поэтому действительный сертификат Let's Encrypt помечался «לא מאושרת / שם לא תואם». Теперь проверяется имя, которое покрывает активный сертификат.
- В истории было около 50 событий от тестов. Откаты «השינוי לא אושר» писались от имени `system`, а `test_tls.py` такие события не удалял. Очистка исправлена, накопленный мусор удалён.
- Загрузка портала: JS отдавался без сжатия (3,6 МБ). В шаблон сайта у `servicedesk-nginx` добавлен gzip, а страницы в `App.tsx` загружаются лениво (`React.lazy`). Основной бандл теперь 690 КБ (222 КБ в gzip); через внешний адрес dev-сервера страница SSL открывалась за 2 минуты, теперь за 9 с.
- **На production после обновления:** выполнить `sudo bash scripts/install_tls_helper.sh` и один раз нажать «החל על האתר», чтобы шаблон с gzip попал в nginx.

## [2.7.0] - 2026-10-01

Deploy: automatic (`update.sh` runs migration `c7e9a1b3d5f7`, the `mail_templates` table). No manual steps. The texts work with the built-in defaults until Creator edits them. Check the system SMTP with «שליחת בדיקה אליי».

### 2026-10-01: Login details and password resets by e-mail
- **New user:** the portal e-mails the login details: portal address, user name and temporary password. "שליחת פרטי הכניסה במייל" is on by default and can be unchecked.
- **Password reset:** the new temporary password is e-mailed too, with its own checkbox.
- **Editable texts** (Creator, "מיילים למשתמשים" on the users page):
  - subject and text with placeholders `{name} {username} {email} {password} {portal_url} {admin}`;
  - one attachment, e.g. a Duo guide;
  - a preview with sample values, a test e-mail to yourself, and "ברירת מחדל".
- **Default texts:** when nothing was written, a Hebrew default is used. It explains the first login (changing the temporary password) and that turning on the two-factor login (Duo) is mandatory, with the exact steps in the portal.
- **If the e-mail fails** (no SMTP, or a send error), the user is still created or reset, and the admin sees the reason. Sending uses the system SMTP; the portal address comes from the Duo settings or the current address.
- **Password generator:** the create and reset dialogs have a strong password generator and a show/hide button.
- **Backend:** table `mail_templates` (migration `c7e9a1b3d5f7`), `services/user_mail.py`, `routers/mail_templates.py`. The result of sending is written to the audit log.
- **Tests:** `tests/test_user_mail.py` (4); `e2e/user-mail.e2e.cjs` (10 checks, no real e-mail sent).

## [2.6.0] - 2026-10-01

Deploy: automatic. `update.sh` runs migrations `a5c7e9b1d3f5` (folder colors) and `b6d8f0a2c4e6` (KMS search trigger, fills existing articles) and restarts the services. There are no manual steps. Employee settings convert on read, so there is no data migration.

The version is now set in every place: package.json, the package-lock root, version.ts, the FastAPI app (`/api/docs`) and the README.

### 2026-10-01: Employees module reworked — field schema, field editor, Excel import wizard
- **Analysis:** `docs/EMPLOYEES_MODULE.md` describes the old module, 13 problems, the new schema and the exact rules of how Excel columns map to portal fields. Real data on this host showed companies hiding every system field and recreating them as own fields. As a result, names were imported as "Employee N", and an «מייל» column went into the hidden system e-mail field and became invisible.
- **Field schema v2** (`services/employee_fields.py`, stored in `companies.employee_settings`; v1 is converted on read, so no data migration):
  - ordered fields, with one order for the table, form, export and template;
  - types: text, long text, e-mail, phone, number, date, select, yes/no, link; values are validated on the server;
  - shown / in table / required flags and select options;
  - own fields get stable keys, so they can be renamed; old keys are kept;
  - the employee name can be built from chosen fields, e.g. first + last name;
  - deleting an own field deletes its values (the editor shows how many employees have one).
- **Field editor:** drag or ↑↓ to reorder; rename, type, visibility, table, required, options, add or delete fields, the name fields and the page title.
- **Import wizard:** file → column mapping → dry run → import.
  - Every column gets a suggested field with its reason: earlier import of this company / same name as a field / known name / recognized by content / new field. The type of a new field is guessed from the values.
  - Aliases of a hidden system field go to the visible own field with the same meaning, and hidden fields are never suggested.
  - The header row and sheet are detected automatically and can be changed.
  - Existing employees can be updated, skipped or added again. They are matched by e-mail, user name or name, also when the e-mail is kept in an own field.
  - New fields and select options are created on import, and the mapping is remembered.
  - .xls, .ods and .csv (UTF-8 / Windows-1255) are supported, and so is the template download.
- **Fixed:**
  - an empty header cell shifted every later column;
  - leading zeros of phones and IDs stored as numbers were lost;
  - unknown columns were dropped silently;
  - re-import created duplicates;
  - .xls failed;
  - the Russian word in a Hebrew dialog;
  - `/companies/:id/employees` loaded forever;
  - export was hidden from read-only users, and the settings button was shown to them.
- **Page:**
  - the status filter with counts and search in all fields;
  - bulk "left" / "active again" / delete (`POST /bulk-status`);
  - typed cells (mailto / tel / links / ✓ / dates), double click to edit, a Hebrew data grid.
- **Tests:** `tests/test_employees.py` (9) and `e2e/employees.e2e.cjs` (15 checks, stable). All 13 companies' stored settings convert and validate. 486 backend tests pass.

### 2026-10-01: Knowledge base — import several files at once
- **New:** "ייבוא מאמרים מקבצים" imports many files in one go, and every file becomes its own article. The dialog is `components/KnowledgeBase/KbImportDialog.tsx`.
- **Adding files:** pick several files, or drop them on the dialog. Files dropped from the computer on the sidebar open the dialog too; dropped on a folder, they go into that folder.
- **Before import:** there is a target folder. Unsupported types, files over 50 MB, empty files and duplicates are marked and skipped before upload. Up to 100 files per run.
- **During import:** files go to the existing import endpoint one at a time. Each file shows its state, warnings and an "open" link; failed files can be retried, and the run can be stopped after the current file. A summary closes the run.
- **Tests:** `e2e/kb-sidebar.e2e.cjs` has 29 checks now, including the multi-file import into a folder and a file dropped on a folder row.

### 2026-09-30: Same page width everywhere
- **The problem:** Domains, the domain page, Mail2Priority, SSL and «דיווחים והצעות» had their own centered `maxWidth` of 1300–1600 px, so their working area was narrower than on ניהול / משתמשים. משתמשים had no inner padding (8 px from the edge instead of 32).
- **The fix:** all pages use the full width with the same padding as ניהול (`p: { xs: 1.5, md: 3 }`). Checked at 1920 px: every page is 1856 px wide and starts 32 px from the edge.

### 2026-09-30: KB sidebar, second stage — KMS on the same panel, modern folders, mobile header, search per company
- **New folder look** in both sidebars:
  - folders are rounded tinted tiles with eight colors, chosen in the folder menu (`color` on `kb_folders` / `kms_folders`, migration `a5c7e9b1d3f5`, validated by the API);
  - counts are pills, and nesting guides take the folder color;
  - articles have thin outline icons;
  - menus are rounded, with a shadow.
- **Internal KMS** now uses the shared sidebar (`KbSidebar`): folders and articles in one tree, item menu, drag and drop, pins, colors, content search, keyboard. The trash is in the "⋯" menu, and `?zone=&open=` links open an article.
- **KMS bugs found and fixed:**
  - `/kms/search` never found anything: `search_vector` had no trigger. Migration `b6d8f0a2c4e6` adds the trigger (title, content, tags) and fills the existing articles.
  - `/kms/tree` omitted `folder_id`, so a folder's article list was always empty.
  - The editor moved an edited article to the selected folder, usually the top level.
  - Deleting a folder cascade-deleted its subfolders and dropped their articles to the top level, bypassing the trash. Subfolders now move up to the parent.
  - Parents were not checked against zone and owner, and cycles were not checked. The same `check_parent` as the KB is now used.
  - The search query was concatenated into the URL without encoding.
- **KB search:**
  - `GET /search?company_id=` searches inside one company; the sidebar uses it.
  - Only word characters reach `to_tsquery`, so `'`, `:` or `&` in a query no longer cause a 500. The same applies to KMS.
- **Mobile header** (`Header.tsx`): below `md` the navigation moves to a ☰ drawer and the KB search to its own row. Before, every page was wider than a phone screen. On phones the KB list button is labelled "מאמרים ותיקיות".
- **Tests:**
  - backend: `tests/test_kms_tree.py` (4), new cases in `tests/test_kb_tree.py`; 472 backend tests pass;
  - e2e: `e2e/kms-sidebar.e2e.cjs` (7), and `e2e/kb-sidebar.e2e.cjs` now has 26 checks, including the color from the menu.

### 2026-09-30: Knowledge base sidebar («מאגר מידע») reworked
- **Analysis:** `docs/KB_SIDEBAR_UX.md` lists 10 bugs and the usability issues of the old panel, with what was fixed.
- **Bugs fixed:**
  - the open article inside a folder was never highlighted;
  - a folder dropped into its own subfolder formed a cycle, and the whole branch vanished;
  - `PUT /kb/reorder` and the folder endpoints accepted items and parents of another company (IDOR);
  - content search ran on every keystroke, but its results were never shown;
  - every pin created an article version;
  - Enter on a row started a drag instead of opening the item;
  - subfolders could not be created from the UI;
  - deleting a folder flattened its content to the top level instead of moving it to the parent.
- **New panel** (`frontend/src/components/KnowledgeBase/`):
  - The tree shows article counts per folder, "empty folder" hints and nesting guides.
  - Expanded folders are remembered, and opening an article (also by link) reveals it.
  - Each item has a menu (⋮, right click or the keyboard): new article or subfolder here, import here, rename, move to…, pin, export the folder, copy the link, delete.
  - Drag and drop works before, after or into a folder, with a drop indicator. Touch uses a long press.
  - Pinned items are shortcuts at the top.
  - Search covers titles, tags, folders and article content, with the folder path and highlighted matches.
  - The keyboard follows the WAI-ARIA tree pattern (RTL).
  - The sidebar can be resized and hidden. On mobile it is a drawer.
  - Batch export has a filter, select all and folder paths.
- **API** (`routers/knowledge.py`):
  - tree integrity checks (`_check_parent`) on create and update of folders and articles, and on reorder;
  - reorder accepts only items of this company;
  - deleting a folder moves its content one level up and returns `moved_to`.
- **Tests:**
  - `tests/test_kb_tree.py` (3), `kbTree.test.ts` (8), `e2e/kb-sidebar.e2e.cjs` (25 checks, stable over 4 consecutive runs);
  - 466 backend tests pass;
  - the Mail2Priority API tests no longer depend on the real pause state of the host.
- **Known, not in this change:** the global header (`Header.tsx`) overflows on phone widths and shifts every page sideways; that needs a separate fix.

## [2.5.0] - 2026-09-30

Deploy: automatic (`update.sh` runs migration `f4d6a8c0e2b3` and restarts api, worker and beat). No manual steps.

### 2026-09-30: Mail2Priority — pause scanning
- **New:** a «עצור סריקה» / «חדש סריקה» button on the panel (permission `mail2priority.journal:write`, audited).
  - While paused, no scheduled or manual pass runs: «הפעל כעת» is disabled and the API answers 409. «נסה שוב» and the company choice only queue the email.
  - A pass that is already running stops before the next email, writes «⏹️» to its log, and still expunges the emails it has processed.
  - The pause is stored in the database (migration `f4d6a8c0e2b3`), survives restarts, and shows who paused and when.
  - After resume, the next scheduled pass runs one interval later.
- **Tests:** a pause/resume API case and a worker-loop stop case; 463 backend tests pass.
- **Deploy:** `alembic upgrade head`, restart api, worker and beat, build the frontend.

### 2026-09-30: Guide — production behind FortiGate on port 4444
- `deployment_guide.md` has a new section for the production move: a new subnet and external IP, a FortiGate VIP and policy, the port `portal.cloudapps.co.il:4444`, split DNS, outbound access, and the SSL and Duo settings.
- **Key point:** forward 4444 → 4444, not → 443. The http:// → https:// redirect (nginx 497) uses the port the request arrived on.
- No code change is needed.

### 2026-09-30: Dev host lost its address after a reboot (no code change)
- **The problem:** after the reboot DHCP gave the host 10.0.0.11 instead of 10.0.0.12, so the site at 10.0.0.12 was unreachable.
- **The fix:** 10.0.0.12 is now a fixed second address in `/etc/netplan/90-servicedesk-static-ip.yaml`; the DHCP address stays.
- **Note:** from the internet, getupway.com is reachable only from allow-listed IPs; that is by design.

## [2.4.0] - 2026-09-30

Deploy (automatic update, then on each server):
1. `update.sh` must install the new Python packages (`imap-tools`, `pyspnego`) and run `alembic upgrade head` (migration `e2b4d6f8a0c1`).
2. Restart `servicedesk-api`, `servicedesk-worker` **and `servicedesk-beat`**: beat carries the new Mail2Priority tick.
3. For the http:// → https:// redirect on the HTTPS port: `sudo bash app/scripts/install_tls_helper.sh`, then press "Apply" on the SSL page.
4. Mail2Priority starts in MOCK mode and without permissions: grant `mail2priority.*` to the groups that need it, and check the connections with the test buttons in its settings. The server must be able to reach the mail server's IMAP/SMTP ports and Priority.

### 2026-09-29: Mail2Priority — why emails were not processed, and test buttons in the settings
- **Diagnosis on the dev host:** every pass ended with `[Errno 110] Connection timed out`.
  - `webmail.mailee.co.il` (37.19.114.146) answers only port 443 from this host (62.56.232.13); IMAP 993/143 and SMTP 587/465/25 time out. Other IMAP servers (Gmail, Office 365) are reachable from here, so the block is on the mail provider's side, probably an IP allow-list. The provider has to open IMAP for this IP, or give the right host.
  - The saved Priority credentials are refused as well: `ApiUser` gets HTTP 401 on `pr.compu-center.co.il/…/test/`.
- **Fixes:**
  - IMAP connections time out after 30 s; before this, an unreachable server hung the pass for minutes.
  - The last run log explains the connection error in Hebrew: timeout, DNS, refused, login.
  - Port 143 now uses STARTTLS as the settings hint says; the original always used SSL.
- **Test buttons next to each settings section:**
  - Priority, IMAP (login, folder, how many emails the scan date covers) and SMTP (login only, no email sent), through `POST /api/mail2priority/settings/test/{priority,imap,smtp}`. They use the values typed in the form; an empty password means the stored one.
  - An attachment check (file name + size against the typed rules) and a scan agent check (beat alive, next and last pass, the error line of the last log).
- **Tests:** `tests/test_m2p_checks.py` and a new case in `test_m2p_api.py`; 459 backend tests pass.

### 2026-09-29: Mail2Priority module (support mailbox → Priority service calls)
- **What:** the standalone Mail2Priority service is now a portal module at `/mail2priority`, with the tabs לוח בקרה, ייבוא אנשי קשר and הגדרות.
  - The mailbox is scanned on a schedule. For each email the module opens a Priority ticket for the sender's contact, or appends a reply to an `SC########` ticket.
  - Attachments go to the ticket. Wix and שידורית form emails are parsed.
  - The customer gets an auto-reply. Processed emails get a subject prefix and are moved.
  - The journal has «נסה שוב» and a manual company choice for Many Companies. Customer contacts can be imported from Excel.
  - The business logic (docs/mail2priority/PLAN.md v14) is ported unchanged, together with all 8 original test files.
- **Replaced with the portal's stack:**
  - SQLite → PostgreSQL (migration `e2b4d6f8a0c1`);
  - the separate `FERNET_KEY` → the portal `ENCRYPTION_KEY`;
  - APScheduler in the API process → a Celery beat tick every 10 s plus Redis state and a lock (one pass at a time, fail closed without Redis);
  - the sync DB session in a thread → `AsyncSession.run_sync` in the Celery task;
  - Jinja2 / vanilla JS → React + MUI pages.
- **New in the portal:** permissions `mail2priority.journal`, `mail2priority.settings` and `mail2priority.contacts`, the module switch `mail2priority`, and audit events for settings changes and contact imports.
- **Deliberate differences from the original:**
  - the counters and the last log survive restarts;
  - an interval change applies on save;
  - IMAP UIDs are stored as BIGINT;
  - GET of the settings creates no row.

  Details are in docs/PROJECT_STATE.md §5.15.
- **New dependencies:** `imap-tools==1.15.0` and `pyspnego==0.12.2`. They were checked with `pip install --dry-run` in a clean venv.
- **Tests:** 93 new tests, 450 backend tests pass in total; vitest passes and the frontend builds.
- **Deploy:**
  1. `pip install -r requirements.txt` and `alembic upgrade head`.
  2. Restart the API, the worker and **beat** (beat carries the new tick).
  3. Build the frontend.
  4. The module starts in MOCK mode: no real tickets until MOCK is switched off in the settings.
  5. Stop the old standalone service if it watches the same mailbox.

### 2026-09-29: http:// on the HTTPS port redirects instead of "400 Bad Request"
- **The problem:** on production, `portal.cloudapps.co.il:11443` typed without `https://` opened as http:// and nginx answered "400 — The plain HTTP request was sent to HTTPS port". The certificate itself was fine.
- **The fix:** the helper template now has `error_page 497 =308 https://$host:$server_port$request_uri;` in the HTTPS server block, so plain HTTP on any HTTPS port goes to https:// on the same port.
- **Checked on the dev host:** `http://…:11443/ssl` redirects with 308 to `https://…:11443/ssl`.
- **Deploy:** after the next deploy, re-install the helper and press "Apply" on the SSL page, or re-apply the current state.

## [2.3.1] - 2026-09-29

Deploy: automatic. Then, on each server that uses the SSL page: `sudo bash app/scripts/install_tls_helper.sh` (installs the queue units, may restart api / worker).

### 2026-09-29: Portal SSL works under systemd NoNewPrivileges (production)
- **The problem:** on production the SSL page showed `sudo: The "no new privileges" flag is set`, because the API unit is hardened with `NoNewPrivileges=yes`. `/api/tls/status` answered 500, and uploading the `*.cloudapps.co.il` certificate could not work.
- **Queue mode, no sudo needed:**
  - the app drops a request into `/var/lib/servicedesk-tls/in`;
  - `servicedesk-nginx.path` starts the helper as root, which validates the request as before;
  - the answer appears in `/var/lib/servicedesk-tls/out`.

  `install_tls_helper.sh` creates the directories and the units. The app uses the queue when it is available and falls back to sudo otherwise.
- **Hardened units:** when `servicedesk-api` or `servicedesk-worker` has `ProtectSystem`, the script adds a drop-in with `ReadWritePaths` for `backend/data/tls` and the queue, then restarts the services.
- **Clearer errors:**
  - `/tls/status` never answers 500;
  - a storage write error on upload has a clear message;
  - a certificate that covers none of the site names (e.g. `*.cloudapps.co.il` with only `172.22.15.120` and `localhost`) says which name to add.
- **Checked on the dev host:** under `setpriv --no-new-privs`, sudo is refused but status and apply go through the queue in under a second. 340 tests pass.
- **After deploy, on production:** run `sudo bash app/scripts/install_tls_helper.sh`.

## [2.3.0] - 2026-09-29

Deploy: automatic (includes migration `d1a3c5e7f9b2`). Then, once on each server that uses the SSL page: `sudo bash app/scripts/install_tls_helper.sh`.

### 2026-09-29: Portal SSL on a non-standard public HTTPS port (NAT, e.g. pfSense 11443)
Migration `d1a3c5e7f9b2` (`system_settings.tls_https_port`). Re-install the helper on each server: `sudo bash app/scripts/install_tls_helper.sh`.
- **New setting "פורט HTTPS חיצוני".** Use it when port 443 of the external IP is taken and the firewall forwards another port.
  - nginx listens on 443 and on that port.
  - The HTTP→HTTPS redirect goes to `https://$host:<port>`, and so do the browser reachability check and the jump after applying.
  - A port change goes through confirm-or-revert.
- **Server names:** `localhost` and IP addresses no longer need to be covered by the certificate, but at least one name must be.
- **Checked:** port 11443 on the dev host's real nginx (listen, redirect, revert). New tests cover the helper template with a port, invalid ports and IP names.
- **Docs:** `deployment_guide.md` explains pfSense NAT, NAT reflection / DNS override, Cloudflare "DNS only", Let's Encrypt DNS-01 and the Duo URL with a port.

## [2.2.2] - 2026-09-28

Deploy: automatic. Then, once on each server that uses the SSL page: `sudo bash app/scripts/install_tls_helper.sh --reconfigure --diff`.

### 2026-09-28: SSL helper template keeps the site's logs, caching and timeouts
- **Found with `--diff` on production:** taking over the hand-made nginx site would have dropped its own log files, the browser caching of static files and `proxy_connect_timeout`.
- **What the template now has:**
  - `access_log` / `error_log` from `nginx.json`, path-validated;
  - `location ^~ /assets/`: 1 year, `immutable` (Vite file names are content-hashed);
  - `/static` cached for 7 days, `proxy_connect_timeout 30s` and `index index.html`.
- **The install script** reads `access_log`, `error_log` and the `proxy_pass` address from the current site when it writes `nginx.json` (with `--reconfigure` for an existing file). The default API address is `http://127.0.0.1:8000`.
- **Checked on the dev host:** the helper was re-installed and re-applied (HTTP, HTTPS and API are 200; `/assets/` sends `expires` and `immutable`).
- **Production, after the next deploy:** run `sudo bash app/scripts/install_tls_helper.sh --reconfigure --diff`.

## [2.2.1] - 2026-09-28

- **Fix for the production deploy of 2.2.0.** `pip install -r requirements.txt` failed with ResolutionImpossible: `certbot` and `pdfminer.six` need a newer `cryptography` than the pinned 44.0.0. The dev host had silently upgraded it to 50.0.1 when certbot was installed. `cryptography` is now pinned to `50.0.1`, the version all tests run with.
- **Check before every release:** the requirements are resolved in a clean virtualenv with `python3 -m venv /tmp/x && /tmp/x/bin/pip install --dry-run -r requirements.txt`.
- **Deployed to production** by GitHub Actions (run 36425251277, success). `update.sh` runs pip, migrations, the restart of api / worker / beat, the build and a health check. The SSL helper still has to be installed by hand on production if it is needed.
- **SSL helper on production:** the owner ran `install_tls_helper.sh` there and it succeeded (user `servicedesk`). Production runs in a closed network without a domain; `getupway.com` is the test domain of the dev host. The docs now say so.

## [2.2.0] - 2026-09-28

Domain monitoring rebuilt (full DNS / mail / SSL / registration report per domain, integrations, Excel export), feedback button with screenshots, Cisco Duo two-factor login, SSL management of the portal's own site, and fixes.

**Deploy to a server (in this order):**
1. `cd backend && venv/bin/pip install -r requirements.txt`. New packages: `dnspython`, `httpx`, `tldextract`, `duo_universal`, `certbot`, `certbot-dns-cloudflare`; `python-whois` was removed.
2. `alembic upgrade head`. Migrations `d4a6c8e0f2b1`, `e5b7d9f1a3c4`, `f6c8e0a2b4d5`, `a7d9f1b3c5e7`, `b8e0a2c4d6f8`, `c9f1b3d5e7a9`.
3. Restart **api, worker and beat**. New Celery tasks: `scan_domain`, `scan_all_domains_periodic`, `tls_issue`, `tls_renew_daily`, `tls_revert_unconfirmed`.
4. `cd frontend && npm run build`.
5. Once per server, as root: `sudo bash scripts/install_tls_helper.sh`. This is needed only for the SSL page; the current nginx is not changed until "Apply" there.
6. Outbound access the server needs:
   - DNS (53) and WHOIS (43);
   - HTTPS to RDAP, crt.sh, Cert Spotter, HackerTarget, InternetDB, Duo (`api-*.duosecurity.com`) and Let's Encrypt;
   - SMTP (25) to the domains' mail servers.

   Inbound: ports 80 and 443 for HTTPS / Let's Encrypt HTTP-01.

### 2026-09-28: Duo — the redirect URI must be https://
- Turning 2FA on failed with Duo's `invalid_grant: Redirect URI 'http://getupway.com/login/duo-callback' must begin with 'https://'`. The Duo dialog had pre-filled the portal URL from a page opened over HTTP.
- The portal URL in the Duo settings now accepts only `https://`, with a Hebrew 422 message; the dialog suggests the https:// form of the current address.
- `redirect_base` upgrades an http:// base to https:// when the portal serves HTTPS (`tls_https`). Otherwise it returns a clear error instead of sending the user to a Duo error page.
- On this host the stored value was fixed to `https://getupway.com`.
- Tests added to `test_mfa.py`.

### 2026-09-28: Portal SSL — no more lock-out when HTTPS is not reachable
Incident: the owner issued a Let's Encrypt certificate for getupway.com and turned on the HTTP→HTTPS redirect. The router forwards only port 80 to this host, so browsers outside could not open HTTPS and the site "hung"; the login POST of an already open page also broke, because a 301 turns it into a GET. Access was restored by keeping HTTPS on without the redirect. Migration `c9f1b3d5e7a9` (`system_settings.tls_pending`); re-run `sudo bash scripts/install_tls_helper.sh` on every server.

- **Confirm or revert:** a risky change (HTTPS on/off, redirect or HSTS on) is reverted automatically after 3 minutes unless the SSL page confirms it from the new address (`POST /api/tls/confirm`, Celery task `tls_revert_unconfirmed`). A banner shows a pending change.
- **Browser check first:** to force HTTPS, the page first turns HTTPS on without the redirect, then checks from the user's own browser that `https://<host>` opens. Only then does it turn the redirect on; otherwise it explains that port 443 or the certificate is the problem.
- **Redirect code:** the HTTP→HTTPS redirect is now `308`, which keeps the request method.
- **HSTS:** the API no longer sends a fixed one-year `Strict-Transport-Security` header. HSTS comes only from nginx, and only when it is enabled in the SSL settings.

### 2026-09-28: SSL certificate management of the portal's own site (Let's Encrypt, upload, self-signed)
Migration `b8e0a2c4d6f8` (`tls_certificates`, `tls_events`, `system_settings.tls_*`). New deps: `certbot==5.8.0` and `certbot-dns-cloudflare==5.8.0`.
**One-time root step on each server:** `sudo bash scripts/install_tls_helper.sh`. Then `pip install -r requirements.txt`, `alembic upgrade head`, restart api / worker / beat (new tasks `tls_issue` and `tls_renew_daily`), and `npm run build`.

- **Creator page `/ssl`** ("תעודת SSL של הפורטל" in the user menu). It shows what the site actually serves (a live check over 127.0.0.1:443 with SNI) and has the site settings: server names, HTTPS on/off, HTTP→HTTPS redirect, HSTS.
- **Certificate sources:**
  - Let's Encrypt, free: HTTP-01 through the ACME webroot, with a reachability test first; or DNS-01 through a Cloudflare integration, which also works for internal servers and wildcards. Staging mode is available. Issuance runs in Celery.
  - Upload: PEM/DER files or pasted text, or PFX/P12. Encrypted keys, chain reordering, and checks that the key matches and the certificate is not expired are supported.
  - Self-signed, for internal hosts.
- **Automatic renewal:** daily at 04:15 UTC, 30 days before expiry; the active certificate is re-applied to nginx. Creator gets an e-mail when the active certificate expires within 14 days.
- **The only privileged piece is the root helper** `/usr/local/sbin/servicedesk-nginx` (`scripts/tls/servicedesk-nginx`), run through a sudoers rule limited to that one command.
  - It writes the portal's nginx site from its own template, taking only validated flags and names, and reads certificates only from the app store after an openssl key/certificate check.
  - It runs `nginx -t` and rolls back on failure, keeps backups, and picks the `http2` syntax for the installed nginx version.
- **Takeover of the nginx site:** the existing file is not touched until the first "Apply". If that file already serves HTTPS, a warning is shown first.
- **Keys:** private keys stay on the server (0600) and are never returned by the API.
- **Tests:** `backend/tests/test_tls.py` (parsing, PFX, chain order, helper template, API; the helper and certbot are fakes) and `frontend/e2e/ssl.e2e.cjs` (with `E2E_APPLY=1` it really switches nginx and reverts).
- **On this host:** the helper is installed and nginx is now portal-managed, still HTTP-only as before; the new file matches the old one plus the ACME location. HTTPS on/off, rollback, and a Let's Encrypt staging request were verified.

### 2026-09-27: Two-factor login with Cisco Duo
Migration `a7d9f1b3c5e7` (`users.mfa_enabled`, `mfa_enabled_at`; `system_settings.duo_*`, `portal_url`). New dependency `duo_universal==2.3.1`. Deploy: `pip install -r requirements.txt`, `alembic upgrade head`, restart the API, `npm run build`. The server needs outbound HTTPS to `api-*.duosecurity.com`.

- **Duo Web SDK v4 (Universal Prompt).**
  - Creator enters the Client ID, the Client Secret (encrypted, never shown again) and the API hostname under "אימות דו-שלבי (Duo)" on the Users page, and can test the connection there.
  - The same dialog sets the name sent to Duo (username or e-mail) and the portal URL used for the redirect back.
- **Per user, off by default.**
  - A user can turn two-factor on for themselves from the user menu; one successful Duo login is required first.
  - Creator can turn it on or off for anyone from the 2FA column on the Users page. **Only Creator can turn it off.**
- **Login:** after the password, the browser goes to Duo and returns to `/login/duo-callback`, where the session token is issued.
  - The pending login is kept in Redis for 10 minutes and can be used once.
  - A password change or logout-all between the two steps cancels it.
  - Without Redis, two-factor login fails closed.
- **When Duo is unreachable,** only Creator users can request a one-time 6-digit code by e-mail: valid 10 minutes, 5 attempts, a new code at most once a minute. Everyone else sees "Duo unavailable" with a retry button.
- **When Creator switches Duo off,** accounts with two-factor on log in with the password alone. This is audited, and the settings dialog shows a warning.
- **Audit events:** `LOGIN_PASSWORD_OK`, `LOGIN` with `details.mfa`, `MFA_DUO_FAILED`, `MFA_DUO_UNAVAILABLE`, `MFA_EMAIL_SENT`, `MFA_EMAIL_FAILED`, `MFA_ENABLE`, `MFA_DISABLE`, `DUO_SETTINGS`, `LOGIN_MFA_SKIPPED`.
- **The login page is now in Hebrew** and shows the server's message, for example the lockout text, instead of a generic English error.
- **Tests:** `backend/tests/test_mfa.py` (8). The four pre-session MFA routes are added to the `PUBLIC` list of `test_rbac_inventory.py` on purpose.

### 2026-09-27: Feedback — closing e-mail to the reporter; red-panda icon saved
Migration `f6c8e0a2b4d5` (`feedback_reports.reporter_notified_at`, `reporter_notified_by`, `reporter_message`).

- **"עדכן את המדווח במייל"** on the report card (Creator) e-mails the technician who sent the report and sets the status at the same time.
  - Starting texts are provided for "טופל" (separate ones for a bug, a suggestion and a question), "בטיפול" and "לא יטופל", and can be edited before sending.
  - The e-mail shows the status and quotes the original report; Reply-To is the Creator who sent it.
  - The endpoint is `POST /api/feedback/{number}/notify-reporter`. If sending fails, it returns 502 and the status is not changed.
  - The card shows when the reporter was notified and by whom. A closed report whose reporter was not notified shows a hint; the list marks notified reports.
- **The red-panda icon** approved by the owner is saved as `frontend/src/assets/brand/red-panda.svg`, with PNG renders at 64, 128, 256 and 512 and a README. `backend/app/assets/red-panda-128.png` is now embedded in both feedback e-mails. The PNGs were rendered with headless Chrome through `playwright-core`: open the SVG in a page sized N×N and take a screenshot with `omitBackground: true`.

### 2026-09-27: Feedback button (red panda) — bug reports and suggestions by e-mail
Migration `e5b7d9f1a3c4` (tables `feedback_reports`, `feedback_attachments`; `system_settings.feedback_recipients`). Deploy: `alembic upgrade head`, restart the API, `npm run build`. Screenshots are stored in `backend/data/feedback/`, which is not part of the `pg_dump` backups.

- **Floating button** with a hand-drawn red-panda SVG on every page for signed-in users.
- **Opening the form** captures the visible page automatically. The form has: bug / suggestion / question, severity, title, description, steps to reproduce, expected and actual result.
- **Screenshots:** up to 6. Capture the page again, take a real browser screen capture (HTTPS only), paste with Ctrl+V, drag in, or attach a file. Each screenshot can be marked up with a rectangle, an arrow or a pen.
- **Optional technical data:** recent JS errors and `console.error`, failed API calls (axios interceptor), recent pages, screen and browser. It is kept in memory only and sent only with a report.
- **After submitting:**
  - the report is stored and e-mailed to `system_settings.feedback_recipients` (empty = all Creator users);
  - SMTP: the system SMTP, otherwise the domain module's SMTP;
  - screenshots are inline, the diagnostics are attached as JSON, Reply-To is the author, and the mail links to the report;
  - the recipient on this host is set to alex@cloudapps.co.il: the Creator account's own address is a placeholder.
- **Creator page `/feedback`** ("דיווחים והצעות" in the user menu): status workflow, screenshots, diagnostics, internal note, resend e-mail, delete, recipient settings.
- **Security:** submitting needs any signed-in user, limited to 20 per hour; everything else is Creator only. Images are validated with Pillow (PNG/JPEG/WEBP/GIF only, 8 MB each, 25 MB total). Files are served only through the API with `CSP default-src 'none'`.
- **Other:** `frontend/src/version.ts` (`APP_VERSION`) replaces the version hard-coded in `Footer.tsx`. `domain_email_service` can now send attachments and inline images (`MailAttachment`, `resolve_any_smtp`).
- **Tests:** `backend/tests/test_feedback.py`, `frontend/e2e/feedback.e2e.cjs`.

### 2026-09-27: Domain monitoring — clearer "certificate does not match the name"
- The `tls.hostname_mismatch` finding now lists the names the certificate covers, its owner name (CN), and which name is missing.
- The advice now suggests what to do: add the name to the certificate, install a separate one, or point the name elsewhere.
- The SSL tab shows the certificate's names on hover and marks a mismatch explicitly.
- Found on `mailee.co.il`: its root name returns the mail server certificate `webmail.mailee.co.il`, which does not include `mailee.co.il`.

### 2026-09-27: Tabs no longer jump on hover (whole app)
- The global `button` / `button:hover` / `button:focus` rules in `frontend/src/index.css` hit every MUI component, because MUI renders `<button>` too. On hover a tab was filled blue with unreadable text and shifted 1px (`translateY`); after a click it kept a 2px focus outline.
- The rules now apply only to plain buttons (`button:not(.MuiButtonBase-root)`). MUI components use their own theme styles, so the intended 1px lift of `MuiButton` from `theme/index.ts` stays.

### 2026-09-27: Domain monitoring — Excel export
- "ייצוא לאקסל" on the domain list exports everything into one workbook; the same button on a domain page exports that domain only. Endpoints: `GET /api/domains/export.xlsx` and `GET /api/domains/{id}/export.xlsx`, both need `domains:read`.
- Built by `app/services/domain_export.py` from the latest full scan of each domain.
- 16 right-to-left sheets with filters and a frozen header: domains, findings (coloured by level), registration and owner, contacts, DNS names, DNS records, names that no longer exist, MX, SPF/DMARC/DKIM, blacklists, SSL certificates, web, name servers, IP addresses, changes (last 90 days, or the whole history for one domain), and data sources.
- Values that start with `=` are written as text, never as formulas. All 44 domains take about 2 s and 200 KB.

### 2026-09-27: Domain monitoring rebuilt
Migration `d4a6c8e0f2b1` (tables `domain_scans`, `domain_changes`, `domain_integrations`; new columns in `domains` and `domain_settings`; the module SMTP password is moved to `smtp_password_enc`, Fernet). New Python deps: `dnspython`, `httpx`, `tldextract` (`python-whois` removed). Deploy: `pip install -r requirements.txt`, `alembic upgrade head`, restart **api, worker and beat** (new tasks `scan_domain`, `scan_all_domains_periodic`), then `npm run build`.

- **Domain page** `/domains/:id` (click a domain in the list). Tabs:
  - overview with findings and advice;
  - registration and owner: registrant, contacts, registrar, dates, statuses, history, raw WHOIS;
  - every DNS name found, with IPs, IP owner (ASN) and source; all records, a type filter and CSV export;
  - mail: MX, PTR, provider, SMTP/STARTTLS, SPF lookup count, DMARC, DKIM, MTA-STS, TLS-RPT, BIMI, blacklists;
  - SSL and web for up to 25 names: TLS versions, HTTPS redirect, security headers;
  - name servers: authority, SOA serial, delegation, open recursion, DNSSEC, AXFR;
  - security: open ports and CVEs from Shodan InternetDB, VirusTotal, Safe Browsing, AbuseIPDB;
  - history: changes, past scans, sent e-mails.
- **Full scan engine** `app/services/domain_intel/`, fully async:
  - runs in Celery on demand and nightly at 01:30 UTC;
  - names come from crt.sh, Cert Spotter, HackerTarget, a wordlist, AXFR and the optional integrations;
  - the last 30 reports are kept; changes between scans are recorded and can be e-mailed (NS, MX, registration, blacklist, invalid certificate; all DNS changes / new names optional).
- **Optional integrations** (dialog "אינטגרציות"): Cloudflare (several accounts, exact zone records, import of all zones), SecurityTrails, VirusTotal, AlienVault OTX, Google Safe Browsing, AbuseIPDB. Keys are encrypted and write-only. Without any of them the scan still uses every public source; each keyless source can be switched off.
- **List page:** health column, owner / DNS provider / mail provider, filters, sorting by any column (sorting did not work before), 7-day change feed, check buttons only for users with write access.
- **Settings:** module SMTP or the system SMTP, notification days and types, e-mail template; recipients can be paused.
- **Fixed** (docs/DOMAIN_EVALUATION.md):
  - an expired or mismatched certificate returned no date and no alert (M1);
  - mail-only domains without an A record were flagged as errors (M2);
  - `.il` WHOIS without expiry crashed (M3);
  - "check now" blocked the whole API (M4);
  - only one e-mail was sent when both expiries fell on the same day (M5);
  - expired items never alerted (M6);
  - URLs were not normalized, and renaming to an existing domain gave a 500 (M8);
  - UI issues: buttons shown without permission, wrong "added" count (M9);
  - the module SMTP password was stored in plain text, port 465 was not supported and login errors were ignored (M10);
  - `.xls` was accepted but could not be read, and a header-less Excel file lost its first row (M11);
  - the domain name was not HTML-escaped in e-mails (M12).
- Celery tasks of the module are bound to `celery_app`: a `shared_task` queued from the API went to Celery's default broker, not Redis.
- Tests: `backend/tests/test_domains.py` (34), `frontend/e2e/domains.e2e.cjs` (16 checks).
- After the first scan of all 44 domains:
  - DS records are read directly from the parent zone's server, because systemd-resolved answered DS queries with SERVFAIL and every signed zone looked unsigned;
  - a signed zone without DS at the registrar is now a warning ("DS missing"), not "DNSSEC invalid"; dnspython's signature check needs a newer `cryptography`, so it is reported as unknown and trust is decided by matching DS to the KSK;
  - an NS name with one dead address among several working ones is a warning, not a failure;
  - privacy-proxy owners ("Registration Private") are shown as hidden;
  - a TLD without public registry data (`.gr`) is no longer a check error.

### 2026-09-27: Domain monitoring analysis
- Added `docs/DOMAIN_EVALUATION.md`: review of the domain tracking module (13 bugs, M1–M13, verified on the 44 live domains), what DNS/WHOIS/RDAP/crt.sh data is actually obtainable, and the plan to keep the tables and API while rewriting the check engine and adding a per-domain page. No code changed yet.

## [2.1.0] - 2026-09-27

Production was updated to this version on 2026-09-27 by the Claude agent on the production server; `update.sh` now uses `git fetch` + `reset --hard origin/main`, so it works with the rewritten history.

Diagram module rebuilt on self-hosted draw.io, and diagrams linked to knowledge-base articles. Deploy: `alembic upgrade head` (migrations `b7d4e2a9c1f0`, `c3e8f1a2d4b6`), then `npm run build`. The build installs draw.io into `vendor/drawio` and needs internet access the first time. nginx needs the `location ^~ /drawio/` block from `deployment_guide.md`.

### 2026-09-27: Diagrams linked to KB articles
- Update: diagrams open in a new tab, both from the linked-diagrams block and from links in the article text, so the article stays open.
Migration `c3e8f1a2d4b6` (table `kb_article_diagram_links`). Deploy: backend first, then `npm run build`.

- **Linked diagrams under an article.**
  - The diagram toolbar button "מאמרים מקושרים (N)" replaces "קישור למאמר", which only copied a URL; it opens a checklist of company articles.
  - Linked diagrams appear under the article, next to its attachments, with previews and names; a click opens the diagram.
  - In edit mode the article can also link or unlink diagrams itself ("קשר דיאגרמה").
  - Links are limited to one company, need `portfolio.kb:write`, and cascade when either side is deleted.
- **Diagram link inside the article text.**
  - New editor toolbar button "קישור לדיאגרמה": pick a diagram and give the link your own text (defaults to the selected text or the diagram name).
  - Links look like `/portfolio/<company>/diagram?open=<id>`; the portfolio page opens the diagram from `?open=`, and clicks in an article navigate without a page reload.
- **Fixed.**
  - Saving only a preview no longer changes a diagram's "updated" date.
- **Tests.**
  - `test_article_diagram_links`, a sanitizer test for diagram links, and 6 new e2e checks in `e2e/diagram.e2e.cjs` (21 in total).
  - 226 backend tests pass.

### 2026-09-26: Diagram editor replaced with self-hosted draw.io
Implements option A of `docs/DIAGRAM_EVALUATION.md` and fixes D1–D13 there. Deploy: backend first (`alembic upgrade head` → migration `b7d4e2a9c1f0`, restart API), then `npm run build`. The build runs `scripts/install_drawio.sh` first; the nginx block `location ^~ /drawio/` is in `deployment_guide.md`.

- **Editor.**
  - draw.io 31.5.3 (Apache-2.0) is served from our own host (`vendor/drawio`, pinned version and checksum) and embedded with the JSON protocol.
  - It runs in a sandboxed iframe without `allow-same-origin`, so it cannot read the app token.
  - The UI is in Hebrew and gets real shapes, connectors with labels and arrows, containers, layers, alignment, copy/paste, PNG/SVG/PDF export and Visio (.vsdx) import/export.
  - Libraries: our "CloudApps MSP" (37 MSP devices with IP/VLAN/description fields) plus Network, Active Directory, Office, Azure, Rack and flowcharts; Cisco, AWS, GCP and more via "more shapes".
- **Saving.**
  - Debounced autosave with `base_version`: a concurrent save by someone else returns 409 and a choice ("load latest" / "save mine as a copy") instead of a silent overwrite.
  - Edits made during a save are queued, and edits are no longer lost when leaving the tab.
  - Documents are stored as uncompressed XML (defusedxml validation, 10 MB limit).
- **History.**
  - Version snapshots (at most one per 10 minutes per user, always before a restore) with read-only view and restore.
- **List.**
  - Real SVG previews (inert `<img>`; the endpoint sends `CSP default-src 'none'`), generated on first open for converted diagrams.
  - Rename, duplicate, import `.drawio`, author and version shown.
  - "Link to article" copies a KB article URL to put on a shape.
- **Migration.**
  - The 6 existing diagrams were converted: positions, labels, IP/VLAN/description, colors, groups → containers, edges with the same connection points.
  - The old graph is kept in `legacy_json` for downgrade.
- **Removed.**
  - The React Flow editor (InfraDiagramEditor, ShapeLibrary, PropertiesPanel, DiagramToolbar, nodes) and zustand. React Flow and dagre stay for the network map.
- **Fixed on the way.**
  - The global security-headers middleware no longer overwrites a stricter CSP set by an endpoint.
  - API tests share one TestClient (`tests/conftest.py`): separate event loops broke the DB pool when several API test modules ran together.
- **Tests.**
  - `tests/test_diagrams.py` (conversion, XML validation, conflicts, versions, previews, permissions): 220 backend tests pass.
  - `e2e/diagram.e2e.cjs`: 15 checks, including sandbox isolation, conflict handling and uncompressed storage; passes against both the dev server and the nginx production build.

## [2.0.0] - 2026-09-26

Major release that bundles everything below dated 2026-09-26: RMM removal, security fixes, new KB editor (TipTap) and document import, OCR, and the RBAC rework. Breaking: the permission format changed (migration `f1a2b3c4d5e6`), everyone must log in again, and the API refuses to start without a proper `SECRET_KEY`.

### 2026-09-26: Diagram module analysis (docs only)
- `docs/DIAGRAM_EVALUATION.md`: how the infrastructure diagram editor works, bugs D1–D14 (autosave can lose edits, device type does not change the icon, fixed connection directions, no edge labels/arrows, groups do not contain nodes, export PNG is clipped), and options: self-hosted draw.io embed (recommended) vs. extending React Flow.

### 2026-09-26: Git history cleaned of secrets
- History rewritten with `git filter-repo`:
  - `backend/.env.bak` (contained the current Fernet `ENCRYPTION_KEY`), `backend/app/rmm_ca/ca.key`, `backend/test.db` and `backend/scripts/add_alex.py` (contained a real server password) were removed from every commit;
  - hard-coded seed passwords were replaced with `***REMOVED***`.
- All branches and tags were force-pushed, so every commit hash changed and existing clones must be re-cloned.
- gitleaks reports no leaks afterwards.
- `celerybeat-schedule`, `*.env.bak` and `backend/test.db` are now git-ignored.
- The leaked secrets still have to be rotated: the sudo password and `ENCRYPTION_KEY`.

### 2026-09-26: RBAC rework (users, groups, permissions, sessions)

Implements `docs/RBAC_REWORK_PLAN.md` (owner's decisions recorded there); fixes `docs/RBAC_AUDIT.md` V1–V14 and F1–F8.

Deploy steps (order matters):
1. Backend: `alembic upgrade head` (migration `f1a2b3c4d5e6`), then restart `servicedesk-api`, `servicedesk-worker` and `servicedesk-beat`.
2. `backend/.env` needs a `SECRET_KEY` of at least 32 characters (the API refuses to start otherwise) and a valid Fernet `ENCRYPTION_KEY`.
3. nginx: add `location ^~ /static/attachments/ { return 404; }` and the same for `/static/kms_attachments/` before `location /static` (see `deployment_guide.md`), then reload nginx.
4. Then `npm run build`.

Everyone has to log in again: the token format changed.

### Security
- **Permission catalog** in `app/core/permissions.py` is the single source of truth.
  - Groups store a flat, validated map `{key: none|read|write}`.
  - "Management" is split into `companies`, `tickets.forms`, `system.smtp`, `system.modules` and `system.backup`.
  - Users is split into `users`, `users.groups` and `users.audit`.
  - Portfolio gains `portfolio.notes` and a real `portfolio.home`.
  - `GET /api/rbac/catalog` serves the catalog to the UI.
- **No privilege escalation.**
  - Non-Creators cannot edit their own account or group.
  - Groups can only be assigned or edited within the actor's own permissions.
  - System groups are editable only by Creator, and `is_system` is no longer client-settable.
  - The last active Creator is protected, and nobody deletes or deactivates themselves.
  - Creator is identified by `user_groups.is_superuser`, not by the group name.
- **Passwords.**
  - Users change only their own password (old password required; other sessions end; a new token is returned).
  - Only Creator resets others' passwords (`POST /users/{id}/reset-password`), which sets a temporary password and forces a change.
  - The `password` field was removed from `PUT /users/{id}`.
  - New users get a temporary password that must be changed at first login.
  - Policy: 10–128 characters, no username, not a common password.
- **Sessions.**
  - JWT carries the user id, `ver` (`users.token_version`) and `jti`; the lifetime is 12 hours instead of 8 days.
  - Password change or reset, deactivation and "log out everywhere" invalidate old tokens.
  - `POST /auth/logout` revokes the current token; `/auth/logout-all` and `/users/{id}/logout-all` end all of a user's sessions.
  - An account is locked for 15 minutes after 10 failed logins.
  - Usernames and emails are case-insensitive, with unique lower-case indexes.
- **Fail-closed authorization.**
  - The fail-open `RBACMiddleware` was removed; every route has its own dependency.
  - `tests/test_rbac_inventory.py` fails on an unguarded route.
  - Module switches are enforced on the backend for all modules.
  - Users without a group were moved to the system group "ללא הרשאות".
- **Audit.**
  - Only denials and changes are logged, with before/after `details` for users, groups and modules.
  - Cleanup is Creator-only and keeps at least 90 days.
- **Backups.**
  - Restore, directory browsing and `backup_path` changes are Creator-only.
  - Restore validates the file name.
  - The Docker fallback no longer uses `shell=True` (command injection through the path).
- **Files.**
  - KMS attachment download checks zone and owner.
  - FastAPI no longer serves `attachments/` or `kms_attachments/` under `/static`; nginx still needs the rule from step 3.
  - `/upload` accepts only PNG/JPEG/GIF/WebP/BMP/MP4/WebM (no SVG), up to 50 MB, with random file names.
- `DEBUG` and `SQL_ECHO` settings are off by default (tracebacks no longer reach clients, SQL is no longer logged).
- `backend/.env` got the Fernet `ENCRYPTION_KEY`; before this, saving SMTP passwords failed.
- Removed `backend/scripts/add_alex.py`, `seed_alex.py` and `seed_admin.py`: they no longer ran (`UserRole` is gone) and hard-coded passwords (one of them is a real server password and remains in git history, so it must be changed). Replaced by `scripts/create_superuser.py`, which prompts for the password and applies the policy.

### Fixed
- Users with only ticket submission can open the ticket form (it used to need "management").
- A users admin can list groups.
- Portfolio editors can save the company card and employee field settings without `companies:write`.
- KMS users can paste images.
- The KMS personal zone works without the general-zone permission.
- Deleting a user no longer fails on audit rows, notes or attachments (FKs are now `ON DELETE SET NULL`).
- KB/KMS attachment files are deleted from disk together with their articles, personal folders and the 30-day KMS purge.

### Frontend
- `checkPermission` reads `/auth/me.permissions` (no own inheritance logic).
- Routes are guarded by permission and module; `/` redirects to the first allowed section; there is a "no access" screen.
- The group editor is rebuilt from the catalog (Hebrew levels, whole-category buttons, locked levels above your own, change counter).
- The users page:
  - buttons by permission;
  - Creator-only password reset;
  - "log out everywhere";
  - no password field when editing.
- Everyone gets "שינוי סיסמה" and "יציאה מכל המכשירים" in the user menu; the forced change dialog accepts the new token.
- A 401 interceptor sends the user to the login page.
- Module switches moved to `GET/PUT /api/system/modules`.

### Tests
- `tests/test_permissions.py` and `tests/test_rbac_inventory.py`.
- `tests/test_rbac_api.py`: 22 end-to-end rule checks on the real DB with temporary `rbactest_*` users.
- 204 backend tests pass; editor e2e passes 43/43.

### 2026-09-26: RBAC audit and rework proposal (docs only)

### Added
- `docs/RBAC_AUDIT.md`: audit of users, groups and permissions, with vulnerabilities V1–V14 and permission bugs F1–F8. The file had been truncated mid-section and is now complete.
- `docs/RBAC_REWORK_PLAN.md`: proposed rework, awaiting the owner's decision. It covers:
  - a permission catalog in code, and splitting "management" into separate categories;
  - anti-escalation rules;
  - passwords: users change only their own, Creator resets anyone's;
  - fail-closed guards, session revocation and protected attachments;
  - migration of existing groups, done in three stages.
- No code changed. Verified during the audit: `ENCRYPTION_KEY` is missing from `backend/.env`, so `encrypt_password()` raises `ValueError` (saving an SMTP password would return 500).

### 2026-09-26: Large PDF import (nginx) and Word-manual fidelity

### Fixed
- **Importing PDFs larger than 1 MB failed.** nginx rejected them with 413 before the API, because of its default `client_max_body_size` of 1 MB. The same limit silently broke KB attachments over 1 MB (advertised limit is 600 MB). The nginx site now sets `client_max_body_size 600m` and `proxy_read_timeout/proxy_send_timeout 300s` for long OCR/LibreOffice imports; `deployment_guide.md` is updated.
- **Import error messages:** the import UI now shows a Hebrew message for 413 (file too large) and 504/timeout instead of a generic error.
- **PDF import of Word manuals:**
  - **Table of contents:** dot leaders and page numbers are removed, and the leader acts as a bidi segment separator ("של iTest", not "של 4 ...... iTest").
  - **Bordered/shaded note boxes** are no longer imported as broken tables; they become info callouts.
  - **Repeated template images** (footer bands and logos on most pages) are skipped: 73 → 47 images on the test manual. Running footers are compared without page numbers.
  - **Brackets split across lines** follow a document-level mirroring vote.
  - **Headings keep their numbers** ("1. כללי").
  - **Lists:**
    - Word sub-bullets ("o" in Courier New, Wingdings) are recognised;
    - Hebrew letter numbering (א. ב.) is rendered with `list-style-type: hebrew` and the correct `start`;
    - English continuation lines of RTL list items stay in the item.
- **Tests:** added a regression test on a private 27-page Word 2016 manual (23 backend tests).

### 2026-09-26: New article editor (TipTap) and OCR for broken/scanned PDFs

Deploy steps:
- Backend:
  - `pip install -r requirements.txt`;
  - optional `apt install tesseract-ocr tesseract-ocr-heb` (OCR);
  - restart the API.
- Frontend: `npm install --legacy-peer-deps && npm run build`. Quill packages are removed.
- No DB migration: existing Quill-era articles are converted when opened in the editor and render as before.

### Changed
- **Article editor replaced: Quill 2 + quill-better-table → TipTap 3 (ProseMirror, MIT)** for the portfolio KB and the internal KMS (`src/components/RichTextEditor/`).
  - **Hebrew:** per-paragraph direction by the share of Hebrew letters, the same rule as read mode. Automatic direction is not stored; toolbar RTL/LTR buttons store `dir`.
  - **Tables:** real tables with a header row, merge/split and column resize.
  - **Blocks:** callouts (info/warning/success/danger), task lists, code blocks with syntax highlighting (PowerShell, CMD, Bash, SQL, …).
  - **Media and links:** image upload on toolbar, paste and drop, with resize; links and wiki links to other articles.
  - **HTML blocks:** raw HTML is now a proper node with preview, edit and delete.
  - **Paste from Word:** cleaned up on paste.
  - **Toolbar:** in Hebrew.
- Quill-era HTML is converted on load (`prepareHtmlForEditor`): `ql-align-*`, `ql-direction-rtl`, Quill code blocks, better-table tables, bullet `ol`.
- Read mode highlights code blocks with lowlight/highlight.js, and styles callouts and task lists.

### Added
- **PDF import with OCR** (`app/utils/kb_ocr.py`, Tesseract `heb+eng`):
  - pages with a broken text layer are recognised with OCR, for example WeasyPrint PDFs where Hebrew glyphs map to empty text and spaces to whole phrases;
  - scanned pages are recognised with OCR instead of being imported as an image.
- **OCR words are cross-checked with the PDF layer:**
  - intact English terms, versions and code chips come from the PDF;
  - script is inferred from the glyph font;
  - low-confidence words are re-recognised per script from a 400-DPI crop;
  - icon and border noise is dropped;
  - geometric word-level reading order, merged same-line segments, numbered headings.
- `<ol start>` is kept for numbered lists split by paragraphs.
- **Tests:**
  - backend: OCR tests (a generated Hebrew scan, and a private customer fixture in the git-ignored `tests/fixtures/private/`) and a sanitizer test for TipTap attributes — 22 backend tests;
  - frontend: vitest unit tests for `articleHtml.ts` (happy-dom) and a Playwright e2e test of the editor, `frontend/e2e/editor.e2e.cjs` (43 checks).

### Fixed
- **Import from the UI failed with 422.** The rebuilt frontend was served while the API still ran old code. The API was restarted, and the client keeps sending the legacy `format` hint.
- **Editor, found by e2e:**
  - an image inserted and still selected was replaced by the next insert;
  - Ctrl+Home and Ctrl+End did not move the cursor.
- **Read mode:** paragraphs inside list items got their own direction; they now follow the list.

### Removed
- `quill`, `react-quill-new`, `quill-better-table`, the Quill `kbHtml` blot, the `quill-better-table` type stub, `.ql-*` CSS in `App.css` and the Vite `optimizeDeps` for Quill.

### 2026-09-26: Knowledge base import, HTML blocks, Hebrew rendering

Deploy steps:
- `pip install -r requirements.txt`: new packages pdfplumber, pdfminer.six, pypdfium2, pillow, tinycss2, plus bleach, slowapi and requests, which were used but not pinned before.
- Optional: install LibreOffice on the server for `.doc/.odt/.rtf/.xls/.ods` import.
- Frontend: `npm install --legacy-peer-deps && npm run build`.
- No DB migration.

### Added
- **Document import rewritten.** `app/utils/kb_import.py` dispatches by file extension; PDF lives in `app/utils/kb_pdf.py`.
  - **PDF:** glyph-level layout reconstruction with pdfplumber. It produces correct Hebrew logical order with spaces and punctuation, paragraphs from wrapped lines, headings by font size, bold/italic/code runs, `<pre>` for monospace lines, bullet and numbered lists with nesting, RTL tables with header detection, and images at their position.
  - **PDF clean-up:** page numbers and running headers/footers are dropped. Scanned pages are imported as images with a warning.
  - **PDF producers handled:** LibreOffice/Word (logical brackets) and Chrome/Skia (mirrored brackets, vector bullets), as well as the app's own xhtml2pdf export.
  - **DOCX:** monospace paragraphs become `<pre>`; Hebrew and English style maps; header rows become `thead/th`; single `<p>` in cells is unwrapped; BMP/TIFF images are converted, EMF/WMF are skipped with a warning.
  - **New formats:** `.doc/.odt/.rtf` and `.xls/.ods` via LibreOffice; `.html/.htm`; `.csv`; `.md/.log`.
  - **TXT:** encoding detection including Windows-1255, escaping, links, `=====` becomes `<hr>`.
  - **XLSX:** all sheets, header row, date formatting.
  - **Endpoint:** returns `warnings[]` and `images_count`, and accepts `folder_id`. Parsing runs in a threadpool. User-facing errors in Hebrew come back as 422. Size limit 50 MB. `updated_at` is set.
- **HTML blocks in the KB editor.** Toolbar button `</>` opens a dialog with the code on one side and a live preview on the other. The block is stored as `<div class="kb-html-block">`, and double-clicking it edits or removes it. Markup Quill cannot represent (`hr`, styled `div`, `details`, figures, nested tables) is wrapped into such blocks automatically when an article is opened for editing, so it is no longer silently dropped. KMS editor keeps them too.
- **Shared article HTML pipeline (`app/utils/kb_html.py`, KB and KMS):**
  - bleach with a CSS sanitizer;
  - quill-better-table attributes are allowed;
  - pasted base64 images are saved to `/static`;
  - `&nbsp;` is normalized.
- **Tests:** `tests/test_kb_import.py` and `tests/test_kb_html.py` (19 passing together with `test_kb_export.py`), with fixture files in `tests/fixtures/kb_import/`. `requirements-dev.txt` added.
- `vite.config.ts`: `API_TARGET` and `PORT` env overrides for running the dev server against a second backend.

### Fixed
- **Inline styles were wiped on every save.** bleach allowed `style` without a CSS sanitizer, so colours, font sizes and backgrounds were emptied.
- **Tables created in the editor were corrupted after one save/reopen.** better-table `data-*` attributes were stripped; a 3×3 table came back as 3×1 and cell contents were lost.
- **Pasted screenshots lost their `src` on save** (`data:` URIs were stripped).
- **Text did not wrap by words.** Quill 2 writes every space as `&nbsp;`, and a CSS workaround (`word-break: break-word`, `white-space: pre-wrap`) broke Hebrew words mid-word. Now `&nbsp;` is normalized on save and on render, and the workaround is removed.
- **Imported HTML was stored unsanitized** (stored XSS). Import now goes through the same pipeline.
- **Import response crashed** with `MissingGreenlet` (lazy `related_articles`).
- **RBAC middleware re-ran `call_next` when an endpoint raised,** which hung the request forever because the body was already consumed. It also held a DB session for the whole request.
- **Read-mode direction.** Per-block direction now comes from the share of Hebrew letters (≥30%), not the first letter. URLs and commands in Hebrew articles render LTR, and Hebrew sentences starting with an English term stay RTL. List items and table cells follow their list or table.
- **Read-mode styling:**
  - Quill alignment and indent classes, `li[data-list=bullet]` and Quill 2 code blocks are now styled outside the editor;
  - tables have borders, a header and horizontal scroll;
  - code blocks are dark LTR with a copy button, using event delegation instead of inline `onclick`.

### Fixed after first rollout
- Import failed with 422 when the rebuilt frontend was served while the API still ran the old code: the old endpoint requires `?format=`. The client sends the legacy `format` hint again; it is harmless for the new API. Even with the hint, the **old** API still hangs on import (MissingGreenlet plus the middleware retry, both fixed here), so the API must be restarted with the new code.

### Changed
- `SmartArticleRenderer` now uses `utils/articleHtml.renderArticleHtml`. All article content CSS moved to `src/styles/article.css`; global `pre`, `code`, `.copy-code-btn` and article `img` rules with `!important` were removed.
- Old import functions were removed from `knowledge_utils.py`, which now only handles export.

### 2026-09-26: RMM removal, security and bug fixes

Before this release run `alembic upgrade head`, then `npm install --legacy-peer-deps && npm run build`, and restart `servicedesk-api`, `servicedesk-worker` and `servicedesk-beat`.

### Removed
- **RMM module removed completely**, by owner decision: it was insecure and unfinished. Removed:
  - `rmm_agent/`;
  - backend routers `rmm.py` and `rmm_ws.py` (`/api/rmm/*`, `/api/ws/*`), `models/rmm.py`, `utils/rmm_tokens.py`, `utils/mtls_ca.py`;
  - `app/rmm_ca/` (CA key), `app/static/rmm_template/` and the `/rmm-bin` mount;
  - frontend `components/Rmm/`, the `/portfolio/:id/rmm` tab, the module toggle, the RBAC node and the `xterm` deps.
- Migration `e9e815634f18` drops `rmm_devices` and `rmm_system_metrics`, and strips the `rmm` key from `system_settings.module_settings` and `user_groups.permissions`.
- DB backup taken before removal: `backend/data/backups/pre_rmm_removal_20260926_074932.dump`.
- Debug endpoint `POST /api/topology/company/{id}/upload_raw`.
- Dead Celery task `send_new_ticket_notification`.
- Unused `TopologyUploader.tsx`.

### Security
- Git remote no longer embeds a GitHub token. **The old token must be revoked on GitHub.**
- Added authorization to endpoints that had none:
  - `/api/smtp/global*` and `/api/companies/{id}/smtp[/test]`: `management` (GET read, PUT/test write);
  - `GET /api/companies[/{id}]`: read on `management`, `portfolio` or `open_ticket`; company create/update/delete/import: `management` write;
  - `/api/companies/{id}/employees/*` incl. export: `portfolio.employees` (read/write);
  - all of `/api/topology/*`: `portfolio.network_map`, via the new router-level `require_module_access` (GET read, mutations write);
  - `GET /api/backup/health`: authenticated;
  - `POST /api/tickets/`: `open_ticket` write. Frontend `/` and `/new-ticket` now require login; anonymous submission never worked, because the form schema already required auth.
- `get_current_user` rejects deactivated users (`is_active=False`) immediately.
- Ticket Excel export filename is reduced to a basename inside `data/exports` (path traversal).

### Fixed
- **Celery beat**: `worker.py` overwrote `beat_schedule`, so only the domain check ever ran. Auto-backup, audit-log cleanup and KMS trash purge now run as well; the schedule lives only in `celery_app.py`.
- Celery tasks use `app.tasks.async_runner.run_async` (one event loop per process) instead of `asyncio.run`, which breaks the shared asyncpg pool on the second run.
- Auto-backup hour check and backup filenames use UTC, matching the UI.
- `DELETE /api/domains/{id}` actually deletes (it previously only printed); returns 404 for an unknown id.
- Ticket Excel export crashed on every ticket (`ensure_dir` → `ensure_export_dir`).
- `POST /api/users/change-password` was blocked by the RBAC middleware for users without `users:write`, which broke forced password change.
- KB tree endpoints (`/companies/{id}/kb`, `/folders`) were mapped to `management` in the RBAC middleware; they are now `portfolio.kb`.
- PDF export renders Hebrew on Linux, using bundled DejaVu Sans (`backend/app/assets/fonts`) via `@font-face` instead of `C:/Windows/Fonts/arial.ttf`.
- KMS attachment download used `window.open` without a token (401); it now downloads a blob through the API client.
- Topology UI used bare `axios` without the auth header; it now uses the exported `apiClient`.
- `GET /api/smtp/global` returned 500 when not configured (empty placeholder failed `EmailStr`); it now returns 404 and the UI shows an empty form.
- Old migrations `91a0ab03ea57` and `cc89c87cbca5` no longer require TimescaleDB.

### Changed
- RBAC access-tree resolution is unified in `dependencies.resolve_access` (it was copy-pasted in three places). Added `check_any_permission` and `require_module_access`.

### Docs
- Added `docs/PROJECT_STATE.md` (as-built description, kept up to date with every change) and `CLAUDE.md`.

## [1.2.0] - 2026-03-06

### Added
- **Production Deployment Plan**: Detailed step-by-step guide for non-Docker deployment on dedicated VM (ESXi 8)
- **GitHub Integration**: Successful sync with GitHub repository and version tagging
- **System Readiness**: Optimized for running with Google Antigravity assistance

## [1.1.0] - 2026-02-03

### Added
- **Notes Board Feature**:
  - Google Keep-style interactive notes board for each company
  - Accessible from Portfolio → Company → Home tab
  - Masonry grid layout (4/2/1 columns for desktop/tablet/mobile)
  - 8 color themes for note organization
  - Inline editing with double-click activation
  - Auto-save functionality with 500ms debounce
  - Smooth animations using Framer Motion
  - FAB button for quick note creation
  - Color picker menu with visual swatches
  - Company-specific notes isolation
- **Backend Notes API**:
  - New `CompanyNote` model with full CRUD support
  - Async database operations using `AsyncSession`
  - Database migration for `company_notes` table
  - REST API endpoints: GET, POST, PATCH, DELETE
- **Knowledge Base Enhancements**:
  - One-click code copy button in code blocks
  - Visual feedback (icon changes to checkmark)
  - Minimalist design with glassmorphism effects
  - Improved inline event handlers for React compatibility

### Changed
- **UI Spacing Optimization**:
  - Reduced global padding from `p: 3` to `p: 1`
  - Reduced margin-top from `mt: 4` to `mt: 1`
  - Better content density across all pages
- **Backend Architecture**:
  - Removed blocking startup event that caused server hangs
  - All database operations use async/await pattern
  - Improved error handling in API routes

### Fixed
- **Backend Startup Issues**:
  - Fixed server hanging on `engine.begin()` in startup event
  - Removed blocking database connection check
- **Import Path Corrections**:
  - Fixed `get_db` import path: `app.db.session` (was `app.core.database`)
  - Fixed `get_current_user` import path: `app.dependencies` (was `app.core.security`)
- **Async/Sync Mismatch**:
  - Converted all `company_notes` endpoints to async
  - Fixed `Session` vs `AsyncSession` conflicts
  - Proper use of `await` for all database operations
- **Login Functionality**:
  - Resolved backend startup blocking that prevented login
  - Fixed authentication flow after async migration

### Technical Improvements
- Consistent use of `AsyncSession` throughout backend
- Proper async/await patterns in all database queries
- Optimized database connection handling
- Better code organization in routers

## [1.0.0] - 2026-01-31

### Added
- **Role-Based Access Control (RBAC)**:
    - Three user roles: Admin, Technician, Helpdesk
    - Admin: Full system access
    - Technician: Read/write access except user and company management
    - Helpdesk: Read-only access with restricted UI
- **UI Restrictions for Helpdesk Role**:
    - Hidden "Management" (Companies) tab in header
    - Hidden "Edit Details" button on Company Home page
    - Hidden "Field Settings" button on Employees page
- **User Deactivation**:
    - Soft delete functionality - users can be set as inactive
    - Inactive users cannot log in
    - Active/Inactive toggle in user management dialog
    - User data preserved when deactivated
- **User Management Page**:
    - Create, edit, and delete users (Admin only)
    - Role assignment
    - Password management
    - User status display

### Changed
- **Companies Page UI**: Removed employees icon from action buttons for cleaner interface
- **Authentication**: Enhanced login validation to check user active status

### Fixed
- **PostgreSQL Connectivity**: 
    - Fixed database connection issues by using 127.0.0.1 instead of localhost
    - Resolved IPv6 resolution problems on Windows
- **Login System**:
    - Fixed password hash validation
    - Implemented proper Argon2 password hashing
    - Resolved hanging/failing login attempts
- **Database Models**: Reverted all models from JSON to JSONB for PostgreSQL compatibility

## [0.9.0] - 2026-01-28

### Added
- **Company Home Tab**:
    - Dedicated dashboard for each company
    - Customizable fields for General Info, Services Location, and Used Services
    - Data isolation per company
- **Knowledge Base Tables**:
    - Added table support to the article editor (`quill-better-table`)
    - Support for copying and pasting tables from Excel
    - Added "Table" button to the toolbar

### Fixed
- **Editor**: Fixed "Cannot register format" errors in `KnowledgeBasePage`
- **UI**: Improved layout stability in `CompanyHome` by replacing `Grid` with `Box`

## [0.7.0] - 2026-01-28

### Added
- **Customer Portfolio Module**:
    - **Employees Management**: View, add, edit, and delete company employees
    - **Knowledge Base**: Create, read, update, and delete rich-text articles with image support
- **Rich Text Editor**: Integrated `react-quill-new` for article editing
- **File Uploads**: Backend support for uploading images to `data/uploads`

### Fixed
- **Routing**: Flattened Portfolio module routes to resolve white page errors
- **Performance**: Implemented lazy loading for `react-quill-new` to prevent bundle load failures
- **Backend Stability**:
    - Fixed `IndentationError` and `ModuleNotFoundError` in `knowledge.py`
    - Fixed async/sync session mismatch in database queries
    - Fixed `created_at` validation errors by generating defaults on save
- **Static Files**: Configured Vite proxy to correctly serve uploaded images from `/static`
