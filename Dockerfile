FROM python:3.12-slim

WORKDIR /app

# psycopg2/asyncpg собираются из исходников без этих системных пакетов
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Конкретная команда запуска переопределяется в docker-compose.yml per-service
CMD ["python", "-m", "app.bot.main"]
