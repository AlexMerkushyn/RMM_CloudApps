# Удалённый доступ: Cloudflare Tunnel + Access (Duo) и бесшовный вход

Реализовано 2026-10-02 по плану [REMOTE_ACCESS_PLAN.md](REMOTE_ACCESS_PLAN.md).

**По умолчанию выключено.** Включается и настраивается целиком в «ניהול» → «גישה מרחוק» (только Creator). Пока функция выключена, портал работает как раньше, только основной вход nginx удаляет заголовки `X-Portal-Ingress` и `Cf-*` — так подделать вход заранее невозможно.

## Как это устроено

```
Офис → FortiGate (allowlist) → nginx :443/:4444 (удаляет X-Portal-Ingress, Cf-*) → uvicorn 127.0.0.1:8000
Удалённо → Cloudflare Access (Duo) → Tunnel → cloudflared → nginx 127.0.0.1:<порт> (ставит X-Portal-Ingress: tunnel) → uvicorn
```

| Часть | Где |
|---|---|
| Вход туннеля в nginx | `scripts/tls/servicedesk-nginx`: `ingress_headers()`, server `listen 127.0.0.1:<port> default_server` + `allow 127.0.0.1; deny all`, без редиректа. Включается полем `tunnel` в запросе к помощнику; приложение передаёт его из `routers/tls.apply_settings` |
| Настройки | `system_settings.remote_access` (JSONB, миграция `f5a7b9c1d3e5`); `services/remote_access.py`: `DEFAULTS`, `normalize`, `validate`, кэш 10 с |
| Определение входа | `remote_access.ingress()`: метка `X-Portal-Ingress: tunnel` учитывается, только пока функция включена. Ставит её только nginx; uvicorn слушает только 127.0.0.1, поэтому мимо nginx до него не дойти. Адрес пира тут не помогает: uvicorn уже подставляет реальный клиент из `X-Forwarded-For` |
| Проверка JWT | `remote_access.verify()`: только подписанный `Cf-Access-Jwt-Assertion` — RS256, ключи `https://<team>/cdn-cgi/access/certs` (кэш 1 ч; неизвестный `kid` — перечитать не чаще раза в минуту; сбой — отказ), `iss`, `aud` (теги AUD), `exp`/`nbf` с допуском, `type=app`, наличие `email`. Заголовку `Cf-Access-Authenticated-User-Email` не доверяем |
| Middleware | `main.RemoteAccessMiddleware`: через туннель каждый `/api` (кроме `bypass_paths`) требует действующий JWT, иначе 401 `cf_*`. Claims кладутся в `request.state.cf_identity` |
| Непрерывная проверка | `dependencies._check_remote_identity`: через туннель email пользователя портала должен совпадать с email в JWT. Токен с claim `ing=tunnel` на прямом входе отклоняется (`sso_tunnel_only`) |
| Бесшовный вход | `GET /api/auth/sso/status`, `POST /api/auth/sso/cloudflare` (`routers/auth.py`). Ищется существующий активный пользователь (email или username), проверяются блокировка и разрешённые группы; при `trust_cf_mfa=false` и включённом Duo запускается и Duo портала. Затем `issue_session(method="cloudflare")`. Отказы пишутся в аудит как `SSO_DENIED` |
| Сессия | `issue_session`: вход через туннель получает claim `ing=tunnel`; бесшовный вход живёт `sso_session_hours`. Duo портала возвращает на `tunnel_url` |
| Ссылки | `user_mail.portal_url`: при включённой функции — адрес по `links_via` (прямой или туннель) |
| Реальный IP | `remote_access.client_ip` (аудит, rate limiter). Обычно это клиент uvicorn из `X-Forwarded-For`; через туннель — реальный адрес из Cloudflare |
| API раздела | `routers/remote_access.py` (Creator): настройки (при смене `enabled` / порта — `apply_settings` → nginx; при сбое откат), `test/jwks`, `test/me`, `test/cloudflared` (`systemctl is-active` + metrics `/ready`), `logins` |
| UI | `components/Admin/RemoteAccessSection.tsx` (статус, проверки, инструкция, входы, Cloudflare, SSO, дополнительно, журнал); `LoginPage` — автовход и кнопка «כניסה כ-…»; `AuthContext` — выход через `/cdn-cgi/access/logout`, перезагрузка страницы, когда сессия Access истекла; карточка в «סקירה» |
| cloudflared | `scripts/install_cloudflared.sh <token>`: пакет Cloudflare, служба, metrics на 127.0.0.1:20241. Токен хранит только служба cloudflared |

