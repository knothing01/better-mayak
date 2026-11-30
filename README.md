# Better Mayak

Marketplace analytics for Wildberries sellers: a Chrome extension that overlays analytics on WB pages, a backend that tracks products over time and connects to sellers' official APIs, and a web dashboard.

> Status: Phase 1 (backend + tracker) done. See [PROGRESS.md](PROGRESS.md) for what works and what doesn't, [DATA_SOURCES.md](DATA_SOURCES.md) for which data actually exists, and [DECISIONS.md](DECISIONS.md) for the choices made.

## What data is real and what is estimated

- **Exact:** product name, brand, category, seller (with INN), rating, review count, review dates, your own sales/finance (via your WB API token, Phase 3).
- **Exact, from the extension only:** live price, search position. The server cannot read these without bypassing WB anti-bot protection, which this project does not do.
- **Estimated (always labeled «оценка», with a range):** competitors' sales. WB stopped publishing sales and real stock in Sept 2025.

## Repository layout

```
backend/     FastAPI + SQLAlchemy + Alembic + Celery (Python 3.12)
extension/   Chrome MV3 extension (Phase 2)
web/         Next.js dashboard (Phase 5)
```

## Run locally with Docker

```bash
cp .env.example .env          # then set JWT_SECRET
docker compose up --build
```

- API docs: http://localhost:8000/docs
- Health: http://localhost:8000/health

Services:
- `db`: PostgreSQL 16 + TimescaleDB
- `redis`
- `api`: runs migrations, then uvicorn
- `worker`: Celery with the embedded beat scheduler; runs the daily snapshot job at `TRACKER_CRON`

## Backend development without Docker

```bash
cd backend
uv venv -p 3.12 .venv && . .venv/bin/activate
uv pip install -e ".[dev]"
export DATABASE_URL=postgresql+psycopg://USER@localhost:5432/mayak REDIS_URL=redis://localhost:6379/0
alembic upgrade head
uvicorn app.main:app --reload
celery -A app.worker worker -B --loglevel=INFO      # second terminal
```

### Tests

The tests need a real PostgreSQL and Redis. All WB HTTP calls are mocked with fixtures captured from real responses.

```bash
export TEST_DATABASE_URL=postgresql+psycopg://USER@localhost:5432/mayak_test   # will be wiped!
export TEST_REDIS_URL=redis://localhost:6379/15
pytest --cov=app
ruff check . && mypy app
```

## API overview (v1)

| Method | Path | What |
|---|---|---|
| POST | `/api/v1/auth/register`, `/api/v1/auth/login` | email + password → JWT |
| GET | `/api/v1/auth/me` | current user |
| PUT | `/api/v1/auth/me/consent` | opt in/out of anonymized data sharing |
| POST | `/api/v1/lookup` `{ref}` | **paste an article or link** → public product card now |
| GET/POST | `/api/v1/products` | list / track products |
| DELETE | `/api/v1/products/{id}` | stop tracking |
| GET | `/api/v1/products/{id}/history?days=` | price, rating and daily review series |
| GET | `/api/v1/products/{id}/reviews?start=&end=` | reviews in a period (+ whether coverage is complete) |
| GET/POST/DELETE | `/api/v1/keywords` | tracked search queries |
| GET | `/api/v1/keywords/{id}/positions` | daily best position of your tracked products |
| POST | `/api/v1/observations/products`, `/api/v1/observations/search` | data sent by the extension |

Deployment, extension loading, backups and monitoring docs come in Phase 6.
