# Service Support / RMM CloudApps: фактическое состояние проекта

> Документ описывает то, что **реально реализовано в коде** (ветки `beta` и `main`, версия v2.33.2). Последнее обновление: 2026-11-11.
> **Правило:** любое изменение кода сопровождается обновлением этого файла и записью в `CHANGELOG.md`. Первоначальные планы и ТЗ (`rrr.md.txt`, `CHANGELOG.md`) расходятся с кодом; при конфликте источником истины считается этот документ и сам код.
> Ссылки вида `file:line` даны относительно корня репозитория `serviceSupport/`.

---

## 1. Что это за продукт

Внутренний портал MSP-компании (cloudapps) для техподдержки клиентов. Интерфейс на иврите (RTL). Состав:

| Модуль | Назначение | Флаг в `module_settings` | RBAC-ключ |
|---|---|---|---|
| Открытие заявки | Форма тикета по JSON-схеме компании, письмо и выгрузка в Excel | `open_ticket` | `tickets.submit`; конструктор форм — `tickets.forms` |
| Управление (ניהול) | Компании, SMTP, бэкапы, модули | — | `companies`, `system.smtp`, `system.backup`, `system.modules` |
| Пользователи | Пользователи, группы, журнал аудита | — | `users`, `users.groups`, `users.audit` |
| Microsoft 365 клиентов | Пользователи, лицензии и продления, 2FA, безопасность, отчёты; «עובדים» и контакты Priority (§5.18) | `m365` | `m365.view/priority/settings` |
| Синхронизация «עובדים» ↔ Priority | Сотрудники компании ↔ контакты её клиента в Priority в обе стороны, удаление с ожиданием и письмом Creator (§5.19) | — (включается в настройках) | `priority_sync.run/settings/delete/cancel` |
| Портфель клиента (תיק לקוח) | «דף הבית» компании (настраиваемые разделы, сводка модулей), заметки, сотрудники, KB, сетевая карта, инфраструктурные диаграммы | `portfolio.enabled` + `portfolio.submodules.*` | `portfolio.home/notes/employees/kb/network_map/diagram` |
| Мониторинг доменов | Сроки SSL и регистрации, полный DNS/почта/безопасность/владелец по каждому домену, история изменений, интеграции (Cloudflare и др.), email-уведомления | `domain_tracking` | `domains` |
| Внутренняя KMS | Личная (любой пользователь, только свои) и общая база техников | `internal_kms` | `kms.general` (общая зона) |

> **RMM-модуль удалён целиком 2026-09-26** (агент, backend, UI, таблицы, CA). См. CHANGELOG. Название репозитория и продукта «RMM CloudApps» сохранилось исторически.

---

## 2. Стек и структура репозитория

```
serviceSupport/
├── backend/            FastAPI + async SQLAlchemy 2 + asyncpg + PostgreSQL + Celery/Redis
│   ├── app/
│   │   ├── main.py             сборка приложения, CORS, security headers, `/static` без папок вложений, монтирование роутеров
│   │   ├── core/               config (pydantic-settings), security (JWT/argon2/Fernet), permissions (каталог прав), passwords (политика), sessions (отзыв токенов, блокировка входа), limiter (slowapi)
│   │   ├── db/session.py       async engine (echo=True!) и get_db
│   │   ├── dependencies.py     get_current_user, check_permission(module, level), check_kms_enabled
│   │   ├── models/             ORM-модели (~27 таблиц)
│   │   ├── schemas/            Pydantic-схемы
│   │   ├── routers/            23 роутера (см. §5)
│   │   ├── services/           email, excel, schema, ssl/whois checkers, notification
│   │   ├── utils/              kb_html (санитизация статей), kb_import + kb_pdf + kb_ocr (импорт документов), knowledge_utils (экспорт), excel_utils, audit_logger
│   │   ├── tasks/              Celery-задачи: backup, domain, audit, kms + async_runner.run_async
│   │   ├── assets/fonts/       DejaVu Sans (иврит) для PDF-экспорта
│   │   ├── celery_app.py       Celery + ЕДИНСТВЕННОЕ место beat_schedule (см. §8)
│   │   ├── services/domain_intel/  движок проверки доменов (DNS, WHOIS/RDAP, TLS, почта, NS, IP, интеграции)
│   │   └── worker.py           Celery-задача check_all_domains_periodic
│   ├── alembic/versions/       60 миграций, одна линейная цепочка, head = c8d0e2f4a6b8
│   ├── tests/                  2 файла, фактически smoke-тесты
│   ├── scripts/ + *.py в корне  разовые debug- и seed-скрипты (мусор, см. §11)
│   └── data/{uploads,backups,exports}
├── frontend/           React 19 + TS 5.9 + Vite 6 + MUI 7, RTL через stylis-plugin-rtl
│   └── src/{pages,components,api/client.ts,contexts,store,theme,utils,types}
├── .github/workflows/deploy.yml   self-hosted runner: `cd /opt/servicedesk && bash update.sh` (update.sh в репо нет; `update.sh` работает от `compu`, а `backend/.env` 0600 только для `servicedesk` — миграции идут через `/usr/local/sbin/servicedesk-migrate`, `scripts/install_deploy_helper.sh`, см. CHANGELOG [Unreleased])
└── deployment_guide.md, README.md, CHANGELOG.md (устарел, последняя запись 1.2.0)
```

**Объём:** backend ~8k строк Python, фронтенд ~13.7k строк TS/TSX.

### Ключевые зависимости
- **Backend** (`backend/requirements.txt`): fastapi 0.115.6, sqlalchemy 2.0.36, asyncpg, alembic 1.14, pydantic 2.10, celery 5.4, redis 5.2, python-jose, passlib[argon2], cryptography, openpyxl, jsonschema, python-docx, xhtml2pdf, mammoth, pypdf, bs4, lxml, arabic-reshaper, python-bidi, python-whois.
  - Также: bleach + tinycss2, slowapi, requests, imap-tools 1.15 и pyspnego 0.12 (Mail2Priority: IMAP и SMTP NTLM), pdfplumber/pdfminer.six/pypdfium2/pillow (импорт PDF). Dev: `requirements-dev.txt` (pytest, pyflakes).
  - Опционально на сервере: LibreOffice (`libreoffice-writer-nogui`, `libreoffice-calc-nogui`) для импорта `.doc/.odt/.rtf/.xls/.ods`; Tesseract (`tesseract-ocr tesseract-ocr-heb`) для OCR сканов и PDF с повреждённым текстовым слоем. Без них соответствующие страницы импортируются картинкой с предупреждением.
- **Frontend**: MUI 7 (+x-data-grid 8, x-date-pickers 8), react-router 7, axios, **TipTap 3** (`@tiptap/*`, ProseMirror; редактор статей), lowlight + highlight.js (подсветка кода), dompurify, react-diff-viewer, @xyflow/react 12 + dagre, html-to-image, @dnd-kit, @rjsf 6 + ginkgo form-builder, notistack, framer-motion. Dev: vitest + happy-dom (unit), playwright-core 1.47 (e2e, совместим с Node 18). Quill, react-quill-new и quill-better-table удалены 2026-09-26.
  - `npm install` требует `--legacy-peer-deps` (react-diff-viewer 3 объявляет peer React ≤18).
  - ⚠ `zustand` и `@emotion/cache` импортируются, но не объявлены в `package.json` (приходят транзитивно).

---

## 3. Окружения и запуск

### Текущая машина (dev-хост, 10.0.0.12)
Работает из `/home/alex/Project/serviceSupport` под пользователем `alex`:
- Сеть: интерфейс `ens34`, адрес по DHCP (с 2026-09-30 это 10.0.0.11) и постоянный **10.0.0.12**, закреплённый в `/etc/netplan/90-servicedesk-static-ip.yaml`. Причина: после перезагрузки 30.09 DHCP выдал .11, а проброс портов на роутере и все ссылки ведут на .12, и сайт стал недоступен. Снаружи (`getupway.com`) сайт открыт только с разрешённых IP; тайм-ауты из публичных сервисов проверки — это нормально. Проверять надо изнутри сети по 10.0.0.12.
- systemd: `servicedesk-api` (uvicorn `127.0.0.1:8000`, **1 воркер**), `servicedesk-worker` (`celery -A app.celery_app worker`), `servicedesk-beat` (`celery -A app.celery_app beat`). Все читают `EnvironmentFile=backend/.env`.
- nginx (`/etc/nginx/sites-enabled/servicedesk`, `server_name localhost getupway.com`):
  - `/` отдаёт `frontend/dist`;
  - `/api` проксирует на `:8000` с заголовками Upgrade/Connection, поэтому WebSocket работает;
  - `/static` раздаётся как `alias backend/data/uploads`.
  - `client_max_body_size 600m`: вложения KB до 600 МБ, импорт до 50 МБ. Раньше действовал дефолт nginx в 1 МБ, и импорт PDF больше 1 МБ падал с 413 ещё до API. Тот же лимит молча ломал крупные вложения и картинки.
  - `proxy_read_timeout` и `proxy_send_timeout` — 300 с, потому что импорт с OCR или LibreOffice бывает долгим.
  - Резервная копия прежнего конфига: `/etc/nginx/servicedesk.bak-20260926`.
- PostgreSQL `127.0.0.1:5432` и Redis `127.0.0.1:6379`. TimescaleDB больше не нужен: старая миграция RMM создаёт hypertable, только если расширение установлено.
- Состояние БД: `alembic current` = `c8d0e2f4a6b8 (head)`.
- LibreOffice (`/usr/bin/soffice`) и Tesseract 5.3 с `heb`/`eng` установлены, так что импорт `.doc/.odt/.rtf/.xls` и OCR на этой машине работают.
- `sudo` требует пароль. Владелец разрешил агенту перезапуски и нужные системные действия, если даст пароль в сессии; пароль нигде не сохраняется. Для проверок агент может поднять второй uvicorn на `:8010` из того же кода.

### Production
Отдельный сервер `/opt/servicedesk` в закрытой сети, пока без домена (домен `getupway.com` в коде и конфигурации — тестовый домен dev-хоста). Деплой идёт через GitHub Actions: push в `main` запускает self-hosted runner, тот выполняет `update.sh`. Сам скрипт в репозитории отсутствует. Лог деплоя: `/var/log/servicedesk/deploy.log`. Домен в коде: `getupway.com`.
- **2026-09-27: production обновлён до v2.1.0** агентом Claude на сервере production по промпту владельца. По словам владельца, сделано:
  - git синхронизирован с переписанной историей;
  - проверены `.env`, зависимости, миграции до `c3e8f1a2d4b6`, draw.io, блоки nginx (`/drawio/`, закрытие `/static/attachments/` и `/static/kms_attachments/`, лимиты загрузки);
  - `update.sh` исправлен: `git fetch` + `reset --hard origin/main` вместо `git pull`.

  С dev-хоста production недоступен (ни `getupway.com`, ни 172.22.15.120), поэтому результат отсюда не проверялся. Успешного запуска «Deploy to Production» после исправления в Actions пока нет: подтвердить, что автодеплой работает, можно следующим push в `main` или кнопкой Re-run.
- **2026-09-28: v2.2.1** — первый автодеплой v2.2.0 упал на `pip install`: конфликт `cryptography==44.0.0` с `certbot` и `pdfminer.six`. Исправлено закреплением `cryptography==50.0.1`. **Деплой v2.2.1 прошёл успешно** (Actions run 36425251277, 1 мин 9 с). Production — отдельный сервер `/opt/servicedesk/app`. По журналу `update.sh` выполняет:
  1. `git fetch`, затем `reset --hard origin/main`;
  2. `pip install -r requirements.txt`;
  3. `alembic upgrade head`;
  4. перезапуск `servicedesk-api`, `-worker`, `-beat`;
  5. `npm install`, затем `npm run build` (в сборке ставится draw.io);
  6. health check.

  Не делает он только одно: не ставит root-помощника SSL. На production его один раз вручную установил владелец (2026-09-28).
- **Сеть production (со слов владельца, 2026-10-17):** портал `172.18.100.53`, адрес `https://portal.cloudapps.co.il:4444/`; сервер ScreenConnect владельца — `172.18.100.52` (публично `https://9119.co.il`).
- **Правило:** перед выпуском проверять `requirements.txt` в чистом venv (`pip install --dry-run -r requirements.txt`): локальный venv может молча содержать версии, которые не совпадают с закреплёнными.
- **2026-09-28: выпуск v2.2.0**, `main` = `beta`, тег `v2.2.0`. Шаги деплоя — в CHANGELOG `[2.2.0]`. Все они, кроме установки помощника SSL, выполняются автоматически в `update.sh` (см. v2.2.1 ниже).
- **Серверы (со слов владельца, 2026-09-28):**
  - `getupway.com` — **тестовый домен этого dev-хоста** (10.0.0.12, публичный IP 62.56.232.13). Здесь выпущен Let's Encrypt, включён Duo.
  - **Production** работает в закрытой сети, пока без домена: сервер `/opt/servicedesk/app`, пользователь приложения `servicedesk`, деплой через Actions.
  - Для HTTPS на production подходит Let's Encrypt с проверкой DNS-01 через Cloudflare для внутреннего имени (доступ из интернета не нужен), сертификат внутреннего CA или самоподписанный. HTTP-01 там невозможен. Duo на production заработает только после HTTPS: `redirect_uri` должен начинаться с `https://`.
- **2026-09-28:** на production владелец выполнил `sudo bash app/scripts/install_tls_helper.sh`. Помощник установлен (`ok: true`, `managed: false`), правило sudo создано для пользователя `servicedesk`. `--diff` на production показал, что в шаблоне не хватало собственных журналов, кэширования и `proxy_connect_timeout` — шаблон дополнен. На production после обновления кода нужно выполнить `sudo bash app/scripts/install_tls_helper.sh --reconfigure --diff`: `nginx.json` перепишется с журналами `/var/log/nginx/servicedesk_{access,error}.log` и `http://127.0.0.1:8000`. Отличаться от текущего файла должны только комментарии, блок acme-challenge, `location ^~ /assets/` вместо кэширования по расширениям, заголовки WebSocket и `/api` вместо `/api/`.

