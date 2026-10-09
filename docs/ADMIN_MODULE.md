# Модуль «ניהול» (администрирование портала)

Переработан 2026-10-01. Это единое место для всех административных настроек портала. Страница `/admin/:section` (`frontend/src/pages/AdminPage.tsx`, разделы в `components/Admin/`). Каждый раздел показывается только при наличии своего права; backend проверяет права в любом случае.

| Раздел | Путь | Право | Что внутри |
|---|---|---|---|
| סקירה | `/admin` | любой из `OVERVIEW_KEYS` | `GET /system/overview`: версия, адрес портала, число компаний и пользователей, SMTP, последний бэкап, SSL и Duo (только Creator), Redis; предупреждения |
| חברות | `/admin/companies` | `companies` / `tickets.forms` / `system.smtp` (read) | `CompaniesSection.tsx`: список, поиск, фильтр неактивных, счётчики, создание и правка, удаление с отчётом, импорт из Excel с сопоставлением колонок в «דף הבית» (`CompanyImportDialog.tsx`, docs/PORTFOLIO_HOME.md § Импорт); «ייבוא וסנכרון מ-Priority» (`PriorityCustomersWizard.tsx`, право `priority_sync.customers`, docs/PRIORITY_SYNC.md § Компании) |
| דואר יוצא | `/admin/mail` | `system.smtp` | `MailSection.tsx`: системный SMTP, таблица «кто через что шлёт», уведомления о тикетах по компаниям, письма пользователям (Creator) |
| מודולים ואינטגרציות | `/admin/modules`, `/admin/modules/<key>` | `system.modules` или право настроек любого модуля (`MODULE_SETTINGS_KEYS`) | витрина модулей, мастера настройки и все настройки интеграций (docs/MODULES_HUB.md, с 2026-10-08) |
| גיבוי ושחזור | `/admin/backup` | `system.backup:read` | `BackupRestoreDialog` в режиме `inline` |
| אבטחה וגישה | `/admin/security`, `/admin/security/<ssl\|login\|remote>` | Creator | карточки SSL, «כניסה ואימות דו-שלבי» (Duo), «גישה מרחוק» с состоянием, страницами и мастерами (docs/MODULES_HUB.md § אבטחה וגישה, с 2026-10-09) |

Старые адреса перенаправляют на новые: `/companies` → `/admin/companies`, `/global-smtp` и `/companies/:id/smtp` → `/admin/mail`, `/ssl` → `/admin/ssl`, `/admin/priority-sync` → `/admin/modules/priority_sync`, вкладки настроек модулей (`/m365/settings` и др.) → `/admin/modules/<key>`. `/companies/:id/form` (конструктор формы) остался на месте.

Диалоги показываются внутри страницы через `components/Admin/PanelOrDialog.tsx`: при `inline` это `Paper` вместо `Dialog`, а кнопки «закрыть» скрыты. На странице пользователей кнопки Duo и «מיילים למשתמשים» остались и открывают те же компоненты как диалоги.

## Исходящая почта

Сервис: `backend/app/services/system_mail.py`.

**Системный SMTP** — строка `smtp_configs` с `company_id IS NULL`. Через него шлёт всё, у чего нет своей настройки SMTP:
- письма пользователям (`user_mail`);
- код входа по почте (`mfa`);
- репорты красной панды (`feedback_service`);
- предупреждение о сертификате портала (`tls_tasks`);
- уведомления о тикетах;
- модуль доменов при `smtp_source=system`.

Всё это идёт через `resolve_any_smtp`, который теперь вызывает `system_mail.system_smtp`. Если системный SMTP не задан, выбрасывается `SmtpNotConfigured` с текстом «…(ניהול ← דואר יוצא)».

**Модули со своим SMTP** работают как раньше:
- «מעקב דומיינים» (`smtp_source=module`, `resolve_smtp`);
- Mail2Priority (свой SMTP автоответа).

Раньше `resolve_any_smtp` при отсутствии системного SMTP молча брал SMTP модуля доменов. Этот fallback убран.

**Поля сервера:**
- `host`, `port`;
- `security` — `starttls` / `ssl` / `none`, миграция `d8f0b2c4e6a8`. Старые строки получили значение по `port` и `use_tls`: 465 → ssl, `use_tls` → starttls, иначе none;
- `username` (пусто = relay без логина), `password_enc`;
- `verify_certs`;
- `sender_email`, `sender_name` — в From пишется «Имя <адрес>»;
- `recipients` — получатели уведомлений о тикетах по умолчанию.

