# PROGRESS.md

Status as of **2026-11-30**. Rule: nothing is listed as working unless it was run. "Not verified" means exactly that.

## Scope changes from the original brief (user's decisions, 2026-11-30)

- **Website instead of a Chrome extension.** Phase 2 (extension) is dropped. Its consequences are in DECISIONS.md.
- **Wildberries only.** Ozon is out of scope for now. The code keeps a `marketplace` column so Ozon can be added later.
- **Code on GitHub:** waiting for the repository to be created (see "Open items").

## Phase 0 — Data sources — DONE

See DATA_SOURCES.md. Key facts:
- WB storefront APIs are anti-bot protected (our replays got 403).
- WB static CDN files are public.
- Public stock has been capped at 100 since Sept 2025.
- Russian warehouses have been pooled as «Склад WB РФ» since Aug 2026.
- WB price-history files are frozen at 2026-09-20.
- Seller-API finance methods changed in 2026 (WB finance-api v1; Ozon accrual/by-day).

## Phase 1 — Backend + tracker — DONE

- Auth (email + password, bcrypt, JWT).
- Lookup by article or link; tracking; history; reviews per period.
- Daily Celery job (`TRACKER_CRON`) that takes snapshots of rating, rating count and the review timeline from WB public files. It keeps to ≤ 1 request/s per host, stops for 6 h after a block, and logs every request.

## Phase 2 — Chrome extension — DROPPED (website instead)

What replaces it:
- A **manual price** field on the product page; the value is stored in the history as «введено вручную».
- The observation API is kept for a possible future browser companion.

Not available without it: automatic competitor price history, and keyword positions.

## Phase 3 — Seller analytics — DONE (verified with mocks and demo data, NOT with a real WB token)

- Connecting a WB token: Fernet-encrypted at rest, never returned or logged (only `…abcd` is shown).
- Background sync every 6 h, with a per-account rate limit of 61 s. Datasets:
  - orders and sales (statistics-api, incremental by `lastChangeDate`);
  - stocks (a daily snapshot, because WB keeps no stock history);
  - realization report (finance-api v1, cursor `rrdId`, re-reads the last 3 weeks for corrections);
  - ad spend per SKU (Promotion API fullstats).
- Each dataset fails independently. A 401/403 marks the token invalid.
- Cost prices: an editable table plus CSV import (`;` or `,`, comma decimals, cp1251, by WB article or seller article, optional effective date).
- P&L per SKU and in total, unit economics (margin, ROI, WB fee %, logistics per unit, profit per unit, buyout share), ABC by revenue or profit, optional tax %. Account-level costs stay in an "unallocated" bucket.
- Stocks, days left and a supply plan (target days + lead days, split by warehouse using where orders shipped from).
- Forecast v1 with a backtest on the user's own last 14 days (WAPE, MAE, bias, compared with a naive forecast).

## Phase 4 — Sales estimator for competitors — DONE

- A pluggable interface (`ESTIMATOR=heuristic_v0`).
- v0 method: ratings gained ÷ share of buyers who rate. Ratings come from rating-count growth when our daily snapshots span the period, otherwise from written reviews ÷ WB's written-review share.
- Always a range: Poisson interval × rate range. It is labeled «оценка» everywhere, with confidence, method, warnings, and a "≥" sign when the period is only partly covered.
- Calibration from consenting sellers' real sales: the weekly job and a consent flag in Settings.
- **Not validated against real sales yet.** The default 2–10% rating rate is an assumption, so ranges are wide (about 5× between low and high).

## Phase 5 — Website — DONE

Next.js 16 + Tailwind + Recharts + SWR, Russian UI with an i18n layer (English partially translated). Pages:
- login / register;
- products: lookup by article or link, and the tracked list;
- product: stats, sales estimate for any period, manual price, charts of rating count, daily reviews and price;
- my store: P&L and unit economics, ABC, stocks and supply, forecast;
- settings: WB token, sync status per dataset, tax, cost prices (table + CSV), data-sharing consent, language.

## Phase 6 — Ship — DONE locally, NOT run on a VPS

- `docker-compose.yml`: db (Timescale) + redis + api + worker + web, a one-command start, and demo seed when `DEMO_MODE=true`.
- `docker-compose.prod.yml` plus a Caddyfile for HTTPS.
- `scripts/backup.sh` / `restore.sh`.
- `.env.example` with every variable explained.
- `README.md` covering local run, WB token setup, VPS deploy, backups and monitoring.
- Monitoring:
  - `/health` (DB + Redis);
  - structured JSON logs with secret redaction;
  - an hourly scraping success-rate check that logs, and sends a Telegram alert if configured, when a source drops below 80% over 24 h.

## Product analysis v2 (2026-11-30, user priority: "give a link or article → analysis, how many sales, viz")

- `GET /api/v1/products/{id}/analysis`: estimated sales pace (buyouts/day and per 30 days, revenue) for **this colour** and for the **whole card**. Also included:
  - a sales-over-time series (whole Moscow days, or weeks when > 20 days are covered) with low/mid/high;
  - the star distribution;
  - the data window, plus the assumptions behind every number.
