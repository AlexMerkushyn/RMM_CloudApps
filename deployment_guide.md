# Глобальное руководство по деплою Service Support (Ubuntu Server) - v1.2.0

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
# DATABASE_URL=postgresql+asyncpg://serviceuser:your_password@localhost/servicedesk
# REDIS_URL=redis://localhost:6379/0
# SECRET_KEY=сгенерируй_длинную_строку
```

## 4. Сборка Frontend (Production Build)

```bash
cd ../frontend
npm install
npm run build
```

## 5. Настройка Nginx

Создай конфиг в `/etc/nginx/sites-available/servicedesk`.

## 6. Настройка Systemd

Создай службы для uvicorn и celery.

Подробности в README.md.
