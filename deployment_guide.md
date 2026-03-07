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

# Настрой .env
cp .env.example .env # Если есть пример, или создай новый
# Обязательно укажи:
# DATABASE_URL=postgresql+asyncpg://serviceuser:your_password@localhost/servicedesk
# REDIS_URL=redis://localhost:6379/0
# SECRET_KEY=сгенерируй_длинную_строку
```

## 4. Сборка Frontend (Production Build)

```bash
cd ../frontend
npm install
npm run build
# Это создаст папку 'dist', которую будет раздавать Nginx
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

    # Прокси для API
    location /api {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # Прокси для статических файлов (uploads)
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
ExecStart=/path/to/serviceSupport/backend/venv/bin/celery -A app.worker worker --loglevel=info

[Install]
WantedBy=multi-user.target
```

Запусти службы:
```bash
sudo systemctl daemon-reload
sudo systemctl enable servicedesk-api servicedesk-worker
sudo systemctl start servicedesk-api servicedesk-worker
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
