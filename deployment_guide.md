# Подробное руководство по деплою Service Support (Ubuntu Server)

Это руководство поможет тебе развернуть проект на чистой виртуальной машине с Ubuntu Server 24.04 LTS.

## 1. Подготовка системы

Обнови пакеты и установи необходимые зависимости:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-pip python3-venv nodejs npm postgresql postgresql-contrib redis-server nginx git curl
```

## 2. Настройка базы данных (PostgreSQL)

```bash
# Переключись на пользователя postgres
sudo -u postgres psql

# Создай базу данных и пользователя (замени 'your_password' на свой)
CREATE DATABASE servicedesk;
CREATE USER serviceuser WITH PASSWORD 'your_password';
GRANT ALL PRIVILEGES ON DATABASE servicedesk TO serviceuser;
\q
```

## 3. Клонирование и настройка Backend

```bash
git clone https://github.com/AlexMerkushyn/serviceSupport.git
cd serviceSupport/backend

# Создай виртуальное окружение
python3 -m venv venv
source venv/bin/activate

# Установи зависимости
pip install -r requirements.txt

# Опционально: импорт .doc/.odt/.rtf/.xls/.ods в базу знаний конвертируется через LibreOffice
sudo apt install -y libreoffice-writer-nogui libreoffice-calc-nogui
# Опционально: OCR для сканов и PDF с повреждённым текстовым слоем (иврит + английский)
sudo apt install -y tesseract-ocr tesseract-ocr-heb tesseract-ocr-eng

# Настрой .env
cp .env.example .env # Если есть пример, или создай новый
# Обязательно укажи:
# DATABASE_URL=postgresql+asyncpg://serviceuser:your_password@localhost/servicedesk
# REDIS_URL=redis://localhost:6379/0
# SECRET_KEY=сгенерируй_длинную_строку   # минимум 32 символа, иначе API не стартует:
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
# ENCRYPTION_KEY=ключ_Fernet             # для SMTP-паролей:
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# ACCESS_TOKEN_EXPIRE_MINUTES=720        # срок сессии, 12 часов
# DEBUG и SQL_ECHO не включать на production
```

## 4. Сборка Frontend (Production Build)

```bash
cd ../frontend
npm install --legacy-peer-deps
npm run build
# Это создаст папку 'dist', которую будет раздавать Nginx.
# Перед сборкой (prebuild) scripts/install_drawio.sh ставит редактор диаграмм draw.io в vendor/drawio
# (скачивание ≈50 МБ с GitHub при первом запуске, затем проверка версии). Вручную: bash scripts/install_drawio.sh
```

## 5. Настройка Nginx (Reverse Proxy)

Создай конфиг `/etc/nginx/sites-available/servicedesk`:

```nginx
server {
    listen 80;
    server_name your_domain_or_ip;

    # Раздача фронтенда
    location / {
        root /path/to/serviceSupport/frontend/dist;
        try_files $uri $uri/ /index.html;
    }

    # Вложения базы знаний до 600 МБ, импорт документов до 50 МБ (по умолчанию nginx принимает только 1 МБ)
    client_max_body_size 600m;

    # Прокси для API
    location /api {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        # Импорт PDF с OCR / конвертация LibreOffice могут идти несколько минут
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }

    # Вложения KB и KMS отдаются только через API с проверкой прав
    location ^~ /static/attachments/ { return 404; }
    location ^~ /static/kms_attachments/ { return 404; }

    # Редактор диаграмм draw.io (scripts/install_drawio.sh). CORS * нужен: редактор работает
    # в изолированном iframe (sandbox без allow-same-origin) и загружает свои файлы как чужой origin
    location ^~ /drawio/ {
        alias /path/to/serviceSupport/vendor/drawio/;
        add_header Access-Control-Allow-Origin "*" always;
        add_header X-Content-Type-Options "nosniff" always;
        expires 7d;
    }

    # Прокси для статических файлов (uploads: картинки в статьях)
    location /static {
        alias /path/to/serviceSupport/backend/data/uploads;
    }
}
```

Активируй конфиг:
```bash
sudo ln -s /etc/nginx/sites-available/servicedesk /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

## 6. Настройка системных служб (Systemd)

