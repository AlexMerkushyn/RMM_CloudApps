# ScreenConnect — компьютеры клиентов (только чтение)

Статус: **реализовано 2026-10-17** (ветка `beta`).
- Анализ и решения владельца — [PLAN.md](PLAN.md).
- Разведка на production-сервере — [DISCOVERY.md](DISCOVERY.md).
- Копии документации ConnectWise — [vendor/](vendor/).

## 1. Что делает
Портал читает из ScreenConnect владельца (on-premise, `https://9119.co.il`, LAN `172.18.100.52`, версия 26.6.6.9747) **все компьютеры** — сессии типа Access, включая отключённые и ни разу не подключавшиеся.

Для каждого компьютера хранится всё, что отдаёт ScreenConnect:
- имя, домен, вошедший пользователь и все пользователи на машине;
- ОС: версия, язык, дата установки, часовой пояс;
- производитель, модель, SKU, серийный номер;
- процессор, ядра, память;
- IP внутренний и внешний, MAC;
- версия агента;
- подключён ли сейчас и с какого времени, последнее подключение и отключение, последняя загрузка;
- последний техник, который подключался;
- CustomProperty1…8.

Компьютер попадает в «תיק לקוח» компании через **группу** — значение CustomProperty1. Какая группа относится к какой компании, решает человек, как с клиентами Acronis и тенантами M365.

## 2. Правила, которые нельзя нарушать
- **Только чтение.**
  - Все вызовы идут через `services/screenconnect/client.py`.
  - Разрешены только `READ_METHODS`: `GetSessionsByFilter`, `GetSessionBySessionID`, `GetSessionDetailsBySessionID`, `GetSessionsByName`.
  - Любой другой метод вызывает `ReadOnlyViolation` до отправки. Это `CreateSession`, `SendCommandToSession`, `SendMessageToSession`, `SendToolboxItemToSession`, `UpdateSessionCustomProperties`, `UpdateSessionName`, `AddNoteToSession`.
  - Другого HTTP-клиента к ScreenConnect в портале нет.
  - Секрет расширения открывает и запись (команды от SYSTEM на всех машинах), поэтому список не расширять.
  - Действия в ScreenConnect — только отдельным решением владельца (на 2026-10-17 — «нет»).
- **Секрет** `RESTfulAuthenticationSecret`:
  - хранится только в `sc_settings.secret_enc` (Fernet) и никогда не возвращается API;
  - не попадает в журнал `sc_requests`, аудит и тексты ошибок.
- **Никогда не хранится** (`parse.DROP_*`):
  - скриншот (решение владельца 2026-10-17);
  - заметки техников `Notes` / `AddedNoteEvents` — там бывают пароли (решение владельца);
  - токен Wake-on-LAN, публичный ключ агента;
  - команды в очереди и их данные, cookie клиента;
  - `GetSessionDetailsBySessionID` (история событий и скриншот) портал не вызывает.
- **Компания назначается только человеком** (`sc_group_links`, `PUT /screenconnect/groups/link`). Портал лишь предлагает. По `Name` не привязываем: он совпадает с клиентом у 7 % машин.
- **Синхронизация только в Celery** под Redis-блокировкой `sc:sync`. Из API вызывается только «רענון» одного компьютера (`GetSessionBySessionID`).
- **Удаление из портала** — только после `MISSING_TO_REMOVE` (2) полных списков подряд без компьютера. Если полный список намного короче прежнего (`SHRINK_GUARD` 0,5), ничего не помечается, пока следующий список не придёт того же размера.
- **«התחברות» / «פתיחה ב-ScreenConnect»** — обычная ссылка на страницу Host самого ScreenConnect. Техник входит своей учётной записью; портал доступа не даёт и не проксирует.
  - Адрес — **шаблон** в настройках (`sc_settings.link_template`, миграция `g5i7k9m1o3q5`), по умолчанию `/Host#Access/{host_group}//{session_id}`.
  - Часть после `#` — маршрут самой страницы Host: `Access/<группа>/<путь подгрупп>/<SessionID>`. Какой путь выделяет машину, зависит от того, как устроены группы на сервере: одна общая группа, группа на клиента по CustomProperty1, подгруппы по Site.
  - Поля: `{session_id}`, `{host_group}`, `{company}` (CP1), `{site}`, `{tag}`, `{machine}`, `{name}`; значения URL-кодируются.
  - Шаблон принимается, только если начинается с `/Host`, содержит `{session_id}` и только эти поля (`store.check_template`).
  - «התחברות» = тот же адрес + `/Join`.
  - 2026-10-18 владелец сообщил, что ссылка с «All Machines» не всегда выделяет машину. Нужный шаблон берётся из адресной строки браузера, когда машину выбирают вручную в ScreenConnect.

