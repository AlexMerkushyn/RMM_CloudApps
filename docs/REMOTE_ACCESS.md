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

Пути без Access (`bypass_paths`) по умолчанию — `/api/whatsapp/webhook/`. Сейчас это ни на что не влияет: WhatsApp через туннель не работает. Путь нужен на будущее, вместе с политикой Bypass в Cloudflare.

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