Создай файлы служб в `/etc/systemd/system/`:

1. `servicedesk-api.service` (для FastAPI)
2. `servicedesk-worker.service` (для Celery)

Пример для API (`/etc/systemd/system/servicedesk-api.service`):
```ini
[Unit]
Description=Service Desk API
After=network.target postgresql.service redis.service

[Service]
User=your_user
Group=your_user
WorkingDirectory=/path/to/serviceSupport/backend
# Важно: Включаем системные пути, чтобы были доступны pg_dump, git и др.
Environment="PATH=/path/to/serviceSupport/backend/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ExecStart=/path/to/serviceSupport/backend/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

[Install]
WantedBy=multi-user.target
```

Пример для Worker (`/etc/systemd/system/servicedesk-worker.service`):
```ini
[Unit]
Description=Service Desk Celery Worker
After=network.target postgresql.service redis.service

[Service]
User=your_user
Group=your_user
WorkingDirectory=/path/to/serviceSupport/backend
Environment="PATH=/path/to/serviceSupport/backend/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ExecStart=/path/to/serviceSupport/backend/venv/bin/celery -A app.celery_app worker --loglevel=info

[Install]
WantedBy=multi-user.target
```

3. `servicedesk-beat.service` (планировщик Celery: автобэкап, очистка аудита и корзины KMS, быстрая проверка доменов каждые 5 часов, полная проверка доменов в 01:30 UTC). Файл такой же, как у Worker, но с командой
   `ExecStart=/path/to/serviceSupport/backend/venv/bin/celery -A app.celery_app beat --loglevel=info`

Во всех трёх юнитах рекомендуется `EnvironmentFile=/path/to/serviceSupport/backend/.env`.

Перед первым запуском и после каждого обновления примени миграции:
```bash
cd /path/to/serviceSupport/backend && venv/bin/alembic upgrade head
```

Запусти службы:
```bash
sudo systemctl daemon-reload
sudo systemctl enable servicedesk-api servicedesk-worker servicedesk-beat
sudo systemctl start servicedesk-api servicedesk-worker servicedesk-beat
```

## 8. Настройка SSL (HTTPS) с Let's Encrypt

Для получения бесплатного SSL-сертификата используй **Certbot**. Это безопасно, бесплатно и признано стандартом индустрии.

### Требования:
- У тебя должно быть доменное имя (например, `service.yourcompany.com`).
- Домен должен быть направлен (A-запись) на IP-адрес твоего сервера.

### Шаги:

1. **Установи Certbot:**
   ```bash
   sudo apt install certbot python3-certbot-nginx -y
   ```

2. **Получи и настрой сертификат:**
   Certbot сам проверит домен и обновит конфиг Nginx:
   ```bash
   sudo certbot --nginx -d your_domain_name
   ```
   *Следуй инструкциям на экране (введи почту и согласись с условиями).*

3. **Проверь авто-продление:**
   Сертификаты выдаются на 90 дней, но Certbot обновляет их автоматически. Проверить это можно командой:
   ```bash
   sudo certbot renew --dry-run
   ```

## 9. Установка Google Antigravity

На новой VM установи расширение или CLI версию Google Antigravity, чтобы я мог подключиться и помогать тебе в реальном времени!


## Мониторинг доменов: сетевые требования (с 2026-09-27)
Серверу нужны исходящие соединения: DNS (53/udp+tcp, в том числе напрямую к авторитетным серверам и AXFR), WHOIS (43/tcp), HTTPS (443) к RDAP, crt.sh, Cert Spotter, HackerTarget, Shodan InternetDB и опциональным интеграциям (Cloudflare, VirusTotal и т.д.), SMTP (25/tcp) к почтовым серверам доменов. Для запросов к Spamhaus нужен собственный резолвер (systemd-resolved или unbound), а не публичный 8.8.8.8 — иначе Spamhaus отвечает «запрос отклонён». После обновления перезапустить **api, worker и beat** (новые задачи Celery). После смены `ENCRYPTION_KEY` заново ввести SMTP-пароль модуля и ключи интеграций.