**Редактор диаграмм (`/drawio`, 2026-10-22).** На production через туннель «דיאגרמה» открывался белым экраном.
- **Причина.** draw.io работает в iframe `sandbox` без `allow-same-origin` (непрозрачный origin). Его собственные запросы к `/drawio/…` считаются межсайтовыми, и cookie Access (`SameSite=Lax`) к ним не прикладывается. Access отвечает переадресацией на вход, скрипты не загружаются.
- **Исправление.** Мастер в обоих маршрутах создаёт приложение Access `<host>/drawio` с политикой Bypass (`cloudflare_setup.EDITOR_PATH`, `editor_path`, `cf.editor_bypass_id`). Там только статические файлы draw.io, данных портала нет: схема передаётся через postMessage, а API по-прежнему требует JWT.
- **Блок «עורך הדיאגרמות דרך Cloudflare»** (2026-10-22, вторая версия: в первой предупреждение показывалось только при настройке мастером, а production настроен вручную — владелец его не нашёл). `components/Admin/EditorPathPanel.tsx` стоит вверху обеих вкладок «גישה מרחוק» («אשף ההגדרה» и «הגדרות מתקדמות»).
  - **Проверка снаружи** — `GET /remote-access/editor-path`: `https://<host>/drawio/index.html` должен ответить 200, а не переадресацией на вход.
  - **Исправление** — `POST /remote-access/editor-path` (Creator), `services/editor_path.fix`:
    - токен Cloudflare — сохранённый или вставленный один раз (после успеха хранится Fernet в `cf_token_enc`, никогда не возвращается; права `Access: Apps and Policies · Edit` и `Zone · Zone · Read`);
    - аккаунт — из состояния мастера или найденный по токену (аккаунт зоны адреса, иначе единственный; при нескольких — выбор);
    - создаётся только `<host>/drawio` с Bypass; настройка, сделанная вручную, остаётся ручной (`mode`, `app_id` не появляются);
    - аудит `REMOTE_ACCESS_EDITOR_PATH`.
  - **Автоматика.** Celery `remote_access_editor_check` (beat раз в час, `tasks/remote_access_tasks.py` → `editor_path.auto`): если файлы заблокированы и токен сохранён — исправляет сам; результат пишется в `remote_access.editor_auto` (at / ok / by / message) и в аудит.
  - **Из редактора.** `DrawioEditor`, если draw.io не ответил за 20 с, вызывает `POST /remote-access/editor-path/stuck` (право `portfolio.diagram:read`, не чаще раза в 2 минуты, Redis `ra:editor:stuck`). Этот вызов только ставит в очередь ту же проверку — сам ничего не меняет.
  - `POST /remote-access/wizard/editor-path` остался как синоним с сохранённым токеном.
- **Проверки.** `probe` проверяет `/drawio/index.html` (200, без переадресации) в обоих маршрутах. Сам редактор через 20 с без ответа draw.io показывает объяснение (`DrawioEditor`, `drawio-stuck`) вместо белого экрана.

Пути без Access (`bypass_paths`) по умолчанию — `/api/whatsapp/webhook/`. В маршруте «הכול דרך Cloudflare» мастер добавляет все пути систем (`cloudflare_setup.MACHINE_PATHS`) и такие же Bypass-приложения в Cloudflare.

## Мастер настройки (с 2026-10-10)

«ניהול» → «אבטחה וגישה» → «גישה מרחוק» → вкладка «אשף ההגדרה» (первая; ручная форма — «הגדרות מתקדמות»). Только Creator. Цель — чтобы настроить мог человек, не знающий Cloudflare: всё, что можно, делает портал.

