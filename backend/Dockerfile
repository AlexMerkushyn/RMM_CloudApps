FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install PostgreSQL client for pg_dump/pg_restore
RUN apt-get update && apt-get install -y postgresql-client && rm -rf /var/lib/apt/lists/*

COPY . .

# Command will be overridden by docker-compose for worker/web choice
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