## 3. Как устроено
| Файл | Что |
|---|---|
| `models/screenconnect.py` | `sc_settings` (id=1), `sc_machines`, `sc_group_links`, `sc_requests`. Миграция `e3g5i7k9m1o3` |
| `services/screenconnect/client.py` | `ScClient`: POST JSON-массива параметров на `/App_Extensions/2d558935-…/Service.ashx/<Метод>`, заголовок `CTRLAuthHeader`. `connect_ip` — подключение по IP с именем в SNI/Host (сертификат проверяется по имени). Прокси из окружения не используется (`trust_env=False`). Ошибки на иврите: 401 — секрет, 404 — расширение, 500 «Web method does not exist» — метод; при сбое соединения — причина (`reason`: нет DNS-имени, порт закрыт, нет ответа, сертификат не совпадает с адресом / не проверен). `diagnose` — пошаговая проверка DNS → TCP → TLS без HTTP и без секрета |
| `services/screenconnect/parse.py` | Сессия → строка: времена (7 цифр дроби, с `Z` и без, «никогда» = `0001-01-01…`), убирает U+200F из названия ОС, заглушки BIOS → пусто, `group_key` (нижний регистр, `_` / `-` / пробелы = один пробел), online = `ActiveConnections` с `ProcessType` 2, never = агент не подключался (`0.0`) |
| `services/screenconnect/sync.py` | `run_full`, `run_delta`, `refresh_one`, `check`, `due`, `record` |
| `services/screenconnect/groups.py` | Сводка групп, подсказки, группы компании |
| `services/screenconnect/store.py` | Настройки, `build_client` (с журналом вызовов), ссылки на Host |
| `tasks/screenconnect_tasks.py` | `screenconnect_tick` (beat, каждую минуту), `screenconnect_sync_now` |
| `routers/screenconnect.py` | API (§6) |

## 4. Синхронизация
- **Полный список** — `SessionType = 'Access'`, раз в `full_minutes` (по умолчанию 60, допустимо 15–1440).
  - На нашем сервере это 2827 сессий, 10 МБ, ~1,3 с в ScreenConnect.
  - В портале ~5 с, пик памяти ~40 МБ (проверено на 2827 строках).
- **Изменения** — `SessionType = 'Access' AND LastEventTime > '<UTC − 2 мин>'`, раз в `delta_minutes` (по умолчанию 5, допустимо 1–120).
  - За 15 минут набирается ~600 сессий: отсюда подключён / отключён и свежие данные.
  - Если ScreenConnect читает время как местное, ответ только больше, но не меньше.
  - Пауза больше 6 ч → вместо изменений полный список.
  - Фильтр по `LastAlteredVersion` не работает: молча возвращает `[]`.
- **Расписание** работает только при «סנכרון אוטומטי» (`sc_settings.enabled`). «סנכרון עכשיו» — полный список и при выключенном.
- **Результат** пишется в `sc_settings.last_sync` (kind, at, ok, counts, error). `last_full_at` / `last_delta_at` — время начала успешного чтения.
- **Журнал вызовов** `sc_requests` хранится 14 дней: метод, статус, время, размер, число сессий.

## 5. Группы и компании
- **Подписи полей в нашем ScreenConnect.** Они взяты из публичного `Script.ashx`, `SessionProperty.CustomN.LabelText`, на 2026-10-18:
  - CP1 = Company;
  - CP2 = **Site**;
  - CP3 = Department;
  - CP4 = Device Type;
  - CP5–7 скрыты;
  - CP8 = Custom Property 8 — у владельца это **Tag**.

  Портал подписывает поля так же (`scUtil.PROP_LABELS`), CP8 — «Tag».
- **Подгруппы — Site (CP2) и Tag (CP8)** (2026-10-18). Это `groups.site_of` / `tag_of`, в сводке групп поля `sites`, `tags`, `no_site` — машины без того и другого.
  - Одни клиенты делятся по Site, другие по Tag: у одного клиента Tag заполнен у 77 из 87 машин, Site — у 4. Портал делит сам по тому, что заполнено.
  - Если у клиента есть оба поля, показываются разделы и по Site, и по Tag. Машина с обоими значениями (на 17.10 их 4) попадает в оба раздела.
  - Такая машина помечена: у имени стоит «גם ב-Tag: …» или «גם ב-Site: …», в заголовке раздела — их число.
  - На 2026-10-17 Site был заполнен у 138 машин в 20 группах, Tag — у 78 машин в 2 группах.