### Два маршрута (`remote_access.mode`)
| | `hybrid` — «היברידי, שתי כתובות» | `cloudflare_only` — «הכול דרך Cloudflare» |
|---|---|---|
| Прямой адрес | остаётся как есть (офис, Meta, FortiGate, AD) | в конце закрывается (`direct_lock`) |
| Адрес Cloudflare | для работы снаружи (люди, Access + Duo) | для всех — людей и систем |
| Пути систем | не нужны | Bypass в Access + `bypass_paths` в портале |
| Перенастройка интеграций | не нужна | `portal_url`, Meta (кнопкой), блоки FortiGate, скрипты AD, Redirect URI Azure |

### Шаги
1. **מסלול** — выбор маршрута (`PUT /remote-access/wizard/mode`).
2. **חיבור ל-Cloudflare** — инструкция создания API-токена (5 прав: Account · Cloudflare Tunnel · Edit; Account · Access: Apps and Policies · Edit; Account · Access: Organizations, Identity Providers, and Groups · Read; Zone · DNS · Edit; Zone · Zone · Read), `POST /wizard/connect` (проверка, список аккаунтов и доменов; токен — Fernet в `cf_token_enc`, не возвращается), `POST /wizard/check` (что токен может прочитать, Zero Trust / team, способы входа, пользователи портала, DNS имени). Если Zero Trust не включён — инструкция. Аккаунт: из `GET /accounts`, а если он пуст (токен без «Account Settings: Read» — так было на production 2026-10-13) — из зон, которые видит токен; если нет и зон — Account ID вручную (проверяется через `/accounts/{id}/cfd_tunnel`).
3. **כתובת ומי נכנס** — поддомен + домен из списка; проверка занятости (замена существующей записи только с явной галочкой, при отмене возвращается); способ входа (IdP из Zero Trust; инструкция подключения Duo SAML со значениями Entity ID / ACS для этого team); кто входит — активные пользователи портала с email (email должен совпадать) + дополнительные.
4. **יצירה אוטומטית** — `POST /wizard/apply` (`cloudflare_setup.apply`, идемпотентно): Tunnel `cloudapps-portal` (config_src cloudflare, ingress host → `http://127.0.0.1:<tunnel_port>`), CNAME `<tunnel>.cfargotunnel.com` (proxied), переиспользуемая политика Allow (emails) + приложение Access на host (allowed_idps, auto_redirect при одном IdP); в `cloudflare_only` — политика Bypass (everyone) и по приложению на каждый путь системы; проверка Bot Fight Mode. Потом в портале: team, AUD, `tunnel_url`, bypass, `enabled` → nginx через помощник SSL.
5. **התקנה בשרת** — `GET /wizard/connector`: команда `cd <root> && sudo bash scripts/install_cloudflared.sh <tunnel token>` (токен туннеля берётся из Cloudflare при каждом запросе, не хранится); экран опрашивает каждые 5 с, пока Tunnel не подключён (Cloudflare + локальный `/ready`). Предупреждение, если на сервере уже работает другой cloudflared.
6. **בדיקה** — `POST /wizard/probe` (`cloudflare_setup.probe`): запросы с сервера на `https://<host>` — `/` должен вести на вход Access; в `cloudflare_only` каждый путь системы должен ответить JSON самого портала (не 302 Access, не 403 HTML Bot Fight / WAF, не 530). Плюс «הכניסה שלכם» при входе через Cloudflare.
7. `cloudflare_only` — **העברת השירותים** (`GET /wizard/migrate`): `portal_url` → адрес Cloudflare (`POST /wizard/portal-url`, тогда блоки FortiGate / скрипты AD / Duo / M365 / письма берут его); Meta — `GET/POST /wizard/meta` (`services/meta_webhook.py`: app id через `debug_token`, подписка `/{app}/subscriptions` и override WABA `/{waba}/subscribed_apps`; меняется только схема + хост, путь с токеном остаётся; общая для двух ботов app меняется один раз с verify token того бота, чей путь в URL; только по нажатию); таблицы FortiGate и AD-скриптов по `portal_host` последнего push (✓ после первого push на новый адрес); Redirect URI Azure со ссылкой прямо на Authentication приложения.
   `hybrid` — **סיום**: какой адрес в письмах (`links_via`), Redirect URI Azure для подключений M365 снаружи.
