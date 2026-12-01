#!/bin/bash
# Stops everything start.command launched: the launcher itself, API, site, an in-progress build, Postgres.
ROOT="$(cd "$(dirname "$0")" && pwd)"
RUN="$ROOT/.run"
[ -f "$RUN/lock.pid" ] && kill "$(cat "$RUN/lock.pid")" 2>/dev/null
pkill -f "$ROOT/start.command" 2>/dev/null
pkill -f "$RUN/venv/bin/uvicorn" 2>/dev/null
pkill -f "$RUN/venv/bin/pip" 2>/dev/null
pkill -f "$ROOT/web/.next/standalone/server.js" 2>/dev/null
pkill -f "$ROOT/web/node_modules" 2>/dev/null
for f in web api; do [ -f "$RUN/$f.pid" ] && kill "$(cat "$RUN/$f.pid")" 2>/dev/null; done
sleep 1
for c in /Applications/Postgres.app/Contents/Versions/latest/bin /Applications/Postgres.app/Contents/Versions/*/bin \
         /opt/homebrew/opt/postgresql@16/bin /opt/homebrew/bin /usr/local/bin; do
  [ -x "$c/pg_ctl" ] && { "$c/pg_ctl" -D "$RUN/pgdata" -m fast stop 2>/dev/null; break; }
done
rm -f "$RUN/api.pid" "$RUN/web.pid" "$RUN/url" "$RUN/lock.pid"
echo "Better Mayak stopped. You can close this window."