`host`, `port`, `username`, `password_enc` и `sender_email` теперь nullable. Раньше при создании без пароля шифровалась строка `"dummy"`.

**Строка компании** (`company_id` = id компании) хранит получателей уведомлений о тикетах. Если в ней заполнен `host`, компания шлёт через собственный сервер. `system_mail.ticket_mail` выбирает сервер и получателей так:
- сервер — компании, если он задан, иначе системный;
- получатели — компании, иначе системные.

**API** (`routers/smtp_config.py`):
- `GET/PUT /smtp/global`. GET всегда отвечает 200 с `configured`; раньше был 404. Пустой пароль при сохранении означает «оставить сохранённый», `clear_password` удаляет пароль.
- `POST /smtp/global/test` принимает `{server?, to?}`: проверяет значения из формы (сохранённый пароль подставляется) и отправляет на заданный адрес, по умолчанию — себе. Раньше тест слал на `recipients`.
- `GET /smtp/overview` возвращает системный сервер, строки компаний и список «кто через что шлёт» (`system_mail.USAGE`).
- `GET/PUT/DELETE /companies/{id}/smtp` и `POST /companies/{id}/smtp/test`; в PUT передаётся `{recipients, own_server, server?}`.

**Отправка** идёт через общий `domain_email_service._send`. В `SmtpParams` добавлены поля `security` и `sender_name`. Если `security` = None, старые правила по порту (для параметров модуля доменов) сохраняются. Старый `services/email_service.py` удалён: он слал только plain text и только через STARTTLS, логировал через `print`.

**Уведомление о тикете** (`notification_service.py`) — RTL HTML на иврите. Поля подписываются по `title` из JSON Schema формы, HTML экранируется. Раньше было «New Ticket: …» на английском и plain text. Ошибки уходят в log, а не в `print`.

## Компании (`routers/companies.py`)

Найденные и исправленные проблемы:

| Было | Стало |
|---|---|
| `GET /companies` с `limit=100` — 101-я компания пропадала из всех списков | без лимита, сортировка по имени, `?active_only=true` |
| slug вводился вручную, дубликат давал 500 | пустой slug генерируется из имени (`unique_slug`; для имени на иврите — `company-…`), формат `^[a-z0-9-]`, дубликат даёт 409 с текстом на иврите |
| можно было сделать компанию родителем самой себя или своего потомка (цикл) | `_check_parent` → 422 |
| имя могло быть пустым или из одних пробелов | `_norm_name` |
| удаление молча удаляло тикеты и формы, вызывалось из ORM | `GET /companies/{id}/usage` показывает, что будет удалено; UI требует ввести имя компании; удаление явное (smtp, tickets, forms, employees; остальное — CASCADE в БД); дочерние компании становятся корневыми; запись в audit |
| импорт Excel: нечёткое совпадение заголовков (`v in header`), «שם מלא» считался именем; slug обязателен; только xlsx | точные заголовки (`IMPORT_COLUMNS`), чтение через `employee_import.read_sheets` (xlsx/xls/ods/csv), автогенерация slug, колонки «חברת אם» и «פעילה», отчёт по строкам, `GET /companies/import-template` ; с 2026-10-05 — мастер с сопоставлением колонок (`/companies/import/preview`, `/companies/import`), значения уходят в «דף הבית» |
| `is_active` нельзя было поменять в UI | переключатель в строке и в диалоге; неактивные скрыты из выбора компании в «תיק לקוח» (кроме открытой по ссылке) и в «פתיחת קריאה» |
| UI на английском, английская локаль DataGrid | иврит, `heIL` |
| — | `GET /companies/stats` — число сотрудников, статей и тикетов в списке |

Создание, изменение (кроме `portfolio_data` и `employee_settings`), удаление и импорт пишутся в `audit_logs` (module `companies`).

## Тесты

- `backend/tests/test_admin.py`: режимы безопасности SMTP, системный SMTP без fallback, тест на адрес, уведомления о тикетах (компания / своя / системная), slug, циклы, удаление, отсутствие лимита, импорт, обзор.
- `frontend/e2e/admin.e2e.cjs` (25 проверок):

```
E2E_TOKEN=<JWT Creator> E2E_BASE=http://127.0.0.1 node e2e/admin.e2e.cjs
```

Сохранение и тест системного SMTP в e2e перехватываются, реальная почта не уходит.
