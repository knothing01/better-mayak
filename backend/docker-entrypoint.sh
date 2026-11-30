#!/bin/sh
set -e
alembic upgrade head
if [ "${DEMO_MODE:-false}" = "true" ]; then
  python -m app.seed_demo || echo "demo seed skipped"
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'
