#!/bin/sh
# Daily Postgres backup with 14-day retention. Cron example (as the deploy user):
#   15 2 * * *  cd /opt/better-mayak && ./scripts/backup.sh >> backups/backup.log 2>&1
set -eu
cd "$(dirname "$0")/.."
. ./.env 2>/dev/null || true
DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
mkdir -p "$DIR"
FILE="$DIR/mayak-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-mayak}" -d "${POSTGRES_DB:-mayak}" --no-owner --format=plain \
  | gzip -9 > "$FILE.partial"
mv "$FILE.partial" "$FILE"
find "$DIR" -name 'mayak-*.sql.gz' -mtime +"$KEEP_DAYS" -delete
echo "$(date -u +%FT%TZ) backup ok: $FILE ($(du -h "$FILE" | cut -f1))"