## Двухфакторный вход (Duo), с 2026-09-27
- Нужен исходящий HTTPS к `api-*.duosecurity.com`. Пакет `duo_universal` ставится вместе с `requirements.txt`.
- В Duo Admin Panel создаётся приложение **Web SDK**. Его Client ID, Client Secret и API hostname вводятся в портале: «ניהול משתמשים» → «אימות דו-שלבי (Duo)». Там же указывается «כתובת הפורטל» — HTTPS-адрес портала, например `https://getupway.com`. Duo возвращает браузер на `<адрес>/login/duo-callback`.
- nginx: маршрут `/login/duo-callback` — это обычная страница SPA; он работает через тот же `try_files … /index.html`.
- Без Redis вход с 2FA невозможен: сервис `redis` должен работать.

## SSL сайта портала (с 2026-09-28)
1. Один раз на каждом сервере: `sudo bash scripts/install_tls_helper.sh`. С флагом `--diff` скрипт покажет, как портал перепишет текущий файл nginx. Скрипт ставит помощник `/usr/local/sbin/servicedesk-nginx` и правило sudoers только для него. Текущий nginx не меняется.
2. После изменений в `scripts/tls/servicedesk-nginx` скрипт нужно запустить снова: помощник копируется, а не берётся из репозитория.
3. Дальше всё делается в портале: «תעודת SSL של הפורטל» (Creator). Первое «החל על האתר» переводит файл сайта nginx под управление портала; прежний файл сохраняется в `/etc/servicedesk/backup/`. Если в текущем файле уже есть HTTPS, сначала загрузите или выпустите сертификат и применяйте с включённым HTTPS.
4. Let's Encrypt HTTP-01: имя сайта должно указывать на сервер, а порт 80 должен быть доступен из интернета. DNS-01: нужна интеграция Cloudflare в модуле доменов, токену нужно право Zone:DNS:Edit.
5. Сертификаты и ключи лежат в `backend/data/tls/`. Бэкап `pg_dump` их не содержит: при переносе сервера копируйте этот каталог или выпустите сертификаты заново.

## Портал за pfSense на нестандартных портах (пример production, 2026-09-29)
Исходные данные: имя `portal.cloudapps.co.il`, внешний IP 37.19.114.115 (порты 80 и 443 на нём заняты другими сервисами), портал на 172.22.15.120.

1. **Cloudflare DNS:** запись A `portal.cloudapps.co.il` → `37.19.114.115`, режим **DNS only** (серое облако). Прокси Cloudflare не пропускает порт 11443.
2. **pfSense → Firewall → NAT → Port Forward**, два правила, у каждого «Filter rule association: Add associated filter rule»:
   - WAN, TCP, Destination «WAN address», порт **11443** → Redirect target IP `172.22.15.120`, порт **11443**. nginx портала слушает и 443, и внешний порт, поэтому один и тот же адрес работает и снаружи, и внутри.
   - По желанию: WAN, TCP, порт **8080** → `172.22.15.120`, порт **80**. Нужно только для того, чтобы `http://portal.cloudapps.co.il:8080` перенаправлял на HTTPS.
3. **Доступ изнутри сети по тому же имени**, один из вариантов:
   - **Services → DNS Resolver → Host Overrides:** `portal.cloudapps.co.il` → `172.22.15.120`;
   - или **System → Advanced → Firewall & NAT → NAT Reflection mode = Pure NAT**.
4. **Сертификат:** в портале «מעקב דומיינים → אינטגרציות» добавьте Cloudflare с токеном, у которого есть право **Zone:DNS:Edit** на зону `cloudapps.co.il`. Затем «תעודת SSL של הפורטל» → Let's Encrypt → имя `portal.cloudapps.co.il` → проверка **DNS (Cloudflare)**. Порт 80 снаружи для этого не нужен.
5. **Настройки сайта:** имена `portal.cloudapps.co.il` и `172.22.15.120` (плюс `localhost`), выберите сертификат, «פורט HTTPS חיצוני» = **11443**. Сначала примените **без** перенаправления, откройте `https://portal.cloudapps.co.il:11443`, потом включите перенаправление.
6. **Duo:** «כתובת הפורטל» = `https://portal.cloudapps.co.il:11443`. Duo вернёт браузер на `…:11443/login/duo-callback`.
