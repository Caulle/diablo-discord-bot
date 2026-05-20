#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${PROJECT_DIR:-/opt/diablo-bot}"
BACKUP_DIR="${BACKUP_DIR:-${PROJECT_DIR}/backups}"
DATABASE_PATH="${DATABASE_PATH:-${PROJECT_DIR}/data/bot.sqlite3}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"

if [[ ! -f "${DATABASE_PATH}" ]]; then
  echo "Database not found at ${DATABASE_PATH}."
  exit 0
fi

timestamp="$(date +%Y%m%d-%H%M%S)"
backup_path="${BACKUP_DIR}/bot-${timestamp}.sqlite3"

sqlite3 "${DATABASE_PATH}" ".backup '${backup_path}'"
gzip -f "${backup_path}"
sqlite3 "${DATABASE_PATH}" "PRAGMA busy_timeout=30000; PRAGMA wal_checkpoint(TRUNCATE);"
find "${BACKUP_DIR}" -type f -name 'bot-*.sqlite3.gz' -mtime "+${RETENTION_DAYS}" -delete

echo "Database backup created at ${backup_path}.gz"
