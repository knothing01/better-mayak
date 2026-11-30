# PROGRESS.md

## Phase 0 — Data source verification — DONE (2026-11-30)

**What was actually run**
- Opened real WB pages (search "футболка", product 1845488855, reviews of 16001948) and Ozon pages (search, product 5914274104) in a desktop browser. Recorded every data request and read each page's embedded data.
- Fetched WB static files from the page context: `card.json` 200, `sellers.json` 200, `price-history.json` 200 (older product) / 404 (new product), `feedbacks1/2.wb.ru` 200, static review list 200 (768 KB).
- Re-sent WB's own `u-card/detail` and `u-search` requests from the page: **403** both times, meaning they are anti-bot protected. Stopped probing there.
- Researched the WB and Ozon seller API docs and the 2026 changes.

**What works / is confirmed** → see DATA_SOURCES.md §2–3 (✅ rows).

**What doesn't / is limited**
- No server-side live WB price, stock or search (403 on replay). WB `price-history.json` is frozen at 2026-09-20 (4 of 4 older products) and 404s for new ones. **Consequence: a daily price series for a tracked SKU exists only if someone with the extension opens that product page.** The server alone can track rating and review count daily, but not price. Public stock is capped at 100. No sales data for other sellers. WB Russian warehouses are aggregated. Ozon storefront is challenge-protected and regional (am.ozon.com / AMD from an Armenian IP).
- No seller-API call has been made yet (no credentials).
- This cloud workspace cannot reach WB/Ozon hosts (outbound allowlist). Live checks have to run in your browser or on your machine/VPS.

**Open questions for you**
1. **Where should the code live?** A folder on your computer (I can work there directly, and `docker compose up` / loading the extension then happen locally) or a GitHub repo? Until you answer, it lives in my cloud workspace.
2. **Scheduled opt-in refresh in the extension:** with the user's opt-in, the extension would open each tracked product page and each tracked keyword search once a day in a background tab and read the data. That is about 1 page load every 10 s, from the user's own browser. **This is the only compliant way to get a daily price and position series.** It is ordinary page loading with no protection bypassed, but it is automated browsing, so it's your call. Without it, data updates only when someone opens the page.
3. For Phase 3 testing, a **read-only WB token** (Statistics + Analytics + Promotion) and an **Ozon Client-Id/Api-Key** would let me verify the finance mapping on real data. I will not ask until Phase 3, and they never go into git or logs.

**Answers received (2026-11-30):** GitHub; Ozon out of scope for now; B-mode (scheduled opt-in refresh in the extension) approved. Seller API keys are still needed in Phase 3.

## Phase 1 — Backend + tracker — DONE (2026-11-30)

**What was actually run**
- `pytest`: **56 passed**, 94% line coverage. The suite runs against a real PostgreSQL 16 and Redis; WB HTTP is mocked with fixtures captured from real WB responses on 2026-11-30. `ruff` and `mypy` are clean.
- Alembic: `upgrade` → `check` (models match migrations) → `downgrade` → `upgrade` all pass.
- End-to-end in this workspace, with uvicorn, a Celery worker and beat all running:
  - `/health` returned ok.
  - Register gave a JWT.
  - Tracking a product by link created the tracking row and returned `503 marketplace_unavailable`. This is expected: this workspace's network blocks WB, and every attempt was written to `fetch_log`.
  - Posting an extension observation stored the price, and `GET /products` showed it as the latest price.
  - The `daily_snapshots` task, triggered through Celery, ran and reported `failed: 1` for the same network reason.

**What works**
- Email/password auth (bcrypt, JWT) and a consent flag (for Phase 4).
- Lookup by nmId or any WB link, tracking, and per-user lists.
- Price, rating and daily-review history; reviews for any date range, with a "coverage complete" flag.
- Keywords, and daily best search position computed from extension search observations.
- Ingest of extension observations, validated, deduplicated to one per product per hour, with stock flagged when it hits WB's 100 cap.
- WB static client:
  - verified CDN mirrors;
  - at most 1 request/s per host, shared via Redis;
  - retries only transient errors;
  - on 403/429/anti-bot it stops and cools down for 6 h;
  - every request is logged for Phase 6 monitoring.
- Daily Celery beat job, schedule set by `TRACKER_CRON`; one transaction per product; the run stops when a host blocks it.
- TimescaleDB hypertables when the extension is present, plain indexed Postgres otherwise. Migrations work on both; only the plain-Postgres path was run here.

**What doesn't / limits**
- **Live WB fetches were never run from here.** This workspace cannot reach WB, and Docker Hub is blocked, so `docker compose up` and the image build were not run (`docker compose config` validates). Both need a first run on your machine or a VPS.
- WB lists only reviews **with text**. The review timeline and review velocity therefore count written reviews, while `review_count` counts all ratings. The Phase 4 estimator must use one or the other consistently.
- Price history exists only from extension observations and from the frozen WB weekly file (until 2026-09-20).

**Next:** Phase 2 — the Chrome extension: WB product panel, search badges, observation sending, and opt-in B-mode refresh.