- **Названия групп со страницы Host** (например, «פעמית תבניכל שיווק» — имя группы, к которой машины попадают фильтром по CP1, с подгруппами по Site) — это настройка самого ScreenConnect, а не поле машины.
  - RESTful API Manager отдаёт только сессии: во всех полях всех 2827 машин этих названий нет.
  - Поэтому в портале название берётся из привязанной компании (имя из Priority).
  - Получить названия групп автоматически можно только через встроенный API с входом пользователя ScreenConnect (вариант C в PLAN.md, отклонён) или загрузкой списка вручную (не сделано — по решению владельца).
- Группа — нормализованный CustomProperty1. На нашем сервере 265 написаний сводятся к 147 группам. У 65 машин группы нет: им нужно заполнить CustomProperty1 в ScreenConnect.
- Подсказка (`groups.suggest`):
  - 100 — имя или slug компании совпадает;
  - 80 — более длинное имя уже привязанной группы («acme laptops» → компания «acme»);
  - 60 — одно имя начинается с другого.

  Если две компании подходят одинаково, подсказки нет.
- У компании может быть несколько групп. Привязывает только `screenconnect.settings:write` во вкладке «קבוצות וחברות» страницы модуля (с 2026-10-18 не из «תיק לקוח»). Каждое изменение пишется в аудит (`SC_GROUP_LINK`).

## 6. API
| Метод | Путь | Право |
|---|---|---|
| GET / PUT | `/api/screenconnect/settings` | `screenconnect.settings` read / write; пустой секрет = оставить сохранённый |
| POST | `/api/screenconnect/settings/check` | write. Проверяет данные формы; результат сохраняется, только если форма совпадает с сохранённым. При сбое соединения — `details`: шаги DNS → TCP → TLS |
| POST | `/api/screenconnect/sync` | write. Полный список в Celery, 409 если уже идёт |
| GET | `/api/screenconnect/sync/status` | read. Последний результат и журнал вызовов |
| GET | `/api/screenconnect/overview` | `screenconnect.view`. Итоги, версии агентов, ОС |
| GET | `/api/screenconnect/machines[?removed=1]` | `screenconnect.view` |
| GET | `/api/screenconnect/machines/{id}` | `screenconnect.view` или `portfolio.screenconnect` (только машины привязанных групп) |
| POST | `/api/screenconnect/machines/{id}/refresh` | так же. Один `GetSessionBySessionID` |
| GET | `/api/screenconnect/groups` | `screenconnect.view` или `screenconnect.settings` |
| PUT | `/api/screenconnect/groups/link` | только `screenconnect.settings` write (2026-10-18; не из «תיק לקוח») |
| GET | `/api/screenconnect/company/{id}` | `screenconnect.view` или `portfolio.screenconnect` |

**Права:**
- `screenconnect.view` — все машины;
- `screenconnect.settings` — настройки, синхронизация, группы;
- `portfolio.screenconnect` — вкладка «מחשבים» в «תיק לקוח», только чтение.

По умолчанию права есть только у Creator. Флаг модуля `screenconnect` («מודולים ואינטגרציות»): выключенный модуль закрывает API и останавливает синхронизацию.

## 7. Интерфейс
- **`/screenconnect` «מחשבים — ScreenConnect»** (пункт «Screen-Connect» в шапке, с 2026-10-18).
  - Карточки: всего, подключены, отключены, ни разу не подключались, серверы, без компании, старый агент (старше самой новой версии на машинах).
  - Таблица всех машин: быстрые фильтры, поиск по имени, пользователю, IP, серийному номеру…, выбор колонок, экспорт CSV.
  - Переключатель «כולל מחשבים שהוסרו».
  - Окно машины: разделы כללי / מערכת הפעלה / חומרה / רשת / ScreenConnect и «כל השדות מ-ScreenConnect».
- **`/screenconnect/groups` «קבוצות וחברות»**: группы с написаниями, числом машин и подключённых, выбор компании, подсказки и «אישור כל ההצעות».
- **«תיק לקוח» → «מחשבים»** (`/portfolio/:id/computers`), только чтение (2026-10-18):
  - в строке заголовка — группы ScreenConnect компании;
  - машины — в раскрывающихся разделах по Site / Tag; «ללא אתר» всегда первый. Изначально разделы свёрнуты, поиск раскрывает те, где есть совпадения;
  - если у компании нет ни Site, ни Tag — одна таблица.
  - **Привязка групп — только на странице модуля** («מחשבים» → «קבוצות וחברות», `screenconnect.settings:write`). Право `portfolio.screenconnect` теперь только «צפייה» (миграция `f4h6j8l0n2p4` переводит write → read).