8. `cloudflare_only` — **סגירת הגישה הישירה**: `PUT /wizard/lock` — включается **только запросом, пришедшим через Cloudflare с действующим Access** (иначе 409 — нельзя запереть себя); `direct_allow` — сети, которым прямой адрес остаётся открыт (по умолчанию частные сети; сам сервер — всегда). `RemoteAccessMiddleware`: прямой `/api` не из списка → 403 `direct_locked` с адресом Cloudflare. Инструкция закрыть проброс портов 443 / 80 / внешний HTTPS-порт на пограничном межсетевом экране (SFTP для FortiGate — оставить, ограничив IP клиентов). Аварийно на сервере: `cd backend && venv/bin/python -m app.remote_unlock`.

Внизу мастера: «מחיקת טוקן ה-API» (`DELETE /wizard/token`) и «ביטול והסרה מ-Cloudflare» (`POST /wizard/remove`: удаляет Bypass-приложения, приложение Access, политики, CNAME, Tunnel по сохранённым id; заменённые DNS-записи создаются заново; выключает удалённый доступ; `portal_url` не трогает — ответ его называет).

### Чего мастер не делает
- Не устанавливает cloudflared сам (нужен sudo; правило sudoers помощника SSL не расширяем) — одна команда.
- Не создаёт IdP Duo (нужны данные из Duo Admin) — пошаговая инструкция с готовыми значениями; без IdP работает One-time PIN Cloudflare.
- Не меняет ничего на FortiGate / серверах AD клиентов (портал к ним не подключается) — показывает, кто ещё не перешёл.
- Не закрывает порты на пограничном межсетевом экране — инструкция.
- SFTP-приёмник FortiGate через Cloudflare Tunnel не проходит (не HTTP).

### Тесты
- `tests/test_remote_access.py::test_setup_wizard_end_to_end` — поддельный API Cloudflare (`FakeCF`): маршрут, токен (не возвращается), проверка, отказ занятого DNS, создание и повторное (без дублей), команда, bypass через туннель, `portal_url`, блокировка только через Cloudflare, офисная сеть, аварийная разблокировка, удаление с возвратом A-записи, удаление токена.
- `test_editor_path_hand_made_setup_and_auto` — ручная настройка: проверка, просьба о токене, неверный не сохраняется, аккаунт по зоне, только `/drawio`, ежечасное автоисправление, «stuck» из редактора (очередь, раз в 2 минуты).
- `test_setup_wizard_probe_and_meta` — проверка снаружи (Access / Bypass / Bot Fight / `/drawio` без входа и с переадресацией) и перенос webhook Meta (одна общая app — одно изменение, verify token нужного бота).
- `e2e/remote-wizard.e2e.cjs` — маршруты, шаги каждого, шаг токена, блокировка только через Cloudflare, телефон; к Cloudflare не подключается.

## Адреса для систем и для возврата браузера (с 2026-10-18, `services/portal_address.py`)
На production гибридный вход: часть администраторов работает через Cloudflare, часть напрямую. Правило владельца: **все интеграции и внешние синхронизации идут только на прямой адрес**, даже если блок или скрипт создаёт администратор, работающий через Cloudflare.
- **`direct_base` — куда шлют внешние системы:**
  - блок FortiOS (webhook и хост SFTP), скрипт AD (`__URL__`, «יוצא בלבד: HTTPS ל-…» на вкладке AD), подсказки webhook WhatsApp и «בוט טכנאים»;
  - порядок: `remote_access.direct_url` → `system_settings.portal_url` (если это не адрес туннеля) → адрес запроса, только если он пришёл напрямую;
  - если ничего не известно, а запрос пришёл через туннель — 409 с объяснением, где вписать прямой адрес;
  - исключение: режим «הכול דרך Cloudflare» (`cloudflare_only`) — прямой адрес там закрыт, системы идут через Bypass-пути туннеля, поэтому `direct_base` = адрес туннеля.
- **`browser_base` — куда возвращается браузер:**
  - согласие администратора Microsoft 365 (`m365/store.redirect_uri`) возвращается на адрес, через который работает администратор: через туннель — на туннель, иначе — на прямой или `redirect_base`;
  - Duo работает так же (`routers/auth.py:redirect_base`);
  - в настройках Microsoft 365 показываются все Redirect URI для регистрации в приложении (`redirect_uris`: прямой и туннеля). Если адреса туннеля нет в приложении Azure, Microsoft показывает AADSTS50011.
