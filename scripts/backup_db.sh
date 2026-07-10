#!/usr/bin/env bash
#
# Резервное копирование БД (раздел 9 ТЗ).
# Делает pg_dump, сжимает, кладёт в локальную папку и (опционально) в S3-совместимое
# хранилище через AWS CLI. Старые локальные бэкапы старше RETENTION_DAYS удаляются.
#
# Использование:
#   DATABASE_URL=postgresql://user:pass@host:5432/dbname ./scripts/backup_db.sh
#
# Настройка по расписанию (пример cron — ежедневно в 03:00):
#   0 3 * * * DATABASE_URL=... /path/to/project/scripts/backup_db.sh >> /var/log/db_backup.log 2>&1

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/specialists_platform}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
S3_BUCKET="${S3_BACKUP_BUCKET:-}"   # если задано — бэкап дополнительно загружается в S3
TIMESTAMP="$(date +%Y-%m-%d_%H-%M-%S)"
FILENAME="db_backup_${TIMESTAMP}.sql.gz"

if [ -z "${DATABASE_URL:-}" ]; then
  echo "ERROR: переменная DATABASE_URL не задана" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"

echo "[$(date)] Начинаю бэкап -> ${BACKUP_DIR}/${FILENAME}"
pg_dump --dbname="$DATABASE_URL" --format=plain | gzip > "${BACKUP_DIR}/${FILENAME}"
echo "[$(date)] Бэкап создан: $(du -h "${BACKUP_DIR}/${FILENAME}" | cut -f1)"

if [ -n "$S3_BUCKET" ]; then
  if command -v aws >/dev/null 2>&1; then
    echo "[$(date)] Загружаю в S3: s3://${S3_BUCKET}/${FILENAME}"
    aws s3 cp "${BACKUP_DIR}/${FILENAME}" "s3://${S3_BUCKET}/${FILENAME}"
  else
    echo "WARNING: aws CLI не найден, пропускаю загрузку в S3" >&2
  fi
fi

echo "[$(date)] Удаляю локальные бэкапы старше ${RETENTION_DAYS} дней"
find "$BACKUP_DIR" -name "db_backup_*.sql.gz" -mtime +"$RETENTION_DAYS" -delete

echo "[$(date)] Готово."
