@echo off
echo Starting Services...

cd /d "c:\Users\user\my project\Service"
echo Starting Docker containers (db, redis)...
docker-compose up -d db redis

cd /d "c:\Users\user\my project\Service\backend"
echo Repairing database schema...
venv\Scripts\python.exe force_fix_db_v3.py

echo Starting Backend...
start "Backend" venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload

echo Starting Worker...
start "Worker" venv\Scripts\python.exe -m celery -A app.worker worker --loglevel=info

echo Services started. Please wait 1-2 minutes for initialization.
pause