- **«כתובת הפורטל לחזרה מ-Microsoft»** (`m365_settings.options.redirect_base`) — только адрес портала, без пути.
  - Портал сам добавляет `/m365/consent` (`store.clean_redirect_base`, `_with_consent`).
  - 2026-10-19 там стоял полный путь, и прямой вход возвращался на удвоенный адрес. Ответ Microsoft на «чужой» адрес M365 теперь всё равно доходит до `/m365/consent`.
- **Ссылки в письмах** — по-прежнему по `links_via` (`user_mail.portal_url`): это ссылки для людей, не для систем.
- **Перенос webhook Meta на туннель** (`services/meta_webhook.py`, кнопка мастера) остаётся явным действием человека — для режима «הכול דרך Cloudflare». В гибридном режиме нажимать её не нужно.
- Тесты: `tests/test_portal_address.py`.

## Настройка (один раз)

0. **Сервер (с версии 2.10.0):** выполнить `sudo bash scripts/install_tls_helper.sh`, затем нажать «החל על האתר» в «תעודת SSL». Так nginx получит новый шаблон с удалением заголовков.

1. **Cloudflare Zero Trust → Settings → Authentication → Add new.**
   - Выбрать SAML или OpenID Connect и связать с Duo SSO: в Duo Admin создать приложение «Generic SAML Service Provider» или «Generic OIDC Relying Party».
   - После этого в Cloudflare — Test.
2. **Networks → Tunnels → Create a tunnel (Cloudflared).**
   - Скопировать токен.
   - На сервере выполнить `sudo bash scripts/install_cloudflared.sh <token>`.
3. **Public Hostname в туннеле.**
   - Адрес: например, `portal2.cloudapps.co.il`.
   - Service: `HTTP` → `127.0.0.1:8088` (порт из настроек портала).
4. **Access → Applications → Add → Self-hosted** на `portal2…`.
   - Политика Allow: Login method = Duo, плюс список email или группа.
   - Скопировать **Application Audience (AUD) Tag**.
5. **В портале: «ניהול» → «גישה מרחוק».**
   - Заполнить Team domain (`<team>.cloudflareaccess.com`), AUD, прямой адрес и адрес туннеля.
   - Включить функцию и сохранить: nginx получит вход для туннеля.
   - Проверить кнопками «מצב cloudflared» и «מפתחות Cloudflare».
6. **С portal2: «בדיקת הכניסה שלי».** Портал должен показать, что запрос пришёл через туннель, и вывести ваш email из Cloudflare.
7. **По желанию — бесшовный вход.**
   - Включить, выбрать группы.
   - Решить, нужен ли Duo портала после Duo Cloudflare (`trust_cf_mfa`).

**Важно:** через туннель email пользователя в портале должен совпадать с email, под которым он входит в Cloudflare/Duo. Иначе — 401 «משתמש הפורטל אינו המשתמש שאומת ב-Cloudflare». Это касается и обычного входа формой через portal2.

## Тесты

- `backend/tests/test_remote_access.py`: JWT подписываются тестовым RSA-ключом. Проверяются:
  - отсутствие токена, истёкший, чужой `aud`, чужой `iss`, чужой ключ, неизвестный `kid`;
  - чужой пользователь, прямой вход, обход для webhook;
  - автовход и отказы (неизвестный, неактивный, группа не разрешена);
  - `ing=tunnel` на прямом входе;
  - API настроек и применение nginx.
- `tests/test_tls.py`: рендер входа туннеля и удаление заголовков, отказ на плохой `tunnel`.
- `e2e/admin.e2e.cjs`: раздел «גישה מרחוק».
- Живая проверка на dev 2026-10-02 (функция включалась с тестовыми данными и затем выключалась):
  - туннель без JWT → `cf_missing`, поддельный JWT → `cf_invalid`;
  - метка на прямом входе удаляется;
  - `:8088` недоступен с LAN-адреса;
  - после выключения порт закрыт.