### Git
- Remote: `github.com/AlexMerkushyn/RMM_CloudApps`.
- Ветки `main` и `beta`. Разработка идёт в `beta`; `main` обновляется только по команде владельца. Последний выпуск: v2.33.2 (2026-11-11), после него `main` = `beta`. Смена пароля номера с настольным телефоном: при helper < 3 портал отказывает (409), при ≥ 3 использует `protect` (защита адреса офиса от fail2ban + check-sync); helper v3 ещё не сделан (`PROMPT_PBX_AGENT_ROTATE_SAFE.md`). Проверка на телефоне 201 от 2026-11-11 не удалась (бан офиса на ~15 минут), пароль админа M7 не подтверждён.
- **История переписана 2026-09-26** (`git filter-repo`): из всех коммитов удалены `backend/.env.bak`, `backend/app/rmm_ca/ca.key`, `backend/test.db`, `backend/scripts/add_alex.py`; пароль sudo и слабые пароли из seed-скриптов заменены на `***REMOVED***`; force-push `main`, `beta` и тегов. Хеши всех коммитов сменились — старые клоны нужно пересоздать (`git clone` заново). Проверка после: gitleaks — «no leaks found». Резервная копия прежней истории (содержит секреты!): `/home/alex/repo-backups/RMM_CloudApps-before-rewrite-20260926.bundle` (права 600); там же `old-stash-wip-on-main-20260926.bundle` — старый локальный stash «WIP on main» (v1.2), убранный из рабочего репозитория, потому что ссылался на старую историю (восстановить: `git fetch <bundle> refs/stash:refs/old-stash`). Удалить обе копии, когда станут не нужны.
- `celerybeat-schedule`, `*.env.bak`, `backend/test.db` в `.gitignore`.
- Теги v0.5 … v1.3.13, v2.0.0 (2026-09-26: удаление RMM, новый редактор и импорт KB, переработка RBAC), v2.1.0 (2026-09-27: диаграммы на draw.io, связи диаграмм со статьями), v2.2.0 (2026-09-28: новый мониторинг доменов, обратная связь, Duo 2FA, SSL портала), v2.2.1 (исправление зависимостей для деплоя), v2.2.2 (шаблон помощника SSL сохраняет журналы, кэш и тайм-ауты), v2.3.0 (2026-09-29: внешний HTTPS-порт для NAT, production за pfSense), v2.3.1 (режим очереди помощника SSL для NoNewPrivileges), v2.4.0 (2026-09-30: модуль Mail2Priority, редирект http:// на HTTPS-порту через nginx 497), v2.5.0 (2026-09-30: пауза сканирования Mail2Priority), v2.6.0 (2026-10-01: новая боковая панель KB и KMS с цветными папками, массовый импорт статей, исправления KMS, мобильная шапка, одинаковая ширина страниц, переработка модуля עובדים), v2.7.0 (2026-10-01: письма пользователям с данными первого входа и при сбросе пароля, редактируемые шаблоны), v2.8.0 (2026-10-01: единый модуль «ניהול», системный SMTP для всей почты портала, SSL перенесён в «ניהול», исправления очереди помощника SSL, gzip и ленивая загрузка страниц), v2.9.0 (2026-10-02: модуль WhatsApp → Priority — бот открытия тикетов с настраиваемым сценарием, Meta Cloud API / Green-API / симулятор, полный журнал обращений), v2.10.0 (2026-10-03: опциональный удалённый доступ через Cloudflare Tunnel + Access (Duo) с бесшовным входом — по умолчанию выключен; на production после выпуска переустановить помощник nginx), v2.11.0 (2026-10-05: модуль Acronis Cyber Protect Cloud только на чтение — мониторинг всех клиентов, тренды, конструктор отчётов с галереей и рассылкой; новый настраиваемый «דף הבית» компании с именованными шаблонами; импорт компаний из Excel с сопоставлением колонок; 5 миграций до `f2a4b6c8d0e2`), v2.12.0 (2026-10-07: Microsoft 365 клиентов только на чтение — пользователи, лицензии, 2FA, отчёты, «עובדים» и контакты Priority после одобрения; Acronis — несколько подключений, «חיוב ושימוש» с историей потребления, загрузкой прошлых месяцев из Acronis, колонками отчёта Acronis, тарифами и счетами партнёрам; исправления синхронизации Acronis и создания статей KB; 5 миграций до `e8a0c2d4f6b8`), v2.12.1 (2026-10-07: исправлен цикл запросов панели Mail2Priority на паузе, из-за которого «застывали» переходы по меню; без миграций), v2.13.0 (2026-10-07: права «תיק לקוח» на вкладки Acronis и Microsoft 365 — `portfolio.acronis` / `portfolio.m365` в редакторе групп, данные только компании; миграция `f9b1d3e5a7c9`), v2.14.0 (2026-10-08: синхронизация «עובדים» ↔ контакты Priority в обе стороны с удалением через ожидание и письмом Creator; компании ↔ клиенты Priority — мастер импорта с сопоставлением, материнскими компаниями и двусторонней синхронизацией данных; экономия платного API Priority — копия клиентов, пакетное чтение, счётчик; Microsoft 365 → «עובדים» → Priority по одной модели полей с одобрением; колонка «מקור»; 4 миграции до `d5f7h9j1l3n5`), v2.15.0 (2026-10-09: локальный Active Directory клиентов (скрипт PowerShell, push в портал); автозаполнение «דף הבית» из Microsoft 365 и AD; «מודולים ואינטגרציות» — все модули и настройки в одном месте, общие подключения и «אבטחה וגישה»; «נהלי החברה»; переработка «מאגר מידע פנימי» — запросы в общий раздел, виды статей, избранное, корзина и версии, «прочитать и одобрить» с необязательным тестом; новый фавикон; WhatsApp-бот — кнопки, напоминание «סיימתי / ביטול» и вопрос «את/ה כאן?»; 9 миграций до `m4o6q8s0u2w4`), v2.15.1 (2026-10-09: исправлено удаление папок, указанных родителем самим себе (500 на production у одной компании); миграция `n5p7r9t1v3x5` разрывает такие петли и запрещает их в базе), v2.16.0 (2026-10-10: модуль «פיירוולים» для FortiGate клиентов — push через Automation Stitch, состояние, лицензии, VPN, проверки безопасности, резервные копии конфигурации (приёмник SFTP, по умолчанию выключен), уязвимости прошивки по PSIRT / CISA KEV, рекомендуемая версия и путь обновления, оповещения по почте; «בוט טכנאים» — фото и сообщения клиентов техникам через WhatsApp; Microsoft 365 — безопасность, находки, оценка, оповещения, кнопка «עדכון הרשאות»; имя клиента открывает консоль Microsoft 365 / Acronis; новая зависимость `asyncssh`; 6 миграций до `t2v4x6z8b0d2`), v2.17.0 (2026-10-11: мастер «גישה מרחוק» — «היברידי» или «הכול דרך Cloudflare», портал сам создаёт Tunnel / DNS / Access / пути систем, проверка снаружи, перенос webhook Meta, безопасная блокировка прямого адреса; переработка «מעקב דומיינים» — без ложных изменений, уровни и балл, готовые исправления DNS, привязка к клиентам и вкладка в «תיק לקוח», ежедневная сводка в 08:00, подсказки при наведении; 2 миграции до `v4x6z8b0d2f4`), v2.18.0 (2026-10-13: 2FA включается при создании пользователя, выключение — только с новым правом `users.mfa`; письмо «דוח גרסה» на иврите при каждом выпуске; помощник nginx v3 — версия, отказ на незнакомые поля, предупреждение об устаревшем помощнике, проверка входа туннеля; мастер находит аккаунт Cloudflare по зонам; на сервере выполнить `install_tls_helper.sh`; миграция `w5y7a9c1e3g5`), v2.19.0 (2026-10-14: «עובדים» — основной список = Priority, изменения из M365 / AD / Excel / правки ждут «עדכון ב-Priority», «סיסמה לאתר» (шифрование, право `portfolio.employee_passwords`), «איש קשר ראשי לשירות», сохранённые представления и шаблоны для всех компаний, экспорт по представлению, один человек — одна строка M365 + AD; файрволы — несколько FortiGate в компании (`fw_links`), FortiGate с несколькими VDOM, состав HA в 7.4; 5 миграций до `b0d2f4h6j8l0`), v2.20.0 (2026-10-18: новый модуль «מחשבים — ScreenConnect» только на чтение — все компьютеры клиентов, группы → компании, вкладка «מחשבים» в «תיק לקוח»; «אבחון מערכת» в «ניהול»; колокольчик уведомлений; одобрение сотрудников M365 / AD в два шага, права `portfolio.employee_approve` и `priority_sync.relink`; введённые вручную сотрудники создаются в Priority только по «עדכון ב-Priority»; «לא פעיל» вместо «עזב»; домены — «מקובל», уровень и «ביטול התראה» в письмах, домены на «דף הבית», исправлен ложный CNAME для DKIM; боты WhatsApp хранят всю переписку с файлами, «ניקוי קבצים», счётчики и лимиты, напоминание в открытом канале; 3 миграции до `e3g5i7k9m1o3`), v2.20.1 (2026-10-18: ScreenConnect — подгруппы Site (CustomProperty2), подписи полей как в ScreenConnect, понятная причина при сбое подключения и пошаговая «בדיקת חיבור», IP в поле адреса отклоняется, без прокси; шапка — лишние кнопки в «עוד ▾»; без миграций), v2.20.2 (2026-10-18: «תיק לקוח» → «מחשבים» — только просмотр, раскрывающиеся разделы по Site / Tag («ללא אתר» первым, машина с обоими помечена), одна строка инструментов, колонки по умолчанию владельца; привязка групп только на странице модуля; миграция `f4h6j8l0n2p4`), v2.21.0 (2026-10-18: «עובדים» ↔ Priority — синхронизация только читает Priority (кнопка с предупреждением о замене неотправленного), в Priority — только «סנכרון כל השינויים / המסומנים ל-Priority»; VIP, «גישה לאתר הלקוחות», «משתמש ראשי באתר הלקוחות» в один щелчок и по умолчанию; изменения M365 / AD у сотрудников на странице — без одобрения, с колокольчиком; точный ключ контакта (исправлено «record … not found»); мастер компаний — только новые; гибридный вход — интеграции на прямой адрес, возврат M365 через туннель; шаблон ссылки ScreenConnect, пункт «Screen-Connect»; предупреждение о файрволе хостинга в AD / FortiGate; 3 миграции до `i7k9m1o3q5s7`), v2.21.1 (2026-10-19: «תיק לקוח» — имя клиента на вкладках и булавка списка; AD считает только своих ожидающих; вход возвращает на исходную страницу с параметрами (ответ Microsoft не теряется), согласие M365 возвращает туда, где начато; без миграций), v2.22.0 (2026-10-20: «עובדים» ↔ Priority / M365 / AD / Excel — совпадения только «הצעות קישור» со сравнением и «איחוד» с выбором, противоречия с объяснением и выбором, один источник правды `outbox`, удалённые = «מוסתרים», история каждого сотрудника, отправка в Celery под блокировкой компании, импорт Excel со сравнением на шаге проверки, имя «имя фамилия» (Priority хранит наоборот), «סיסמה חדשה למסומנים», AD «לא פעיל» как M365, иконки; 2 миграции до `k9m1o3q5s7u9`), v2.23.0 (2026-10-22: новая вкладка «נהלי עבודה» в «תיק לקוח» — три колонки (קריטיים справа, חשובים, נוספים слева), тёмный просмотр как в галерее, редактор с подтверждением прочтения и тестом, перетаскивание, право `portfolio.work_procedures`; импорт папок в базу знаний с сохранением структуры; перетаскивание на «בית»; поиск «עובדים» в строке фильтра; ScreenConnect — 25 / 50 / 100 строк; привязки Acronis / ScreenConnect / доменов / Priority один к одному, менять только после «ביטול השיוך»; миграция `l1n3p5r7t9v1`), v2.23.1 (2026-10-22: ScreenConnect — 0 минут = синхронизация только вручную, кнопка «סנכרון עכשיו» на странице модуля; без миграций), v2.24.0 (2026-10-22: редактор диаграмм через Cloudflare — Bypass `/drawio` в мастере и кнопка «תיקון עורך הדיאגרמות», подсказка вместо белого экрана; файрвол — «טוקן» на карточке каждого FortiGate, замена токена только после предупреждения, «לא מדווח» объясняет причину в окне и в письме, отклонённые push в `fw_push_rejects`; миграция `m2o4q6s8u0w2`), v2.24.1 (2026-10-22: блок «עורך הדיאגרמות דרך Cloudflare» в обеих вкладках «גישה מרחוק» — проверка снаружи, исправление и для ручной настройки (токен вставляется один раз), ежечасное автоисправление и проверка сразу при незагрузившемся редакторе; без миграций), v2.25.0 (2026-10-22: «עובדים» — «גישה לאתר» для отмеченных, значки Excel / Priority / Microsoft 365, строка фильтра одного размера; «נהלי החברה» удалены; вкладка «נהלי עבודה» выделена; домены со страниц «בית» сами добавляются в «מעקב דומיינים» с исключениями и колокольчиком; 2 миграции до `o4q6s8u0w2y4`), v2.26.0 (2026-10-24: «מרכז הידע» — портал помощи `/help` (108 статей на иврите, поиск, «?» в шапке); C-Data — лицензии Microsoft (чтение, 31 операция за предохранителем, история изменений, журнал действий, состав лицензий); несколько групп у пользователя, профиль, «שכחתי סיסמה»; миграции p5r7…, q6s8…, r7t9…, s8u0…), v2.27.0 (2026-10-31: «ספריית מסמכים» и письма сотрудникам с шаблонами; своё имя FortiGate; несколько аккаунтов Microsoft 365 и Acronis у одной компании, каждый со своими вкладками; исправление «одобренные сотрудники пропадали»; 6 миграций до `y3a5c7e9g1i3`), v2.28.0 (2026-11-02: Acronis — автозагрузка отчётов раз в месяц в 05:00 по Израилю, «דוח שימוש» только из загруженных из Acronis отчётов с «סנכרון עכשיו», медленный отчёт EU ждётся, а не падает; PDF с повреждённым текстом в библиотеке документов — картинками страниц; без миграций), v2.28.1 (2026-11-02: Acronis — подключение EU синхронизируется в последний день месяца, режим «סוף החודש»; без миграций), v2.29.0 (2026-11-04: импорт «עובדים» — одно решение для всех совпадений с существующими сотрудниками; документация по телефонии `docs/asterisc/`; без миграций), v2.29.1 (2026-11-07: аудит безопасности — httpOnly-cookie вместо JWT в `localStorage`, CSP, лимиты автоответа Mail2Priority, лимиты импорта/push/SFTP, интервал обновления клиентов Priority; помощник nginx v4 — на сервере `install_tls_helper.sh`; миграция `q4s6u8w0y2a4`), v2.29.2 (2026-11-08: пароли «סיסמה לאתר» без `+ # &`; без миграций), v2.30.0 (2026-11-08: модуль «טלפוניה» — провижининг АТС через helper: список телефонов и шаблон M7, QR Linphone, продление SSL АТС по CSR, монитор телефонов, поиск по телефону; 4 миграции до `u8w0y2a4c6e8`; `qrcode==8.2` в requirements; по умолчанию выключен), v2.30.1 (2026-11-08: исправление автодеплоя — миграции через `servicedesk-migrate`, `install_deploy_helper.sh`; без миграций), v2.31.0 (2026-11-09: телефония — журнал звонков, карточка звонка с новой вкладкой, пропущенные в колокольчике, статистика; миграция `v9x1z3b5d7f9`; слушатель AMI ещё нет), v2.31.1 (2026-11-09: телефония — «תיקון עברית הפוכה» в шаблоне M7; без миграций), v2.32.0 (2026-11-09: телефония — слушатель AMI, настоящие звонки в журнал; миграция `w0y2a4c6e8g0`; служба `servicedesk-pbx` ставится один раз), v2.33.0 (2026-11-09: телефония — SSE вместо опроса, кнопки BLF из списка, смена пароля номера и единый пароль админа M7 (портал), v2.33.1 (2026-11-10: телефония — настоящие ответы helper v2, предупреждение о суточном подхвате M7), v2.33.2 (2026-11-11: телефония — защита смены пароля номера с настольным телефоном после бана офиса), месячный отчёт минут по компаниям).
- Версия указывается в `frontend/package.json` (+ корень `package-lock.json`), `frontend/src/version.ts` (футер и отчёты обратной связи), `backend/app/main.py` (`FastAPI(version=…)`, видна в `/api/docs`) и в заголовке `README.md`.
- Remote переведён на URL без токена (2026-09-26). Ранее вшитый токен `ghp_…` **должен быть отозван на GitHub** (пользователь). Push с этого хоста идёт через GitHub CLI: владелец выполнил `gh auth login` (fine-grained token в keyring пользователя alex), `gh auth setup-git` подключил его к git (2026-09-26). Токен в remote и в файлах проекта не хранится.

### Локальная разработка
```bash
# backend
cd backend && source venv/bin/activate
uvicorn app.main:app --reload --port 8000          # API docs: /api/docs
celery -A app.celery_app worker -l info
celery -A app.celery_app beat -l info
alembic upgrade head

# frontend
cd frontend && npm install
npm run dev        # :3000, прокси /api и /static → 127.0.0.1:8000 (ws-прокси не включён)
npm run build      # tsc -b && vite build → dist/ (раздаётся nginx)
npm run lint       # около 350 старых проблем (no-explicit-any, unused-vars, …); новые файлы чистые
API_TARGET=http://127.0.0.1:8010 PORT=3010 npm run dev   # dev-сервер против второго (тестового) backend
npx tsc -p tsconfig.app.json --noEmit   # сейчас проходит без ошибок (strict: false)
```

### Переменные окружения (`backend/.env`)
`DATABASE_URL` (postgresql+asyncpg://…), `REDIS_URL`, `SECRET_KEY`, `ENCRYPTION_KEY` (Fernet, для SMTP-паролей), `ACCESS_TOKEN_EXPIRE_MINUTES` (по умолчанию 720 = 12 часов; на этом хосте 720), `DEBUG` (по умолчанию false: трейсбеки клиенту не уходят), `SQL_ECHO` (по умолчанию false), `POSTGRES_USER/PASSWORD/DB` (обязательны в `Settings`).
- **API не стартует**, если `SECRET_KEY` не задан, равен `default_secret` или короче 32 символов (`app/main.py`).
- `ENCRYPTION_KEY` обязан быть валидным ключом Fernet (`Fernet.generate_key()`), иначе сохранение SMTP-пароля падает. 2026-09-26 ключ скопирован в `backend/.env` из корневого `.env` (раньше его не было, и шифрование падало). **Проверить на production.**
- ⚠ При отсутствии `DATABASE_URL` приложение молча переключается на SQLite `test.db`.
- ⚠ `alembic.ini` содержит захардкоженный `postgres:postgres@localhost`.

---

## 4. Аутентификация и авторизация

Переработано 2026-09-26: аудит — `docs/RBAC_AUDIT.md`, решения и план — `docs/RBAC_REWORK_PLAN.md` (выполнен).

### Аутентификация и сессии
- `POST /api/auth/token` (OAuth2 password form): имя пользователя без учёта регистра; лимит 5/мин с IP (slowapi; реальный IP приходит от nginx через `X-Forwarded-For`, uvicorn ему доверяет по умолчанию для 127.0.0.1).
  - Блокировка учётной записи: 10 неудачных входов за 15 минут → вход закрыт на 15 минут (429), счётчики в Redis (`app/core/sessions.py`). Сбрасывается успешным входом и сбросом пароля Creator.
  - Неактивный пользователь получает тот же ответ, что и при неверном пароле. Все входы, неудачи и блокировки пишутся в аудит.
- JWT HS256: `sub` = id пользователя, `ver` = `users.token_version`, `jti`, срок 12 часов. `get_current_user` (`app/dependencies.py`) отклоняет токен, если пользователь неактивен, `ver` не совпадает или `jti` отозван.
  - `token_version` увеличивается при смене и сбросе пароля, деактивации, «выйти на всех устройствах» (`/auth/logout-all`, `/users/{id}/logout-all`) — все старые токены сразу перестают работать.
  - `POST /api/auth/logout` отзывает текущий токен (`revoked_jti:*` в Redis до истечения срока). Если Redis недоступен, отзыв и блокировка не работают (пишется ошибка в лог), `token_version` и лимит по IP действуют.
- `GET /api/auth/me`: пользователь, группа, `is_superuser` и `permissions` — эффективные права `{ключ: уровень}`, посчитанные backend.
- Сессия браузера (с 2026-11-07, аудит 2-M3): cookie `portal_session` (`HttpOnly`, `SameSite=Lax`, `Secure` за HTTPS), токен в тело ответа не попадает (`token_type: "cookie"`). SPA шлёт `X-Portal-Client: web` (его просит сервер, чтобы выдать cookie), запрос с cookie, который меняет данные, без этого заголовка — 403 `CSRF check failed`. `Authorization: Bearer` (API-клиенты, тесты, e2e-скрипты получают токен из `/auth/token` без заголовка) работает как раньше и приоритетнее cookie. Токен выдают только `routers/auth.deliver_token` (через `issue_session` и смену пароля). Frontend (`contexts/AuthContext.tsx`): сессия узнаётся запросом `/auth/me` (cookie не читается из JS); интерсептор 401 чистит состояние и уводит на `/login`; `logout` отзывает токен и стирает cookie; после смены пароля — `renewSession`. Старый `localStorage['token']` удаляется при загрузке.
- Токены старого формата (sub=username) после выката недействительны: всем нужно войти заново.

### Двухфакторный вход (Duo), с 2026-09-27
Код: `app/services/mfa_service.py`, `app/routers/mfa.py`, `start_second_factor` и `issue_session` в `routers/auth.py`. Используется Duo Web SDK v4 (Universal Prompt), библиотека `duo_universal`. Миграция `a7d9f1b3c5e7`.

- **Кто и как включает:**
  - флаг `users.mfa_enabled` у каждого пользователя, по умолчанию выключен;
  - пользователь включает сам: меню → «אימות דו-שלבי» → «הפעל דרך Duo». Сначала он один раз проходит Duo (`POST /auth/mfa/enroll`, цель `enroll`), и только потом флаг ставится — так человек, которого нет в Duo, не заблокирует себя;
  - **при создании пользователя** (`POST /users/`, `mfa_enabled`, галочка «אימות דו-שלבי (Duo) מופעל מההתחלה», по умолчанию включена) — флаг ставится сразу, если Duo активен (иначе 400); пользователь ничего не включает сам — при первом входе Duo Universal Prompt предлагает зарегистрировать телефон. Приветственное письмо подставляет `{duo_step}`: «уже включено» или «включите сами» (с 2026-10-13);
  - включить или выключить флаг другому: `PUT /users/{id}/mfa` — право **`users.mfa:write`** (Creator всегда) и только пользователю, чьи права не выше ваших (`_group_within_actor`); на странице пользователей это чип в колонке 2FA;
  - **выключить 2FA может только обладатель `users.mfa`** (до 2026-10-13 — только Creator). Все изменения пишутся в аудит (`MFA_ENABLE` / `MFA_DISABLE`).
- **Настройки** (только Creator, «אימות דו-שלבי (Duo)» на странице пользователей; `GET/PUT /auth/duo/settings`, `POST /auth/duo/test`). Хранятся в `system_settings.duo_*`:
  - `duo_client_id`, `duo_client_secret_enc` (Fernet), `duo_api_host`, `duo_enabled`;
  - `duo_username_field`: что отправляется в Duo — логин или email;
  - `portal_url`: база для `redirect_uri` = `<portal_url>/login/duo-callback`. Если пусто, берётся Origin запроса.
    - **Duo принимает только `https://`**, иначе отвечает `invalid_grant: Redirect URI … must begin with 'https://'`. Поэтому `PUT /auth/duo/settings` принимает только `https://`, а окно настроек подставляет HTTPS-вариант текущего адреса.
    - `redirect_base` превращает базовый адрес `http://` в `https://`, если портал сам отдаёт HTTPS (`tls_https`); иначе в Duo не перенаправляет и показывает понятную ошибку.
    - На этом хосте 2026-09-28 в `portal_url` было `http://getupway.com`; исправлено на `https://getupway.com`.
- **Порядок входа:**
  1. `POST /auth/token` проверяет пароль (лимиты и блокировка — как раньше).
  2. Если у пользователя `mfa_enabled` и Duo включён, вместо токена возвращается `{mfa_required, mfa_token, duo_auth_url}`, а в аудит пишется `LOGIN_PASSWORD_OK`.
  3. Браузер идёт в Duo, затем возвращается на `/login/duo-callback?state&duo_code` (`DuoCallbackPage`).
  4. `POST /auth/mfa/duo/callback` обменивает код в Duo, проверяет `auth_result == allow` и выдаёт токен (`LOGIN` с `details.mfa = duo`).
- **Незавершённый вход:**
  - хранится в Redis: `mfa_pending:<token>` и `mfa_state:<state>`, 10 минут, одноразово;
  - смена пароля, logout-all или деактивация между шагами отменяет его (проверяется `token_version`);
  - **без Redis 2FA закрыта** (503), без проверки никого не пускает.
- **Duo недоступен** (health check не прошёл):
  - только пользователи Creator (`is_superuser`) могут запросить 6-значный код на email из своего профиля: `POST /auth/mfa/email/send`, затем `/verify`;
  - код живёт 10 минут, 5 попыток, повторный запрос не раньше чем через 60 секунд; хранится только HMAC кода;
  - если в этот момент Duo доступен, код не выдаётся;
  - остальные пользователи видят «Duo недоступен, обратитесь к администратору» и кнопку «נסה שוב» (`/auth/mfa/duo/retry`);
  - SMTP: `resolve_any_smtp` — только системный SMTP («ניהול» → «דואר יוצא», §5.8).
- **Duo выключен Creator-ом** (`duo_enabled=false`): пользователи с `mfa_enabled` входят по паролю. Это пишется в аудит (`LOGIN_MFA_SKIPPED`), а в настройках показывается предупреждение.
- **Публичные маршруты** (до появления сессии, привязаны к одноразовому `mfa_token` или `state`, с лимитами): `/auth/mfa/duo/callback`, `/duo/retry`, `/email/send`, `/email/verify`. Они внесены в `PUBLIC` в `tests/test_rbac_inventory.py`.
- ⚠ **Email Creator в профиле должен быть настоящим:** на этом хосте у пользователя `alex` стоит `alex@example.com`, и резервный код туда не дойдёт.
- Тесты: `tests/test_mfa.py` (Duo и SMTP заменены заглушками, Redis настоящий).

### Удалённый доступ через Cloudflare (с 2026-10-02, `docs/REMOTE_ACCESS.md`)
- **Опционально, по умолчанию выключено:** «ניהול» → «גישה מרחוק» (Creator), `system_settings.remote_access`, миграция `f5a7b9c1d3e5`.
- **Вход туннеля:** nginx (шаблон `servicedesk-nginx`) открывает `127.0.0.1:<port>` для cloudflared и ставит `X-Portal-Ingress: tunnel`. Основной вход **всегда** удаляет эту метку и `Cf-*`.
- **Проверка:** через туннель каждый `/api` требует подписанный `Cf-Access-Jwt-Assertion` (`RemoteAccessMiddleware`, `services/remote_access.verify`), а email должен совпадать с пользователем портала.
- **Бесшовный вход:** `POST /auth/sso/cloudflare` → `issue_session(method="cloudflare")`, claim `ing=tunnel`.
- **Публичные маршруты:** `GET /auth/sso/status`, `POST /auth/sso/cloudflare`.
- **Мастер настройки** (с 2026-10-10, «אבטחה וגישה» ← «גישה מרחוק» ← «אשף ההגדרה», `RemoteAccessWizard.tsx`, `/remote-access/wizard/*`, `services/cloudflare_setup.py`):
  - два маршрута — `mode`: `hybrid` (прямой адрес остаётся + адрес Cloudflare) и `cloudflare_only` (всё через Cloudflare, пути систем — Access Bypass);
  - по API-токену Cloudflare (Fernet в `remote_access.cf_token_enc`, никогда не возвращается) портал сам создаёт Tunnel `cloudapps-portal` с публичным адресом, CNAME, приложение Access (политика по email пользователей портала), Bypass-приложения для `MACHINE_PATHS`; сохраняет team / AUD / адрес / bypass и включает вход туннеля в nginx; идемпотентно; «ביטול» удаляет только созданное (по id) и возвращает заменённую DNS-запись;
  - установка cloudflared — одна команда с токеном туннеля (не хранится), мастер ждёт подключения; проверка снаружи (`probe`): страница за Access, пути систем отвечает сам портал;
  - перенос (`cloudflare_only`): `portal_url`, webhook Meta по кнопке (`services/meta_webhook.py`: debug_token → app id, `/{app}/subscriptions` и override WABA, меняется только адрес), список FortiGate / AD-скриптов по адресу последнего push (`fw_sources.portal_host`, `ad_sync_sources.portal_host`, миграция `u3w5y7a9c1e3`), Redirect URI Azure со ссылкой;
  - блокировка прямого адреса (`direct_lock`, `direct_allow`; `RemoteAccessMiddleware` → 403 `direct_locked`) — включается только запросом через Cloudflare с действующим Access; аварийно: `venv/bin/python -m app.remote_unlock` на сервере;
  - **редактор диаграмм через туннель** (2026-10-22): Bypass-приложение `<host>/drawio` в обоих маршрутах (`cloudflare_setup.EDITOR_PATH`). Без него draw.io в iframe sandbox загружается без cookie Access, и редактор белый (баг production). Блок «עורך הדיאגרמות דרך Cloudflare» вверху обеих вкладок «גישה מרחוק» (`EditorPathPanel`, `GET/POST /remote-access/editor-path`, `services/editor_path.py`, 2026-10-22):
    - проверка снаружи;
    - исправление и для ручной настройки: токен Cloudflare вставляется один раз и хранится Fernet, аккаунт находится по зоне;
    - Celery `remote_access_editor_check` раз в час исправляет сам, если токен сохранён;
    - редактор, не загрузившийся за 20 с, сразу ставит эту проверку в очередь (`/editor-path/stuck`).

    `probe` мастера тоже проверяет путь. Подробно — `docs/REMOTE_ACCESS.md`.
- **Адреса** (`services/portal_address.py`, с 2026-10-18, `docs/REMOTE_ACCESS.md`):
  - внешние системы (блок FortiOS и SFTP, скрипт AD, подсказки webhook WhatsApp) всегда получают **прямой** адрес (`direct_base`), даже если администратор работает через Cloudflare; в режиме `cloudflare_only` — адрес туннеля;
  - возврат браузера после согласия Microsoft 365 — на адрес, через который работает администратор (`browser_base`, как у Duo); в настройках M365 показаны оба Redirect URI.

### Пароли
- Политика (`app/core/passwords.py`, дублирована подсказкой во frontend `utils/passwords.ts`): 10–128 символов, без пробелов по краям, не содержит имя пользователя, не из списка частых, минимум 4 разных символа. Применяется при создании, смене и сбросе.
- **Свой пароль** меняет любой пользователь: `POST /api/users/change-password` (нужен старый пароль; ответ содержит новый токен, остальные сессии завершаются). В UI: меню пользователя → «שינוי סיסמה».
- **Чужой пароль** меняет только Creator: `POST /api/users/{id}/reset-password` → временный пароль, `force_password_change=True`, все сессии пользователя завершаются. В `PUT /users/{id}` поля пароля нет.
- Новый пользователь (создаёт `users:write` или Creator) получает временный пароль и обязан сменить его при первом входе (`ChangePasswordDialog forced`).
- Первый Creator на новой установке или восстановление доступа: `venv/bin/python -m scripts.create_superuser <username> <email>` (пароль спрашивается интерактивно). Старые `seed_*.py` с паролями в коде удалены.

### Модель прав
- **Каталог** `backend/app/core/permissions.py` — единственный источник ключей. Frontend получает его через `GET /api/rbac/catalog` и строит по нему редактор групп. Ключи:

| Категория | Ключ | Уровни |
|---|---|---|
| Компании | `companies` | none/read/write |
| Портфель клиента | `portfolio.home`, `portfolio.employees`, `portfolio.kb`, `portfolio.notes`, `portfolio.network_map`, `portfolio.diagram`, `portfolio.acronis`, `portfolio.m365`, `portfolio.ad` | none/read/write |
| Заявки | `tickets.submit` (read — форма, write — отправка), `tickets.forms` | `tickets.forms`: none/write |
| Домены | `domains` | none/read/write |
| KMS | `kms.general` (общая зона) | none/read/write |
| Пользователи | `users`, `users.groups`, `users.audit` | `users.audit`: none/read |
| Система | `system.smtp`, `system.modules`, `system.backup` | `system.modules`: none/write |
| Mail2Priority | `mail2priority.journal` (read — панель и журнал, write — запуск, сброс счётчиков, «נסה שוב», выбор клиента), `mail2priority.settings`, `mail2priority.contacts` | `mail2priority.contacts`: none/write |

- `user_groups.permissions` — плоский JSON `{ключ: уровень}`, проверяется по каталогу (неизвестный ключ или уровень → 422). `inherit` и дерево больше не используются; старое дерево сохранено в `legacy_permissions` (миграция `f1a2b3c4d5e6`).
- `write` включает `read`. Отсутствующий ключ = `none`.
- **Суперпользователь**: группа с `is_superuser=true` (Creator). Флаг ставит только миграция; проверка — `is_superuser(user)`, по имени группы больше ничего не решается. Creator проходит все проверки прав (флаги модулей действуют и на него).
- **Только Creator**: восстановление и обзор бэкапов (`/backup/restore`, `/backup/explore`), смена `backup_path`, сброс чужих паролей, очистка аудита, назначение группы Creator, правка системных групп.
- Системные группы: `Creator` (superuser) и `ללא הרשאות` (все `none`; в неё попали пользователи без группы). `users.group_id` NOT NULL.
- **Несколько групп у пользователя** (2026-10-22, просьба владельца; миграция `p5r7t9v1x3z5`).
  - **Хранение.** `users.group_id` — основная группа, дополнительные — `user_group_members` (`User.extra_groups`, загружается всегда, `lazy="selectin"`).
  - **Права.** `effective_permissions` берёт по каждому ключу **высший** уровень из всех групп; `is_superuser` — если любая из групп Creator.
  - **«Кто Creator».** Каждый запрос идёт через `services/user_groups.py` (`in_superuser_group`, `creator_emails`, `in_group`): письма о версии, обратная связь, удаления Priority, статус 2FA, «последний Creator».
  - **API.** `POST/PUT /users` принимают `group_ids` (первая — основная); каждая добавляемая или снимаемая группа должна быть в пределах прав действующего.
  - **Управление.** Управлять пользователем можно, только если **все** его группы в пределах своих прав (users, MFA).
  - **Группы.** Группу с участником через доп. членство удалить нельзя; `user_count` считает и их; свою группу (любую из своих) не редактируют.
  - **SSO.** `sso_groups` — по любой группе.
  - **Тест:** `tests/test_users_groups_profile.py::test_several_groups`.
- Кеш прав в Redis убран: группа загружается вместе с пользователем.

### Правила против повышения прав (backend, `routers/users.py`, `routers/rbac.py`)
- Не-Creator не редактирует и не удаляет **себя** через управление пользователями и не редактирует **свою группу**.
- Назначать группу и управлять пользователем можно, только если права группы **не превышают собственные** по каждому ключу (`exceeding_keys`).
- Создавать/менять группы можно только с правами не выше собственных; системные группы — только Creator; `is_system`/`is_superuser` клиент не задаёт.
- Нельзя удалить, деактивировать или перевести в другую группу последнего активного Creator; никто не удаляет и не деактивирует себя.
- Удалить группу с пользователями нельзя. Удаление пользователя не ломается на истории: FK из `audit_logs`, `company_notes`, `article_attachments` — `ON DELETE SET NULL`.
- Все изменения пользователей и групп пишутся в аудит с `details` (до/после).

### Где проверяется
- **Только зависимости FastAPI** (`app/dependencies.py`): `get_current_user`, `check_permission(key, level)`, `check_any_permission([keys], level)`, `require_module_access(key)` (уровень роутера: GET → read, остальное → write), `require_superuser`, `user_can(user, key, level)` для логики внутри эндпоинтов. Ключ проверяется при импорте: опечатка роняет старт, а не молча запрещает.
- `RBACMiddleware` **удалён**: он был fail-open и из-за префиксов URL ломал доступ (форма заявки, список групп, карточка компании).
- **Тест `tests/test_rbac_inventory.py`** проходит по всем маршрутам и падает, если у маршрута нет зависимости авторизации (публичны только `POST /api/auth/token` и `GET /`).
- Флаги модулей проверяются в `check_permission` для ключей с модулем (`employees`, `kb`, `network_map`, `diagram`, `open_ticket`, `domain_tracking`, `internal_kms`, `mail2priority`, `whatsapp`, `acronis`, `m365`, с 2026-10-08 также `priority_sync` и `ad`): выключенный модуль → 403 «Module is disabled», KMS-роутер → 503.
- Аудит пишется для отказов (403) и изменений (POST/PUT/PATCH/DELETE); успешные чтения не пишутся.
- Особые случаи: `GET /companies` и `/companies/{id}` доступны любому ключу, работающему с компаниями (`COMPANY_READERS` в `routers/companies.py`); `PUT /companies/{id}` без `companies:write` разрешает менять только `portfolio_data` (`portfolio.home:write`) и `employee_settings` (`portfolio.employees:write`). `POST /upload` — `portfolio.kb:write` или включённый KMS (личная зона). Личная зона KMS доступна любому пользователю, только свои объекты; вложения KMS скачиваются с проверкой зоны и владельца.
- Вложения KB и KMS (`data/uploads/attachments`, `kms_attachments`) не отдаются через `/static` в FastAPI (`PublicUploads` в `main.py`). **В nginx закрытие этих путей нужно добавить** (см. §10, P0) — пока nginx раздаёт их без входа.

**Frontend:** `checkPermission(user, key, level)` / `checkAnyPermission` в `components/PermissionGuard.tsx` читают `user.permissions` из `/auth/me` (префикс категории, например `portfolio`, совпадает с любым ключом внутри). Роуты в `App.tsx` защищены `RequireAuth permission=… module=…` (прямой переход — экран «אין הרשאה»); `/` ведёт в первый доступный раздел (`HomeRedirect`). Редактор групп — `RbacManagementModal` (строится из каталога, недоступные уровни заблокированы). Пользователи — `UsersPage` (кнопки по правам, сброс пароля и ключ только у Creator).

### Включение и выключение модулей
Флаги в `system_settings.module_settings` (JSONB, строка id=1). Читаются любым вошедшим пользователем через `GET /api/system/modules`, меняются `PATCH /api/system/modules/{key}` (один переключатель) или `PUT /api/system/modules` (право `system.modules`, с аудитом). `/backup/settings` модули больше не меняет. UI — «ניהול» → «מודולים ואינטגרציות» (с 2026-10-08: карточки с состоянием из `GET /api/system/modules/status`, мастер настройки при первом включении, страница настроек каждого модуля; все настройки интеграций перенесены сюда — `docs/MODULES_HUB.md`), контекст `SettingsContext`. С 2026-10-08 есть и флаги `priority_sync` (права `priority_sync.*`, Celery tick) и `ad` (`portfolio.ad`, push); при выключенном `domain_tracking` периодические проверки доменов не выполняются.

---

## 5. Backend: модули и API

Все роутеры смонтированы с префиксом `/api`. Для краткости ниже «auth» означает `get_current_user`, «perm(x)» — `check_permission`, «**нет**» — эндпоинт без авторизации.

### 5.1 Компании: `routers/companies.py`, таблица `companies` (переработано 2026-10-01, `docs/ADMIN_MODULE.md`)
- Поля: `name`, уникальный `slug` (`^[a-z0-9-]`, ≤50), `parent_id` (иерархия, SET NULL), `employee_settings` JSONB, `portfolio_data` JSONB, `is_active`.
- `GET /companies/` (без лимита, по имени, `?active_only=true`), `GET /companies/{id}` — любой из `COMPANY_READERS`.
- `POST` (пустой slug генерируется, дубликат → 409), `PUT` (проверка циклов родителя → 422; портфельные редакторы меняют только свои поля), `DELETE` (явно удаляет smtp, tickets, forms, employees; дочерние становятся корневыми), импорт из Excel с сопоставлением колонок (`POST /import/preview`, `POST /import` с dry_run; колонки идут в свойства компании, поля «דף הבית», контакты или новые поля; `docs/PORTFOLIO_HOME.md` § Импорт), `GET /import-template` — `companies:write`. `GET /stats`, `GET /{id}/usage` — `companies:read`. Изменения пишутся в `audit_logs` (module `companies`).
- Неактивные компании скрыты из выбора в «תיק לקוח» и «פתיחת קריאה».
- «תיק לקוח» → «הוסף חברה» (право `companies:write`): меню «חברה אחת» (форма, ошибки видны, после создания — «דף הבית» компании) или «ייבוא מ-Excel» (`CompanyImportDialog`, как в «ניהול»).
- **«דף הבית» компании** (`routers/portfolio_home.py`, `services/portfolio_home.py`, `pages/CompanyHome.tsx`, `components/PortfolioHome/*`; подробно — `docs/PORTFOLIO_HOME.md`, переработано 2026-10-05):
  - шапка: имя, родитель, дочерние компании, описание, теги;
  - плитки модулей по правам: сотрудники, статьи, карты, диаграммы, заметки, состояние Acronis;
  - разделы, которые настраивает пользователь: поля с типами (телефон / почта / ссылка / IP / да-нет / дата / число), контакты, текст; ширина и порядок;
  - карточка базы знаний и доска заметок.
- `portfolio_data` версии 2. Версия 1 переводится при чтении; запись и чтение идут только через `normalize`.
- Шаблоны — таблица `portfolio_home_templates`: несколько, с именами, один по умолчанию (для незаполненных страниц и импорта). Управление — «ניהול» → «חברות» → «תבניות דף הבית» (`companies:write`).
- Шаблон применяется к компании и по желанию ко всем дочерним (`apply-template`, `portfolio_home.merge`): заполненное не меняется, недостающее добавляется, пустое и отсутствующее в шаблоне удаляется.
- Ширина раздела: четверть / треть / половина / вся. Виджеты по умолчанию выключены, кроме заметок.
- **Автозаполнение** (`services/home_autofill.py`, с 2026-10-08): после синхронизации M365 и push AD, и кнопкой «מילוי אוטומטי» (`POST /portfolio-home/{id}/autofill`) — домены, адрес, телефон, лицензии, внешний / внутренний IP, шлюз, DNS, DHCP, контроллеры домена, серверы и др. Пишет только в пустые поля или в поля, где всё ещё его значение (`portfolio_data.auto`); введённое человеком не меняется. Подробно — `docs/PORTFOLIO_HOME.md` § Автозаполнение.

### 5.2 Заметки компании: `company_notes.py`, таблица `company_notes`
Стикеры в стиле Google Keep: title, content, color, x/y. С 2026-10-09 у стикера три цвета — зелёный, жёлтый и красный, светлые оттенки статусных цветов сайта (`company_notes.NOTE_COLORS`, `note_color` переводит любой другой цвет в ближайший). CRUD по `/companies/{id}/notes`, права `portfolio.notes` (чтение / запись); создание для несуществующей компании → 404. UI — `NotesBoard` на «דף הבית»: на иврите, правки одной заметки объединяются (600 мс) и досылаются при закрытии и уходе, удаление с подтверждением, без права записи — только чтение.

### 5.3 Сотрудники: `employees.py`, таблица `employees` (переработано 2026-10-01, анализ и правила импорта — `docs/EMPLOYEES_MODULE.md`)
- **Что на вкладке «עובדים»** (с 2026-10-13, `services/employee_identity.py`): основная база компании — сотрудники, которые есть в Priority (`priority_linked`), и введённые в портале / из Excel. Импортированные из Microsoft 365 / AD (`source` m365 / ad), которых ещё нет в Priority, на «עובדים» не показываются: они ждут одобрения на своей вкладке (M365 и AD → «אישור לעובדים»); после одобрения создаются в Priority и появляются на «עובדים». Компания без номера клиента Priority: одобрение только добавляет их на «עובדים» (`approval.local_plan` / `approve_local`). `GET /companies/{id}/employees/` по умолчанию `scope=core` (`scope=all` — все строки), экспорт — те же строки; `GET …/employees/waiting` — сколько ждёт из M365 / AD (уведомление со ссылками на вкладке).
- **Один человек — одна строка:** у строки оба ID — `m365_id` и `ad_guid` (миграция `x6z8b0d2f4h6`, заполнены из `external_id`); `external_id` / `source` — система-владелец (опция AD «primary», auto = M365 при подключённом тенанте). Точная связь M365 ↔ AD — `onPremisesImmutableId` пользователя M365 (`m365_users.on_prem_guid` = objectGUID в AD), затем e-mail / UPN. Синхронизация M365 и импорт AD узнают строку другой системы и не создают вторую (не-владелец только заполняет пустые поля); `merge_duplicates` после каждой синхронизации объединяет старые пары (оставляется контакт Priority, иначе строка владельца; две строки, обе в Priority, не объединяются — `conflicts`).
- **Новые введённые вручную / из Excel** (с 2026-10-17) в Priority уходят тоже только по «עדכון ב-Priority» (отметка «עוד לא ב-Priority»); синхронизация их не создаёт.
- **Одобрение в два шага** (с 2026-10-17, право `portfolio.employee_approve` — по умолчанию только Creator):
  - «אישור לעובדים» на вкладке M365 / AD (`approval.mark`) ставит `m365_pending.approved` = {by, at}: сотрудник появляется на «עובדים» (`employee_identity.approved` → `is_core`), в Priority ничего не пишется. Синхронизация такого не создаёт и не отправляет (`engine.run`: «awaiting»).
  - На «עובדים» отметка «אושר — עוד לא ב-Priority» и кнопки «עדכון ב-Priority» (по одному, выделенным, «עדכון כולם») → `approval.execute` и «ביטול» → `approval.unmark` (обратно на вкладку, в Priority не попадает).
  - Вкладки M365 / AD: поиск, фильтры «ממתינים לאישור / רק מאושרים / …», одобренные остаются в списке с отметкой, отправленные — «ב«עובדים» · ב-Priority» (`action: in_employees`). Вкладка показывается только с этим правом.
- **Привязка компании к клиенту Priority** (с 2026-10-17, право `priority_sync.relink`, по умолчанию только Creator):
  - отменить или сменить уже заполненный «מספר לקוח ב-Priority» можно только с этим правом — и на «דף הבית» (`PUT /portfolio-home/{id}`, 403), и в мастере (`POST /priority-sync/customers/relink`: отмена / перенос клиента на другую компанию);
  - один клиент — одна компания (409);
  - сотрудники компании, сменившей клиента, теряют связь с контактами (`customers.forget_employee_links` — чтобы следующая синхронизация не отметила их «לא פעיל»).
- **Priority — основная база отображения** (с 2026-10-13, решение владельца «значения Priority + отметка», `services/employee_proposals.py`):
  - у связанного с Priority сотрудника поля = значения Priority. Изменения из M365 (`employees_sync`), AD (`ad_sync/push`), импорта Excel (режим update), ручной правки (`PUT /employees/{id}`) не пишутся в поле. Они уходят в `employees.proposed` = {колонка: {new, src, at, dismissed?}} (`prop.before` / `prop.divert`), только для полей, связанных с колонкой Priority, которую портал пишет (`pushes`);
  - отправка — только человеком: `POST …/employees/proposals/push` {ids} → `approval.execute` (прогон движка с `approve`, `engine.run` берёт предложения как значения портала, при успехе пишет их в поля и снимает); `…/proposals/discard` помечает `dismissed` (то же значение из того же источника больше не поднимается);
  - движок сам не отправляет: для связанных строк ушло правило «M365 владеет полем» (`owned`), изменения Priority подтягиваются; предложение, которое Priority уже содержит, снимается;
  - баннер «עובדים» (`GET …/waiting`): `changes` = связанные сотрудники с активными предложениями; m365 / ad = ожидающие, пришедшие или изменённые после последнего одобрения (`max(m365_push_runs.started_at)`).
- **Человек уже в Priority:** сотрудник M365 / AD связывается с существующим контактом (сопоставление движка: ключ → почта → телефон → имя). При первом связывании значения Priority приходят в портал, а отличающиеся значения M365 / AD становятся предложениями (старые строки с `_kept` переводятся так же). Пустые поля контакта заполняются тоже только через «עדכון ב-Priority». Сотрудник портала, уже связанный с Priority под другим источником, при совпадении почты M365 / AD только дополняют (`secondary`). На вкладке одобрения новые не отмечены по умолчанию.
- **Данные.** Шесть стандартных колонок (`full_name`, `email`, `work_phone`, `mobile_phone`, `position`, `username`), `extra_data` (JSONB) для своих полей, `terminated_date`. Изменений схемы БД нет.
  - ⚠ У `employees.company_id` в БД нет `ON DELETE CASCADE`, каскад только в ORM. Удалять компанию нужно через ORM или сначала удалять сотрудников.
- **Шаблоны представлений для всех компаний** (с 2026-10-13): `system_settings.employee_view_templates` = [{id `t_xxxxxxxx`, name, columns: [{b|p|l}], by, at}] (`services/employee_view_templates.py`: ссылки на встроенное поле / колонку Priority / название, `resolve` в схеме каждой компании, `apply` → обычное представление `v_<hex шаблона>` через `normalize_views`). API `/api/employee-view-templates`: GET — `portfolio.employees` чтение; POST (сохранить, `apply_all`, `main`) и DELETE — только Creator; `POST /{id}/apply` в одну компанию — `portfolio.employees` запись, во все (`company_id` пуст) — Creator. UI — `components/Employees/ViewTemplatesMenu.tsx` («תבניות»).
- **Экспорт** `GET …/export?columns=<ключи>` — столбцы выбранного представления в его порядке (страница передаёт их сама); без параметра — видимые поля.
- **«סיסמה לאתר» и «איש קשר ראשי לשירות»** на странице — см. §5.19 (право `portfolio.employee_passwords`).
- **Представления столбцов** (с 2026-10-13): `employee_settings.views` = [{id `v_xxxxxxxx`, name, columns}], `default_view` = "" (поля «в таблице») | "priority" (встроенное: все поля с `priority`, в порядке `columns.COLUMNS`, отдаётся как `priority_order` в `GET …/settings`) | id. Пишутся только `PUT …/employees/views` (`validate_views`: имя обязательно и уникально, хотя бы один известный столбец, до 30); `validate_settings` переносит их из предыдущих настроек, убирая удалённые поля. Выбор пользователя — `localStorage` `emp.view.<company>`. В строке — генерация пароля (`components/Users/passwordGen.ts`, не сохраняется).
- **Схема полей** — `companies.employee_settings` версии 2 (`services/employee_fields.py`):
  - упорядоченный список полей с типом (text, textarea, email, phone, number, date, select, checkbox, url) и флагами «показывать», «в таблице», «обязательное»;
  - варианты для списков, состав имени сотрудника (`display_name_fields`), заголовок страницы, запомненные сопоставления импорта;
  - старый формат v1 (`labels` / `hidden` / `custom_fields`) переводится при чтении; новые свои поля получают ключ `cf_xxxxxxxx`.
- **API** `/companies/{id}/employees`:
  - `GET /`, `POST /`, `PUT /{id}`, `DELETE /{id}` — значения проверяются по типам и обязательности (422 с текстом), имя собирается из полей имени;
  - `POST /bulk-delete/`, `POST /bulk-status` (уход с датой / снова активен);
  - `GET/PUT /settings`: удаление своего поля удаляет его значения у всех сотрудников, аудит `EMPLOYEE_FIELDS_UPDATE`;
  - `POST /import/preview` — колонки, примеры значений, предложенное поле с причиной (saved / label / alias / content / new / empty) и тип для нового поля;
  - `POST /import` (`options`: сопоставление, режим add / update / skip, `match_by`, `dry_run`, `remember`), аудит `EMPLOYEE_IMPORT`;
  - `GET /import/template`, `GET /export?format=excel|csv` — колонки в порядке схемы.
- **Чтение таблиц** — `services/employee_import.py`: xlsx / xls / ods / csv, автоопределение строки заголовков, пустые заголовки не сдвигают колонки, ведущие нули восстанавливаются по формату ячейки.
- **Права.** Чтение: список, настройки, экспорт, шаблон, предпросмотр импорта. Остальное — запись (`portfolio.employees`).
- **UI**: `pages/EmployeesPage.tsx`, `components/Employees/` (`EmployeeFieldsDialog`, `EmployeeFormDialog`, `EmployeeImportDialog`, `employeeFields.ts`).
- **Синхронизация с Priority (§5.19).** Поля с атрибутом `priority` создаёт синхронизация; диалог «שדות» показывает чип «Priority · COL», тип таких полей зафиксирован (`validate_settings` берёт `priority` только из прежней схемы). `MAX_FIELDS` = 120. Удаление привязанного сотрудника идёт с ожиданием: `DELETE` / `bulk-delete` возвращают `{deleted, pending, due_at, delay_days, mail_error}`.
- **Тесты:** `tests/test_employees.py`, `e2e/employees.e2e.cjs`.

### 5.4 База знаний компании (KB): `knowledge.py`, `article_attachments.py`

- **Импорт папки с сохранением структуры** (2026-10-21, `KbImportDialog`, `kbImport.filesFromDrop` / `filesFromPicker`):
  - перетащенная (в диалог или на боковую панель) или выбранная «בחירת תיקייה» папка приносит все файлы на всех уровнях;
  - диалог спрашивает: «לשמור את מבנה התיקיות» (те же папки с теми же именами внутри целевой; существующая папка с таким именем на том же месте используется заново) или «רק הקבצים»;
  - до 500 файлов за раз.
- **«נהלי החברה» удалены** (2026-10-22, просьба владельца — их заменила вкладка «נהלי עבודה», §5.25).
  - **Что удалено:** блок в боковой панели, значок, плашка, карточки на пустой странице, строка на «דף הבית», `PUT …/procedure`, `guard_procedure`, право `portfolio.procedures`, `tests/test_kb_procedures.py`, `e2e/kb-procedures.e2e.cjs`.
  - **Миграция** `n3p5r7t9v1x3` удалила колонку `knowledge_articles.is_procedure` и право у групп.
  - **Статьи**, бывшие нормами, остались обычными статьями базы знаний.
- **Палитра цветов редактора** (исправлено 2026-10-22): образцы «צבע טקסט» / «צבע רקע» были простыми `<button>`, и глобальное правило `index.css` (`button:not(.MuiButtonBase-root)`) красило их все в синий — выбрать было нельзя. Теперь это `ButtonBase` (`EditorToolbar.tsx`, `data-testid=editor-color`); так же исправлена ссылка на консоль Acronis при нескольких серверах (`AcrMonitor.ConsoleLink`). Проверка — `e2e/editor.e2e.cjs` «colours».
- Таблицы: `knowledge_articles` (HTML content, tags, is_pinned, order, `search_vector` поддерживается триггером), `kb_folders` (дерево), `kb_article_relations` (связанные статьи), `article_versions`, `article_attachments`.
- **Создание статьи** (`POST /companies/{id}/articles`). Связанные статьи — только этой компании — передаются в конструктор объекта. До 2026-10-07 их присваивали уже добавленной статье, это вызывало ленивую загрузку: `MissingGreenlet`, ответ 500 при создании статьи со связанными. Тест — `tests/test_kb_tree.py::test_create_article_with_related`.
- **Файлы и диаграммы при создании** (`components/ArticleDraftExtras.tsx`, с 2026-10-07). В новой статье файлы (до 600 МБ каждый) и диаграммы компании выбираются до первого сохранения. Сразу после создания статьи `KnowledgeBasePage.handleSave` загружает файлы (`POST /articles/{id}/attachments`) и привязывает диаграммы (`POST /infra-diagrams/{id}/articles`). Что не удалось, перечисляется в сообщении. e2e — `e2e/kb-create.e2e.cjs`.
- Защита: perm(`portfolio.kb`).
- Функции:
  - дерево папок и статей: `GET /companies/{id}/kb`; `PUT /companies/{id}/kb/reorder` меняет порядок, родителя и закрепление без создания версий статьи;
  - целостность дерева (`_check_parent`, с 2026-09-30): родитель папки или статьи должен быть папкой этой компании, папка не может попасть в себя или в своего потомка (400). `reorder` принимает только элементы этой компании (404). Удаление папки переносит её подпапки и статьи в родительскую папку (ответ `moved_to`). Если цепочка родителей замыкается на саму папку (старые данные до `_check_parent`), содержимое уходит на верхний уровень (`_surviving_parent`, так же в KMS). Миграция `n5p7r9t1v3x5` (2026-10-09) разрывает такие петли в `kb_folders` / `kms_folders` и добавляет CHECK `parent_id <> id`. Причина: на production у одной компании две папки были родителями сами себе, и удаление падало с 500 `CircularDependencyError`;
  - версии: снапшот при каждом PUT, просмотр, восстановление;
  - связанные статьи;
  - FTS-поиск `GET /search?q=&company_id=`: без `company_id` — по всем компаниям (глобальный поиск в шапке), с ним — внутри компании (боковая панель). В `to_tsquery` попадают только словесные символы, так что `'`, `:`, `&` в запросе больше не дают 500;
  - цвет папки `kb_folders.color` (ключ палитры `blue|violet|teal|green|amber|orange|rose|slate`, пусто = синий; миграция `a5c7e9b1d3f5`);
  - превью `GET /articles/{id}/preview`;
  - загрузка картинок `POST /upload` в `data/uploads`, отдаются через `/static`;
  - вложения до 600 МБ в `data/uploads/attachments/`.
- Экспорт одной статьи в docx (python-docx) или pdf (xhtml2pdf + arabic_reshaper + bidi, встроенный шрифт `backend/app/assets/fonts/DejaVuSans*.ttf`), пакетный экспорт в ZIP.

#### Хранение HTML статьи: `backend/app/utils/kb_html.py`
`prepare_article_html()` — единая точка для create, update и import в KB и KMS:
1. `data:image/*` (вставленные в редактор скриншоты) сохраняются в `data/uploads/pasted_*.ext`, в HTML остаётся ссылка `/static/...`. Раньше bleach просто вырезал `src`.
2. bleach с `CSSSanitizer`: inline-стили (цвет, размер, фон, рамки) сохраняются, `script`, `style`, `iframe` удаляются вместе с содержимым, `on*`, `javascript:` и `data:` в ссылках отбрасываются. Раньше без CSS-санитайзера все `style` становились пустыми.
3. Разрешены атрибуты редактора: TipTap (`data-type`, `data-checked`, `data-variant`, `data-color`, `data-colwidth`) и старого quill-better-table (`data-row`, `data-cell`, `data-rowspan`, `data-colspan`, `colgroup/col[width]`). Без них таблицы, чек-листы и callout ломались бы при сохранении.
4. `normalize_nbsp`: одиночный `&nbsp;` между словами заменяется обычным пробелом. Старый Quill 2 писал все пробелы как `&nbsp;`, из-за чего текст не переносился по словам; внутри `pre` и `code` пробелы сохраняются. Для старых статей нормализация применяется и при отображении.

#### Импорт документов: `backend/app/utils/kb_import.py` + `kb_pdf.py`
`POST /companies/{id}/articles/import`:
- **Параметры:** `file`, опционально `folder_id`. Старый `format=` принимается как подсказка, но формат определяется по расширению.
- **Импорт нескольких файлов сразу** (с 2026-10-01): диалог `components/KnowledgeBase/KbImportDialog.tsx`.
  - Каждый файл становится отдельной статьёй. Файлы отправляются на этот же эндпоинт **по одному**, потому что PDF, OCR и LibreOffice тяжёлые; отдельного пакетного API нет.
  - Файлы добавляются через выбор (несколько сразу) или перетаскиванием на диалог, а также на боковую панель: брошенные на папку попадают в неё.
  - Есть выбор папки назначения.
  - Ещё до отправки отсеиваются неподдерживаемые расширения, файлы больше 50 МБ (`MAX_IMPORT_BYTES`), пустые файлы и дубли. За раз — не больше 100 файлов (`components/KnowledgeBase/kbImport.ts`).
  - У каждого файла свой статус и предупреждения; упавшие можно повторить, импорт можно остановить после текущего файла.
  - Проверка: `e2e/kb-sidebar.e2e.cjs`.
- **Ответ:** `ArticleRead` + `images_count` + `warnings[]`.
- **Ошибки:** 422 с сообщением на иврите для пользователя (неподдерживаемый формат, пустой файл, битый PDF), лимит 50 МБ.
- Разбор идёт в `run_in_threadpool`. Заголовок статьи — имя файла, если оно осмысленное; иначе первый `h1/h2`. Первый заголовок, совпадающий с названием, удаляется. `updated_at` заполняется.

| Формат | Как |
|---|---|
| `.docx` | mammoth + style map (Title, Quote, «כותרת 1..4», Code). Абзацы, где весь текст моноширинный, превращаются в `<pre>` (предобработка python-docx). В таблицах распаковываются одиночные `<p>`, первая строка целиком жирная становится `thead/th`. BMP и TIFF конвертируются в PNG, EMF/WMF пропускаются с предупреждением |
| `.doc` `.odt` `.rtf` | LibreOffice (`soffice --headless`, отдельный профиль) → docx → как выше. Если LibreOffice не установлен, возвращается 422 с просьбой сохранить файл как docx |
| `.pdf` | `kb_pdf.py`: pdfplumber (MIT) даёт каждый глиф с координатами (подробности ниже). Строки собираются по геометрии, visual→logical для иврита делается упрощённым bidi-алгоритмом (нейтральные символы, числа, смешанные строки). Восстанавливаются: абзацы (склейка перенесённых строк), заголовки по размеру шрифта (h1–h3), жирный, курсив и `code` по шрифту, моноширинный код → `<pre>`, маркированные и нумерованные списки **с вложенностью**, таблицы (`find_tables`, для RTL порядок колонок справа налево, заголовок по жирности), картинки на своих местах (рендер фрагмента страницы через pypdfium2). Удаляются номера страниц и колонтитулы, повторяющиеся на ≥50% страниц. Сканы и страницы с повреждённым текстовым слоем распознаются через OCR (см. ниже) |
| `.txt` `.md` `.log` | Кодировки: BOM, UTF-8, **cp1255** (частая для иврита), latin-1. Пустая строка разделяет абзацы, одиночный перевод строки даёт `<br>`, строки `=====`/`-----` превращаются в `<hr>`, URL становятся ссылками. Текст экранируется |
| `.html` `.htm` | `<body>`, без `script/style/head`, теги Office вида `o:p` распаковываются; дальше общая санитизация |
| `.xlsx` | Все видимые листы (у каждого `h2` с названием листа, если листов больше одного), первая строка → `th`, даты в формате `dd/mm/yyyy`, лимит 5000 строк на лист (с предупреждением) |
| `.xls` `.ods` | LibreOffice → xlsx |
| `.csv` | Автоопределение разделителя `, ; \t |` |

Особенности разных генераторов PDF (покрыты тестами, фикстуры в `backend/tests/fixtures/kb_import/`):
- **Скобки.** LibreOffice и Word хранят в PDF логический код скобок, Chrome/Skia — визуальный. Направление определяется по каждой строке: если закрывающая идёт раньше открывающей, скобки зеркалятся.
- **Маркеры списков.** Chrome рисует маркеры векторными кружками (ищутся маленькие фигуры у начального края строки), LibreOffice — отдельными глифами, собственный экспорт системы (xhtml2pdf) — у дальнего края.
- **Дубли глифов.** Дублем считается только глиф, перекрывающий предыдущий более чем на 65% ширины: две одинаковые соседние буквы («וו» в «לצוות») не схлопываются.
- **Скобки, разорванные переносом строки.** Строка только с одной скобкой не даёт информации о направлении. Для неё применяется решение, принятое голосованием по строкам документа, где пара скобок есть (`_detect_bracket_mirroring`).

Особенности документов Word (регрессионный тест на 27-страничном руководстве, приватная фикстура `word2016_hebrew_manual.pdf`):
- **Оглавление.** Точки-заполнители считаются разделителем сегментов в bidi, а `_strip_toc_leader` на визуальной строке убирает точки и номер страницы: он у левого края в RTL-документе и у правого в LTR.
- **Рамки-примечания.** Абзацы с рамкой или заливкой `find_tables` видит как таблицу. «Таблица», где в каждой строке не больше одной непустой ячейки, становится `div.kb-callout[data-variant=info]`.
- **Картинки шаблона страницы.** Логотипы и полосы в колонтитулах, повторяющиеся на том же месте на половине страниц и больше (минимум 3 страницы), пропускаются. Колонтитулы-тексты сравниваются без учёта цифр (`_edge_key`).
- **Слайды PowerPoint, сохранённые в PDF** (2026-10-22, файл клиента «תיק אתר» — раньше вся страница превращалась в одну рамку-примечание, а картинки пропадали):
  - **Не таблица.** «Таблица» размером ≥ 85% страницы (`PAGE_FRAME`) — это белый фон или рамка слайда. Иначе она забирала всю страницу в одну `kb-callout` и прятала картинки внутри себя.
  - **Рисунок с подписями.** Большая картинка (≥ 20% страницы, `FIGURE_AREA`), поверх которой ≥ 20 символов текста (план этажа с метками, стрелками, рамками), импортируется одной картинкой (`_figure_regions`). Область расширяется на таблицы и строки, выступающие за её край; подписи внутри не становятся абзацами.
  - **Повторы на каждой странице.** Картинка или строка, повторяющаяся на том же месте на **каждой** странице документа из 2+ страниц (логотип, полоса под ним), остаётся один раз — на первой странице. Маленькие такие значки в полосе колонтитула (телефон, факс) удаляются, как и текст колонтитула.
  - **Тесты:** `test_pdf_slides_background_figure_and_template` (синтетический PDF через reportlab), `test_pdf_powerpoint_site_file` (файл клиента в `tests/fixtures/private/`, не в git — в нём пароли).
- **Маркеры второго уровня.** Word рисует их символом «o» шрифтом Courier New или глифами Wingdings/Symbol; они распознаются как маркеры.
- **Нумерация.** Номер заголовка («1. כללי», «4.1») сохраняется. Ивритская буквенная нумерация («א.», «ב.») даёт `ol style="list-style-type: hebrew"` с `start` по букве.
- **Строки-продолжения.** Строка почти без иврита, продолжающая RTL-строку выше (тот же правый край, не доходит до левого поля), считается RTL: «...Windows Server / 2003.».

##### Три режима страницы PDF (`_PageText` в `kb_pdf.py`)
| Режим | Когда | Откуда текст |
|---|---|---|
| `normal` | текстовый слой исправен | глифы PDF |
| `broken` | `_text_layer_broken`: больше 5% глифов с пустым текстом или больше 2% глифов, которым сопоставлена целая фраза. Так бывает у **WeasyPrint** с ивритом: ToUnicode отдаёт ивритским кластерам пустой текст, а пробелам — целые строки. Пример — `tests/fixtures/private/weasyprint_broken_tounicode.pdf` | слова OCR (`kb_ocr.py`, Tesseract `heb+eng`, 300 DPI), сверенные со слоем PDF (см. ниже) |
| `scanned` | почти нет текста, и картинка занимает больше 40% страницы | только OCR; если текста нет совсем, страница импортируется картинкой |

Сверка OCR со слоем PDF в режиме `broken`, по каждому слову (`_ocr_segments`, `_word_text`):
- **Исправное слово PDF побеждает OCR.** Если под словом OCR лежит целиком исправное слово PDF, берётся точный текст из PDF: чипы кода, версии, английские термины.
- **Письменность определяется по шрифту.** Латиница набрана шрифтами, у которых есть исправные латинские глифы (Noto), иврит набран другим шрифтом (DejaVu).
- **Когда OCR принимается как есть.** Уверенность не ниже 70, все исправные символы PDF входят в текст OCR, и под «ивритскими» глифами OCR прочитал иврит. Цифры и пунктуация от письменности не зависят.
- **Повторное распознавание.** Иначе фрагмент распознаётся заново по вырезке в 400 DPI: `-l heb` для иврита, `-l eng` для латиницы. Смешанные слова («ה-UUID») распознаются по частям.
- **Шум отбрасывается.** Слова OCR, под которыми в PDF нет ни одного глифа (иконки, рамки), удаляются.
- **Порядок чтения строится геометрически.** Внутри строки работает bidi на уровне слов (`_reading_order`); порядку Tesseract в смешанных строках доверять нельзя, он пропускает слова рядом с жирными. Пунктуация английской вставки переносится в её конец («של Duo,»).
- **Сегменты одной строки склеиваются.** Tesseract иногда выделяет жирное слово в отдельную строку (`_merge_same_line`), а границы колонок и ячеек определяются по большим промежуткам по x.
- **Нумерованные заголовки.** Жирная короткая строка с номером («1. שם השלב») становится `<h3>1. …</h3>`, у настоящих списков сохраняется `<ol start>`.

⚠ Ограничения импорта:
- многоколоночные PDF;
- таблицы без линий сетки (в PDF они выглядят как обычный текст);
- жирный текст на иврите в DOCX без `w:bCs`;
- вложенность нумерации в DOCX только через уровни списков Word (`ilvl`), а не через стили «List Number 2»;
- OCR даёт ошибки на низкокачественных сканах; результат OCR всегда помечается предупреждением, и статью стоит проверить глазами. Мелкий шум возможен, например лишняя точка после иконки.
- Импорт PDF с OCR занимает около 10–15 с на 2 страницы, а 27-страничный документ Word без OCR около 10 с.
- Последовательность чисел через запятую внутри английской вставки в RTL-строке («Windows Server 2008, 2012») может выйти в обратном порядке: упрощённый bidi не моделирует правила EN/CS полностью.

⚠ Прочие известные проблемы:
- При экспорте в PDF bidi применяется к каждому текстовому узлу отдельно, поэтому при смешении inline-тегов в одной строке порядок фрагментов может перепутаться.
- `paragraph_format.rtl` в python-docx ничего не делает: экспортированный docx только выровнен вправо.
- `to_tsquery` на сырых словах: символы `:()'!` дают 500.

### 5.5 «מאגר מידע פנימי» (внутренняя база знаний): `internal_kms.py`, префикс `/api/kms`

Переработан 2026-10-09. Подробно — `docs/INTERNAL_KMS.md`.

**Зоны:**
- **«כללי»** — статьи всей организации, не привязанные к клиенту. Чтение и запись — по праву `kms.general` (read / write).
- **«אישי»** — личные статьи каждого пользователя: инструкции, скрипты, код. Видит только владелец; чужая личная статья отвечает 404.

**Перевод в общую зону.** Личную статью можно предложить в «כללי» через запрос (`kms_promotions`). Решает пользователь с новым правом `kms.approve` («אישור העברה לאזור הכללי»):
- при одобрении создаётся копия в общей зоне вместе с файлами, автор — запросивший;
- запросившему приходит письмо о решении, одобряющим — о каждом новом запросе.

**Возможности:**
- тип статьи — מאמר / הוראות / סקריפט / קוד, у скрипта и кода есть язык и шаблон блока кода с копированием;
- корзина на 30 дней и версии с предпросмотром — в обеих зонах;
- избранное, копия себе (fork), поиск по всему хранилищу, фильтры по типу и тегам;
- подтверждение прочтения: уже данные подтверждения сохраняются, можно запросить заново, есть статистика для редакторов, блок «לקריאה», письма;
- вложения со значками форматов;
- аудит изменений общей зоны;
- пункт в главном меню.

**Таблицы:** `kms_folders`, `kms_articles` (+ `kind`, `language`, `updated_by`, `origin_article_id`, CHECK на `zone`), `kms_article_versions`, `kms_attachments`, `kms_read_confirmations`, `kms_promotions`, `kms_favorites`. Миграция `j1l3n5p7r9t1`.

**Исправленные ошибки** перечислены в `docs/INTERNAL_KMS.md` § «Исправлено», среди них:
- неработающая вкладка «כללי»;
- стирание подтверждений прочтения при каждом сохранении;
- отсутствие проверки доступа у версий и подтверждений;
- 500 при пустом или null заголовке;
- безвозвратное удаление личных статей.

**«Прочитать, понять и одобрить»** (2026-10-09). Пользователь с правом `kms.confirm_request` просит выбранных пользователей или целые группы одобрить общую статью, можно со сроком. Пользователи отвечают «מאשר/ת» или «יש לי שאלה» с комментарием, который уходит письмом запросившему. Есть «שליחת תזכורת», ежедневные напоминания о сроке (`kms_confirmation_reminders`), вкладка «אישורי קריאה» с прогрессом и выгрузка в CSV. Миграция `k2m4o6q8s0u2`.

Необязательный **тест перед одобрением**: до 5 вопросов, одобрить можно только при всех верных ответах, правильные ответы не отправляются тем, кто проходит тест, попытки считаются (`confirm_quiz`, `quiz_attempts`, миграция `l3n5p7r9t1v3`).

**Вход** — через меню пользователя (значок в шапке).

**Тесты:** `tests/test_kms_overhaul.py`, `tests/test_kms_tree.py`; e2e: `e2e/kms.e2e.cjs`, `e2e/kms-sidebar.e2e.cjs`.

### 5.6 Формы и тикеты: `forms.py`, `tickets.py`
- `form_schemas`: JSON Schema, UI Schema, `excel_export_config`, версионирование (каждый PUT создаёт новую версию).
- `POST /forms/schema/{target}/copy` копирует схему из другой компании. `GET` схемы — `tickets.submit` или `tickets.forms`; `PUT` и copy — `tickets.forms:write`.
- `POST /tickets/` — perm(`tickets.submit`, write). Анонимная подача тикетов не поддерживается: роуты `/` и `/new-ticket` закрыты `RequireAuth`, а схема формы и раньше требовала логина.
  - валидирует данные jsonschema и сохраняет со статусом NEW;
  - отправляет RTL HTML-письмо на иврите через FastAPI BackgroundTasks (`notification_service`, `system_mail.ticket_mail`): сервер компании, если задан, иначе системный; получатели компании, иначе системные;
  - дописывает строку в Excel по правилам export config.
- Excel-выгрузка пишет в `data/exports/<basename>.xlsx`: имя файла из правила очищается от путей, и добавляется `.xlsx`.
- Списка и обработки тикетов нет, статусы PENDING и CLOSED не используются.

### 5.7 Мониторинг доменов (переработан 2026-09-27, анализ — `docs/DOMAIN_EVALUATION.md`)
- **Домены со страниц «בית» добавляются сами** (2026-10-22, просьба владельца; `services/home_domains.py`, миграция `o4q6s8u0w2y4`).
  - **Откуда:** поля «בית», в названии которых есть «דומיי…» / «domain» (заполненные вручную или автозаполнением из Microsoft 365 / AD), и поля типа «url» (сайт). Каждое имя → регистрируемый домен (`mail.x.co.il` → `x.co.il`).
  - **Что не добавляется:**
    - имя без публичного суффикса (`corp.local`, имя сервера) — никогда;
    - `domain_settings.auto_exclude` — `x.y` = домен и его поддомены, `.x` = любое имя с таким окончанием; по умолчанию `onmicrosoft.com`, `.localhost`, `.inc`, `.local`;
    - всё, пока выключено `auto_add`.
  - **Удалённый домен не возвращается.** Домен, добавленный так и удалённый человеком, сам попадает в `auto_exclude`.
  - **Привязка.** Новый домен привязывается к компании, на странице которой он указан (если указан у двух компаний — ни к одной, решает человек), помечается `domains.auto_added` (at / company / field) и сканируется.
  - **Когда:** Celery `home_domains_sync` раз в час, сразу после сохранения «בית» и после изменения настройки (только при включённом модуле). Тесты эту задачу в очередь не ставят (`conftest.no_home_domains_task`) и вызывают `run(scan=False, only=…)`.
  - **Настройка:** «ניהול» → «מעקב דומיינים» → «דואר והתראות» → вкладка «הוספה מדפי הבית» (переключатель и список исключений, `PUT /domain-settings` `auto_add` / `auto_exclude`).
  - **Колокольчик:** «N דומיינים נוספו למעקב מדפי הבית» за последние 7 дней (kind `domains`, право `domains:read`).
  - **Тест:** `tests/test_domains.py::test_home_page_domains_join_the_monitoring`; e2e modules — вкладка настройки.
- **Слово человека о находке и отключение писем** (с 2026-10-17, `services/domain_overrides.py`, миграция `c1e3g5i7k9m1`):
  - у находки есть отпечаток `fp` (id + заголовок + детали). `domains.finding_overrides[fp]` = {mode: accepted | level | mute, level, note, until, by, at, id, title} применяется в `scanner.finish(report, overrides)` → `scoring.summarize`:
    - **accepted** (`tier="accepted"`, группа «מקובלים») — не в уровне, не в оценке, не в письмах;
    - **level** — другой tier;
    - **mute** (`muted`) — в портале как есть, письма его пропускают (`summary.mail_action`).
  - Изменился текст находки — это новая находка, она снова тревожит. Истёк `until` — переопределение не действует.
  - `domains.mail_mutes`: `ssl_expiry` / `domain_expiry` {date} — письма о сроке не уходят, пока дата та же (продление их возвращает; `ssl_expiry` глушит и «SSL Certificate Problem»); `chg:<категория>:<хеш>` {subject} — изменения этой записи не отправляются.
  - В ежедневной сводке и отдельных письмах у каждой строки «ביטול התראה» — ссылка в портал `/domains/{id}?finding=<fp>` / `?mute=<key>` / `?changes=1`. Действие происходит только в портале: вход, право `domains:write`, аудит `DOMAIN_FINDING_OVERRIDE` / `DOMAIN_MAIL_MUTE`.
  - API: `PUT /domains/{id}/findings/{fp}` (mode none — снять), `PUT /domains/{id}/mail-mutes` {key, on, note}. UI: значок у находки (`OverrideDialog`), «ביטול התראות תוקף» на карточках SSL / регистрации, значок в истории изменений.
- **Висящий CNAME** (исправлено 2026-10-17): раньше NXDOMAIN цели терял цепочку CNAME (опасный случай не находился), а «цель есть, адреса нет» считалось висящим. Из-за этого DKIM-записи (`*._domainkey` → `dkim.smtp2go.net`) были «критическими». Теперь `common.resolve` сохраняет цепочку при NXDOMAIN, хост получает `target: nxdomain | noaddr`. `dns.dangling_cname` — только при nxdomain; служебные имена с «_» без адреса — норма; прочие — `dns.cname_noaddr` (информация).
- **Пересчёт при смене правил:** `scoring.RULES_VERSION`. Тик сводки (`domain_digest_tick`) один раз вызывает `rescore_all`, если версия в Redis (`domains:rules_version`) другая. Сохранённые отчёты получают новые правила без нового сканирования.
Роутеры `domains.py`, `domain_settings.py`, `domain_recipients.py`, `domain_integrations.py`; движок `app/services/domain_intel/`; сервисный слой `app/services/domain_service.py`; письма `app/services/domain_email_service.py`; задачи `app/tasks/domain_tasks.py`. Все права — `domains` (чтение / запись).

**Две проверки:**
- **Быстрая** (`POST /domains/{id}/check` и Celery `check_all_domains_periodic` раз в 5 часов). Проверяет:
  - сертификат хоста или `www.<хост>`: сертификат читается всегда, даже просроченный или с неправильным именем, а доверие проверяется отдельным рукопожатием; у домена только с почтой `ssl_status='none'`, и это не ошибка;
  - регистрацию: запрос в WHOIS/RDAP идёт не чаще раза в 20 часов (так просит ISOC-IL) или чаще, если до окончания меньше 45 дней.

  Пишет поля `domains.*` для списка и шлёт письма о сроках.
- **Полная** (`POST /domains/{id}/scan` ставит Celery-задачу `scan_domain`; всем доменам — `POST /domains/scan-all`; по расписанию — `scan_all_domains_periodic` в 01:30 UTC, по очереди). Длится 15–60 секунд на домен. Отчёт (JSON) сохраняется в `domain_scans.result`, хранятся 30 последних. Сводка пишется в `domains.health`, `health_counts`, `dns_provider`, `mail_provider`, `last_scan_at`. Пока идёт проверка, `scan_status` = `queued` или `running`; если оно висит дольше 20 минут, API показывает `idle`.

**Модули движка** (всё асинхронно с тайм-аутами, API не блокируется):
- `common` — нормализация адреса (схема, путь, регистр, IDN → punycode) и регистрируемый домен по Public Suffix List (снимок из `tldextract`, без скачивания).
- `registration` — RDAP (bootstrap IANA, затем RDAP регистратора) и сырой WHOIS на порт 43:
  - свой разбор ответа ISOC-IL: владелец, email, контакты, `validity: N/A`, история изменений;
  - общий разбор для других зон;
  - признак скрытых данных (privacy-прокси, GDPR);
  - сырой ответ сохраняется;
  - для `.gr` публичного источника нет.
- `dns_scan` — имена собираются из нескольких источников и затем резолвятся:
  - корень и `www`;
  - словарь из ~170 типовых имён;
  - crt.sh и Cert Spotter;
  - HackerTarget;
  - AXFR, если сервер разрешает;
  - Cloudflare, SecurityTrails, VirusTotal, OTX — если настроены.

  Также: определение wildcard, записи корня (A/AAAA/MX/NS/TXT/SOA/CAA), типовые SRV. Имена, которые видел только пассивный источник и которые больше не резолвятся, попадают в «устаревшие».
- `nameservers` — каждый NS отвечает и авторитетен (если не отвечает только один из нескольких IP сервера — это предупреждение), SOA serial совпадает, делегирование у родительской зоны совпадает, нет открытой рекурсии, серверы в разных /24, DNSSEC. DS запрашивается напрямую у сервера родительской зоны: systemd-resolved отвечает на DS SERVFAIL. Доверие проверяется по совпадению DS с KSK. Проверку подписи dnspython 2.8 не выполняет со старой `cryptography` 44 — тогда результат «неизвестно», а не «неверно». Зона подписана, но DS нет → предупреждение «DS не добавлен у регистратора».
- `tls` — для до 25 имён: статус, издатель, SAN, ключ, подпись, версии TLS (у основного хоста).
- `web` — перенаправление HTTP → HTTPS, итоговый URL, заголовки безопасности, `Server`.
- `mail`:
  - MX: адреса, PTR/FCrDNS, провайдер;
  - SMTP на порту 25: баннер, STARTTLS, сертификат;
  - SPF с подсчётом DNS-запросов (лимит 10), DMARC (с запасным вариантом — организационный домен), DKIM по ~27 типовым селекторам;
  - MTA-STS (с загрузкой политики), TLS-RPT, BIMI;
  - DNSBL для IP почтовых серверов (Spamhaus ZEN, Barracuda, SpamCop, PSBL, UCEPROTECT, Manitu) и для домена (DBL, SURBL, URIBL). Ответ 127.255.255.x означает «запрос отклонён», это не листинг.
- `ip_info` — PTR, ASN, префикс и страна (Team Cymru через DNS), открытые порты и CVE (Shodan InternetDB, пассивно), AbuseIPDB (если настроен).
- `findings` — выводы на иврите с уровнем `ok/info/warn/fail` и советом; `health` — худший уровень. Сертификаты и CVE сторонних сервисов (CNAME за пределы зоны, MX известного провайдера) понижаются до `info`.
- `diff` — изменения между двумя полными проверками → `domain_changes`: NS, MX, записи DNS (A/AAAA за CNAME не сравниваются), новые и пропавшие имена, регистрация (регистратор, владелец, срок, статус), сертификат, чёрные списки.

**Интеграции** (`domain_integrations`; секрет шифруется Fernet и никогда не возвращается). Все необязательны:
- Cloudflare — можно несколько аккаунтов. Даёт точный список записей зоны, статус proxy, DNSSEC, а также импорт зон в мониторинг (`GET /domain-integrations/{id}/zones`, `POST /domain-integrations/import-cloudflare`);
- SecurityTrails — по умолчанию только при ручной проверке, чтобы экономить квоту (`config.scheduled=false`);
- VirusTotal, AlienVault OTX, Google Safe Browsing, AbuseIPDB.

Проверка ключа — `POST /domain-integrations/{id}/test`. Источники без ключа (crt.sh, Cert Spotter, HackerTarget, словарь, AXFR, InternetDB, Cymru, DNSBL, SMTP-проверка) включены по умолчанию и отключаются в `domain_settings.sources`.

**Уведомления:**
- Сроки SSL и домена считаются независимо друг от друга: раньше при совпадении уходило одно письмо. Письмо уходит за N дней (`notify_days_before`), в день окончания и потом раз в неделю ещё 8 недель.
- Сертификат стал недействительным — письмо `ssl_invalid`, не чаще раза в сутки.
- Изменения после полной проверки — одно письмо со списком изменений.
- Типы писем задаются в `domain_settings.notify_types` (по умолчанию выключены «любое изменение DNS» и «новое имя»).
- SMTP: свой для модуля (`smtp_source='module'`, пароль в `smtp_password_enc`, Fernet; порт 465 = SSL, 587 = STARTTLS, 25 — как раньше, без TLS) или системный (`smtp_source='system'`, из `smtp_configs`). Отправка идёт в потоке. Ошибка логина теперь считается ошибкой отправки.
- Журнал писем — `domain_notification_logs`, типы: `ssl_expiry`, `domain_expiry`, `ssl_invalid`, `changes`, `manual`.

**API** (`/api/domains`):
- список и CRUD;
- `POST ""` → `{created, skipped}`: адреса нормализуются, дубликаты и некорректные адреса возвращаются с причиной;
- `import` — только `.xlsx` до 5 МБ; первая строка без заголовка больше не теряется;
- `{id}/check`, `{id}/scan`, `scan-all`;
- `{id}/report` (последний снимок или `null`), `{id}/scans`, `{id}/scans/{scan_id}`, `{id}/changes`, `changes/recent?days=`;
- `{id}/notifications`, `{id}/notify`;
- `export.xlsx` (все домены) и `{id}/export.xlsx` (один домен): Excel из последних полных проверок, собирается в `app/services/domain_export.py`. 16 листов с RTL и автофильтром (список, выводы, регистрация, контакты, DNS-имена и записи, устаревшие имена, MX, SPF/DMARC/DKIM, чёрные списки, SSL, сайт, NS, IP, изменения, источники). Значения, начинающиеся с `=`, пишутся как текст. Кнопка «ייצוא לאקסל» есть и в списке, и на странице домена.

Смена адреса проверяет дубликат (400 вместо 500) и сбрасывает результаты, снимки и изменения. Остальное:
- `GET /domain-settings` ничего не создаёт;
- `PUT` меняет пароль, только если он передан (`""` — удалить);
- получатели нормализуются и проверяются.

**Frontend:**
- `DomainsPage` (`/domains`, переработана 2026-10-11):
  - сверху плитки-фильтры: «דורש טיפול», «מומלץ לשפר», «תקין», «תוקף מסתיים ב-30 יום», средний балл, «בלי לקוח» (с кнопкой «הצעות שיוך»); `GET /domains/overview`;
  - «בעיות נפוצות» — частые находки по портфелю (`summary.issues`), клик фильтрует список;
  - компактная таблица: домен + клиент, уровень с баллом, главная проблема, SSL и регистрация (дни, дата при наведении), почта + DMARC, проверка; на телефоне — карточки;
  - фильтр по клиенту, поиск и по клиенту / проблеме;
  - лента изменений показывает по умолчанию только важные (ns / mx / регистрация / чёрные списки / статус сертификата);
  - подсказка при наведении на каждый параметр (`components/Domains/domainHelpText.ts` + `domainHelp.tsx`: что это и что значит значение).
- Страница домена: уровень + балл, клиент (`CompanyLink`: связь, подсказка «принять / не этот», выбор), «מה למצוא ולתקן» — находки по уровням («דורש טיפול» / «מומלץ לשפר» открыты, «מידע» / «תקין» свёрнуты), под находкой — готовая запись для копирования (`fix`); в истории — только важные изменения с переключателем.
- Вкладки страницы домена: סקירה, רישום ובעלים, רשומות DNS (фильтр по типу, CSV), דואר, SSL ואתר, שרתי שמות, אבטחה, היסטוריה (изменения, прошлые проверки, отправленные письма). Вкладка хранится в `?tab=`.
- «תיק לקוח» → «דומיינים» (`/portfolio/:id/domains`, право `portfolio.domains` или `domains`, `CompanyDomains.tsx`, `GET /domains/by-company/{id}`): домены клиента карточками; с `domains:write` — добавить домен сразу клиенту.
- Диалоги в `components/Domains/`: настройки (в т. ч. ежедневная сводка), получатели (с включением и выключением), интеграции (с импортом из Cloudflare).

**Переработка 2026-10-11 (точность, уровни, клиенты, сводка; миграция `v4x6z8b0d2f4`):**
- **Шум изменений:** `diff_reports(old, new, older)` — DNS-записи и имена сравниваются по трём сканам: «удалено» только после двух сканов подряд без записи, «добавлено» — только если её не было и два скана назад; адреса прокси Cloudflare считаются одним значением; имена — только разрешающиеся. DNS-запрос при TIMEOUT / SERVFAIL повторяется (`common.resolve`). Миграция удалила «мигавшие» записи (2126 → 118 на dev).
- **Уровни и балл** (`domain_intel/scoring.py`, `scanner.finish`): у находки `tier` — `action` (все fail + список `ACTION`: истекающие / неверные сертификаты сайта, регистрация ≤ 30 дней, NS, чёрные списки, ни один MX не отвечает, опасные порты…), `improve` (остальные warn: DMARC, TLS 1.0/1.1, HSTS, CVE от Shodan — их подбирают по баннеру, запасной MX не отвечает…), `info`, `ok`. Проблемы сертификата / сайта на других именах (cam., brc1., crm.) — `improve`, кроме истёкшего. Одинаковые находки для нескольких имён объединяются (`hosts`). Балл 100 − 30 (fail) / 15 (action) / 4 (improve), каждый id один раз. `domains.health` = fail (есть action) / warn (есть improve) / ok; `score`, `top_issue`, `summary` (dmarc / spf / dnssec / https / old_tls / issues). `domain_service.rescore_all` пересчитывает сохранённые сканы без нового сканирования.
- **Регистрация:** ≤ 30 дней — `reg.expiring` (action), 31–45 — `reg.expiring_soon` (improve).
- **SMTP:** если хотя бы один MX ответил, неответивший — `mail.smtp_backup_unreachable` (improve); если не ответил ни один — `mail.smtp_unreachable` (action). Перед проверкой — раз в час проверка, открыт ли у сервера портала исходящий порт 25 (`mail._port25_open`, несколько разных крупных MX); если закрыт — `sources.smtp = blocked` и `mail.smtp_not_checked` (info), а не предупреждения доменам.
- **Cloudflare:** 403 на записи зоны (у токена нет DNS:Read для этой зоны) — статус `no_access`, не «ошибка».
- **Готовые исправления** (`domain_intel/fixes.py`): DMARC (новый / p=quarantine вместо p=none), SPF (по найденным провайдерам MX), SPF ?all → ~all, `v=spf1 -all` для доменов без почты, CAA по издателю сертификата, HSTS — в `finding.fix`.
- **Клиенты** (`domains.company_id`, `company_suggestion`; `services/domain_companies.py`): портал предлагает — домен проверен в Microsoft 365 клиента (high), ≥ 5 сотрудников с почтой в зоне (high) / 2–4 (medium), владелец в WHOIS похож на название (low); подтверждает человек — кроме доменов, которые портал сам добавил со страницы «בית» компании (ниже); домен уже привязанный к компании, к другой не переносится — сначала «ביטול השיוך» (2026-10-21, 409) (`PUT /domains/{id}/company`, `dismiss` — «не этот», `POST /domains/company-suggestions/accept` по ids или уровню, `…/refresh`). Подсказки обновляются после ночного скана и при добавлении домена. Никогда не привязывает сам.
- **Ежедневная сводка** (`services/domain_digest.py`, Celery `domain_digest_tick` каждые 10 мин): одно письмо в `domain_settings.digest_hour` (по умолчанию 8, время Израиля) — «דורש טיפול», «תוקף מסתיים», важные изменения с прошлой сводки; пока включена (`digest_enabled`, по умолчанию да), отдельные письма об истечении / сертификате / изменениях не отправляются. Первая сводка после включения / деплоя — в ближайший выбранный час, не сразу. «שליחת סיכום עכשיו» — `POST /domain-settings/digest/send`. Журнал: `domain_notification_logs` с `domain_id = NULL`, тип `digest`.
- Тесты: `backend/tests/test_domains.py`, `frontend/e2e/domains.e2e.cjs`.

⚠ После смены `ENCRYPTION_KEY` нужно заново ввести пароль SMTP модуля и ключи интеграций: старые не расшифруются. Интеграция тогда пропускается с предупреждением в логе.

### 5.8a Письмо о выпуске («דוח גרסה», с 2026-10-13): `services/release_mail.py`, `routers/release_mail.py`, `app/release_notes/*.json`
- Для каждой версии в репозитории лежит описание на иврите `backend/app/release_notes/<версия>.json`: title, summary, highlights, sections (features / improvements / fixes / security; у пункта title, text, area), admin. Версия портала — `backend/app/version.py`.
- Celery `release_mail_tick` (каждые 15 минут) сравнивает `VERSION` с `system_settings.release_mail.last_version` и один раз отправляет письмо через системный SMTP (`resolve_any_smtp`). Получатели — из настроек, пусто = активные пользователи Creator. После 5 неудач подряд по той же версии повторы прекращаются, ошибка видна на странице. Миграция `w5y7a9c1e3g5`.
- Письмо: таблицы и инлайн-стили (Outlook / Gmail), RTL, шапка с версией и датой, итог, карточки «главное», разделы с цветом и модулем пункта, блок для администраторов, кнопка «כניסה לפורטל»; на телефоне карточки идут друг под другом.
- «ניהול» → «דואר יוצא» → «דוח גרסה» (`ReleaseMailSection.tsx`): включение, получатели, список версий с предпросмотром (iframe без скриптов), «בדיקה אליי» (тест, не отмечает версию отправленной), «לכל הנמענים», журнал. Права: чтение — `system.smtp:read`, изменение и отправка — `system.smtp:write`.
- На dev автоотправка выключена: письма шлёт только production.
- Тесты: `tests/test_release_mail.py` (у текущей версии есть описание, описания полные, письмо экранировано и RTL, отправка один раз, права).

### 5.8 Исходящая почта: `smtp_config.py`, `services/system_mail.py`, таблица `smtp_configs` (переработано 2026-10-01, `docs/ADMIN_MODULE.md`)
- `company_id=NULL` — **системный SMTP** («ניהול» → «דואר יוצא»). Через него шлёт всё без своей настройки: письма пользователям, код входа по почте, репорты, предупреждения SSL, уведомления о тикетах, модуль доменов при `smtp_source=system`. `resolve_any_smtp` берёт только его (fallback на SMTP доменов убран). Свой SMTP — только у «מעקב דומיינים» (`smtp_source=module`) и Mail2Priority.
- Поля: `host`, `port`, `security` (starttls/ssl/none), `username` (пусто = relay), `password_enc` (Fernet, не возвращается), `verify_certs`, `sender_email`, `sender_name`, `recipients`; серверные поля nullable.
- Строка компании: получатели уведомлений о тикетах и, если задан `host`, собственный сервер компании.
- API: `GET/PUT /smtp/global` (GET всегда 200 + `configured`), `POST /smtp/global/test` `{server?, to?}` (значения формы, адрес по умолчанию — свой), `GET /smtp/overview`, `GET/PUT/DELETE /companies/{id}/smtp`, `POST /companies/{id}/smtp/test`. Права `system.smtp`: GET — read, остальное — write.
- Отправка — только `domain_email_service.send_html` (старый `email_service.py` удалён).

### 5.9 Бэкапы и системные настройки: `backup.py`, `tasks/backup_tasks.py`
- `system_settings` (id=1): `backup_path`, `auto_backup_enabled/day/hour`, `module_settings`.
- Создание бэкапа: Celery-задача `pg_dump -Fc`. Восстановление: `pg_restore -c -1`. Статус задачи опрашивается по task_id.
- Права: настройки, список, статус, health — `system.backup:read`; создание, удаление, настройки расписания — `system.backup:write`; **восстановление, `explore` и смена `backup_path` — только Creator**. Имя файла в restore и delete валидируется (`*.dump`, без путей).
- Fallback через `docker exec` выполняется без shell (dump/restore через stdin/stdout-файл), с 2026-09-26 — command injection через путь закрыт.
- `GET /backup/explore?path=` показывает любую директорию сервера, но доступен только Creator.
- Время автобэкапа и имена файлов считаются в UTC.

### 5.10 Пользователи и аудит: `users.py`, `rbac.py`, `audit.py`
- Users: `GET/POST/PUT/DELETE /users` (perm `users`), `PUT /users/me` (своё имя и email), `POST /users/change-password` (свой), `POST /users/{id}/reset-password` (Creator), `POST /users/{id}/logout-all`. Правила — §4.
- **Профиль** (2026-10-22, миграция `p5r7t9v1x3z5`).
  - **Поля** `users.phone`, `city`, `address`, `gender` (male / female / other), `avatar` (`""` / `photo` / `icon:<key>`), `photo` — квадрат 160 px JPEG в виде data URI (`services/user_photo.py`: только изображения через Pillow, до 8 МБ при загрузке, ~5–15 КБ хранится).
  - **API:** `PUT /users/me` и `PUT /users/{id}` (те же поля), `POST/DELETE /users/me/photo`, `POST/DELETE /users/{id}/photo` (`users:write` и право управлять пользователем).
  - **«הפרופיל שלי»** в меню шапки (`components/Users/ProfileDialog.tsx`); в шапке и списке пользователей — картинка (`components/Users/avatars.tsx`: `UserAvatar`, `AvatarPicker`, 30 значков в `avatarList.ts`; без картинки — инициалы на цвете имени).
  - **«משתמשים».** В диалоге несколько групп (Autocomplete, первая — «(ראשית)»), картинка и поля профиля; в списке — все группы чипами.
- **«שכחתי סיסמה» на входе** (2026-10-22, `services/password_help.py`).
  - **Запрос.** `POST /auth/forgot-password` — публичный, 3 в минуту с IP, ответ **всегда одинаковый**.
  - **Письмо** (только для существующего активного пользователя, не чаще раза в 15 мин на пользователя, Redis `pwhelp:<id>`) идёт на `system_settings.password_help_recipients`, а если пусто — всем Creator. В письме имя, логин, почта, время, IP и ссылка на `/users`; сам пароль не меняется.
  - **Настройка:** «ניהול» → «דואר יוצא» → ««שכחתי סיסמה» במסך הכניסה» (`GET/PUT /system/password-help`, `system.smtp`).
  - **Аудит** `PASSWORD_HELP_REQUEST`.
- **Выбор получателей** (`components/Users/RecipientsPicker.tsx`): пользователи портала с автоподбором (имя, логин, почта) плюс любой адрес. Используется в «שכחתי סיסמה» и в «נמעני המייל» обратной связи (хранение прежнее — строка адресов).
- **Редактор групп** (`RbacManagementModal`, 2026-10-22): категории свёрнуты, открываются щелчком (в заголовке — сколько прав и сколько выдано), «לפתוח / לסגור הכל», поиск по названию, описанию и ключу (показывает только найденное, категории раскрыты).
- **Проверки:** `tests/test_users_groups_profile.py`, `e2e/users-profile.e2e.cjs` (12 проверок).
- RBAC: `GET /rbac/catalog` (любой вошедший), `GET /rbac/groups` (`users` или `users.groups`, с `user_count`), `POST/PUT/DELETE /rbac/groups` (`users.groups:write`, правила §4).
- Аудит: `GET /audit-logs` (`users.audit:read`), `POST /audit/cleanup?days=` — только Creator, `days ≥ 90`; автоочистка старше 180 дней (Celery, полночь). Колонка `details` (JSONB) — до/после для изменений пользователей, групп, модулей.

- **Письма пользователям** (с 2026-10-01, `services/user_mail.py`, `routers/mail_templates.py`, таблица `mail_templates`, миграция `c7e9a1b3d5f7`):
  - **Когда отправляются.** При `POST /users/` (по умолчанию `send_email: true`) уходят данные для первого входа; при `POST /users/{id}/reset-password` (тоже `send_email: true`) — временный пароль. Ответ содержит `email_sent` (`null` — не запрашивалось) и `email_error`. Неотправленное письмо не отменяет создание пользователя или сброс: UI предупреждает, что пароль нужно передать иначе. Результат пишется в аудит.
  - **SMTP.** Используется системный SMTP (`resolve_any_smtp` → `system_mail.system_smtp`, §5.8; с 2026-10-01 без fallback на SMTP модуля доменов).
  - **Адрес портала** в письме — `system_settings.portal_url` (настройка Duo «כתובת הפורטל»), иначе адрес текущего запроса.
  - **Шаблоны** `user_welcome` и `password_reset` меняет только Creator, в UI это «מיילים למשתמשים» на странице пользователей:
    - тема и текст с подстановками `{name} {username} {email} {password} {portal_url} {admin}`; один файл до 10 МБ, предпросмотр, тестовое письмо себе;
    - эндпоинты: `GET/PUT /api/mail-templates`, `/{key}/attachment`, `/{key}/test`;
    - пустой текст или текст, совпадающий с текстом по умолчанию, хранится как «по умолчанию»: правки текстов по умолчанию доходят до всех;
    - тексты по умолчанию (иврит) содержат инструкцию первого входа (смена временного пароля) и обязательное включение Duo: Duo Mobile → имя пользователя → «אימות דו-שלבי» → «הפעל דרך Duo».
  - **Тело письма** — обычный текст: экранируется, ссылки становятся кликабельными, письмо RTL.
  - **UI.** В формах создания и сброса есть генератор надёжного пароля (14 символов) и показ пароля.
  - **Тесты:** `tests/test_user_mail.py`, `e2e/user-mail.e2e.cjs` (настоящих писем не отправляет).
### 5.11 Сетевая карта: `network_topology.py`, префикс `/api/topology`
- Таблицы: `network_topologies`, `network_devices`, `network_links` (связи по IP), `vlan_colors`.
- Функции:
  - загрузка результатов сканера (`upload_file`: .json/.csv/.html, авто-построение звезды от `.1`/`.254`);
  - CRUD устройств и связей, bulk-update и bulk-delete;
  - цвета VLAN, позиции узлов.
- Весь роутер защищён `require_module_access("portfolio.network_map")`. Фронтенд вызывает эндпоинты через `apiClient` (экспорт из `frontend/src/api/client.ts`) с токеном. Debug-эндпоинт `upload_raw` удалён.
- ⚠ Операции над device и link по id не проверяют company_id (IDOR внутри модуля).

### 5.12 Инфраструктурные диаграммы: `infrastructure_diagram.py`, префикс `/api/infra-diagrams`
С 2026-09-26 редактор — **draw.io (diagrams.net, Apache-2.0) на нашем сервере**, встроенный через embed-протокол (анализ и причины: `docs/DIAGRAM_EVALUATION.md`).
- **Установка draw.io:** `scripts/install_drawio.sh` (версия и sha256 зашиты, сейчас 31.5.3) ставит web-приложение в `vendor/drawio/` (не в git, ≈150 МБ) и копирует наши переопределения `scripts/drawio/PostConfig.js` (панели на экранах ≤1024 px, несжатый XML). Скрипт вызывается `npm run build` (`prebuild`) и идемпотентен.
- **Раздача:** nginx `location ^~ /drawio/` → `vendor/drawio/` с `Access-Control-Allow-Origin: *`; в dev — middleware в `frontend/vite.config.ts`. В `dist` не копируется.
- **Через Cloudflare Access** (2026-10-22): файлы `/drawio/` должны идти без входа (Bypass `<host>/drawio`, см. «Удалённый доступ»), иначе редактор белый. Если draw.io не ответил за 20 с, `DrawioEditor` показывает объяснение.
- **Безопасность:** iframe `sandbox` **без** `allow-same-origin` — редактор работает в непрозрачном origin и не может читать токен и `localStorage` приложения; сообщения принимаются только от этого iframe. Поэтому draw.io не запоминает свои личные настройки интерфейса (ошибки `localStorage` в консоли фрейма ожидаемы). Внешние сервисы отключены (`stealth=1`, всё с нашего сервера).
- **Хранение:** таблица `infrastructure_diagrams`:
  - `xml` — документ draw.io, несжатый (`<mxfile compressed="false">`), проверяется `validate_xml` через defusedxml: без DTD и сущностей, ≤10 МБ;
  - `preview_svg` — SVG с вшитыми картинками, экспортируется редактором и показывается только через `<img>`/blob; эндпоинт `preview.svg` отдаёт его с `CSP default-src 'none'`;
  - `version` — оптимистическая блокировка, `updated_by`, `legacy_json` (старый граф React Flow для downgrade).
- **История:** `infrastructure_diagram_versions`: снимок прежнего содержимого перед перезаписью — не чаще раза в 10 минут от одного пользователя, всегда при восстановлении и при смене автора. Хранится до 100 снимков.
- **API** (`routers/infrastructure_diagram.py`, всё под `portfolio.diagram`):
  - `GET /library` — библиотека «CloudApps MSP» и список библиотек draw.io по умолчанию;
  - `GET /company/{id}` — список с `has_preview`, `version`, автором;
  - `POST /` — создание, опционально с `xml` для импорта `.drawio`;
  - `GET /{id}`;
  - `PUT /{id}` — `name` и/или `xml` с обязательным `base_version`: при несовпадении **409** с автором и временем; `preview_svg` можно отдельно;
  - `GET /{id}/preview.svg`, `POST /{id}/duplicate`;
  - `GET /{id}/versions`, `GET /{id}/versions/{vid}`, `POST /{id}/versions/{vid}/restore`;
  - `DELETE /{id}`;
  - связи со статьями KB (таблица `kb_article_diagram_links`, миграция `c3e8f1a2d4b6`, одна статья ↔ много диаграмм, только в пределах одной компании): `GET/POST /{id}/articles`, `DELETE /{id}/articles/{article_id}`, `GET /by-article/{article_id}`. Создание и удаление связи требует `portfolio.kb:write` (связь меняет то, что показывает статья); списки возвращают пустой ответ, если нет права на чтение второй стороны. При удалении статьи или диаграммы связи удаляются каскадом.
- **Связь со статьями в UI:**
  - кнопка «מאמרים מקושרים (N)» в диаграмме — диалог с чекбоксами статей компании;
  - под вложениями статьи — блок «דיאגרמות מקושרות» (`components/ArticleDiagrams.tsx`) с превью; клик открывает диаграмму в новой вкладке (обычная ссылка `target=_blank`); в режиме редактирования есть «קשר דיאגרמה» и отвязка; в режиме просмотра блок скрыт, если связей нет;
  - ссылка на диаграмму внутри текста статьи: кнопка «קישור לדיאגרמה» в панели `RichTextEditor` открывает `DiagramPicker` с полем «טקסט הקישור» (по умолчанию выделенный текст или имя диаграммы). Ссылка имеет вид `/portfolio/<company>/diagram?open=<id>` (`diagramHref`, `DIAGRAM_HREF_RE` в `types/diagram.ts`); `PortfolioPage` открывает диаграмму по `?open=`, клик по такой ссылке в статье открывает диаграмму в новой вкладке, статья остаётся открытой.
- Сохранение только превью не меняет `updated_at` (дата «עודכן» в списке отражает правки содержимого).
- **Фигуры:** единый реестр `app/utils/diagram_shapes.py`: 37 фигур MSP на встроенных стенсилах draw.io (Network 2018, Active Directory) с полями `ip`, `vlan`, `description` (редактирование — Ctrl+M в draw.io). Из него строятся и библиотека редактора, и конвертер. Библиотеки по умолчанию: CloudApps MSP, общие, блок-схемы, Network 2025, Active Directory, Office, Azure, Rack; остальные (Cisco, AWS, GCP, Veeam и др.) — через «צורות נוספות».
- **Frontend** (`components/InfraDiagram/`):
  - `DrawioEditor` — iframe, протокол, режим только для чтения `chrome=0`;
  - `DiagramWorkspace` — панель: имя и переименование, состояние сохранения, история с просмотром и восстановлением, «קישור למאמר» (копирует ссылку на статью KB для Alt+Shift+L);
  - `DiagramList` — карточки с превью, импорт `.drawio`, дублирование, удаление.
- **Автосохранение:** через 1,5 с после правки редактор экспортирует SVG, затем `PUT` с XML из события `autosave` (экспорт SVG отдаёт XML сжатым) и `base_version`. Правки во время сохранения ставятся в очередь; уход со страницы сохраняет последнюю версию без превью; закрытие вкладки предупреждает. При 409 автосохранение останавливается, пользователь выбирает «загрузить актуальную» или «сохранить мои изменения копией».
- Если у диаграммы нет превью, оно создаётся при первом открытии пользователем с правом записи, без новой версии.
- **Миграция `b7d4e2a9c1f0`** перевела 6 существующих диаграмм конвертером `app/utils/diagram_convert.reactflow_to_mxfile`:
  - позиции, подписи, IP, VLAN, описания и цвета сохранены;
  - группы стали контейнерами, связи — ортогональными соединителями из тех же точек;
  - две «висячие» связи на удалённые узлы в «test1234» отброшены.

  Бэкап БД перед миграцией: `backend/data/backups/pre_drawio_20260926.dump`. Visio `.vsdx` импортируется внутри редактора: קובץ ← ייבוא.

---

### 5.13 Обратная связь (красная панда): `routers/feedback.py`, `services/feedback_service.py`
- **Кому письма** (с 2026-10-22): «נמעני המייל» — выбор пользователей портала с автоподбором (`RecipientsPicker`) или любые адреса; пусто — все Creator (`user_groups.creator_emails`, с учётом дополнительных групп).
- **Кнопка** `components/Feedback/FeedbackButton.tsx` видна на всех страницах вошедшим пользователям, кроме `/login`. Она зафиксирована в нижнем углу над футером; значок — свой SVG `RedPandaIcon.tsx`.
- **Что происходит при нажатии:**
  - делается снимок видимой части страницы через `html-to-image` с встроенными шрифтами (сама кнопка и диалог в снимок не попадают: у них атрибут `data-feedback-ignore`);
  - затем открывается форма: тип (באג / הצעה / שאלה), важность, заголовок, описание, шаги воспроизведения, «ожидалось» и «произошло»;
  - скриншоты: до 6 штук; «צלם את העמוד», «צילום מסך מלא» (браузерный `getDisplayMedia`, только при HTTPS или localhost; снимает и iframe, например draw.io), вставка Ctrl+V, перетаскивание, файл;
  - разметка скриншота (`ScreenshotEditor.tsx`): прямоугольник, стрелка, перо, 4 цвета, отмена.
  - Черновик хранится, пока открыта вкладка браузера.
- **Техническая информация** (`utils/diagnostics.ts`, подключается в `main.tsx`; можно отключить галочкой, можно посмотреть «מה יישלח?»):
  - последние 25 JS-ошибок, включая `console.error` и необработанные promise;
  - последние 25 ошибок API из interceptor `apiClient`;
  - последние посещённые страницы;
  - размер экрана и окна, язык, часовой пояс.
  - Всё это копится только в памяти и уходит только вместе с отчётом.
- **API** (`/api/feedback`):
  - `POST` (multipart: `data` = JSON и `files`): любой вошедший пользователь, лимит 20 в час;
  - изображения проверяются Pillow: PNG/JPEG/WEBP/GIF, до 8 МБ на файл, 25 МБ всего; SVG отклоняется;
  - остальные маршруты — только Creator (`require_superuser`): `GET ""`, `GET /{number}`, `PATCH /{number}` (статус `new` / `in_progress` / `done` / `rejected`, `admin_note`), `POST /{number}/resend`, `DELETE /{number}` (удаляет и файлы), `GET /attachments/{id}` (с `CSP default-src 'none'`), `GET|PUT /settings`.
- **Хранение:** таблицы `feedback_reports` (у отчёта сквозной номер `number`) и `feedback_attachments`; миграция `e5b7d9f1a3c4`. Файлы лежат в `backend/data/feedback/<report_id>/` (исключено из git). ⚠ Бэкап `pg_dump` эти файлы **не** включает.
- **Письмо:**
  - отправляется после ответа клиенту (BackgroundTasks), результат пишется в `email_status` / `email_error`;
  - получатели — `system_settings.feedback_recipients`; если пусто, все активные Creator (у которых в портале может стоять адрес-заглушка, поэтому получатель задан явно: `alex@cloudapps.co.il`);
  - SMTP: системный (`smtp_configs`, `company_id` NULL, `resolve_any_smtp`, §5.8);
  - содержимое: HTML со всеми полями, скриншоты встроены (`cid:`), `diagnostics-<n>.json` во вложении, `Reply-To` = автор, ссылка `…/feedback?open=<n>`.
- **Страница Creator** `/feedback` (`FeedbackPage.tsx`, пункт «דיווחים והצעות» в меню пользователя): фильтр по статусу, карточка отчёта со скриншотами (загружаются как blob), техническая информация, заметка, повторная отправка себе, удаление, получатели писем.
- **Письмо автору** («עדכן את המדווח במייל», `POST /feedback/{number}/notify-reporter`, только Creator):
  - шаблоны текста для «טופל» (свой для бага, предложения и вопроса), «בטיפול» и «לא יטופל»; текст правится перед отправкой;
  - одновременно меняется статус;
  - в письме: статус, заголовок и описание исходного отчёта, `Reply-To` = Creator;
  - отправка синхронная: при ошибке ответ 502, и статус не меняется;
  - в отчёте сохраняются `reporter_notified_at`, `reporter_notified_by`, `reporter_message`; миграция `f6c8e0a2b4d5`.
  - Если отчёт закрыт, а автор не уведомлён, в карточке появляется подсказка.
- **Значок красной панды:** оригинал и PNG (64, 128, 256, 512) лежат в `frontend/src/assets/brand/`, с README. Копия `backend/app/assets/red-panda-128.png` встраивается в оба письма (`cid:panda`). Владелец одобрил значок для дальнейшего использования.
- Тесты: `backend/tests/test_feedback.py`, `frontend/e2e/feedback.e2e.cjs` (с `E2E_SUBMIT=1` отчёт отправляется по-настоящему).

### 5.14 SSL сайта портала: `routers/tls.py`, `services/tls_service.py`, `tasks/tls_tasks.py`, `scripts/tls/servicedesk-nginx`
- **Доступ:** всё только для Creator. Страница «ניהול» → «תעודת SSL» (`/admin/ssl`, `SslPage embedded`; `/ssl` перенаправляет туда). С 2026-10-01 пункта в меню профиля нет. Миграция `b8e0a2c4d6f8`: таблицы `tls_certificates`, `tls_events` и поля `system_settings.tls_*`.
- **Привилегированная часть — только помощник** `/usr/local/sbin/servicedesk-nginx`: Python, stdlib, работает как root. Он ставится **один раз** командой `sudo bash scripts/install_tls_helper.sh`; скрипт идемпотентный, с `--diff` показывает, что будет записано. Установка создаёт:
  - сам помощник;
  - `/etc/servicedesk/nginx.json` — пути этой копии проекта, владелец root;
  - `/etc/sudoers.d/servicedesk-tls` — пользователь приложения может выполнять только этот помощник, без пароля;
  - каталоги `backend/data/tls/{webroot,store,letsencrypt}` (исключены из git).
- **Что делает помощник:**
  - `apply` читает JSON из stdin: `https`, `redirect`, `hsts`, `server_names` (проверяются регулярным выражением), `cert_id` (UUID);
  - пишет **весь** файл сайта nginx по своему шаблону. Первая строка — маркер «Managed by»; в HTTP-блоке всегда есть `/.well-known/acme-challenge/`;
  - сертификат берёт только из `<store>/<cert_id>/`, проверяет через `openssl`, что ключ соответствует сертификату, и копирует в `/etc/servicedesk/tls/` (ключ — 0600);
  - выполняет `nginx -t`, при ошибке **откатывает** конфигурацию и файлы; после этого `systemctl reload nginx`;
  - хранит бэкапы в `/etc/servicedesk/backup/` и текущее состояние в `/etc/servicedesk/tls-state.json`;
  - `status` и `render` ничего не меняют. Директиву `http2` помощник подбирает по версии nginx (`http2 on` появилась в 1.25.1). IPv6 включается в `nginx.json`.
  - **Что сохраняет шаблон** (по `--diff` production, 2026-09-28):
    - журналы сайта `access_log` и `error_log` — из `nginx.json`, путь проверяется регулярным выражением;
    - кэш `/assets/` (хэшированный вывод Vite) на 1 год с `immutable`, `/static` — на 7 дней;
    - `proxy_connect_timeout 30s`;
    - `index index.html`.
  - При установке, а также с `--reconfigure`, скрипт берёт из текущего файла сайта `access_log`, `error_log` и адрес `proxy_pass`; по умолчанию `http://127.0.0.1:8000`, а не `localhost`, который nginx может пробовать по IPv6.
- **Внешний HTTPS-порт** (`system_settings.tls_https_port`, миграция `d1a3c5e7f9b2`, поле «פורט HTTPS חיצוני»). Нужен, когда порт 443 внешнего IP занят и межсетевой экран пробрасывает другой порт, например 11443.
  - nginx слушает 443 и этот порт; перенаправление идёт на `https://$host:<порт>$request_uri`.
  - Если на HTTPS-порт приходит обычный `http://` (например, `portal:11443` набран без `https://`), nginx отвечает 497 «The plain HTTP request was sent to HTTPS port». Шаблон перехватывает это через `error_page 497 =308 https://$host:$server_port$request_uri`.
  - Проверка из браузера и переход после применения используют этот же порт.
  - Смена порта считается рискованной (подтверждение или откат).
  - Внутренние IP и `localhost` в `server_names` не требуют покрытия сертификатом: публичный CA на IP не выпускает, и nginx всё равно обслуживает их как default server. Но хотя бы одно имя сертификат покрывать должен.
- **Production (по отчёту агента production, 2026-10-13; схема с pfSense / 11443 / 172.22.15.120 устарела):**
  - сервер 172.18.100.53 за **FortiGate**; код в `/opt/servicedesk/app`, пользователь приложения `servicedesk`; деплой — GitHub Actions → `/opt/servicedesk/update.sh` (пользователь `compu`, без root);
  - прямой вход `https://portal.cloudapps.co.il:4444`: nginx слушает 443 и 4444, HTTP → `:4444` (308); сертификат GoDaddy `*.cloudapps.co.il` до 27.12.2026, загружен вручную (без автопродления — продлить вручную до срока);
  - удалённый доступ — **hybrid**, настроен владельцем вручную: офис — напрямую на `:4444`, удалённые — `https://portalSSO.cloudapps.co.il` (Cloudflare Access с Duo → Tunnel → cloudflared 2026.10.0 → nginx `127.0.0.1:8088`); `remote_access`: enabled, tunnel_port 8088, sso_enabled, sso_tunnel_only;
  - **помощник nginx обновляется только вручную** (`sudo bash scripts/install_tls_helper.sh`): `update.sh` этого не может. 2026-10-13 на production стоял помощник v2 от 2026-10-01, он молча проигнорировал `tunnel` и не создал вход 8088 → Cloudflare 502 (исправлено переустановкой и «החל על האתר»).
- **Версия помощника** (с 2026-10-13): `HELPER_VERSION` в `scripts/tls/servicedesk-nginx` (сейчас 3, `features`) и `tls_service.MIN_HELPER_VERSION`. Помощник отказывает на незнакомые поля запроса; приложение (`tls_service.helper_outdated`) считает ответ старого помощника (нет версии / меньше минимальной / вход туннеля не применён, хотя запрошен) ошибкой с инструкцией. «תעודת SSL» показывает предупреждение, «מצב cloudflared» в «גישה מרחוק» проверяет ещё и ответ nginx на `127.0.0.1:<tunnel_port>` и версию помощника. **Любое изменение шаблона или протокола помощника = поднять `HELPER_VERSION` и `MIN_HELPER_VERSION` и написать в CHANGELOG «на сервере выполнить install_tls_helper.sh».**
- **Режим очереди** (2026-09-29). На production юнит API запущен с `NoNewPrivileges=yes`, поэтому `sudo` там невозможен («no new privileges flag is set»). Как это работает:
  1. `install_tls_helper.sh` создаёт `/var/lib/servicedesk-tls/{in,out}` (root, группа приложения, 0770) и юниты `servicedesk-nginx.path` (`DirectoryNotEmpty=…/in`) и `servicedesk-nginx.service` (`servicedesk-nginx spool`).
  2. Приложение (`tls_service.helper`) пишет `in/<32hex>.json` = `{"command": "apply"|"status", "request"}`: сначала во временный `.файл`, затем атомарный rename.
  3. Помощник, запущенный от root, выполняет запрос той же проверенной логикой, что и через `sudo` (в дочернем процессе самого себя), и пишет ответ в `out/<имя>` (0640). Приложение ждёт ответ до 120 с и удаляет его. Оставшиеся ответы старше часа и временные файлы старше минуты помощник удаляет сам.
  - Очередь используется, если она доступна; иначе — `sudo -n` как раньше. При ошибке «no new privileges» портал подсказывает переустановить помощника.
  - Если у `servicedesk-api` или `servicedesk-worker` включён `ProtectSystem`, скрипт добавляет drop-in `servicedesk-tls.conf` с `ReadWritePaths=<backend/data/tls> /var/lib/servicedesk-tls/in` и перезапускает эти сервисы.
  - Ошибка записи в хранилище при загрузке возвращает понятный текст, а не 500. `/tls/status` больше не отвечает 500, если помощник падает.
- **Переход под управление:** до первого «החל על האתר» файл nginx остаётся прежним. При первом применении портал записывает его заново по шаблону, прежний файл сохраняется в бэкапе. Если в неуправляемом файле уже есть HTTPS (`listen 443`), страница предупреждает: применение без HTTPS его уберёт.
- **Сертификаты** хранятся в `backend/data/tls/store/<id>/{fullchain.pem,privkey.pem}` (каталоги 0700, ключ 0600). API ключ никогда не отдаёт, скачать можно только цепочку.
  - **Загрузка:** PEM или DER файлами либо текстом, или PFX/P12. Поддерживаются зашифрованный ключ, перепутанный порядок цепочки (выстраивается от leaf к CA), проверка соответствия ключа и срока. Поддерживаются только ключи RSA и EC.
  - **Самоподписанный:** EC P-256, имена и IP в SAN, срок до 3650 дней.
  - **Let's Encrypt:** certbot 5.8 в venv запускается от пользователя приложения, `--config-dir backend/data/tls/letsencrypt`, ключ ECDSA.
    - HTTP-01: webroot; нужен управляемый nginx и доступ из интернета по порту 80. Проверить заранее можно кнопкой, `POST /tls/http01-test`.
    - DNS-01: `certbot-dns-cloudflare` с токеном из интеграции Cloudflare модуля доменов; токену нужно право DNS:Edit. Подходит и для внутреннего сервера, и для wildcard.
    - Есть режим staging. Выпуск идёт в Celery `tls_issue`: сертификат сначала `pending`, затем `valid` или `error`; журнал certbot хранится в `last_log`.
- **Защита от блокировки доступа** (добавлена после инцидента 2026-09-28):
  - **Рискованное изменение** — включение или выключение HTTPS, включение перенаправления или HSTS — сохраняет предыдущие настройки в `system_settings.tls_pending` (миграция `c9f1b3d5e7a9`) и ставит задачу Celery `tls_revert_unconfirmed` с задержкой 180 секунд.
  - **Подтверждение:** страница `/admin/ssl`, открывшись по новому адресу, вызывает `POST /tls/confirm`. Если подтверждения нет, задача возвращает прежние настройки через помощника и пишет событие «לא אושר».
  - **Проверка из браузера:** при включении перенаправления или HSTS страница сначала включает HTTPS без перенаправления, затем из браузера пользователя проверяет, открывается ли `https://<host>` (запрос `no-cors`, тайм-аут 7 с). Только если открывается, включается перенаправление; иначе показывается предупреждение про порт 443 или сертификат.
  - **Перенаправление:** `308`, а не `301` — при 301 запрос входа (POST) превращался в GET.
  - **HSTS:** API больше не отправляет постоянный заголовок HSTS (`main.py`); HSTS ставит только nginx, и только если он включён в настройках.
- **Автопродление:** `tls_renew_daily` в 04:15 UTC продлевает сертификаты LE с `auto_renew`, если до конца меньше 30 дней. Если продлён активный сертификат, nginx переприменяется автоматически. Неудачное продление оставляет старый сертификат рабочим. Если активный сертификат истекает меньше чем через 14 дней, Creator получает письмо (получатели — как у отчётов обратной связи).
- **API** `/api/tls`:
  - `GET /status`: помощник, настройки, активный сертификат, `live` — что реально отдаёт nginx (запрос на 127.0.0.1:443 с SNI, есть ли доверие);
  - `GET /certificates`, `GET /events`;
  - `POST /certificates/upload`, `/self-signed`, `/letsencrypt`;
  - `POST /certificates/{id}/renew`, `/auto-renew`;
  - `GET /certificates/{id}/download`;
  - `DELETE /certificates/{id}`: работающий сертификат удалить нельзя;
  - `PUT /settings` — применение: сертификат должен покрывать все имена, кроме `localhost`; HSTS — только вместе с HTTPS; результат пишется в аудит (`TLS_APPLY`).
- **Этот хост (2026-09-28):** помощник установлен, nginx под управлением портала. Хост доступен из интернета как `getupway.com` (62.56.232.13), но проброшен **только порт 80**: снаружи порт 443 отвечает тайм-аутом.
  - Владелец выпустил настоящий сертификат Let's Encrypt для `getupway.com` (HTTP-01, до 27.12.2026) и включил перенаправление. Браузер снаружи не смог открыть HTTPS, а вход (POST) после 301 не работал.
  - Доступ восстановлен вручную: HTTPS включён без перенаправления.
  - Чтобы включить перенаправление, нужно пробросить порт 443 на роутере или межсетевом экране на 10.0.0.12. Проверено: HTTPS с самоподписанным сертификатом включается и выключается, откат на ключе, не подходящем к сертификату, работает, выпуск Let's Encrypt staging доходит до ответа LE. Для настоящего LE нужен публичный DNS на этот сервер (HTTP-01) или Cloudflare (DNS-01).
- Тесты: `backend/tests/test_tls.py` (помощник и certbot заменены заглушками), `frontend/e2e/ssl.e2e.cjs`; с `E2E_APPLY=1` тест реально переключает nginx и возвращает его обратно.
- **Очередь помощника (с 2026-10-01):**
  - `spool()` не выходит, пока в inbox есть файлы, в том числе временные `.tmp` приложения. Раньше `.path` перезапускал его в цикле, и systemd останавливал очередь (`start-limit-hit`).
  - У сервиса `StartLimitIntervalSec=0`.
  - Приложение ждёт подхвата запроса до 8 с (`SPOOL_PICKUP`), затем проверяет `systemctl is-active servicedesk-nginx.service`.
  - Ручное восстановление: `sudo systemctl reset-failed servicedesk-nginx.service servicedesk-nginx.path && sudo systemctl restart servicedesk-nginx.path`.
- **Живая проверка** берёт имя, которое покрывает активный сертификат, а не `names[0]` (часто это `localhost`).
- **Шаблон сайта** включает gzip для JS/CSS/JSON/SVG.

### 5.15 Mail2Priority (почта → заявки Priority): `routers/mail2priority.py`, `services/mail2priority/`, `tasks/mail2priority_tasks.py`
Добавлен 2026-09-29 из отдельного сервиса `AlexMerkushyn/Mail2Priority` (версия 14). Бизнес-правила перенесены без изменений и описаны в оригинальной документации, скопированной в `docs/mail2priority/`: `PLAN.md` (правила маршрутизации, v14), `PRIORITY_API.md` (особенности OData Priority), `OVERVIEW.md` (обзор для руководства). Эти три файла описывают логику; инфраструктура в портале другая, см. ниже.

**Что делает.** Сервис по расписанию сканирует IMAP-ящик поддержки:
- открывает заявку в Priority от имени контакта отправителя;
- добавляет ответ клиента в существующую заявку, если в теме есть `SC########`;
- прикладывает вложения;
- разбирает формы Wix и «שידורית» (клиент ищется по e-mail из формы, затем по телефону);
- отвечает клиенту автоответом;
- перекладывает письма: `[SC…]` уходят в папку `Priority`, `[No client]`, `[Many Companies]`, `[Error]` и `[Shidurit]` остаются в INBOX.

Журнал за 7 дней; «נסה שוב» и ручной выбор компании для Many Companies. Отдельно есть импорт контактов клиента из Excel в Priority.

**Файлы.**
- `services/mail2priority/`:
  - `priority_client.py`, `body_extractor.py`, `form_parser.py`, `imap_rewriter.py`, `auto_reply.py`, `contact_import.py` — скопированы из оригинала без изменения логики, поменялись только пути импорта;
  - `mail_worker.py` — логика обработки письма та же (`MessageProcessor`, `select_candidates`, `mark_missing`, вложения, автоответ). `run_worker_sync(snapshot, db, heartbeat)` получает sync-сессию снаружи; асинхронная обёртка и ThreadPoolExecutor удалены;
  - `state.py` — состояние воркера в Redis;
  - `settings_store.py` — строка настроек и «снимок» с расшифрованными паролями.
- Модели — `models/mail2priority.py`. Схемы — `schemas/mail2priority.py` (валидация как в оригинале).
- UI — `pages/Mail2PriorityPage.tsx` и `components/Mail2Priority/` (`M2pDashboard`, `M2pContactsImport`, `M2pSettingsTab`; тексты и поведение перенесены из `static/js/*.js` оригинала).

**Что заменено на технологии портала.**

| Оригинал | В портале |
|---|---|
| SQLite + aiosqlite, `create_all` + самодельное добавление колонок | PostgreSQL, миграция Alembic `e2b4d6f8a0c1` |
| Отдельный `FERNET_KEY` в `.env` | `ENCRYPTION_KEY` портала (`core.security.encrypt_password`), колонки `*_enc` (LargeBinary) |
| APScheduler в процессе API + ThreadPoolExecutor(1) | Celery: beat-тик каждые 10 с, проход запускается, когда наступило время (`state.due`, план хранится в Redis) |
| `worker_state` в памяти | Redis: `m2p:lock` (один проход одновременно, TTL 600 с продлевается перед каждым письмом), `m2p:queued`, `m2p:state`, `m2p:next_run` / `m2p:interval` |
| sync SQLAlchemy (`SyncSessionLocal`) в потоке | sync-вид async-сессии портала: `AsyncSession.run_sync(...)` внутри Celery-задачи (asyncpg, без нового драйвера) |
| Jinja2 + vanilla JS + свой CSS | React + MUI (RTL, иврит), вкладки по правам |
| Без авторизации | RBAC (`mail2priority.*`), флаг модуля `mail2priority`, аудит `M2P_SETTINGS_UPDATE` / `M2P_CONTACTS_IMPORT` |
| `bleach` (sanitizer.py, не использовался) | не перенесён |

Новые зависимости: `imap-tools==1.15.0` и `pyspnego==0.12.2`. Установка проверена `pip install --dry-run` в чистом venv вместе со всем `requirements.txt`.

**API** (`/api/mail2priority`):
- `GET/POST /settings`: пароли не возвращаются, есть только флаги `*_is_set`; пустой пароль сохраняет прежний; в URL добавляется `/` на конце. Смена интервала сразу переносит следующий проход на «сейчас + интервал».
- `POST/DELETE /settings/autoreply/attachment` — файл до 5 MB.
- `POST /settings/autoreply/test` — отправка по сохранённым настройкам, тема с префиксом «[בדיקה]».
- `POST /settings/test/priority`, `/settings/test/imap`, `/settings/test/smtp` (право `mail2priority.settings:write`, `services/mail2priority/checks.py`) — кнопки «בדוק» рядом с разделами настроек. Проверяются значения, введённые в форме, даже несохранённые; пустой пароль означает сохранённый. На серверах ничего не меняется:
  - Priority: чтение `PHONEBOOK`, `CUSTOMERS`, `DOCUMENTS_Q`, всегда с `$select`; работает и в MOCK;
  - IMAP: вход, наличие папки (при ошибке показывается список папок), число писем с `scan_since`, есть ли папка `Priority`;
  - SMTP: подключение, STARTTLS и вход (`auto_reply.verify`), письмо не отправляется.
  В браузере без сервера работают проверка файла (будет ли вложение с таким именем и размером приложено к заявке) и «בדוק את סוכן הסריקה» (beat, следующий и последний проход, строка ошибки из лога).
- `GET /worker/status`: в ответе есть `is_mock_mode` для значка MOCK/LIVE.
- `POST /worker/run`, `POST /worker/reset-stats`, `GET /worker/schedule`, `GET /health`.
- **`GET /worker/schedule`** возвращает `paused`, а пока сканирование на паузе — `next_run_at = null`.
  - До 2026-10-07 на паузе отдавалось застывшее прошедшее время. Панель (`M2pDashboard`) запрашивала его снова на каждой перерисовке: около 45 запросов в секунду из одной вкладки. Однопроцессный API и браузер забивались, и переходы по верхнему меню «застывали» примерно на 30 секунд.
  - Теперь прошедшее время перезапрашивается не чаще раза в 30 секунд, а статусный опрос не перезапускается после ухода со страницы.
  - Тест: `test_pause_and_resume_scanning`.
- `POST /worker/pause` и `POST /worker/resume` (`mail2priority.journal:write`, аудит `M2P_SCANNING_PAUSE` / `M2P_SCANNING_RESUME`) — кнопка «עצור סריקה / חדש סריקה» на панели, добавлено 2026-09-30, в оригинале этого не было.
  - Пауза хранится в `m2p_settings.scanning_enabled` / `scanning_paused_at` / `scanning_paused_by` (миграция `f4d6a8c0e2b3`) и переживает перезапуски.
  - Пока пауза: `_pass` не запускает ни плановых, ни ручных проходов, `/worker/run` отвечает 409, «נסה שוב» и выбор клиента только ставят запись в очередь.
  - Идущий проход останавливается перед следующим письмом: ключ Redis `m2p:stop`, `state.pass_heartbeat` возвращает False, `run_worker_sync` пишет в лог «⏹️» и завершает проход. EXPUNGE для уже обработанных писем выполняется.
  - После возобновления следующий плановый проход — через один интервал.
  - В статусе (`/worker/status`) есть поля `scanning_enabled`, `scanning_paused_at`, `scanning_paused_by`.
- `GET /emails?days=7` — без `skipped`, не более 5000 строк.
- `POST /emails/{id}/retry`, `POST /emails/{id}/choose` — сразу запускают проход, если воркер свободен.
- `GET /contacts/customers?q=`, `POST /contacts/preview`, `POST /contacts/import`, `GET /contacts/import/status`.

**Отличия поведения от оригинала (осознанные).**
- Счётчики «обработано / ошибок» и последний лог хранятся в Redis и переживают перезапуск сервисов; в UI подпись «מאז איפוס המונים» вместо «מאז הפעלת השירות».
- Смена интервала применяется сразу при сохранении. В оригинале она применялась на следующем тике по старому расписанию.
- GET настроек не создаёт строку, если её ещё нет: отдаются значения по умолчанию, а `scan_since` показывается как сегодня. Строка создаётся при первом сохранении.
- Подключение к IMAP с тайм-аутом 30 с (`IMAP_TIMEOUT`). В оригинале тайм-аута не было, и недоступный сервер держал проход несколько минут. Ошибки подключения в логе переводятся в понятный текст (`imap_error_text`).
- Порт 143 открывается через STARTTLS (`MailBoxStartTls`), как и обещает подсказка в настройках. В оригинале любой порт открывался как SSL, поэтому 143 не работал.
- IMAP `uid` и `uidvalidity` хранятся как BIGINT: UIDVALIDITY — беззнаковое 32-битное число и может не поместиться в INTEGER.
- Кэш PHONEBOOK есть у каждого процесса Celery. После импорта контактов API увеличивает `m2p:phonebook`, и воркер перед проходом сбрасывает свой кэш. В оригинале кэш был общим в одном процессе.
- Без Redis проход не запускается (fail closed): два параллельных прохода могли бы открыть одну заявку дважды. API отвечает 503 на запуск; статус показывает «не работает».

**Ограничения.**
- Импорт контактов (план по токену на 1 час, прогресс) живёт в памяти процесса API, как в оригинале. Это рассчитано на один процесс uvicorn: так запущено сейчас. После перезапуска API идущий импорт теряется.
- Проход занимает один процесс Celery-воркера на всё время прохода.

**Тесты.**
- `tests/test_m2p_*.py`: перенесены 8 файлов тестов оригинала (фейковый IMAP и Priority, SQLite в памяти, фикстуры `tests/fixtures/mail2priority/*.eml` обезличены).
- API журнала — `test_m2p_choose_and_missing.py` на настроенной БД.
- `test_m2p_api.py`: расписание, блокировка, счётчики, права, шифрование настроек, постановка прохода в очередь, проход Celery через `run_sync` на настоящем PostgreSQL. Строка настроек восстанавливается после теста.
- Всего 93 теста.

**Первое включение.**
1. Назначить группам права `mail2priority.*` (у Creator они есть всегда).
2. На вкладке «הגדרות» заполнить Priority и IMAP. По умолчанию включён MOCK: заявки не создаются, возвращается `SC99999999`.
3. Проверить лог прохода и только потом выключить MOCK.
4. Если старый сервис Mail2Priority работал на той же почте, остановить его, иначе оба будут обрабатывать ящик. Его журнал (SQLite) не переносится: уже обработанные письма узнаются по префиксу в теме и записываются как `skipped`.

### 5.16 WhatsApp → Priority (бот открытия тикетов): `routers/whatsapp.py`, `services/whatsapp/`, `tasks/whatsapp_tasks.py` (с 2026-10-01, подробно — `docs/WHATSAPP_MODULE.md`)
- **С 2026-10-17:**
  - файлы переписки больше не удаляются сами (ни после тикета, ни при истечении, ни при «סימון כטופל»); отклонённые и пришедшие вне сбора (`archived`) тоже сохраняются;
  - «ניקוי קבצים» до даты, превью файлов в окне переписки, счётчики, лимиты — `docs/WHATSAPP_MODULE.md` «Файлы, счётчики и лимиты».
- **Провайдеры:** Meta Cloud API (webhook), Green-API (webhook или опрос — без публичного адреса), симулятор. Таблицы `wa_settings` / `wa_conversations` / `wa_inbound` / `wa_files` / `wa_events`, миграция `e3f5a7b9c1d3`.
- **Сценарий целиком в `wa_settings.flow`** (`flow_config.py`): слова старта, завершения и отмены; выбор компании; файлы (кол-во, МБ, типы, расширения); лимит открытых тикетов за день (статусы, контакт или клиент); поля тикета; данные для входа на портал из контактов клиента (`CUSTPERSONNEL_SUBFORM`, «סיסמה לאתר» = `EPIL_SITEPASS`); каждое сообщение (вкл/выкл + текст с плейсхолдерами).
- **Движок** (`engine.py`) работает только в Celery, под Redis-блокировкой на номер; каждый шаг пишется в `wa_events`.
- **Ошибка создания:** `find_recent_ticket` по уникальному `{ref}` в DETAILS → `review` (с номером, если тикет найден); на портале — «ניסיון חוזר» и «סימון כטופל».
- **Публичные маршруты:** только `GET/POST /api/whatsapp/webhook/{token}` (токен в пути + подпись Meta). Для Meta приложение должно быть подписано на WABA (`subscribed_apps`), иначе сообщения не приходят: это проверяет «בדיקת חיבור», подписывает «רישום האפליקציה לאירועים».
- **Права:** `whatsapp.journal` (панель, журнал, действия, симулятор), `whatsapp.settings`. Флаг модуля `whatsapp`.
- **Секреты** — `*_enc`, никогда не возвращаются. Пароль портала берётся из Priority при отправке; виден в журнале, пока включено `ticket.log_password` (по умолчанию), иначе маскируется.
- **Симулятор:** номера `sim…` никогда не уходят к провайдеру.
- **Кнопки и ожидание** (`flow.interaction`, с 2026-10-09, `docs/WHATSAPP_MODULE.md` «Кнопки и ожидание ответа»):
  - выбор кнопками (Meta button / list, Green-API `sendInteractiveButtonsReply`), id кнопки = сам ответ; при отказе провайдера — текст;
  - напоминание «סיימתי / ביטול» после паузы во время сбора (`collect_prompt`, 10 с);
  - «את/ה כאן?» после N секунд без действия (40 с): «כן» — повтор того, что бот ждёт, «לא» = отмена;
  - таймеры `wa_conversations.nudge_due_at` / `presence_due_at` / `presence_asked_at` (миграция `m4o6q8s0u2w4`), их проверяет `whatsapp_tick`.
- **Тесты:** `tests/test_whatsapp.py`, `e2e/whatsapp.e2e.cjs`.

### 5.17 Acronis Cyber Protect Cloud (только чтение): `routers/acronis.py`, `services/acronis/` (с 2026-10-03, `docs/acronis/`)
- **Несколько клиентов Acronis у компании** (с 2026-10-30, миграция `x2z4b6d8f0h2`, `docs/acronis/README.md` § «Несколько аккаунтов»): `acr_company_links` с PK `(company_id, tenant_uuid)` и уникальным `tenant_uuid` — клиент принадлежит одной компании, у компании их может быть несколько; в «תיק לקוח» карточка и вкладки на клиента, плитка «בית» суммирует.
- Страница одного клиента `/acronis/customers/:uid` — без заголовка модуля и вкладок: кнопка «כל הלקוחות» (`data-testid=acr-back`, проп `back` у `AcrCustomersTab`) в строке с выбором клиента (с 2026-10-08).
- **Ничего не меняем в Acronis.** Клиент пропускает только GET и запрос токена; любой другой метод — `ReadOnlyViolation`. Каждый вызов пишется в `acronis_requests`.
- **Этап 1:** подключение (дата-центр, API client), проверка, дерево тенантов, проводник API (только Creator), журнал запросов.
- **Этап 2 (мониторинг):**
  - Celery (`acronis_tick`) читает Acronis в `acr_*`: тенанты, устройства и статусы, агенты, хранилища и архивы по клиентам, usages, алерты;
  - UI `/acronis`: обзор, клиенты с переключателем и страницей клиента, устройства с карточкой и живыми точками восстановления, алерты;
  - конструктор отчётов по бэкапам (устройство / архив / клиент, Excel / CSV, шаблоны). Подробно — `docs/acronis/README.md`.
- **Этап 3:**
  - тренды: снимки `acr_daily` и SVG-графики;
  - отчёт «потребление и квоты»;
  - рассылка отчётов по расписанию через системный SMTP;
  - связь клиента Acronis с компанией портала и вкладка Acronis в «תיק לקוח» (`/portfolio/:id/acronis`). Связь один к одному: другой клиент или другая компания — только после «ביטול השיוך» (2026-10-21, 409).
- **«דוחות»:**
  - галерея из 21 готового отчёта по темам (`reportPresets.ts`) и сохранённые отчёты с расписанием;
  - пошаговый редактор: уровень → клиенты → фильтры → колонки → вид;
  - результат: итоги, сортировка по заголовку, поиск, печать / PDF, Excel / CSV;
  - уровни: устройство, клиент, план защиты, архив, потребление, алерты;
  - «דוח ללקוח» со страницы клиента (`?preset=&customer=`).
- **«חיוב ושימוש»** (`docs/acronis/BILLING.md`, `routers/acronis_billing.py`, `services/acronis/billing.py`):
  - история потребления по дням `acr_usage_history`: из API после каждой синхронизации и из загруженных CSV «Current usage» — прошлые периоды и аккаунты в других DC, например DEBUG в UK;
  - отчёт за любой период: последний день / максимум / среднее, партнёры или клиенты, выбор метрик, ГБ, Excel;
  - счета Acronis (xlsx) → каталог SKU и себестоимость по клиентам. Право `acronis.billing`;
  - CSV привязываются к тенантам API по имени; Class 1 / Class 2 вычисляются из API;
  - прошлые месяцы — «טעינה מ-Acronis»: разовый отчёт `usage_summary` создаётся в Acronis (единственная разрешённая запись, 2026-10-07), скачивается и импортируется в Celery `acronis_fetch_reports`; SKU из отчётов пополняют каталог;
  - колонки отчёта Acronis в истории и в отчёте (по выбору): Location (`storage_type`), Metric unit, Beginning of the billing period, Quota, Production / Trial / Total usage; кнопка «כמו הדוח של Acronis»;
  - снимок API пишется отдельно для каждого подключения (`source_key` = `api:<id>`) — у двух аккаунтов одинаковые имена корня;
  - **тарифы и счета партнёрам** (`services/acronis/invoicing.py`, вкладки «תעריפים» и «חשבונות ללקוחות», 2026-10-07):
    - тариф (`acr_tariffs`; один — по умолчанию) — все параметры выбираются на портале: валюта ILS / USD / EUR; НДС «добавить» / «включён» / «без» и процент; как брать количество за период; округление количества и сумм; скидка; минимум счёта; строки «метрика → цена, бесплатный объём, минимум»; постоянные платежи; заметки; курс $ для маржи;
    - план партнёра (`acr_billing_plans`) — тариф или собственные настройки, имя в счёте, включён ли;
    - черновики (`acr_invoices`, один на партнёра и период): расчёт (без сохранения), создание, ручная правка строк, статусы «טיוטה → מאושר → נשלח / בוטל». Утверждённый счёт не пересчитывается и не удаляется;
    - себестоимость — из загруженного счёта Acronis (строки самого партнёра и «Partner/Customer»), маржа;
    - Excel (лист на счёт + сводка) / CSV / печать → PDF в браузере. Портал ничего никуда не отправляет; черновик в Priority не создаётся.
- **Несколько подключений** (с 2026-10-06): строки `acronis_settings` с именем, `connection_id` на всех синхронизированных таблицах. Синхронизация обходит подключения по очереди; CRUD — `/acronis/connections`, проверка — `/acronis/connections/{id}/test`; у дерева тенантов и проводника есть параметр `connection`.
- Права `acronis.view`, `acronis.reports`, `acronis.billing`, `acronis.settings`; флаг модуля `acronis`. Справочник API — `docs/acronis/API.md`.
- **Вкладка «תיק לקוח» → Acronis** (`portfolio.acronis`, с 2026-10-07; управляется в «משתמשים» → «קבוצות והרשאות», как остальные вкладки тика). Видимость вкладки и плитки на «דף הבית» зависит только от неё.
  - **Без `acronis.view`.** Endpoint'ы данных (`/customers/{uid}`, `/devices`, `/devices/{id}`, recovery-points, `/archives`, `/alerts`, `/alerts/{id}`, `/trends`) отдают только клиента Acronis, привязанного к компании портала (`_scope` в `routers/acronis_data.py`), и только с указанием клиента. Обзор, отчёты, биллинг и настройки закрыты.
  - **Список `/customers`.** С уровнем «чтение» — только привязанные клиенты. С уровнем «запись» — все клиенты, чтобы было из кого выбрать для привязки (`PUT /links`).
  - **Миграция `f9b1d3e5a7c9`.** Сохранила вкладку группам с `acronis.view` (запись — тем, у кого `acronis.settings:write`). Тест — `test_portfolio_acronis_tab_permission`.

### 5.18 Microsoft 365 клиентов (только чтение в M365): `routers/m365.py`, `services/m365/`, `tasks/m365_tasks.py` (с 2026-10-05, `docs/m365/README.md`)
- **Несколько аккаунтов у компании** (с 2026-10-30, миграция `w1y3a5c7e9g1`, `docs/m365/README.md` § «Несколько аккаунтов»): `company_id` не уникален, пара `(company_id, tenant_id)` уникальна; карточка на аккаунт и свои вкладки (`M365CompanyView` → `M365TenantView`), `label` — своё имя; «בית» (автозаполнение и плитка) и сверка с C-Data берут данные со **всех** настоящих аккаунтов (суммы, объединения, строки по аккаунтам).
- Страница одной компании `/m365/companies/:id` показывается без заголовка модуля и вкладок, только кнопка «כל החברות» (`data-testid=m365-back`) и `M365CompanyView` (с 2026-10-08).
- **Подключение.** Одно мультитенантное приложение Entra у CloudApps, admin consent каждого клиента: `/m365/connect/start` → Microsoft → `/m365/consent` → `/m365/connect/finish` (одноразовый `state` компании и пользователя). Запасные режимы: приложение клиента (`own`) и демо (Creator).
- **Graph-клиент только читает:** GET + токен + `$batch` только с GET. Каждый запрос пишется в `m365_requests`.
- **Ежедневная синхронизация** (Celery `m365_tick`, час `sync_hour`): пользователи, лицензии и даты продления подписок, 2FA (отчёт регистрации или методы), MFA per-user, админы, Security defaults / CA, последний вход (P1), активность, ящики, OneDrive. Что не прочиталось, остаётся в `notes`.
  - С 2026-10-22 у подписки хранится и `commerceSubscriptionId` (`m365_subscriptions.commerce_id`); модуль C-Data сначала ищет по нему, но на наших tenant'ах он не равен `OcpSubscriptionId` — сверка идёт по продукту и дате создания подписки (`created`) (§5.26).
- **Пользователи → «עובדים» компании** — автоматически. Ушедшие помечаются уволенными, недостающие собственные поля добавляются.
- **«עובדים» → контакты клиента в Priority** (`CUSTOMERS(x)/CUSTPERSONNEL_SUBFORM`):
  - номер клиента берётся из поля «מספר לקוח ב-Priority» на «דף הבית»;
  - предпросмотр (было → станет), отправка только отмеченных строк после одобрения;
  - ушедшие из M365 помечаются INACTIVE автоматически ночью (опция);
  - поля настраиваются (always / empty / never); пароль сайта и флаги не трогаются, контакты не удаляются.
- **UI:**
  - `/m365`: обзор, компании, пользователи, лицензии и продления, безопасность и 2FA, 10 отчётов (Excel / CSV), подключение и настройки с пошаговой инструкцией регистрации;
  - вкладка в «תיק לקוח» (`/portfolio/:id/m365`);
  - плитка на «דף הבית».
- Права `m365.view`, `m365.priority`, `m365.settings`; флаг модуля `m365`.
- **Вкладка «תיק לקוח» → Microsoft 365** (`portfolio.m365`, с 2026-10-07). Видимость вкладки и плитки на «דף הבית» зависит только от неё.
  - **Чтение.** Тенант компании: `by-company`, `runs`, `users` / `licenses` / `security` / `reports` с обязательным `tenant` (`_scope` в `routers/m365.py`). Без `m365.view` обзор, список тенантов, журнал и настройки закрыты.
  - **Запись.** Подключение (`connect/start|finish|own`), синхронизация и отключение тенанта. Параметры тенанта и приложение портала остаются за `m365.settings`.
  - **После согласия Microsoft** пользователь без `m365.view` возвращается во вкладку компании.
  - **Миграция `f9b1d3e5a7c9`:** `m365.view` → `portfolio.m365` (запись — при `m365.settings:write`).

- **«עדכון הרשאות»** (с 2026-10-10): повторное согласие для того же тенанта после добавления прав в приложение портала. Данные остаются, ответ `refreshed` / `added`, аудит `M365_REFRESH_PERMISSIONS` (`docs/m365/README.md`).
- **Безопасность, находки, тренды, оповещения** (с 2026-10-09, `docs/m365/SECURITY.md`).
  - **Новые части синхронизации** (`services/m365/security.py`), все только на чтение и необязательные (нет разрешения или лицензии — заметка, остальное работает):
    - Secure Score с действиями;
    - пользователи и обнаружения риска;
    - анализ журнала входов: другие страны, невозможное путешествие, подбор паролей, spray, устаревшие протоколы;
    - журнал изменений: новые администраторы, согласия, Conditional Access;
    - Defender;
    - правила почты: пересылка наружу и прячущие правила;
    - рискованные приложения;
    - сбои Microsoft;
    - устройства Intune.
  - **Новые разрешения Graph** (7, в `graph.PERMISSIONS`): SecurityEvents, SecurityAlert, IdentityRiskyUser, IdentityRiskEvent, MailboxSettings.Read, ServiceHealth, DeviceManagementManagedDevices. Чтобы они заработали, каждый клиент заново даёт согласие.
  - **Таблицы** `m365_events` (по ключу, 180 дней), `m365_devices`, `m365_daily` (снимок в день), `m365_alert_rules` / `_log` / `_sends`, миграция `p7r9t1v3x5z7`.
  - **Находки и оценка 0–100** (`findings.py`).
  - **Оповещения на e-mail** (`alerts.py`): 23 типа; проверяются после каждой синхронизации (глобальный тип — раз в день); дедупликация по ключу пункта; системный SMTP; демо никогда не отправляет.
  - **UI**: вкладка клиента «סקירה» по умолчанию, центр безопасности, устройства; в модуле — «אירועי אבטחה», «מכשירים», «התראות במייל».
  - **Исправлено**:
    - сбой чтения лицензий больше не помечает всех ушедшими и не запускает `auto_deactivate`;
    - `next_date` пересчитывается;
    - `sync_hour=0` работает;
    - `expired` / `in_grace` / `mfa_unknown` считаются правильно;
    - аудит опций тенанта.

### 5.19 Синхронизация «עובדים» ↔ контакты в Priority: `services/priority_sync/`, `routers/priority_sync.py`, `tasks/priority_sync_tasks.py` (с 2026-10-08, `docs/PRIORITY_SYNC.md`)
- **Одобрение до подключения Priority** (баг владельца 2026-10-31, миграция `y3a5c7e9g1i3`): `approval.approve_local` (компания без Priority) ставит отметку `approved`, а не очищает `m365_pending` — иначе после подключения Priority строка пропадала из «עובדים» и не предлагалась на вкладке M365 / AD. Старые такие строки: миграция помечает их `approved`, а `employee_identity.stuck_imported` + `engine.create(dry)` снова предлагают их на вкладке. Тест `test_approved_before_priority_stay_on_employees`.
- **Аудит и переработка 2026-10-19** (`docs/EMPLOYEES_SYNC_AUDIT.md`, §9 — что сделано):
  - совпадения из любых источников (e-mail → телефон → имя, `services/employee_match.py`) — только «הצעות קישור»; «איחוד» с выбором каждого спорного значения (`services/employee_links.py`, `MergeDialog`);
  - что уходит в Priority, решает только `employee_identity.outbox` (с причинами `blocked`);
  - чтение не пишет и не заменяет неотправленное, противоречие = выбор человека (`/resolve`);
  - отправка — ровно `outbox`, с созданием пароля, с отбрасыванием кода, который Priority не знает (`refused`), под Redis-блокировкой компании;
  - удалённые = «מוסתרים»;
  - M365 и AD — одна `employee_sources.apply`; AD `auto_deactivate` как в M365;
  - копия контактов для вкладок одобрения;
  - очистка журналов;
  - убраны общее «כיוון» / `conflict`, `/m365/priority/*`, `priority_push.py`.
  - Миграция `j8l0n2p4r6t8`.
  - 2026-10-20: история сотрудника (`employee_history`, «היסטוריה»); отправка в Priority — Celery `priority_sync_push` (API ждёт до 20 с, потом страница опрашивает `…/proposals/push/{job}`); импорт Excel — совпадения только предложения (выбор на шаге проверки, вид `import`); NAME без учёта порядка слов (Priority хранит «фамилия имя»), портал показывает «имя фамилия»; «סיסמה חדשה למסומנים»; иконки «מקור» / «Priority». Миграция `k9m1o3q5s7u9`.
- **Что синхронизируется.** Сотрудники компании ↔ `CUSTOMERS('<custname>')/CUSTPERSONNEL_SUBFORM` клиента из «דף הבית». Все 47 колонок контакта — поля «עובדים» (`priority` у поля). Пароль портала `EPIL_SITEPASS` — не колонка, у него свой путь (ниже, «סיסמה לאתר»). Статус «לא פעיל» ↔ `INACTIVE`.
- **«סיסמה לאתר» и сайт клиентов** (с 2026-10-13, владелец; `services/site_password.py`, `routers/employee_site.py`, миграция `y7a9c1e3g5i7`):
  - пароль `EPIL_SITEPASS` читается вместе с контактами (`columns.select_list`) и хранится у сотрудника зашифрованным (Fernet, `employees.site_password_enc`, `site_password_at`, `site_password_dirty`). Это не колонка: его нет в полях, строках плана, снимке `_sync`, журналах и экспорте;
  - из Priority пароль приходит, пока в портале нет неотправленного нового;
  - на «עובדים» колонка «סיסמה לאתר»: •••• , «глаз» показывает (каждый показ — `EMPLOYEE_SITE_PASSWORD_VIEW` в журнале аудита), ключ создаёт новый по правилам настроек, после этого подсвечивается кнопка «סנכרון עם Priority» (`POST …/password/push`, один PATCH через `port.py`);
  - отдельное право `portfolio.employee_passwords` (чтение — показать, запись — создать / отправить; у старых групп его нет, Creator всегда);
  - **новым и одобренным** контактам синхронизация ставит «איש קשר לאתר שירות» (`EPIL_SITESERV=Y`) и, если пароля нет, создаёт его (8 символов: заглавная, строчная, цифра, знак). Существующие контакты не трогаются. Опции `site.contact_flag`, `site.password_auto`, правила `site.password` — «ניהול» → «סנכרון עובדים ↔ Priority» → «אתר הלקוחות»;
  - «משתמש ראשי באתר הלקוחות» (`EPIL_SITESERVMAIN`, `POST …/service-main`) и «גישה לאתר הלקוחות» (`EPIL_SITESERV`, `POST …/site-access`, с 2026-10-18; названия владельца, раньше «איש קשר ראשי לשירות» / «איש קשר לאתר שירות»):
    - значок в столбце сразу пишет в Priority и обновляет снимок;
    - оба столбца в таблице по умолчанию (миграция `h6j8l0n2p4r6`).
- **Направления** (с 2026-10-18, `docs/PRIORITY_SYNC.md`):
  - расписание, «סנכרן עכשיו מ-Priority» и «בדיקה» на «עובדים» **только читают** Priority (`engine.run(mode="pull")`);
  - и расписание, и кнопка «קבלת נתונים מ-Priority» оставляют неотправленное в портале; если Priority изменила то же поле — «סתירה» с объяснением и выбором (с 2026-10-19; `row.lost` / `overwrite` удалены);
  - в Priority уходит только по «סנכרון כל השינויים ל-Priority (N)» / «סנכרון המסומנים ל-Priority (N)» (`proposals/push` → `approval.execute`): новые сотрудники, изменения, пароли, статусы;
  - что ждёт отправки — `employee_identity.outbox` → `Employee.priority_changes` (fields / approved / new / password / status) и `priority_blocked` (conflict / refused / причины); ответ отправки называет, что сделано и почему не отправлено (`skipped` с причиной, 2026-10-19);
  - изменения из M365 / AD у сотрудников, уже стоящих на «עובדים», не требуют одобрения на вкладке: сразу ждут отправки, в колокольчике пункт «עובדים עודכנו מ-…» (`employees_sync.settle`);
  - «קוד תפקיד» = VIP — звезда, щелчок пишет в Priority сразу (`POST …/vip`), колонка по умолчанию; при импорте из Excel любой непустой текст в этой колонке = `VIP`;
  - контакт адресуется точным ключом (`priority_key.addr`, `port.address`); устаревший ключ (переименование в Priority) при записи в один щелчок находится заново по PHONE / e-mail / телефону / имени.
- **Как решаются расхождения при отправке.** По колонке: снимок прошлого запуска (`priority_fields["_sync"]`), правило конфликта, направление колонки. Если контакт удалён в Priority — по настройке.
- **Настройки.** Все в «ניהול» → «סנכרון עובדים ↔ Priority» (`priority_sync_settings.options`, `settings.normalize`). По умолчанию выключено. Интервал 48 ч, компании — выбранные или все с номером клиента. «בדיקה» = dry run.
- **Удаление привязанного сотрудника.** Ожидание N дней (7) с `employees.delete_due_at` и `priority_sync_deletions`, письмо группам Creator со ссылкой отмены. Затем DELETE в Priority (если Priority отказал — `INACTIVE`) и удаление с портала. Права `priority_sync.delete` и `priority_sync.cancel`.
- **Компании ↔ клиенты Priority** (`customers.py`, 2026-10-08):
  - выбор номера клиента из списка Priority;
  - мастер «ייבוא וסנכרון מ-Priority» в «ניהול» → «חברות»: сопоставление всех клиентов с компаниями (номер / название / похожее название), привязка или создание компании, соответствие 117 колонок клиента полям компании;
  - двусторонняя синхронизация данных со снимком обеих сторон (`priority_customer_links`); при первой привязке по умолчанию заполняются только пустые поля;
  - **один к одному без переноса в один шаг** (2026-10-21): сменить клиента у компании или перенести клиента к другой — только после отмены привязки («דף הבית»: очистить номер и сохранить; мастер — ✕; `relink` / `custname` отвечают 409); отмена — право `priority_sync.relink`;
  - право `priority_sync.customers`.
- **Экономия платного API** (2026-10-08):
  - копия клиентов `priority_customers` обновляется одним обращением; выбор, сопоставление и импорт читают её;
  - контакты читаются пачками по 20 через `$expand`;
  - ключ нового контакта — из ответа на создание;
  - счётчик обращений по дням в настройках.
- **Мастер компаний.** Импорт пачками с прогрессом и сводкой; замена названия на название из Priority; материнская компания (предложение из `MCUSTNAME`).
- **M365 ↔ «עובדים» ↔ Priority** (2026-10-08): одна модель полей (поля M365 = поля, привязанные к колонкам Priority) и один писатель в Priority. M365 → портал сразу, → Priority после одобрения (`employees.m365_pending`, `approval.py`, вкладка M365 «שליחה ל-Priority»). Priority не перезаписывает значения M365. Колонка «מקור» в «עובדים».
- **Таблицы:** `priority_sync_settings`, `priority_sync_companies`, `priority_sync_runs`, `priority_sync_deletions`, `priority_customer_links`, `priority_customers`.

### 5.20 Локальный Active Directory клиентов: `routers/ad_sync.py`, `services/ad_sync/` (с 2026-10-08, `docs/AD_SYNC.md`)
- Скрипт 1.1 (2026-10-08) отправляет и среду клиента (домен, DC, сайты / подсети, серверы, ОС рабочих станций, DHCP / Exchange в AD, политика паролей, сеть сервера) — при первом push и далее только при изменении; хранится в `ad_sync_sources.environment` (миграция `f7h9j1l3n5p7`, также `m365_tenants.organization`), показывается во вкладке «סביבה ורשת» и заполняет «דף הבית» (`docs/AD_SYNC.md` § Среда клиента).
- **Как приходят данные.** Сгенерированный порталом PowerShell-скрипт (ADSI, без RSAT и без установки ПО) на сервере клиента по расписанию (SYSTEM) делает push полного снимка пользователей на публичный `POST /api/integrations/ad/sync`.
- **Защита.** Только токен компании: SHA-256 в базе, Bearer, закрепление за доменом, не чаще раза в минуту.
- **Куда идут данные.** `ad_users` → «עובדים» (источник `ad`, та же модель полей и то же одобрение, что у M365) → Priority после одобрения (общий endpoint `/priority-sync/company/{id}/approval|approve`).
- **Интерфейс.** Вкладка «Active Directory» в «תיק לקוח» (право `portfolio.ad`): токен, скрипт, состояние push, настройки, пользователи.
- **Отключение.** «ניתוק והסרה»: на портале токен отзывается сразу (`/disconnect`, по желанию удаляется `ad_users`); на сервере `cloudapps-ad-remove.ps1` (`/uninstall-script`) удаляет задание и файлы. Тесты: `tests/test_priority_sync.py`, `e2e/priority-sync.e2e.cjs`.


- **Иконка сайта** (2026-10-09): `frontend/public/favicon.svg` — замок CloudApps из `CA-logo sign.pdf`, в тёмной теме его чёрная часть белая. Плюс `favicon.ico` (16/32/48 с утолщёнными линиями), `favicon-32.png`, `apple-touch-icon.png` (белый фон), `icon-192/512.png`, `site.webmanifest`; ссылки на них — в `index.html`, заголовок «CloudApps». Иконки собраны из PDF: `pdftocairo -svg` для SVG, `pdftoppm` + Pillow для растровых.

### 5.21 «בוט טכנאים» — WhatsApp: фото клиентов техникам: `routers/wa_relay.py`, `services/wa_relay/`, `tasks/wa_relay_tasks.py` (с 2026-10-09, `docs/WA_RELAY.md`)
- **С 2026-10-17:**
  - все файлы хранятся с содержимым, в том числе файлы открытого канала от обеих сторон (`wr_files.sender`) и отклонённые;
  - «ניקוי קבצים» до даты, счётчики отправленного, лимиты из Meta / вручную — общие с WhatsApp → Priority (`services/whatsapp/bot_stats.py`, `routers/bot_admin.py`);
  - напоминание «הערוץ פתוח» с кнопкой «סגירה» после 10 секунд тишины (`timers.open_prompt`).
- **Отдельный номер Meta.** Номер бота заявок использовать нельзя. Если номер в том же приложении Meta, включают «אותה אפליקציה»: общий webhook делится по `phone_number_id` (`MetaProvider.split_by_number`).
- **Сценарий.**
  1. Клиент получает меню услуг; сейчас услуга одна — «שליחת תמונות לטכנאי».
  2. Клиент выбирает техника кнопкой. У техника один канал за раз; если он занят, клиент получает «עסוק».
  3. Технику уходит «открыть канал?» с кнопками כן / לא. Если ответа нет, через 60 с уходит напоминание (клиенту — «מנסים ליצור קשר»), ещё через 60 с клиент получает «לא זמין».
  4. Клиент отправляет до 5 фото и нажимает «סיימתי». Всё уходит технику, дальше сообщения пересылаются в обе стороны.
  5. Через 10 минут тишины технику уходит «לסגור?»: «כן» закрывает канал, «לא» оставляет его открытым, без ответа он закрывается через 30 минут.
  6. Сообщение техника без канала не пересылается.
  7. Все тексты, слова, интервалы и переключатели лежат в `wr_settings.flow` (`flow_config.py`).
- **Номер техника** (`wr_technicians.phone`) используется только для отправки ему; плейсхолдера с ним нет.
- **Окно 24 часа Meta.** Запрос технику вне окна уходит одобренным шаблоном (`flow.templates`).
- **Обработка** идёт только в Celery: `wa_relay_process` / `wa_relay_tick` (каждые 5 с) под одной Redis-блокировкой `wr:lock`.
- **Симулятор:** клиенты `sim…`, техники — псевдонимы `simt…`.
- **Права:** `wa_relay.journal`, `wa_relay.settings`. Флаг модуля `wa_relay`. Миграция `o6q8s0u2w4y6`.
- **Тесты:** `tests/test_wa_relay.py`, `e2e/wa-relay.e2e.cjs`.

### 5.22 Межсетевые экраны клиентов — FortiGate: `routers/firewall.py`, `services/firewall/` (с 2026-10-10, `docs/FIREWALL.md`)
- **Несколько FortiGate в компании** (с 2026-10-14): основное подключение — `fw_sources` (как раньше), дополнительные — `fw_links` (свой токен, учётная запись SFTP, опции, `device_id`). «הוספת FortiGate» на вкладке не отключает остальные. Копия SFTP привязывается `sftp.pick_device` (hostname → устройство подключения → единственное → модель), между несколькими не угадывает.
- **Своё имя FortiGate и команды в окне «טוקן»** (2026-10-27): `fw_devices.alias` (миграция `t9v1x3z5b7d9`), `FwDevice.name` = alias → hostname → serial везде (экраны, письма, колокольчик, имя файла копии); `PUT /firewall/devices/{id}/alias`; `GET /firewall/commands` — команды `diagnose automation test cloudapps-daily` / `…-change` и блок удаления в окне «טוקן». См. `docs/FIREWALL.md`.
- **Несколько VDOM** (с 2026-10-14): блок с `config global`, туннели по каждому VDOM (метка «Current virtual domain»), `fw_devices.vdoms`, проверки безопасности по global и по каждому VDOM (`parse.split_vdoms`). Исправлен разбор состава HA в FortiOS 7.4. Подробно — `docs/FIREWALL.md`.
- **Схема:** FortiGate сам отправляет данные — Automation Stitch (по расписанию и по событиям) запускает команды чтения и передаёт их вывод через webhook на `POST /api/integrations/fortigate/push` (только исходящий HTTPS). Портал никогда не подключается к межсетевому экрану.
- **Подключение:** блок FortiOS для каждой компании генерирует портал (`cli.py`). Токен компании хранится только как SHA-256 и передаётся первой строкой тела.
- **Что видно:** модель, прошивка, HA, нагрузка, лицензии FortiGuard, VPN, интерфейсы, проверки безопасности конфигурации.
- **Резервные копии конфигурации:** только при изменении, gzip + Fernet, сравнение версий. Скачивание и сравнение — по праву `firewall.backups`, с записью в аудит.
- **Полная копия — по SFTP.** Тело webhook ограничено примерно 16 КБ, поэтому `execute backup config sftp` отправляет файл в приёмник `asyncssh` внутри API (`services/firewall/sftp.py`).
  - Слушает только когда включён и задан одобренный порт (`fw_settings`, миграция `r9t1v3x5z7b9`).
  - Для каждой компании — своя учётная запись с правом только на загрузку; блокировка IP после 10 неверных паролей.
  - Статус передаётся тремя частями.
  - Полное описание и включение — в `docs/FIREWALL.md`.
- **Уязвимости прошивки** (`psirt.py`): RSS Fortinet PSIRT (последние 50) + CSAF + CISA KEV → `fw_advisories`; для каждой версии — уязвимости, `upgrade_to` в ветке или переход на новую ветку (`migrate_to`). Вкладки «פגיעויות קושחה» у устройства и «פגיעויות FortiOS» в модуле.
- **Обновления прошивки** (`catalog.py`, с 2026-10-10): версии каждой модели из JSON Fortinet Upgrade Path Tool (`docs.fortinet.com/api/tools/upgrade-path`, не документирован) → `fw_firmware` раз в сутки; рекомендуемая версия (`catalog.advise`: ближайшая Mature без известных уязвимостей) и путь обновления со ссылками на release notes. Запасной источник — сам FortiGate: последняя часть ежедневного stitch (`diagnose test application forticldd 14`, `diagnose fdsm image-list` → `fw_devices.offered`, `parse.offered`). Вкладка «עדכוני קושחה», колонка в списке, оповещение `firmware_update`. Миграция `t2v4x6z8b0d2`.
- **Оповещения по почте** (`alerts.py`, настройки `fw_settings.alerts`): нет связи, лицензии, VPN, уязвимости, нет копии, перезагрузка, изменение конфигурации, серьёзные проверки; одно письмо на устройство через системный SMTP, дедупликация `fw_alert_log`. Celery `firewall_tick` каждые 600 с. Миграция `s1u3w5y7a9c1`. С 2026-10-22 «לא מדווח» в письме несёт причины (`alerts._why` → `diagnose.explain`, как окно портала) и ссылку «פתיחה בפורטל».
- **Права:** `firewall.view` / `firewall.backups` / `firewall.settings` / `portfolio.firewall`. Флаг модуля `firewall`. Миграция `q8s0u2w4y6a8`.
- **Токен на карточке и «почему не отчитывается»** (2026-10-22, просьба владельца). Кнопка «טוקן» на карточке каждого FortiGate: окно с подключением, началом токена и действиями; строк над карточками больше нет.
  - **Замена действующего токена** — только после красного предупреждения и «הבנתי».
  - **«לא מדווח»** открывает причины (`GET /firewall/devices/{id}/diagnosis`, `services/firewall/diagnose.py`).
  - **Отклонённые push** запоминаются в `fw_push_rejects` (миграция `m2o4q6s8u0w2`): без тела и токена, только первые 8 символов; не больше 10 в минуту с IP и 2000 строк, 30 дней. Ответ FortiGate прежний.
  - Подробно — `docs/FIREWALL.md`.
- **Тесты:** `tests/test_firewall.py`, `e2e/firewall.e2e.cjs`.

### 5.23 Диагностика портала «אבחון מערכת»: `routers/diagnostics.py`, `services/diagnostics.py` (с 2026-10-17, `docs/ADMIN_MODULE.md`)
- `/admin/diagnostics`, право `system.diagnostics` (чтение — сводка, запись — «בדיקה מלאה»; по умолчанию только Creator).
- Сводка (кеш 15 с): сервер из `/proc` / `statvfs` (CPU, RAM, swap, диски, inodes, процессы портала), службы из `systemctl show`, PostgreSQL (размер, подключения, кеш, миграции против head, долгие запросы, крупные таблицы), Redis / Celery (очередь, beat), копии, сертификат, входы за 24 ч; предупреждения `_warnings`.
- Полная проверка: одна за раз (Redis `diag:full`), с записью в аудит, таймаут у каждой проверки. Без Priority, Acronis и систем клиентов; SMTP — только подключение и EHLO. Задача Celery `diagnostics_echo`.

### 5.24 ScreenConnect — компьютеры клиентов, только чтение: `routers/screenconnect.py`, `services/screenconnect/` (с 2026-10-17, `docs/screenconnect/README.md`)
- **Источник.** ScreenConnect владельца (on-premise, `https://9119.co.il`, LAN 172.18.100.52, 26.6.6) через расширение RESTful API Manager.
  - `client.py` вызывает только четыре метода чтения (`READ_METHODS`); остальные (`CreateSession`, `SendCommandToSession`…) — `ReadOnlyViolation` до отправки.
  - Секрет `CTRLAuthHeader` — Fernet в `sc_settings.secret_enc`, наружу не отдаётся.
  - `connect_ip` — подключение по LAN-адресу с проверкой сертификата по имени (SNI). Без прокси из окружения.
  - Ошибка соединения называет причину; «בדיקת חיבור» при сбое показывает шаги DNS → TCP → TLS. IP в поле адреса не принимается (сертификат на имя).
  - На production подключено 2026-10-18.
- **Группа ↔ компания — один к одному** (2026-10-21): сменить — только после «ביטול השיוך» (409). Таблица машин — 25 / 50 / 100 строк на странице (бесплатная DataGrid не даёт больше 100).
- **Синхронизация** (Celery `screenconnect_tick` каждую минуту, Redis `sc:sync`):
  - полный список `SessionType = 'Access'` раз в `full_minutes` (60; 0 — только вручную, 2026-10-22);
  - изменения `LastEventTime > …` раз в `delta_minutes` (5; 0 — не читать);
  - только при «סנכרון אוטומטי»; «סנכרון עכשיו» — `screenconnect_sync_now`, кнопка в настройках и в шапке страницы модуля (с 2026-10-22, право `screenconnect.settings:write`);
  - машина помечается удалённой только после 2 полных списков без неё; список меньше половины прежнего ничего не помечает, пока не повторится того же размера.
- **`sc_machines`**: все поля машины — колонки плюс `data` с остальным, очищенным.
  - Никогда не хранятся скриншот, заметки, токен WOL, ключ агента, команды в очереди.
  - Состояние online / offline / never.
- **Группы.** Нормализованный CustomProperty1 привязывается к компании только человеком (`sc_group_links`); портал подсказывает по имени и slug.
  - Подгруппы — Site (CustomProperty2) и Tag (CustomProperty8): во вкладке компании — раскрывающиеся разделы, «ללא אתר» первым; машина с обоими значениями — в обоих разделах.
  - Привязка групп — только `screenconnect.settings` на странице модуля; `portfolio.screenconnect` — только чтение (миграция `f4h6j8l0n2p4`).
  - Таблицы: справа поиск и быстрые фильтры, слева «עמודות» / «ייצוא»; колонки по умолчанию — как решил владелец, остальные скрыты.
  - Подписи CP1–8 — как в нашем ScreenConnect (Company, Site, Department, Device Type…).
  - Названия групп со страницы Host через API не приходят — показываем имя привязанной компании.
- **Экраны.**
  - `/screenconnect`: все машины, фильтры, окно со всеми полями, «התחברות» — ссылка на Host самого ScreenConnect.
  - `/screenconnect/groups`.
  - «תיק לקוח» → «מחשבים» (`/portfolio/:id/computers`).
  - Настройки — в «מודולים ואינטגרציות».
- **Ссылка «פתיחה ב-ScreenConnect»** — шаблон в настройках (`link_template`, по умолчанию `/Host#Access/{host_group}//{session_id}`; поля session_id, host_group, company, site, tag, machine, name). Пункт в шапке — «Screen-Connect».
- **Права:** `screenconnect.view` / `screenconnect.settings` / `portfolio.screenconnect` (только чтение). Флаг модуля `screenconnect`. Миграции `e3g5i7k9m1o3`, `f4h6j8l0n2p4`, `g5i7k9m1o3q5`.
- **Тесты:** `tests/test_screenconnect.py` (поддельный ScreenConnect на обезличенных образцах `tests/fixtures/screenconnect_samples.json`), `e2e/screenconnect.e2e.cjs`.
- **Документация:** анализ `docs/screenconnect/PLAN.md`, разведка `DISCOVERY.md`, копии ConnectWise `vendor/`.

### 5.25 «נהלי עבודה» — процедуры работы с клиентом: `routers/work_procedures.py`, `components/WorkProcedures/` (с 2026-10-21, `docs/WORK_PROCEDURES.md`)
- **Вкладка** «תיק לקוח» между «בית» и «עובדים».
- **Три колонки справа налево (с 2026-10-22, красная справа):** קריטיים (красная) / חשובים (жёлтая) / נוספים (зелёная).
- **Процедура** открывается на тёмном фоне, как в галерее; стрелками можно листать все.
- **Редактор статей** с «בקשת אישור: לקרוא, להבין ולאשר», сроком и тестом — правила и компоненты «מאגר מידע פנימי»: правильные ответы не уходят к проходящему, письма идут через системный SMTP, напоминания общие с KMS.
- **Перетаскивание** внутри колонки и между колонками меняет уровень.
- **Колокольчик** — kind `procedures`.
- **Право** `portfolio.work_procedures` (none / read / write). Миграция `l1n3p5r7t9v1` выдала его с уровнем `portfolio.kb`.
- **«נהלי החברה» в базе знаний** удалены 2026-10-22 (§5.4).
- **Вкладка заметна, но не сильно** (2026-10-22): мягкий красноватый фон и значок `AssignmentTurnedIn` (`PortfolioPage`, `data-testid=tab-procedures`).

### 5.26 C-Data — лицензии Microsoft (живой аккаунт закупок): `routers/cdata.py`, `services/cdata/`, `tasks/cdata_tasks.py` (с 2026-10-22, `docs/cdata/README.md`)
- **Источник.** Наш аккаунт реселлера в C-Data Marketplace (T.A Compucenter, 87 клиентов, USD) через SimpleAPI (`…/SimpleAPIService.svc/rest/<Метод>`, POST JSON, сессия `GetSessionToken`). Разбор API — `docs/cdata/API_REPORT.md`.
- **Аккаунт живой:** покупки и изменения стоят денег. Поэтому:
  - `client.py`: непересекающиеся `READ_METHODS` / `WRITE_METHODS`; `read()` не отправляет запись (`WriteRefused`); `write()` только с `WriteGrant`, который создаёт `ops.execute`; в тестах `NETWORK_ALLOWED = False`.
  - Все 31 изменение — только `services/cdata/ops.py` (`POST /cdata/ops/{kind}/preview|execute`): предохранитель `cdata_settings.writes_enabled` (по умолчанию выкл., включает только Creator вводом «מאשר»), право операции (`cdata.orders` / `cdata.customers` / `cdata.admin`), причина, подтверждение (галочка или точное имя для необратимого), 30 изменений в час на пользователя (Redis, без Redis — отказ), строка `cdata_operations` до отправки, результат, обновление копии, аудит `CDATA_<KIND>`, письмо.
  - `sanitize.clean`: пароли, коды проверки, банковские данные не хранятся и не отдаются (карточки, журнал операций, ответы).
  - Пароль API — Fernet в `cdata_settings.password_enc`; `cdata_requests` — без тел, 30 дней.
- **Синхронизация** (Celery `cdata_tick` каждую минуту → части по своим интервалам, Redis `cdata:sync`; `cdata_sync_now`; только при `sync_enabled`):
  - клиенты и подписки (`customers_minutes` 60), счета / кредиты / заказы на кредите (`invoices_hours` 24, история `history_months` 12), цены / отчёты / роли (`catalog_hours` 168);
  - пропавшее помечается `removed_at`; список клиентов короче половины прежнего не помечает ничего, пока не повторится.
- **Копия:** `cdata_customers`, `cdata_subscriptions` (поля, сроки NCE, цены, очищенная карточка `data.raw`), `cdata_invoices`, `cdata_catalog`, `cdata_cache`.
- **Клиент C-Data ↔ компания** — один к одному (`cdata_links`), связывает человек; подсказки: tenant M365 → домен → имя (`links.py`).
- **Сверка с Microsoft 365** (`reconcile.py`): подписка C-Data находится среди подписок tenant'а по id (`commerceSubscriptionId`, который синхронизация M365 теперь хранит в `m365_subscriptions.commerce_id`, — на наших tenant'ах с `OcpSubscriptionId` не совпадает), иначе по продукту и дню покупки (`createdDateTime` = `BillingStartDate`), иначе по продукту и количеству; по SKU — куплено / в tenant'е / назначено / свободно / из других источников.
- **История изменений** (`changes.py`, `cdata_changes`, с 2026-10-23): каждое чтение (синхронизация и обновление после операции) сравнивает аккаунт с копией и пишет отличия.
  - Подписка: количество, состояние, конец срока / продление, действие в конце, тип оплаты, продукт, плановое окончание, настройки продления, поставка, цены (от полуцента).
  - Клиент: имя, ח.פ, домены, e-mail, город, состояние, кредитный лимит. Плюс новые / пропавшие / вернувшиеся.
  - Источник: `portal` (выполненная операция на этом аккаунте после прошлого чтения, `EXPLAINS`), `auto` (продление, цены, поставка, окончание непродлеваемой), `outside` (решение человека без операции портала).
  - `outside` — колокольчик, «סקירה» и письмо сразу после чтения (`alerts.send_new(kinds={"outside"})` из `cdata_tasks._run`), пока человек не отметит «נבדק» (`/changes/review`, аудит `CDATA_CHANGE_REVIEW`).
  - Первое чтение пустой копии ничего не пишет.
- **Состав лицензий** (`plans.py`, с 2026-10-23): публичный список Microsoft «Product names and service plan identifiers for licensing» (CSV с download.microsoft.com, вместе с частью «catalog», в тестах не скачивается) → `cdata_cache.ms_plans`; `GET /cdata/plans?name=&part=` (по part number, имени без «(NCE)» / «EEA», `ALIASES`, хвостам цены). Главные части на иврите — `plans.KEY`. Во фронтенде — `ProductTip` (`CdProductTip.tsx`) на каждом названии продукта.
- **Журнал действий** (`activity.py`, `cdata_activity`, с 2026-10-23): каждый запрос к `/api/cdata/*` пишет зависимость роутера `activity.track`: кто, IP, действие (`ROUTES` — подпись и вид), цель по имени, `request.state.cd_detail`, статус (отказы тоже), длительность. Не пишутся `SILENT`; экран того же человека — раз в минуту (`DEDUPE`). Системные шаги (синхронизация, письма, переключатель модуля в `routers/system.py`) — `record` / `record_system` от «מערכת». `GET /cdata/activity` (`cdata.settings`), хранение — `activity_days` (365), очистка в `cdata_alerts_daily`.
- **Неиспользуемые лицензии** (`reconcile.unused_all` — несколько запросов на все связанные компании с M365; `reduce_hint` — когда можно уменьшить): «סקירה», `GET /cdata/unused`, «חיסכון אפשרי» в «רישיונות», оповещение `unused`.
- **Оповещения** (`alerts.py`, из копии):
  - продление NCE (`renewal_days` 30 / 7; помесячные P1M — только с `renewal_monthly`), окно отмены, неудачная поставка, кредит ≥ `credit_percent`, конец защиты цены;
  - изменения «לא מהפורטל» (`outside_changes`), неиспользуемые лицензии (`unused_licences`);
  - колокольчик (по пункту на вид), ежедневное письмо в 05:00 UTC (`cdata_alerts_daily`, раз на пункт — `cdata_alert_log`).
- **Экраны** (`/cdata/*`, всё с подсказками при наведении):
  - «סקירה», «לקוחות» (связь, карточка клиента: детали, кредит, подписки, счета, живые пользователи и отделы), «מנויים» (таблица + окно подписки со всеми действиями), «רכישה» (мастер: клиент → продукт → форма C-Data, remote enums, `ValidateFields` → подтверждение), «חשבוניות» (+ Excel и Invoice Aggregation), «מחירון» (наши цены, маркетплейсы), «דוחות» (43 отчёта C-Data + Excel), «ניהול המשווק», «שינויים» (история изменений аккаунта, отметка «נבדק»), «יומן פעולות» («כל הפעולות במודול» — журнал действий; «שינויים שנשלחו ל-C-Data»); у каждого названия продукта — подсказка с составом; «קריאה בלבד» у Creator ведёт на «מתג בטיחות»;
  - «תיק לקוח» → «רישיונות» (`/portfolio/:id/licenses`, `portfolio.licenses`) — только чтение;
  - настройки — «מודולים ואינטגרציות» → C-Data: «חיבור, סנכרון והתראות», «מתג בטיחות», «יומן קריאות».
- **Права:** `cdata.view`, `cdata.orders`, `cdata.customers`, `cdata.admin`, `cdata.settings`, `portfolio.licenses`. Флаг модуля `cdata`. Миграции `q6s8u0w2y4a6`, `r7t9v1x3z5b7` (`cdata_changes`), `s8u0w2y4a6c8` (`cdata_activity`).
- **Тесты:** `tests/test_cdata.py` — только фейковый C-Data; таблицы `cdata_*` сервера тест откладывает и возвращает (`_stash` / `_restore`). UI — `e2e/cdata.e2e.cjs` (ничего не выполняет в C-Data, предохранитель не включает; 47 проверок).
- **dev (2026-10-22):** подключено только на чтение, `writes_enabled` выключен, автосинхронизация выключена; первая синхронизация — 87 клиентов, 236 подписок, ни одного метода записи. 2026-10-23: повторная синхронизация — 0 изменений «לא מהפורטל»; 17 шумовых изменений цены закупки (±0.0001) — отсюда порог `changes.CENT`.

### 5.27 «מרכז הידע» — база знаний по работе портала: `/help`, `frontend/src/help/`, `pages/HelpPortal.tsx` (с 2026-10-23, формат — `frontend/src/help/README.md`)
- **Просьба владельца:** полная база знаний обо всех разделах, функциях, настройках и нюансах — на иврите, структурированно, с удобным поиском; ссылка из портала открывает её в новом окне как отдельный портал.
- **Портал:** `/help/*` вне шапки / подвала портала (`App.tsx` → `HelpGate`), только для вошедших (`RequireAuth`). Своя верхняя полоса (поиск, «רק מה שזמין לי», «לפורטל»), дерево разделов, страницы: главная, раздел, статья (путь, «מי יכול להשתמש» по `/rbac/catalog` и правам читателя, «פתיחה בפורטל», печать, копирование ссылки, оглавление со слежением, предыдущая / следующая, похожие статьи), результаты поиска.
- **Кнопка «?» в шапке портала** (`Header.tsx`, `data-testid="help-link"`) → `/help?from=<адрес>` в новом окне → статья экрана (`content.contextArticle` по `routes` статей, самый точный шаблон побеждает), иначе главная.
- **Статьи** — Markdown в `src/help/articles/<раздел>/<slug>.md`, разделы — `src/help/categories.ts`; загружаются вместе с чанком помощи (`import.meta.glob`), рендер — `marked` 14.1.4 + DOMPurify (`content.renderArticle`: якоря заголовков, выноски `[!TIP|NOTE|IMPORTANT|WARNING]`, ссылки на статьи — внутри портала помощи, на экраны портала — в новой вкладке). Проверка: `node scripts/help-check.mjs` (шапка, разделы, H1, ссылки и якоря; `--partial` — пока статьи пишутся).
- **Поиск** (`src/help/search.ts`, в браузере): нормализация иврита (огласовки, кавычки, конечные буквы), совпадение по началу слова и после однобуквенной приставки (ו ה ב ל מ ש כ) с обеих сторон, синонимы, все слова запроса обязательны, вес: заголовок > теги > заголовок раздела > описание > текст; результат открывает нужный раздел и подсвечивает слова; «אולי התכוונתם» по словарю статей. Тест — `src/help/search.test.ts`.
- **Состояние (2026-10-24):** интерфейс готов; **написаны все 15 разделов — 108 статей** (`help-check.mjs` без `--partial`: 0 ошибок, все ссылки и якоря сходятся). E2E: `frontend/e2e/help.e2e.cjs` (13 проверок). Дальше — только поддержание в актуальном состоянии: каждое изменение экрана или поведения портала обновляет его статью (правило в `CLAUDE.md`).

### 5.28 «ספריית מסמכים» — библиотека документов (с 2026-10-27, `docs/DOCUMENTS.md`)
- Модуль `documents`: `routers/documents.py`, `services/documents.py`, `models/documents.py` (`doc_folders`, `doc_files`, миграция `u0w2y4a6c8e0`), `pages/DocumentsPage.tsx`, `components/Documents/*`. Дерево на `KbSidebar`, редактор — `RichTextEditor`; оригинал файла хранится в БД, текст — HTML статьи. В письма уходит оригинал (текст не правили) или PDF из текста; решение владельца — «всё в редакторе».
- Право `documents` (צפייה / עריכה), переключатель `ModuleSettings.documents`, карточка в хабе модулей.

### 5.29 Письма сотрудникам и шаблоны (с 2026-10-27, `docs/EMPLOYEE_MAIL.md`)
- `routers/employee_mail.py`, `services/employee_mail.py`, `models/employee_mail.py` (`employee_mail_templates`, `employee_mail_files`, миграция `v1x3z5b7d9f1`), `components/Employees/EmployeeMailDialog.tsx`. Поля `{name}`, `{mail}`, `{password}`… подставляются из данных каждого сотрудника; вложения из «ספריית מסמכים» и с компьютера; предпросмотр (пароль замаскирован) и отправка через системный SMTP; история сотрудника (действие `mail`) и аудит `EMPLOYEE_MAIL_SEND` без пароля.
- Права `portfolio.employee_mail`, `portfolio.employee_mail_templates`; `{password}` требует `portfolio.employee_passwords`:read. Есть шаблон «מייל קבלת פנים — פרטי כניסה לאתר השירות».

### 5.30 Телефония: АТС Asterisk / FreePBX (`routers/telephony.py`, `services/pbx/`, `docs/asterisc/`; этапы 1–5 — 2026-11-08, в `main` с v2.30.0)
- **Решение владельца 2026-11-08:** план `docs/asterisc/INTEGRATION_PLAN.md` одобрен. Правило «портал не настраивает АТС» сужено: портал управляет **только провижинингом** через helper `pbx-portal-helper` на АТС (SSH, фиксированный набор операций, контракт — `INTEGRATION_PLAN.md` §6 и `HELPER_REQUEST.md`); маршруты, транки, диалплан и FreePBX не трогает; звонки — только чтение (AMI через SSH-туннель, этап 6). Ссылка Linphone = пароль SIP: не логируется, не хранится, не попадает в аудит/письма/URL.
- **Этап 1 (реализован, только чтение):** модуль `telephony` (**выключен по умолчанию**: `OFF_BY_DEFAULT` в `core/permissions.py`, отсутствие переключателя = выключено), таблица `pbx_settings` (одна строка: адрес, порт, пользователь, **закреплённый публичный ключ хоста** — без доверия при первом подключении, **ключ SSH портала** ed25519 — приватный Fernet, не возвращается), `users.pbx_extension` (уникальный; цифры ASCII 2–6). Миграция `r5t7v9x1z3b5`.
- **`services/pbx/`:** `contract.py` (операции, коды ошибок, `PbxError`), `keys.py` (генерация ключа, отпечатки), `transport.py` (`SshTransport` на asyncssh: ключ хоста сверяется до аутентификации, ответ ≤ 1 МБ, таймауты), `client.py` (`PbxClient`: только операции контракта, замок «один вызов за раз», проверка `helper_version`/`contract`, текст ошибки helper'а не показывается), `demo.py` («מצב הדגמה» — выдуманные ответы для dev/обучения, помечено в интерфейсе), `store.py`.
- **API `/telephony`:** `settings` (GET/PUT), `settings/keypair`, `settings/check` (использует только **сохранённые** настройки — ключ портала не отправляется на адрес из формы), `status` (кэш 10 с), `extensions`, `users` и `users/{id}/extension`, `search?q=` («חיפוש לפי טלפון»: любой формат, префильтр по последним 7 цифрам, точное сравнение `phone_keys`, нужен ещё `portfolio.employees`). Права: `telephony.view`, `telephony.settings`.
- **Интерфейс:** страница `/telephony` (вкладки «מצב המרכזייה», «שיוך מספרים», «חיפוש לפי טלפון»), карточка в «מודולים ואינטגרציות» (создание ключа, host key, проверка), пункт меню «טלפוניה»; справка `help/articles/telephony/`. Тесты: `test_telephony.py` (настоящий SSH к in-process asyncssh-серверу: закрепление ключа хоста, отказ чужому ключу, большие/битые ответы), e2e `frontend/e2e/telephony.e2e.cjs`.
- **Этап 2 (реализован 2026-11-08):** таблицы `pbx_phones` (MAC → номер, портал = источник правды) и `pbx_template_versions`; API `/telephony/phones` (список + вид АТС: `last_fetch`, регистрации, расхождение, «טלפונים חדשים»), `phones` POST/PUT/DELETE, `phones/import`, `phones/sync` (`to_pbx`/`from_pbx`), `phones/assign`, `/unknown`, `/template` (GET, `preview`, PUT, `versions/{id}`, `restore`). Правило записи: сначала `phones.put` полным списком на АТС, коммит в БД только после успеха; при `skipped` нужного MAC — откат и возврат старого списка. Защиты helper'а (`empty_list`, `too_many_removed`, лимиты) повторяет `demo.FakeHelper`. Права `telephony.phones`, `telephony.assign` (только запись), `telephony.template`. Миграция `s6u8w0y2a4c6`. Предпросмотр шаблона (`services/pbx/template.py`) повторяет правило helper'а, показывает только имена отброшенных ключей; XML разбирается через `defusedxml`, ≤ 256 КБ.
- **Этап 6 (часть, 2026-11-08): звонки без AMI** — `services/pbx/calls.py` (`number_key`, `find_people`, `match`, `ingest` — единственное место записи звонка, `rematch`, `purge`), таблицы `pbx_calls` / `pbx_numbers`, `users.pbx_popup_mode`; API `GET /telephony/calls`, `…/calls/{id}/callback`, `GET/POST/DELETE /telephony/numbers`, `GET /telephony/live`, `PUT /telephony/me/popup`, `POST /telephony/calls/simulate` (+ `/{id}/simulate`, только в демо); права `telephony.calls_own` / `telephony.calls_all`. Фронтенд: `TpCalls.tsx`, `CallWatcher.tsx` (опрос 3 с, Web Locks, открытие вкладки при ответе). Миграция `v9x1z3b5d7f9`. **Слушатель AMI не сделан** — ждёт `portalami` + включения `portal_ro` + записей реальных событий (см. `HELPER_REQUEST.md` §6).
- **Этап 7 (часть, 2026-11-09):** пропущенные в колокольчике и статистика — `services/pbx/stats.py` (`summarize`, чистая функция), `calls.missed_cond()` (единое «пропущенное»: без Шидурита), `GET /telephony/stats`, вкладка `TpStats.tsx`, уведомление `tpmissed` в `services/notifications.py`. **Идея F (месячный отчёт по компаниям + CSV) сделана 2026-11-09, ждёт релиза.** **SSE вместо опроса и автогенерация BLF сделаны 2026-11-09 (ждут релиза).** Богатая карточка (N) и заявка из звонка (E) — не будут делаться (решение владельца); **заявка из звонка (E) — владелец решил не делать (2026-11-09)**.
- **Слушатель AMI (2026-11-09, этап 6 завершён):** `services/pbx/ami_calls.py` (сборка звонков из событий, чистая), `ami.py` (разбор кадров, логин, `listen`, туннель `portalami`, статус в Redis `pbx:ami:status`), `ami_service.py` (служба `servicedesk-pbx`), `routers/telephony_ami.py` (`GET/PUT /telephony/ami`, `POST /telephony/ami/keypair`), `TpAmi.tsx`, `scripts/install_pbx_service.sh`; миграция `w0y2a4c6e8g0`; фикстуры `backend/tests/fixtures/pbx_ami/`. Не записано агентом АТС и потому не проверено на живых событиях: ночной режим, исходящий через Bezeq_JLM, несколько устройств на номере, шаг секретаря, настоящий «занято», настоящий экстренный.
- **Зеркальный иврит (2026-11-09):** владелец перевёл M7 на иврит, зеркальные подписи в `common.xml` больше не нужны: `template.unmirror()` + `POST /telephony/template/unmirror` + кнопка в `TpTemplate.tsx` (предпросмотр и сохранение — обычным путём).
- **Этап 5 (реализован 2026-11-08, часть): монитор** — `services/pbx/monitor.py` (`normalize`, `window_start`, `alerts` — чистые функции; `record` пишет `pbx_ext_state`), `tasks/pbx_tasks._monitor` (beat 300 с: один `status`, только реальное подключение и включённый монитор), `pbx_settings.monitor` (enabled / minutes / start / end / days / ignore), `check_fails`. API `GET/PUT /telephony/monitor`; `GET /phones` добавляет `last_registered_at`/`unregistered_since`. Колокольчик (`tpoff:<ext>:<дата>`, `tpdown`) и статус модуля. Миграция `u8w0y2a4c6e8`. **Сторона портала сделана 2026-11-09 (владелец одобрил): `ext.rotate_secret`, единый пароль админа M7** (`routers/telephony_admin.py`, `TpSecrets.tsx`, миграция `x1z3b5d7f9h1`); ждёт реализации операций в helper'е на АТС (`docs/asterisc/PROMPT_PBX_AGENT_ROTATE_ADMIN.md`) и релиза.
- **Этап 4 (реализован 2026-11-08): продление сертификата АТС** — `services/pbx/cert.py` (`renew`: `cert.status` → `cert.csr` → проверка имени в CSR → `certbot certonly --csr` DNS-01 с токеном Cloudflare портала `remote_access.cf_token_enc` → `cert.install` → проверка :8443 с проверкой цепочки и имени), `tasks/pbx_tasks.py` (`pbx_cert_renew` вручную, `pbx_cert_daily` 04:40 UTC), Redis-замок `pbx:cert:lock`; `pbx_settings`: `cert_auto` (включается только после ручного успеха — `cert_manual_ok_at`), `cert_email`, `cert_last`. API `GET /telephony/cert`, `POST /telephony/cert/renew`, `PUT /telephony/cert/settings`. Колокольчик и статус модуля читают срок из `last_status`, который обновляет ежедневная задача. Миграция `t7v9x1z3b5d7`. «QR לנייד» — также в профиле и карточке пользователя (`TpQr.tsx`, `pbx_extension` в `/auth/me`).
- **Этап 3 (реализован 2026-11-08): QR Linphone.** `GET /telephony/provision` (мой номер, устройства, список номеров для `provision_any`), `POST /telephony/provision/qr {ext}` → `image/png`, `no-store`; права `telephony.provision_own` / `telephony.provision_any` (только запись). Ссылка не хранится и не логируется (аудит `PBX_LINPHONE_QR`: ext, own); лимит 5/ч на пользователя (`services/pbx/qr.py`, Redis, fail-closed); пункт колокольчика `kind: telephony` из аудита за 24 ч. Фронтенд: `components/Telephony/TpApp.tsx` (картинка скрывается через 5 минут).
- **Helper на АТС готов (2026-11-08)** — `docs/asterisc/PBX_REPORT_2026-11-08.md`, фикстуры `helper-fixtures/` (тесты портала идут на них: `backend/tests/fixtures/pbx_helper/`). Осталось: ключ портала в `authorized_keys` (вставляет агент АТС), закрепить ключ хоста в настройках, read-only проверка с production. Дальше по плану: 6–7 (звонки). Разворот иврита (2.31.1) и автогенерация кнопок BLF + SSE (2026-11-09) сделаны; SSE за nginx работает без правок конфигурации (заголовок `X-Accel-Buffering: no`, heartbeat 15 с < proxy_read_timeout).
- АТС 176.88.15.10 (Asterisk 22 / FreePBX 17, внутренние 200–208 после перенумерации 03.11, два транка Bezeq) — внешняя система; отчёты агента АТС (`PBX_REPORT_2026-11-02.md`, `PBX_REPORT_2026-11-07.md`) и анализ (`INTEGRATION_ANALYSIS.md`) лежат в `docs/asterisc/`.

### 5.31 Аудит безопасности 2026-11-06 и защитные хелперы
- Полный отчёт: `docs/SECURITY_AUDIT_2026-11-06.md` (находки, что исправлено, что осталось, что аудит не покрыл). Правила, которые теперь действуют в коде:
  - «Проверить соединение» с адресом из формы не использует сохранённый секрет для другого адреса: `core/secret_guard.py` (`same_target`, `secret_for_test`).
  - Всё, что уходит в CSV/XLSX из внешних данных, идёт через `utils/spreadsheet.py` (`safe_row`).
  - Сетевые проверки доменов — только после `domain_intel/netguard.ensure_public`.
  - Ссылки в письмах — только из настроенного адреса портала, не из `Origin`/`Host`.
  - Загрузки — `utils/disk_guard.ensure_free_space`; квота KMS на пользователя.
  - Вебхуки с подписью — без секрета отказ.
- Остаток аудита (2026-11-07): сессия — httpOnly-cookie + CSRF-заголовок (§4); CSP: API `default-src 'none'`, SPA — `script-src 'self'` в шаблоне nginx (`SPA_CSP` в `scripts/tls/servicedesk-nginx`, helper v4 — после деплоя `install_tls_helper.sh`); публичные push-эндпоинты читают тело только после проверки токена (`utils/push_body.py`) и ограничены по IP; SFTP-приёмник — лимиты соединений/загрузок, чистка `_fails`; импорт — `MAX_PDF_PAGES` 300, OCR ≤ 40 страниц / 10 минут, ≤ 2 импорта одновременно (`kb_import._import_slots`); Mail2Priority — автоответ только контакту из Priority и `autoreply_daily_limit` (по умолчанию 3/сутки на получателя, Redis `m2p:autoreply:*`, 0 = без лимита), полные письма по 10 (`BODY_CHUNK`); Priority — ручной refresh копии клиентов не чаще `customers.refresh_min_minutes` (10, 0 = выкл.).

## 6. Frontend

### Каркас
- Провайдеры в `frontend/src/App.tsx`: CacheProvider(RTL) → ThemeProvider → Snackbar → BrowserRouter → AuthProvider → SettingsProvider.
- `document.dir='rtl'`. Тема «cloudapps Cloud Professional», только светлая, шрифты Rubik и Heebo.
- «תיק לקוח» (`pages/PortfolioPage.tsx`, 2026-10-19): на всех вкладках, и на «בית» тоже, — имя клиента (и материнской компании) слева от вкладок; булавка у списка компаний держит его открытым (`localStorage` `portfolio.sidebar.pinned`).
- Вход возвращает туда, куда шли: `RequireAuth` кладёт путь с query в `sessionStorage` `login.return`, `AuthContext.login` переходит туда (только относительный путь портала) — переживает Duo / Cloudflare. Возврат согласия M365 — на страницу, где подключение начато (`m365.consent.back`); неудачная проверка показывается на `/m365/consent`; ответ Microsoft на другом адресе `/m365/*` перенаправляется туда; `redirect_base` — только адрес портала, `/m365/consent` не удваивается.
- Шапка (`components/Header.tsx`):
  - UI-правило (2026-10-30, проверка Hallmark `sloplint --scope app`): в тексте и иконках — без эмодзи (иконки MUI), в CSS — без `transition: all`; эмодзи допустимы только в данных лога Mail2Priority (по ним идёт раскраска). Навык Hallmark стоит в `~/.claude/skills/hallmark`, портал не переделывается им целиком.
  - на телефоне — меню ☰;
  - «ספריית מסמכים» — не в полосе, а в **меню пользователя** (с 2026-10-27), только при праве `documents`;
  - на компьютере кнопки, которые не помещаются (узкий экран, поиск на «תיק לקוח»), уходят в «עוד ▾» (с 2026-10-18; раньше наезжали друг на друга). Ширины меряются по скрытой копии ряда, пересчёт — `ResizeObserver`.
- API: `frontend/src/api/client.ts`, axios с baseURL `/api`, около 100 функций. Для прямых вызовов используется `apiClient` из того же файла; голый `axios` с `/api/...` применять нельзя, он не передаёт токен.

### Маршруты
| Путь | Страница | Защита |
|---|---|---|
| `/login` | LoginPage (на английском) | публичный |
| `/`, `/new-ticket` | TicketSubmissionPage | RequireAuth |
| `/admin`, `/admin/:section` | AdminPage «ניהול»: overview, companies, mail, modules, backup, ssl, security, remote (`docs/ADMIN_MODULE.md`, `docs/REMOTE_ACCESS.md`) | RequireAuth `MANAGEMENT_KEYS`, разделы по правам; ssl, security, remote — Creator |
| `/companies`, `/global-smtp`, `/companies/:id/smtp`, `/ssl` | перенаправления на `/admin/companies`, `/admin/mail`, `/admin/ssl` | — |
| `/companies/:id/form` | FormBuilderPage | RequireAuth |
| `/companies/:id/employees` | EmployeesPage (с 2026-10-01 сама загружает компанию по id) | RequireAuth |
| `/users` | UsersPage + RbacManagementModal + AuditLogModal | RequireAuth |
| `/portfolio[/:id/{home,employees,kb,topology,diagram,acronis,m365,domains,firewall,ad,computers}]` | PortfolioPage (сайдбар-дерево компаний, вкладки) | RequireAuth, гейтинг вкладок внутри |
| `/domains` | DomainsPage (список) | RequireAuth |
| `/domains/:id` | DomainDetailPage (отчёт по домену, вкладки) | RequireAuth |
| `/feedback` | FeedbackPage (отчёты и предложения) | RequireAuth superuser |
| `/mail2priority`, `/mail2priority/contacts`, `/mail2priority/settings` | Mail2PriorityPage: панель и журнал, импорт контактов, настройки (вкладки по правам) | RequireAuth `mail2priority` + флаг модуля |
| `/whatsapp`, `/whatsapp/simulator`, `/whatsapp/settings` | WhatsAppPage: обращения и журнал, симулятор, настройки (§5.16) | RequireAuth `whatsapp` + флаг модуля |
| `/wa-relay`, `/wa-relay/simulator` | WaRelayPage «בוט טכנאים»: каналы и журнал, симулятор клиент + техник; настройки — в хабе модулей (§5.21) | RequireAuth `wa_relay` + флаг модуля |
| `/m365`, `/m365/companies[/:id]`, `/m365/users`, `/m365/licenses`, `/m365/security`, `/m365/events`, `/m365/devices`, `/m365/reports`, `/m365/alerts`, `/m365/settings`, `/m365/consent` | M365Page: обзор, компании (подключение), пользователи, лицензии, безопасность, события безопасности, устройства, отчёты, оповещения на e-mail, настройки; M365ConsentPage — возврат от Microsoft (§5.18) | RequireAuth `m365` + флаг модуля (consent — `m365.settings:write`) |
| `/acronis`, `/acronis/customers[/:uuid]`, `/acronis/devices`, `/acronis/alerts`, `/acronis/reports`, `/acronis/billing`, `/acronis/settings`, `/acronis/explorer` | AcronisPage: обзор, клиенты, устройства, алерты, отчёты, подключение и синхронизация, проводник API (Creator) (§5.17) | RequireAuth `acronis` + флаг модуля, вкладки по правам |
| `/screenconnect`, `/screenconnect/groups` | ScreenConnectPage: все компьютеры клиентов из ScreenConnect, группы ↔ компании; настройки — в хабе модулей (§5.24) | RequireAuth `screenconnect.view` / `screenconnect.settings` + флаг модуля |
| `/login/duo-callback` | DuoCallbackPage (возврат из Duo: завершение входа или включения 2FA) | публичный |
| `/internal-kms` | InternalKmsPage → KmsLayout | RequireAuth + флаг модуля |

Ширина страниц (с 2026-09-30): корень страницы — `<Box sx={{ p: { xs: 1.5, md: 3 } }}>` на всю ширину. У страниц доменов, Mail2Priority, SSL и «דיווחים והצעות» больше нет своих `maxWidth` 1300–1600 px, у «משתמשים» появился тот же отступ.

Страницы в `App.tsx` загружаются лениво (`React.lazy` + `Suspense`, с 2026-10-01): основной бандл 690 КБ вместо 3,6 МБ.

Header показывает пункты меню по правам и флагам модулей. GlobalSearch (поиск по KB) виден только на `/portfolio*`. С 2026-09-30 на ширине телефона (< md) пункты меню уходят в кнопку ☰ (Drawer), GlobalSearch — отдельной строкой под шапкой, у пользователя только иконка. Раньше ряд кнопок был шире экрана, и все страницы сдвигались вбок.

### Отображение и редактирование статей (KB и KMS)
**Редактор: TipTap 3** (`src/components/RichTextEditor/`), общий для KB и KMS. Quill удалён 2026-09-26; причины и PoC миграции описаны в `docs/EDITOR_EVALUATION.md`.
- **`RichTextEditor.tsx`** — неуправляемый компонент. `value` используется как начальный HTML, поэтому для сброса компонент перемонтируется через `key`.
  - `onChange(html)` получает пустую строку для пустого документа.
  - Методы через ref: `insertLink(href, title)` для вики-ссылок из диалога поиска статей и `focus()`.
  - В dev-сборке экземпляр доступен как `window.__kbEditor` (нужен e2e).
- **`EditorToolbar.tsx`** — панель на иврите:
  - отмена и повтор, тип блока (текст, H1–H4);
  - жирный, курсив, подчёркнутый, зачёркнутый, код, надстрочный и подстрочный, цвет и выделение, очистка;
  - выравнивание, направление RTL / LTR / авто;
  - списки (маркированный, нумерованный, чек-лист), отступы;
  - цитата, callout (info / warning / success / danger), блок кода, разделитель;
  - ссылка, вики-ссылка, картинка, таблица, HTML-блок.
  Контекстные строки: для таблицы (строки и колонки, объединение ячеек, строка заголовка, удаление) и для блока кода (язык).
- **`extensions.ts`:**
  - StarterKit (включая Link и Underline), CodeBlockLowlight, TableKit (`resizable`), TextAlign, Image (`allowBase64` + resize), TextStyleKit, Highlight, Sub/Sup, TaskList/TaskItem, Placeholder.
  - **`TextDirection`** — направление блока по доле иврита (≥30%). В редакторе это декорации, в HTML они не сохраняются. Явное направление с панели сохраняется как `dir`. Пункты списков и ячейки наследуют направление от списка или таблицы, как в режиме просмотра.
  - **`Callout`** — `div.kb-callout[data-variant]`.
  - **`HtmlBlock`** — atom `div.kb-html-block` с NodeView `HtmlBlockView.tsx`: превью, редактирование, удаление, двойной клик открывает `HtmlBlockDialog`.
  - **`ImageUpload`** — вставка и перетаскивание файлов картинок загружают их через `/api/upload`. Вставка HTML из буфера идёт как HTML, base64 выносится в файлы на backend.
  - **`PasteCleanup`** — чистит вставку из Word: комментарии, `o:p`, `Mso*`, `mso-*`.
  - **`DocumentNavigation`** — Ctrl+Home и Ctrl+End.
  - **`insertImage`** — после вставки ставит курсор за картинкой; вставка поверх выделенного узла идёт после него.
- **`src/utils/lowlight.ts`** — языки подсветки (PowerShell, CMD, Bash, SQL, JSON, XML, YAML, INI, Python, JS), общие для редактора и просмотра.
- **`src/utils/articleHtml.ts`:**
  - `sanitizeArticleHtml` — DOMPurify;
  - `normalizeNbsp`;
  - `blockDirection`;
  - `prepareHtmlForEditor` — перед загрузкой в TipTap конвертирует разметку Quill (`ql-align-*` → `text-align`, `ql-direction-rtl` → `dir`, `ql-code-block-container` → `pre>code`, better-table → обычная таблица, `ol>li[data-list=bullet]` → `ul`). То, чего нет в схеме TipTap (стилизованные `div`, `details`, `figure`, вложенные таблицы), заворачивается в HTML-блоки;
  - `renderArticleHtml` — режим просмотра: направление по блокам (абзацы внутри `li/td/th` наследуют), подсветка кода lowlight → `hljs-*`, кнопка копирования, прокрутка таблиц, `target=_blank` у внешних ссылок.
- **`SmartArticleRenderer`** использует `renderArticleHtml`, копирование и лайтбокс работают через делегирование событий.
- **Стили:**
  - `src/styles/article.css` — контент статьи (просмотр и редактор с одинаковой типографикой): callout, чек-листы (в просмотре флажок рисуется по `data-checked`, `<input>` не сохраняется), токены подсветки, таблицы, классы старого Quill для нетронутых статей;
  - `src/components/RichTextEditor/editor.css` — оболочка редактора: панель, выделение ячеек, ручки ресайза, NodeView HTML-блока.
- **Импорт в UI:**
  - принимает `.docx,.doc,.odt,.rtf,.pdf,.txt,.md,.html,.htm,.xlsx,.xls,.ods,.csv`;
  - `api.importArticle(companyId, file, folderId?)` отправляет и старую подсказку `format` для совместимости со старым API;
  - показывает `warnings` и текст ошибки.

### Крупные фичи UI
- **KnowledgeBasePage** (около 1300 строк): редактор `RichTextEditor`, вики-ссылки с hover-превью, теги, связанные статьи, оглавление, вложения, версии с diff-viewer, импорт, экспорт, ZIP.
  - **Боковая панель** с 2026-09-30 вынесена в `components/KnowledgeBase/` (`KbSidebar.tsx`; логика дерева в `kbTree.ts` с юнит-тестами; `KbMoveDialog.tsx`; вид папок — `FolderTile.tsx` + палитра `folderColors.ts`). Панель общая для базы знаний компании и внутренней KMS: данные и API передаются через props `search`, `articleLink`, `onReorder`, `moreItems`, `onSetFolderColor`. Анализ и полный список возможностей — `docs/KB_SIDEBAR_UX.md`.
  - Папки — цветные плитки со скруглёнными углами (цвет выбирается в меню папки), счётчик — пилюля, направляющие вложенности цвета папки. Меню — скруглённые, с тенью.
  - Дерево: счётчики статей у папок, раскрытые папки запоминаются (`localStorage`, `kb.expanded.<company>`), открытая статья раскрывает путь к себе.
  - Действия: меню ⋮ или правый клик на каждом элементе; перетаскивание перед, после или внутрь папки с индикатором.
  - Закреплённые — ярлыки сверху. Поиск по заголовкам, тегам, папкам и содержимому (`/search`), с путём и подсветкой совпадений.
  - Клавиатура по WAI-ARIA tree (RTL).
  - Ширина панели меняется и запоминается (`kb.sidebar.width`), панель можно скрыть (`kb.sidebar.hidden`); на мобильном — Drawer.
  - Проверки: `e2e/kb-sidebar.e2e.cjs`, `tests/test_kb_tree.py`.
- **TopologyMap** (930 строк): React Flow + dagre, логический вид и вид диаграммы, bulk-редактирование, экспорт в PNG.
- **Диаграммы**: встроенный draw.io, см. §5.12. Прежний редактор на React Flow (InfraDiagramEditor, ShapeLibrary, PropertiesPanel, zustand) удалён 2026-09-26; React Flow и dagre остаются для TopologyMap.
- **Internal KMS**: `components/InternalKms/*`.
- **NotesBoard** (§5.2): на иврите; потеря правок при быстрой смене полей исправлена 2026-10-05.

### Качество
- `strict: false`. Около 168 `any`, из них в `client.ts` не типизированы диаграммы и KMS.
- **Тесты фронтенда:**
  - `npm test` запускает vitest: `utils/rtlDetection.test.ts` и `utils/articleHtml.test.ts` (happy-dom; конвертация Quill, HTML-блоки, направление, подсветка, санитизация).
  - **e2e редактора:** `frontend/e2e/editor.e2e.cjs`, 43 проверки в настоящем Chrome. Покрывает старый контент, ввод на иврите и английском, направления, списки, callout, код, чек-лист, таблицу, вставку из Word, загрузку картинки, HTML-блок, сохранение, повторное открытие и режим просмотра. Статью создаёт и удаляет сам. Запуск:
    ```
    API_TARGET=http://127.0.0.1:8000 PORT=3010 npm run dev
    E2E_TOKEN=<JWT> E2E_COMPANY=<uuid> node e2e/editor.e2e.cjs
    ```
    JWT можно выпустить так: `venv/bin/python -c "from app.core.security import create_access_token; print(create_access_token({'sub':'<user>'}))"` с загруженным `.env`.
- ⚠ Мобильная ширина (390px): страница портфеля переполняется по горизонтали (`scrollWidth` 1122px из-за контейнера `PortfolioPage` шириной 806px). Проблема существовала и до изменений KB.
- Смешение языков в строках: кириллица внутри иврита в `AuditLogModal.tsx:49`, `BackupRestoreDialog.tsx:168`, `EmployeesPage.tsx:150`.
- Вместо MUI-диалогов местами используются `alert/confirm/prompt`.
- Версия фронтенда — константа `APP_VERSION` в `frontend/src/version.ts`: её показывает футер и отправляют отчёты обратной связи.
- Мёртвый код: `handleExportSvg`, 7 неиспользуемых API-функций.

---

## 7. RMM-подсистема (удалена)

Удалена 2026-09-26 по решению владельца: была небезопасна (удалённый shell от SYSTEM без авторизации, приватный ключ CA в git) и недоделана (OTA и установка патчей не работали).

Что удалено:
- каталог `rmm_agent/`;
- backend: `routers/rmm.py`, `routers/rmm_ws.py`, `models/rmm.py`, `utils/rmm_tokens.py`, `utils/mtls_ca.py`, `app/rmm_ca/`, `app/static/rmm_template/`, mount `/rmm-bin`, WebSocket `/api/ws/*`;
- frontend: `components/Rmm/`, вкладка и роут `/portfolio/:id/rmm`, чекбокс в ModuleManagementModal, узел в RBAC-модалке, API-функции, зависимости `xterm` и `xterm-addon-fit`;
- БД: миграция `e9e815634f18` удаляет `rmm_devices` и `rmm_system_metrics` и убирает ключ `rmm` из `system_settings.module_settings` и `user_groups.permissions`. Downgrade пересоздаёт только пустые таблицы.

Бэкап БД до удаления: `backend/data/backups/pre_rmm_removal_20260926_074932.dump`.

⚠ `ca.key` остаётся в истории git. Переписывать историю не стали. Ключ больше ничем не используется, но уже установленные агенты (одно устройство в БД) доверяют этому CA: их нужно удалить с машин вручную (задачи планировщика `RMMAgentService*`, папка `C:\Program Files\RMM_Agent`).

---

## 8. Фоновые задачи (Celery)

`backend/app/celery_app.py` объявляет:
| Задача | Расписание |
|---|---|
| `check_auto_backup` | каждый час |
| `auto_cleanup_audit_logs` (180 дней) | 00:00 UTC |
| `purge_deleted_kms_articles` (30 дней) | 03:00 UTC |

Плюс `check-domains-every-5-hours` → `check_all_domains_periodic`, `crontab(minute=0, hour='*/5')` (быстрая проверка доменов), и `scan-domains-daily` → `scan_all_domains_periodic`, 01:30 UTC (полная проверка всех доменов по очереди). `release-mail-tick` → `release_mail_tick` каждые 15 минут: письмо «что нового» один раз на развёрнутую версию (§5.8a). `domain-digest-tick` → `domain_digest_tick` каждые 10 минут: ежедневная сводка «מעקב דומיינים», когда наступил её час (§5.7). Задача `scan_domain` (одна полная проверка) ставится из API через `domain_tasks.queue_scan` — задачи привязаны к `celery_app` (брокер Redis), а не через `shared_task` к приложению по умолчанию.

- Расписание задаётся **только** в `celery_app.py`. Раньше `worker.py` перезаписывал `beat_schedule`, и автобэкап, очистка аудита и корзины KMS не запускались ни разу; исправлено 2026-09-26.
- Sync-задачи вызывают async-код через `app.tasks.async_runner.run_async`: один event loop на процесс, совместимый с общим asyncpg-пулом. `asyncio.run` в задачах не использовать.
- Запуск: `celery -A app.celery_app worker|beat`.
- Тикеты шлют почту через FastAPI BackgroundTasks, не через Celery.
- `mail2priority-tick` → `mail2priority_tick`, каждые 10 с (`expires` 10 с): проход по ящику Mail2Priority, только когда прошёл интервал из настроек (§5.15). `mail2priority_run` — проход сразу (кнопка «הפעל כעת», «נסה שוב», выбор клиента), ставится из API через `mail2priority_tasks.queue_run`.
- `whatsapp-tick` → `whatsapp_tick`, каждые 5 с: опрос Green-API (`receive_mode=polling`), закрытие неактивных обращений, «зависшие» submit → review, просроченные таймеры напоминания / «את/ה כאן?» (§5.16). `whatsapp_process(phone)` ставится из webhook и симулятора, `whatsapp_retry(id)` — кнопкой на портале.
- `wa-relay-tick` → `wa_relay_tick`, каждые 5 с: если есть необработанные сообщения или активные обращения «בוט טכנאים» — `RelayEngine.process_all` (сообщения по порядку, затем таймеры) под `wr:lock`. `wa_relay_process` ставится из webhook и симулятора, `wa_relay_close(id)` — из портала (§5.21).
- `firewall-tick` → `firewall_tick` каждые 600 с (`expires` 300): обновление PSIRT раз в 12 часов и каталога версий FortiOS раз в 24 часа / при новой модели (если есть устройства), затем оповещения о FortiGate (§5.22). Redis-блокировка.
- `priority-sync-tick` → `priority_sync_tick` каждые 5 минут: сначала удаления, у которых наступил срок, затем компании, у которых подошёл интервал (при включённой синхронизации). Ручной запуск — `priority_sync_run`. Redis-блокировка `priority_sync:run`.
- `acronis_fetch_reports` (без расписания): отчёты Acronis за прошлые месяцы по кнопке «טעינה מ-Acronis», одно задание за раз (Redis-блокировка). С 2026-11-02: автозагрузка `acronis_auto_fetch` (час 05:00 Израиля, по подключениям с `options.auto_fetch`, `billing.auto_period`), «דוח שימוש» только из импортированных заданий (`billing.synced_cond`), нет данных — `missing` и «סנכרון עכשיו»; неготовый отчёт не ошибка — задача перезапускается каждые 5 мин до 4 ч (`FETCH_MAX_WAIT_H`), запрашивается только закрытый день Acronis (`billing.last_closed_day`), а в отчёте портала файл / отчёт Acronis (`csv`) побеждает снимок API (`docs/acronis/BILLING.md`).
- `m365-tick` → `m365_tick`, каждую минуту: раз в сутки (час `sync_hour`, Израиль) синхронизирует каждый тенант с `auto_sync`, затем автоматически помечает неактивными в Priority ушедших сотрудников; чистит журнал запросов (14 дней). `m365_sync_now` — кнопка «סנכרון עכשיו» и первая синхронизация после подключения (§5.18).
- `home-domains-sync` → `home_domains_sync`, раз в час: домены со страниц «בית», которых ещё нет в «מעקב דומיינים», добавляются (`services/home_domains.py`, §5.7, 2026-10-22).
- `remote-access-editor-check` → `remote_access_editor_check`, раз в час: файлы редактора диаграмм через Cloudflare (`/drawio`) без входа; заблокированы и токен Cloudflare сохранён — исправляет сам (`services/editor_path.auto`, 2026-10-22).
- `screenconnect-tick` → `screenconnect_tick`, каждую минуту: полный список компьютеров из ScreenConnect раз в `full_minutes` (60) или изменения раз в `delta_minutes` (5); 0 = не сам — только при «סנכרון אוטומטי»; чистит журнал вызовов (14 дней). `screenconnect_sync_now` — кнопка «סנכרון עכשיו». Redis-блокировка `sc:sync` (§5.24).
- `cdata-tick` → `cdata_tick`, каждую минуту: части синхронизации C-Data по своим интервалам (клиенты и подписки / счета / цены), только при «סנכרון אוטומטי»; чистит журнал вызовов (30 дней). `cdata-alerts-daily` → `cdata_alerts_daily`, 05:00 UTC: новые оповещения C-Data письмом и очистка журнала действий (`activity_days`); изменения «לא מהפורטל» — письмом сразу после каждого чтения. `cdata_sync_now` — «סנכרון עכשיו». Redis-блокировка `cdata:sync` (§5.26).
- `acronis-tick` → `acronis_tick`, каждую минуту: полная синхронизация Acronis только на чтение (раз в `options.sync_minutes`, по умолч. 60) или только алерты (раз в `alerts_minutes`, 10). Блокировка в Redis. `acronis_sync_now` — кнопка на портале (§5.17).

---

## 9. Модель данных (кратко)

- **Ядро:** `users`, `user_groups`, `companies` (самоссылка parent), `system_settings` (id=1), `audit_logs`.
- **Портфель:** `employees`, `company_notes`, `knowledge_articles`, `kb_folders`, `kb_article_relations`, `article_versions`, `article_attachments`, `network_topologies`, `network_devices`, `network_links`, `vlan_colors`, `infrastructure_diagrams`.
- **Тикеты:** `form_schemas`, `tickets`, `smtp_configs`.
- **Домены:** `domains`, `domain_settings`, `domain_recipients`, `domain_notification_logs`, `domain_scans` (отчёты полных проверок, JSONB), `domain_changes`, `domain_integrations`.
- **KMS:** `kms_folders`, `kms_articles`, `kms_article_versions`, `kms_attachments`, `kms_read_confirmations`.
- **ScreenConnect:** `sc_settings` (id=1, секрет Fernet), `sc_machines` (компьютеры), `sc_group_links` (группа → компания), `sc_requests` (журнал вызовов, 14 дней).
- **Mail2Priority:** `m2p_settings` (одна строка id=1, пароли `*_enc` — Fernet), `m2p_processed_emails` (журнал писем, уникальный `message_id`).

Две параллельные «базы знаний» (KB компании и KMS) имеют почти идентичные модели и скопированный код: санитизация, версии, вложения, поиск. Это кандидат на общий сервисный слой.

**Миграции:** одна линейная цепочка, head `s8u0w2y4a6c8` (`cdata_activity` — журнал действий модуля C-Data, 2026-10-23; перед ней `r7t9v1x3z5b7` — `cdata_changes`, история изменений аккаунта C-Data, 2026-10-23; перед ней `q6s8u0w2y4a6` — таблицы `cdata_*`, `m365_subscriptions.commerce_id` — C-Data, 2026-10-22; перед ней `p5r7t9v1x3z5` — `user_group_members`, поля профиля в `users`, `system_settings.password_help_recipients`, 2026-10-22; перед ней `o4q6s8u0w2y4` — `domains.auto_added`, `domain_settings.auto_add` / `auto_exclude` — домены со страниц «בית», 2026-10-22; перед ней `n3p5r7t9v1x3` — удалены «נהלי החברה»; перед ней `m2o4q6s8u0w2` — `fw_push_rejects` — отклонённые push FortiGate, 2026-10-22; перед ней `l1n3p5r7t9v1` — `work_procedures`, `work_procedure_confirmations`, право `portfolio.work_procedures`, 2026-10-21; перед ней `k9m1o3q5s7u9` — `employee_history`, `employee_link_suggestions.values`, 2026-10-20; перед ней `j8l0n2p4r6t8` — «עובדים»: `employees.hidden_*` / `decisions`, `employee_link_suggestions`, `priority_sync_companies.contacts`, 2026-10-19; перед ней `i7k9m1o3q5s7` — колонка VIP по умолчанию, 2026-10-18; перед ней `h6j8l0n2p4r6` — названия и показ колонок сайта клиентов, 2026-10-18; перед ней `g5i7k9m1o3q5` — `sc_settings.link_template`, 2026-10-18; перед ней `f4h6j8l0n2p4` — `portfolio.screenconnect` write → read, 2026-10-18; перед ней `e3g5i7k9m1o3` — `sc_settings`, `sc_machines`, `sc_group_links`, `sc_requests`, ScreenConnect, 2026-10-17; промежуточные ревизии — в `backend/alembic/versions`; ранее head был `e6g8i0k2m4o6` — `ad_sync_sources`, `ad_users` — локальный AD клиентов, 2026-10-08; перед ней `d5f7h9j1l3n5` — `employees.m365_pending` — одобрение M365 перед Priority, 2026-10-08; перед ней `c4e6g8i0k2m4` — `priority_customers` — наша копия клиентов Priority, 2026-10-08; перед ней `b2d4f6h8j0l2` — `priority_customer_links` — компании ↔ клиенты Priority, 2026-10-08; перед ней `a1c3e5g7i9k1` — синхронизация «עובדים» ↔ Priority: `priority_sync_*`, `employees.delete_due_at`, 2026-10-08; перед ней `f9b1d3e5a7c9` — права `portfolio.acronis` / `portfolio.m365` для групп, видевших вкладки, 2026-10-07; перед ней `e8a0c2d4f6b8` — колонки отчёта Acronis в `acr_usage_history`, `acr_tariffs`, `acr_billing_plans`, `acr_invoices`, 2026-10-07; перед ней `d7f9b1c3e5a7` — `acr_remote_reports`, `acr_usage_history.sku`, 2026-10-07; перед ней `c5e7a9b1d3f5` — Acronis: несколько подключений, `connection_id`, 2026-10-06; перед ней `b4d6f8a0c2e4` — Acronis billing: `acr_usage_history`, `acr_billing_imports`, `acr_skus`, `acr_invoice_lines`, `acr_usage_views`, `acr_infra`, `acr_usages.infra_id`, 2026-10-06; перед ней `a3c5e7f9b1d3` — Microsoft 365: таблицы `m365_*`, колонки связи в `employees`, поле «מספר לקוח ב-Priority» на страницах, 2026-10-05; перед ней `f2a4b6c8d0e2` — `portfolio_home_templates`, виджеты выключены, колонка `system_settings.portfolio_home_template` удалена; перед ней `e1f3a5b7c9d1` — `company_import_mapping`, `d9e1f3a5b7c9` — `portfolio_home_template`; перед ней `c8d0e2f4a6b8` — Acronis: `acr_daily`, `acr_company_links`, расписание отчётов). Аномалии:
- `b6abde3b1188` и `3f165b6f3e4c` делают DROP `knowledge_articles`, `4a7f8d9e1234` восстанавливает таблицу;
- `0b7ca5414a94` пустая;
- `a2efa3ac4dc5` названа «topology», но меняет домены;
- downgrade у `ad04ea9908ed` и `6c6d96a407b9` нерабочие;
- `91a0ab03ea57` (add RMM) и `cc89c87cbca5` доработаны 2026-09-26, чтобы работать на обычном PostgreSQL без TimescaleDB.

---

## 10. Сводка проблем по приоритету

### Сделано 2026-09-26 (подробности в CHANGELOG)
- Токен убран из git remote. RMM удалён целиком.
- Авторизация добавлена на SMTP, компании, сотрудников, топологию, `/backup/health`, тикеты. `is_active` проверяется в `get_current_user`.
- Починены: расписание Celery, event loop в задачах, UTC в автобэкапе, удаление доменов, Excel-выгрузка тикетов, смена пароля без `users:write`, маппинг KB-дерева, иврит в PDF, скачивание KMS-вложений, 500 на незаданном глобальном SMTP.
- KB: новый импорт (PDF, DOCX и другие форматы с корректным ивритом), HTML-блоки, новый рендерер и стили. Починены: потеря стилей, вставленных картинок и таблиц при сохранении, `&nbsp;`, санитизация импорта, `updated_at` у импорта, зависание запросов в RBAC-middleware.
- **RBAC переработан** (§4, `docs/RBAC_REWORK_PLAN.md`): каталог прав, разделение «Управления», защита от повышения прав, пароли (свой — сам, чужие — только Creator), политика паролей, `token_version`/logout/блокировка входа, fail-closed зависимости с тестом-инвентаризацией, удалён middleware. Заодно: `shell=True` в бэкапах, restore/explore только Creator, `/upload` без SVG и со случайными именами, `DEBUG`/`SQL_ECHO` выключены, API не стартует без `SECRET_KEY`, `ENCRYPTION_KEY` в `backend/.env`, вложения KMS с проверкой владельца, файлы вложений удаляются вместе со статьями, личная зона KMS без RBAC.

- **Диаграммы переведены на draw.io** на своём сервере (§5.12): изолированный iframe, версии и защита от одновременной перезаписи, превью, библиотека MSP, перенос 6 диаграмм.

### P0: безопасность
1. ~~nginx раздаёт вложения KB и KMS без входа~~ — закрыто на dev-хосте (2026-09-26) и, по словам владельца, на production (2026-09-27).
2. **Пользователь:** отозвать старый GitHub-токен; **сменить пароль sudo** (он был в `backend/scripts/add_alex.py`) и **`ENCRYPTION_KEY`** (был в `backend/.env.bak`; на этом хосте SMTP-конфигураций нет, на production — перевнести SMTP-пароли после смены). История git очищена 2026-09-26 (см. §3 Git), но секреты, побывавшие в репозитории, считаются скомпрометированными. Для удаления кэша старых коммитов на стороне GitHub — обращение в поддержку GitHub.
3. ~~На production проверить `SECRET_KEY` и `ENCRYPTION_KEY`~~ — сделано при обновлении до v2.1.0 (2026-09-27, по словам владельца).
4. IDOR: операции над device и link в топологии, KB reorder и связи между компаниями (права проверяются, но не принадлежность объекта компании).
5. Удалить установленный RMM-агент с клиентской машины (см. §7).
6. ~~Хранить токен в httpOnly-cookie~~ — сделано 2026-11-07 (§4, §5.31). 2FA через Duo сделана 2026-09-27 (§4), включается для каждого пользователя отдельно.

### P1: функциональные баги
1. ~~Поиск KMS не работает~~ (исправлено 2026-09-30): нужен триггер для `kms_articles.search_vector` и backfill.
3. У статей, импортированных до 2026-09-26, `updated_at=NULL`. Это может ломать `ArticleShort` в связанных статьях, так что нужен backfill.
4. `to_tsquery` падает на спецсимволах.
5. Frontend: сломан роут `/companies/:id/employees`.
6. Экспорт: bidi в PDF при смешанных inline-тегах; docx без реального RTL (`w:bidi`).

### P2: техдолг
- Тесты: `backend/tests/test_kb_import.py` (включая OCR; тест на приватной фикстуре пропускается, если файла нет), `test_kb_html.py`, `test_kb_export.py` , RBAC: `test_permissions.py` (каталог, миграция старых прав, политика паролей), `test_rbac_inventory.py` (у каждого маршрута есть авторизация), `test_rbac_api.py` (правила доступа через приложение на настоящей БД с временными пользователями `rbactest_*`, удаляются после теста) — всего 204 теста, запуск `venv/bin/python -m pytest tests -q --ignore=tests/test_kb_search.py`, dev-зависимости в `requirements-dev.txt` (включая `httpx` для TestClient). `test_kb_search.py` бьёт в живой сервер по несуществующему URL и проходит вхолостую. Домены: `test_domains.py` (разбор WHOIS/RDAP, SPF, выводы, diff, правила писем, API и права).
- `tests/fixtures/private/` исключена из git: там лежат документы клиентов для локальных тестов.
- Устранить дублирование: KB и KMS. (Отправка почты сведена к `send_html` + `system_mail` 2026-10-01; свой SMTP-клиент остался только у Mail2Priority — перенесён из оригинала.)
- Разбить KnowledgeBasePage и TopologyMap, типизировать `client.ts`, включить `strict`.
- Убрать мусор из репозитория: `backend/*.log`, `test.db`, `celerybeat-schedule`, `debug_*.py`, `test_exports*`, `.env.bak`, `post.docx`, `post_content.html`, `post_text.txt`, `ICONS.png`.
- Обновить README.

---

## 11. Рабочие соглашения на будущее

- Ветка разработки `beta`; релиз — merge в `main` (запускает автодеплой в prod!). Версия меняется в `frontend/package.json`, `frontend/src/version.ts`, `README.md`, плюс git-тег.
- Каждое изменение схемы оформляется Alembic-миграцией (`alembic revision --autogenerate`, затем ручная проверка).
- Новый эндпоинт обязан иметь `check_permission(...)`, `check_any_permission(...)`, `require_superuser` или роутер с `require_module_access(...)` — других слоёв защиты нет, `tests/test_rbac_inventory.py` это проверяет. Новое право — только в каталог `app/core/permissions.py` (плюс Alembic-миграция, если существующим группам нужен уровень).
- Во фронтенде все запросы к backend идут через `api`/`apiClient` из `frontend/src/api/client.ts`. Файлы скачиваются как blob, а не через `window.open`.
- HTML статей сохраняется только через `prepare_article_html()` (backend), показывается только через `SmartArticleRenderer`, а в редакторе используется только `RichTextEditor`, который сам вызывает `prepareHtmlForEditor()`. Новые узлы TipTap требуют трёх вещей: разрешить их атрибуты в `kb_html.py`, добавить стиль в `article.css` и проверку в `e2e/editor.e2e.cjs`. Новые стили контента добавляются в `src/styles/article.css`, а не в глобальный CSS.
- Новый формат импорта добавляется в `EXTENSIONS` в `kb_import.py`, в `IMPORT_ACCEPT` в `KnowledgeBasePage.tsx` и тестом в `tests/test_kb_import.py`.
- **Каждое изменение документируется:** обновить этот файл и добавить запись в `CHANGELOG.md` (раздел Unreleased).
- Строки UI пишутся на иврите.
- Глобальные стили `button` в `src/index.css` действуют только на обычные кнопки (`:not(.MuiButtonBase-root)`). Внешний вид MUI-компонентов меняется только через тему `src/theme/index.ts`, не глобальным CSS по тегам: MUI тоже рендерит `<button>`, и такой CSS ломал вкладки.
- **Порядок выкладки:** сначала backend (миграции + перезапуск API), потом `npm run build`. Собранный `dist` nginx отдаёт сразу, и новый фронтенд со старым API может ломаться (так было с импортом 2026-09-26).
- После изменений фронтенда нужен `npm run build`, иначе nginx на dev-хосте отдаёт старый `dist`. После изменений backend — `sudo systemctl restart servicedesk-api servicedesk-worker servicedesk-beat`.