- Why a run-rate: checked live, WB's public list holds only the latest 1 000 written reviews of the *whole card*. For a hit (the 16001948 T-shirt, 10 colours) that is **~8 days**; for a small product it is its whole life. The site measures pace over the covered window and says so.
- Product page: a headline block (3 big numbers with ranges), a range-band chart, a colour/card toggle, a price input, star bars, and a data-window card. The period estimator is kept below.
- Real-shaped check, with WB data captured from the live site and the review list rebuilt from its real per-day × per-colour counts. For 16001948, whole card:
  - ≈ 465 ratings/day;
  - ≈ 10.3k buyouts/day (range 4.4k–24k);
  - ≈ 309k per 30 days.
  The range is wide because the 2–10% "share of buyers who rate" is still an assumption.
- Fixed: Postgres returned timestamps in the server's timezone, which shifted day buckets. Sessions are now pinned to UTC, the analysis normalizes to UTC, and a test covers it.

## What was actually run (2026-11-30)

| Check | Result |
|---|---|
| Backend tests (real Postgres 16 + Redis, WB HTTP mocked with responses captured from WB) | **85 passed**, 92% line coverage |
| Paste-link flow in headless Chrome (register → paste `…/catalog/16001948/detail.aspx` → analysis page, colour toggle, price entry) on replayed real-shaped WB data | **pass**, lookup → analysis in < 1 s, no console errors |
| `ruff`, `mypy app` | clean |
| Alembic `upgrade` → `check` → `downgrade` → `upgrade` (3 migrations) | pass on plain Postgres 16 |
| `npm run lint`, `npm run build` (web) | clean |
| Container entrypoint script (migrate → demo seed → uvicorn) on a fresh DB | pass |
| `docker compose config` (local and prod) | valid |
| **Headless-Chrome end-to-end** against the running API + built site (`e2e/run.py`) | **pass**: redirect to login, register, invalid-article error, WB-unreachable error, empty store state, demo login, product page, estimate, manual price saved and shown, P&L, supply, forecast, settings; no console errors |
| Live WB public fetch (card / sellers / feedbacks) from the server | **not run**: this workspace's network blocks WB. Verified earlier in a real browser (Phase 0); parsers are tested on real captured responses |
| Real WB seller-API sync | **not run**: needs your token. Field names come from docs and SDKs and are read through alias lists |
| `docker compose up --build` / image builds | **not run**: Docker Hub is blocked here. Dockerfiles follow the same steps that were run natively |
| VPS deploy, HTTPS, Telegram alerts | **not run** |
| TimescaleDB hypertables | migration code path not run (no Timescale here); plain-Postgres path run |

## Known limits / risks

1. **Seller-API field mapping is unverified against live data.** If WB renamed a field, that P&L line shows 0. The first real sync should be compared with the WB cabinet's weekly report.
2. **Ad spend may be double-counted** if ads were paid from the balance and also appear in the report's «удержания». Check on real data.
3. **The estimator is uncalibrated** until ≥ 5 consenting SKUs per category have ≥ 14 days of public snapshots.
4. **Competitor price history** exists only where users typed prices in (plus WB's archive up to 2026-09-20).
5. JWT is stored in localStorage (XSS exposure). Follow-up: an httpOnly cookie session.
6. English UI is partial.

## Open items for you

1. ~~Create the GitHub repo~~ Done: pushed to `knothing01/better-mayak`.
2. **First real run:** `cp .env.example .env`, set `SECRETS_KEY`, then `docker compose up --build`. Open http://localhost:3000, log in as demo, then register your own account and connect a **read-only** WB token. Tell me what the store page shows next to your WB cabinet numbers, and I'll fix the mapping.

## 2026-12-01 — Local Mac run, measured daily sales, accuracy plan

Done and verified:
- **Local Mac run without Docker** (`start.command`). Verified end to end in the sandbox and on the user's Mac: Postgres.app, Python 3.13, Node 26.
- **Proxy timeout fix.** The first lookup of a big card gave `http_500` because WB's review list took about 2.5 min to download on the user's link.
- **Measured sales from per-colour rating growth.** Snapshots run every 6 h. The headline switches to the measurement after 7 days.
  - Verified on the Mac: the scheduler ran on its own and snapshotted the tracked products.
  - UI checked with 8 days of simulated snapshots.
- Tests: 95 pass on Python 3.11 and 3.13; ruff and mypy are clean; the web build is clean.

Known accuracy gap vs Mayak (user comparison, 192889786, 1 Dec):
- Mayak shows ≈ 50–120 sales/day for this colour.
- We showed 597/day for the whole card: a 2–10% rating rate was assumed, and the real rate looks closer to 12–15%.
- Fixing the shape of the numbers (daily, per colour) is done. Fixing their **scale** needs the rating rate per category, learned from real sales. See the plan below.

Accuracy plan (rate calibration):
1. Get real sales for ≥ 5 SKUs per category. Sources: connected seller tokens with consent (already built), or a CSV of true monthly sales per nmId.
2. For each SKU: rate = rating growth over the period ÷ true buyouts. Take the median per category into `estimator_calibration`. `recalibrate_estimator` runs weekly; it also needs a local-scheduler hook.
3. Show the calibrated category range in the UI. The badge already shows the rate source.
4. Measure the error on held-out SKUs and publish it (e.g. «±25% на 80% товаров»).
