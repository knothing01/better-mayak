#!/bin/bash
# Better Mayak — local run on macOS without Docker.
# Double-click in Finder. Uses Postgres.app binaries (private cluster in .run/, port 5433),
# a Python venv for the API and a production Next.js build for the site.
# No Redis needed: REDIS_URL is empty, so rate limits live in memory and the Celery worker is not started.
# Stop: close this window, press Ctrl+C, or double-click stop.command.

set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
RUN="$ROOT/.run"
mkdir -p "$RUN"
LOG="$RUN/start.log"
exec > >(tee "$LOG") 2>&1

say()  { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }
fail() { echo; echo "!!! ERROR: $*"; echo "Log: $LOG"; read -r -p "Press Enter to close..." || true; exit 1; }

# ---------- single instance + cleanup ----------
LOCK="$RUN/lock.pid"
if [ -f "$LOCK" ] && kill -0 "$(cat "$LOCK")" 2>/dev/null; then
  echo "Better Mayak is already running (pid $(cat "$LOCK"))."
  [ -f "$RUN/url" ] && open "$(cat "$RUN/url")"
  exit 0
fi
echo $$ > "$LOCK"
# leftovers from a previous run that was not stopped cleanly
pkill -f "$RUN/venv/bin/uvicorn" 2>/dev/null
pkill -f "$ROOT/web/.next/standalone/server.js" 2>/dev/null
rm -f "$RUN/url"
API_PID=""; WEB_PID=""; PGBIN=""; PGDATA="$RUN/pgdata"
cleanup() {
  echo; echo "Stopping..."
  [ -n "$WEB_PID" ] && kill "$WEB_PID" 2>/dev/null
  [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null
  [ -n "$PGBIN" ] && "$PGBIN/pg_ctl" -D "$PGDATA" -m fast stop >/dev/null 2>&1
  rm -f "$RUN/api.pid" "$RUN/web.pid" "$RUN/url" "$LOCK"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
for d in "$HOME"/.nvm/versions/node/*/bin; do [ -d "$d" ] && PATH="$d:$PATH"; done

DB_PORT=5433
pick_port() { local p=$1; while lsof -nP -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1; do p=$((p+1)); done; echo "$p"; }

# ---------- Postgres ----------
say "Postgres"
for c in /Applications/Postgres.app/Contents/Versions/latest/bin /Applications/Postgres.app/Contents/Versions/*/bin \
         /opt/homebrew/opt/postgresql@16/bin /opt/homebrew/bin /usr/local/bin; do
  [ -x "$c/pg_ctl" ] && [ -x "$c/initdb" ] && { PGBIN="$c"; break; }
done
[ -n "$PGBIN" ] || fail "Postgres не найден. Установите Postgres.app (https://postgresapp.com)."
echo "binaries: $PGBIN"
if [ ! -f "$PGDATA/PG_VERSION" ]; then
  "$PGBIN/initdb" -D "$PGDATA" -U mayak --auth=trust -E UTF8 --locale=C >/dev/null || fail "initdb"
fi
if ! "$PGBIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
  lsof -nP -iTCP:$DB_PORT -sTCP:LISTEN >/dev/null 2>&1 && fail "порт $DB_PORT занят другим процессом"
  "$PGBIN/pg_ctl" -D "$PGDATA" -l "$RUN/postgres.log" -w \
    -o "-p $DB_PORT -c listen_addresses=127.0.0.1 -k '$RUN'" start || fail "Postgres не запустился, см. $RUN/postgres.log"
fi
"$PGBIN/psql" -h 127.0.0.1 -p $DB_PORT -U mayak -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='mayak'" | grep -q 1 \
  || "$PGBIN/createdb" -h 127.0.0.1 -p $DB_PORT -U mayak mayak || fail "createdb"
echo "ok: 127.0.0.1:$DB_PORT"

# ---------- Python / API ----------
say "Python"
PY=""
for c in python3.13 python3.12 python3.11 "$HOME/anaconda3/bin/python3" "$HOME/miniconda3/bin/python3" \
         "$HOME/opt/anaconda3/bin/python3" /opt/anaconda3/bin/python3 /opt/homebrew/anaconda3/bin/python3 python3; do
  p="$(command -v "$c" 2>/dev/null || true)"; [ -n "$p" ] || continue
  if "$p" -c 'import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] < (3,14) else 1)' 2>/dev/null; then PY="$p"; break; fi
done
if [ -z "$PY" ] && command -v uv >/dev/null; then
  uv python install 3.12 && PY="$(uv python find 3.12)"
fi
[ -n "$PY" ] || fail "Нужен Python 3.11–3.13. Установите с https://www.python.org/downloads/ и запустите снова."
echo "using $PY ($("$PY" --version))"
VENV="$RUN/venv"
if [ ! -x "$VENV/bin/uvicorn" ] || [ "$ROOT/backend/pyproject.toml" -nt "$VENV/.installed" ]; then
  [ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV" || fail "venv"
  "$VENV/bin/python" -m pip install --upgrade pip setuptools wheel || fail "pip upgrade"
  "$VENV/bin/python" -m pip install -e "$ROOT/backend" || fail "pip install"
  touch "$VENV/.installed"
fi

[ -f "$ROOT/.env" ] || fail "нет файла .env (скопируйте .env.example в .env)"
cp "$ROOT/.env" "$ROOT/backend/.env"
export DATABASE_URL="postgresql+psycopg://mayak@127.0.0.1:$DB_PORT/mayak"
export REDIS_URL=""
export ENV=dev

API_PORT=$(pick_port 8000)
WEB_PORT=$(pick_port 3000)
[ "$WEB_PORT" = "$API_PORT" ] && WEB_PORT=$(pick_port $((API_PORT+1)))
export CORS_ORIGINS="[\"http://localhost:$WEB_PORT\"]"

cd "$ROOT/backend"
say "Миграции БД"
"$VENV/bin/alembic" upgrade head || fail "alembic"
if grep -qE '^DEMO_MODE=true' "$ROOT/.env"; then "$VENV/bin/python" -m app.seed_demo || echo "demo seed skipped"; fi

say "API на :$API_PORT"
"$VENV/bin/uvicorn" app.main:app --host 127.0.0.1 --port "$API_PORT" > "$RUN/api.log" 2>&1 &
API_PID=$!
echo $API_PID > "$RUN/api.pid"
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$API_PORT/health" >/dev/null && break; sleep 0.5; done
curl -sf "http://127.0.0.1:$API_PORT/health" || { tail -30 "$RUN/api.log"; fail "API не отвечает"; }
echo

# ---------- Node / site ----------
say "Node.js"
command -v node >/dev/null || fail "Нужен Node.js 20.9+ (https://nodejs.org). API уже работает на http://127.0.0.1:$API_PORT/docs"
NODE_MAJOR=$(node -p 'process.versions.node.split(".")[0]')
NODE_MINOR=$(node -p 'process.versions.node.split(".")[1]')
{ [ "$NODE_MAJOR" -gt 20 ] || { [ "$NODE_MAJOR" -eq 20 ] && [ "$NODE_MINOR" -ge 9 ]; }; } \
  || fail "Node $(node -v) слишком старый, нужен 20.9+ (https://nodejs.org)"
echo "node $(node -v)"
cd "$ROOT/web"
export NEXT_TELEMETRY_DISABLED=1
if [ ! -d node_modules/next ] || [ package-lock.json -nt node_modules/.installed ]; then
  say "npm ci (первый запуск — 1–2 мин)"
  npm ci --no-audit --no-fund || fail "npm ci"
  touch node_modules/.installed
fi
BUILD_STAMP="api=$API_PORT"
if [ ! -f .next/standalone/server.js ] || [ "$(cat .next/.built-for 2>/dev/null)" != "$BUILD_STAMP" ] \
   || [ -n "$(find src next.config.ts package.json -newer .next/.built-for 2>/dev/null | head -1)" ]; then
  say "Сборка сайта (1–2 мин)"
  rm -rf .next
  API_INTERNAL_URL="http://127.0.0.1:$API_PORT" npm run build || fail "next build"
  cp -R .next/static .next/standalone/.next/static
  [ -d public ] && cp -R public .next/standalone/public
  echo "$BUILD_STAMP" > .next/.built-for
fi

say "Сайт на :$WEB_PORT"
PORT=$WEB_PORT HOSTNAME=127.0.0.1 NODE_ENV=production node .next/standalone/server.js > "$RUN/web.log" 2>&1 &
WEB_PID=$!
echo $WEB_PID > "$RUN/web.pid"


for _ in $(seq 1 60); do curl -sf -o /dev/null "http://127.0.0.1:$WEB_PORT/login" && break; sleep 0.5; done
curl -sf -o /dev/null "http://127.0.0.1:$WEB_PORT/login" || { tail -30 "$RUN/web.log"; fail "site did not start"; }
URL="http://localhost:$WEB_PORT"
echo "$URL" > "$RUN/url"
printf "\n\033[1;32mГотово: %s\033[0m\n" "$URL"
echo "Демо-вход: demo@example.com / demo-password (или зарегистрируйтесь)"
echo "API docs: http://127.0.0.1:$API_PORT/docs"
echo "Логи: $RUN/api.log, $RUN/web.log"
echo "Чтобы остановить — закройте это окно или нажмите Ctrl+C."
open "$URL"
wait "$API_PID" "$WEB_PID"
