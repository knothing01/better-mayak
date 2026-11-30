#!/bin/sh
# Restore a backup INTO AN EMPTY database:  ./scripts/restore.sh backups/mayak-XXXX.sql.gz
# (stop api/worker first:  docker compose stop api worker web)
set -eu
cd "$(dirname "$0")/.."
. ./.env 2>/dev/null || true
[ -f "${1:-}" ] || { echo "usage: $0 <backup.sql.gz>"; exit 1; }
gunzip -c "$1" | docker compose exec -T db psql -U "${POSTGRES_USER:-mayak}" -d "${POSTGRES_DB:-mayak}" -v ON_ERROR_STOP=1
echo "restored $1"
