# Better Mayak — аналитика Wildberries

A website for Wildberries sellers:

- **Any product** (paste an article or link): public data, rating and review dynamics, and an **estimate** of sales for any period.
- **Your own store** (official WB API token): P&L per SKU, unit economics, ABC, stocks and days left, supply plan, and a sales forecast with its error measured on your data.

UI in Russian; English can be added in `web/src/lib/i18n.tsx`.

> **What is real and what is estimated** (details in [DATA_SOURCES.md](DATA_SOURCES.md))
> - **Exact:** product name, brand, category, seller and INN, rating, number of ratings, review dates, and everything about *your own* store (from your WB token).
> - **Not available server-side:** competitors' live price and search position. WB serves them only to a real browser and blocks servers (403). This project does not bypass that. A price you type in is stored as history.
> - **Estimated, always labeled «оценка» with a range:** competitors' sales. WB stopped publishing sales and real stock in Sept 2025.

Status, test results and known limits: [PROGRESS.md](PROGRESS.md). Design decisions: [DECISIONS.md](DECISIONS.md).

## Layout

```
backend/   FastAPI · SQLAlchemy · Alembic · Celery · PostgreSQL/TimescaleDB · Redis   (Python 3.12)
web/       Next.js 16 · TypeScript · Tailwind 4 · Recharts · SWR
deploy/    Caddyfile (HTTPS reverse proxy)
scripts/   backup.sh / restore.sh
e2e/       headless-browser end-to-end check
```

## Quick test: product analysis (paste an article or link)

```bash
git clone https://github.com/knothing01/better-mayak && cd better-mayak
cp .env.example .env
docker compose up --build          # first build ≈ 3–5 min
```

1. Open **http://localhost:3000** and register (any email, password ≥ 8 characters).
2. On **Товары**, paste a WB article (`16001948`) or a link (`https://www.wildberries.ru/catalog/16001948/detail.aspx`) and press **Анализировать**.
3. The product page shows:
   - **Продажи (оценка):** buyouts per day and for 30 days, plus revenue, each as a mid value and a range. Switch between the whole card (all colours) and this colour.
   - **Продажи по дням/неделям:** a chart with an uncertainty band.
   - Star distribution, data window, rating count, written reviews per day, and price history.
   - A period estimator (any date range).
4. Press **Отслеживать**. From then on the server snapshots the product daily. After 1–2 weeks the estimate switches to rating-count growth, which is more accurate, and the charts get longer.

Revenue needs a price. The server cannot see WB's live price, so type the price you see on WB into "ваша цена" or "Цена на WB сейчас". Until you do, WB's frozen archive price (up to 20.09.2026) is used and labelled.

**No Docker?** Install Docker Desktop, or run backend and web natively (see Development).

**Offline demo:** set `WB_REPLAY_DIR=/app/tests/fixtures/wb` to answer WB requests from captured real responses. This is dev-only and refused when `ENV=prod`.

## Run on a Mac without Docker

Needs Postgres.app, Python 3.11–3.13 and Node.js 20.9+. Redis is not needed.

1. Copy `.env.example` to `.env` and set `JWT_SECRET` and `SECRETS_KEY`.
2. Double-click `start.command`. The first run takes 2–3 min: venv, `npm ci`, build. The site then opens at http://localhost:3000.
3. To stop: close the Terminal window, or double-click `stop.command`.

Everything lives in `.run/`: database, venv, logs. The built-in scheduler snapshots tracked products every 6 h while the app is running. A computer that is off measures nothing.

## Run locally (one command)

Requirements: Docker with Compose v2.