- **Строка инструментов таблиц** (модуль и вкладка компании):
  - справа поиск и быстрые фильтры; слева «עמודות» (выбор колонок, «ברירת מחדל», запоминается в браузере) и «ייצוא» (CSV того, что показано; во вкладке компании — с колонкой раздела);
  - второго поиска таблицы нет;
  - фильтр по колонке остаётся в меню заголовка колонки.
- **Колонки по умолчанию** (справа налево): שם ב-ScreenConnect, שם מחשב, מצב, (חברה — на странице модуля), IP חיצוני, IP פנימי, משתמש, מערכת הפעלה, מעבד, זיכרון, יצרן. Остальные (Site, Tag, מחלקה, סוג מכשיר, דגם, מספר סידורי, MAC, דומיין, ליבות, גרסת סוכן, חיבור אחרון, הפעלה אחרונה) скрыты и включаются в «עמודות».
- **«ניהול» → «מודולים ואינטגרציות» → ScreenConnect**:
  - мастер: расширение, подключение и проверка, привязка групп;
  - вкладки «חיבור וסנכרון» и «קבוצות וחברות»;
  - журнал вызовов.

Компоненты: `components/ScreenConnect/*` (`scUtil.tsx` — колонки и подписи), `pages/ScreenConnectPage.tsx`, `types/screenconnect.ts`.

## 8. Подключение на production (после выпуска)
1. **Расширение.** RESTful API Manager уже установлен, секрет задан (DISCOVERY.md). При желании перегенерировать секрет по команде из мастера, затем обновить его и в ScreenConnect, и в портале.
2. **Настройки.** «ניהול» → «מודולים ואינטגרציות» → ScreenConnect → «חיבור וסנכרון»:
   - адрес `https://9119.co.il`;
   - IP пустой: в `/etc/hosts` production-сервера уже есть `9119.co.il → 172.18.100.52`. Можно вписать `172.18.100.52`, тогда запись в hosts не нужна. В поле адреса — только имя: IP там отклоняется, потому что сертификат выдан на имя (2026-10-18 при первом подключении был указан неверный IP — теперь ошибка называет причину);
   - секрет;
   - группа Host — та, в которой на странице Host видны все Access-машины (по умолчанию «All Machines»; проверить ссылку «התחברות» на одной машине).
3. «בדיקת חיבור» → «שמירה» → «סנכרון עכשיו».
4. Проверить число машин (около 2827) → включить «סנכרון אוטומטי».
5. «קבוצות וחברות»: привязать группы (начать с подсказок).
6. Выдать права `screenconnect.view` / `portfolio.screenconnect` нужным группам.
7. Удалить `/root/sc_secret*` и временные файлы разведки на production-сервере.

## 9. Тесты
- `backend/tests/test_screenconnect.py`. Работает только с поддельным ScreenConnect (`httpx.MockTransport`) на обезличенных образцах `tests/fixtures/screenconnect_samples.json`. Проверяет:
  - белый список и то, что запись не уходит;
  - адрес и SNI, ошибки;
  - разбор полей и то, чего никогда нет;
  - полный список, изменения, удаление после двух списков, защиту от короткого списка;
  - расписание, права, привязку и подсказки, вкладку компании, «רענון», флаг модуля.
- Тесты, которые делают полный список, пропускаются, если в `sc_machines` есть настоящие машины.
- UI: `env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY node e2e/screenconnect.e2e.cjs`. Пишет 3 машины прямо в копию портала через Python и создаёт временную компанию; в конце всё удаляет.

## 10. Источники
- Документация ConnectWise (копии от 2026-10-17, [vendor/](vendor/)):
  - [RESTful API Manager](vendor/RESTful_API_Manager.md);
  - Automations — [страница](vendor/Automations.md), [создание сессионной](vendor/Automations_create_session.md) и [security](vendor/Automations_create_security.md), [объекты и события](vendor/Automations_definitions.md), [примеры](vendor/Automations_examples.md);
  - [события сессий](vendor/Session_events.md), [Integration guide](vendor/Integration_guide.md), [Audit](vendor/Audit_page.md), [Security](vendor/Security_page.md), [Host](vendor/Host_page.md);
  - [Report Manager](vendor/Report_Manager.md), [поддерживаемые расширения](vendor/Supported_extensions.md).
- Бюллетени безопасности: [vendor/SECURITY_BULLETINS.md](vendor/SECURITY_BULLETINS.md).
- Сообщество: шлюз [appliedi/screenconnect-rewst-gateway](https://github.com/appliedi/screenconnect-rewst-gateway) — оба API, поля, ограничения. Форум ConnectWise: [API to pull all hosts](https://screenconnect.product.connectwise.com/communities/67/topics/4859-api-to-pull-all-hosts-from-screenconnect) («тяжёлый вызов, не опрашивать постоянно»).