```bash
cp .env.example .env
# set SECRETS_KEY (needed to connect a real WB token):
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:3000 | website. With `DEMO_MODE=true`, log in as **demo@example.com / demo-password** (synthetic data, marked «Демо») |
| http://localhost:8000/docs | API (OpenAPI) |
| http://localhost:8000/health | health check (DB + Redis) |

Services:
- `db`: Postgres 16 + TimescaleDB
- `redis`
- `api`: runs migrations, seeds demo data when `DEMO_MODE=true`, then serves the API
- `worker`: Celery with the embedded scheduler; runs the daily product snapshots, store sync every 6 h, hourly scraping monitor and weekly estimator calibration
- `web`: the Next.js site; proxies `/api` to `api`

## Connect your WB store

1. In the WB seller cabinet go to **Настройки → Доступ к API** and create a token with read access to **Статистика, Финансы, Аналитика, Продвижение**.
2. On the site go to **Настройки → API-токен Wildberries → Подключить**. The token is encrypted with `SECRETS_KEY` (Fernet); it is never logged or shown again.
3. The first sync takes about 5–15 min, because WB allows about 1 request/min per method. Progress is shown per dataset.
4. Enter **себестоимость** (cost price) in the table, or upload a CSV:

   ```
   Артикул продавца;Себестоимость;Дата
   ART-001;310,50;01.11.2026
   ```

   `Артикул WB` works instead of `Артикул продавца`. The date column is optional. Excel's `;` and `,` decimals are fine.

## Deploy to one VPS with HTTPS

Recommended (not yet tried on a real VPS — see PROGRESS.md): Ubuntu 24.04, 2 vCPU / 4 GB RAM, Docker installed.

```bash
git clone <repo> /opt/better-mayak && cd /opt/better-mayak
cp .env.example .env
```

Edit `.env`:
- `DOMAIN`, `ACME_EMAIL`
- `POSTGRES_PASSWORD`, `JWT_SECRET`, `SECRETS_KEY` (all new random values)
- `DEMO_MODE=false`, `ENV=prod`

Then:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

- Point the domain's DNS **A record** to the server and open ports **80 and 443**. Caddy gets and renews Let's Encrypt certificates automatically.
- Only Caddy is exposed. It routes `/api/*` and `/health` to the API and everything else to the site.
- Logs: `docker compose logs -f api worker` (JSON).

**Updating:** `git pull && docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`. Migrations run on API start.

### Backups

```bash
./scripts/backup.sh       # pg_dump → backups/mayak-<time>.sql.gz, keeps 14 days
```

- Cron, daily at 02:15: `15 2 * * * cd /opt/better-mayak && ./scripts/backup.sh >> backups/backup.log 2>&1`
- Copy `backups/` off the server (e.g. `rclone` to S3-compatible storage). A backup on the same disk is not a backup.
- **Restore** into an empty DB: `docker compose stop api worker web && ./scripts/restore.sh backups/<file>.sql.gz && docker compose up -d`.
- Store `SECRETS_KEY` separately from the backups. Without it, encrypted tokens can't be read and users simply reconnect.

### Monitoring

- `GET /health` returns 200 when the DB and Redis are reachable. Point an uptime checker at `https://DOMAIN/health`.
- Every request to WB public data is recorded in `fetch_log`. Every hour the worker checks the success rate per source over 24 h. Below `MONITOR_MIN_SUCCESS_RATE` (80%) it logs `scraping_success_rate_low`, and sends a Telegram message if `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set. That usually means WB changed something: compare with DATA_SOURCES.md.
- After any 403/429/anti-bot page, the tracker stops calling that host for 6 h. It never works around it.

## Development

```bash
# backend
cd backend && uv venv -p 3.12 .venv && . .venv/bin/activate && uv pip install -e ".[dev]"
export TEST_DATABASE_URL=postgresql+psycopg://USER@localhost:5432/mayak_test   # wiped by tests
export TEST_REDIS_URL=redis://localhost:6379/15
pytest --cov=app && ruff check . && mypy app

# web (proxies /api to API_INTERNAL_URL, default http://localhost:8000)
cd web && npm install && npm run dev        # http://localhost:3000
npm run lint && npm run build

# end-to-end in a headless browser (needs the stack running with DEMO_MODE=true)
pip install playwright && playwright install chromium && python e2e/run.py
```

## API overview

| Area | Endpoints |
|---|---|
| Auth | `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `PUT /api/v1/auth/me/consent` |
| Any product | `POST /api/v1/lookup {ref}` (article or link), `GET/POST /api/v1/products`, `DELETE /api/v1/products/{id}` |
| | `GET /api/v1/products/{id}/history`, `/reviews?start&end`, `/estimate?start&end&price_minor` |
| | `POST /api/v1/observations/products` (manual price) |
| Keywords | `GET/POST/DELETE /api/v1/keywords`, `GET /api/v1/keywords/{id}/positions` (needs observed search results) |
| Own store | `POST /api/v1/seller/wb/connect`, `GET /api/v1/seller/status`, `POST /api/v1/seller/sync`, `DELETE /api/v1/seller/wb` |
| | `GET/PUT /api/v1/seller/cost-prices`, `POST /api/v1/seller/cost-prices/import`, `PUT /api/v1/seller/settings` |
| | `GET /api/v1/store/summary?start&end`, `/supply?target_days&lead_days`, `/forecast?nm_id&horizon` |

Money in the API is in kopecks (`*_minor`).
