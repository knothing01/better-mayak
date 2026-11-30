# DECISIONS.md

Format: date — decision — why. Phase 0 decisions D1–D8 are explained in detail in DATA_SOURCES.md §6.

- 2026-11-30 — **No bypassing of anti-bot, ever.** WB's `/__internal/u-card` and `/__internal/u-search` returned 403 when re-sent, and Ozon serves a JS challenge on first load. We read only what a normal page load gives the user, plus public static CDN files. — This is the brief's rule, and it is also the only approach that survives WB's Sept 2025 crackdown on analytics scrapers.
- 2026-11-30 — **D1: the extension is the live public-data collector**, and its observations feed the backend. — Live price, rating and search data are reachable only inside a real page load.
- 2026-11-30 — **D2: the backend tracker uses only static WB CDN files**, at ≤ 1 req/s per host with a 24 h cache, and stops on 403/challenge. Daily rating and review count come from feedbacks; **price comes only from extension snapshots**. — These files are public and unchallenged, but they hold no current price, and price-history.json has been frozen since 2026-09-20 (verified on 4 products).
- 2026-11-30 — **D3: no server-side keyword position tracking.** Positions come from extension observations. — The search API is anti-bot protected.
- 2026-11-30 — **D4: review velocity = daily Δ of review count.** — Robust, and works on both WB and Ozon.
- 2026-11-30 — **D5: public WB stock is stored as capped ("≥ 100")** and never treated as real stock. — WB has capped it at 100 since Sept 2025.
- 2026-11-30 — **D6: WB supply plan for Russia answers "how many", not "where".** — Since Aug 2026, WB reports Russian stock as a single "Склад WB РФ" pool.
- 2026-11-30 — **D7: money is stored as integer minor units plus a currency code.** — Ozon showed AMD prices to an Armenian IP, and WB returns kopecks.
- 2026-11-30 — **D8: finance sync uses only the 2026 methods** (WB `finance-api` v1 sales-reports; Ozon `/v1/finance/accrual/by-day` plus the `/types` dictionary). Ozon `accrual/postings` is not used for P&L. — The old methods are disabled, and `accrual/postings` leaves out acquiring.
- 2026-11-30 — **Ozon key expiry is tracked** via `/v1/roles.expires_at`, with a UI warning 14 days ahead. — Keys issued from 2026-09-03 live 3 months.
- 2026-11-30 — **Ozon is out of scope for now** (user's decision). The code stays marketplace-agnostic (`marketplace` column, per-marketplace client package), so Ozon can be added later.
- 2026-11-30 — **Code lives on GitHub** (user's decision). It will be pushed once the repo exists.
- 2026-11-30 — **B-mode approved** (user's decision): an opt-in daily refresh in the extension that opens tracked product pages and keyword searches in a background tab. Off by default.
- 2026-11-30 — **"Paste article or link → instant analytics"** is the main entry point. The server fetches public metadata plus the review timeline on demand (the last ~1 000 reviews with dates). That gives review velocity and a sales *estimate* for any past range covered by those reviews, without prior tracking. Competitor sales are never shown as exact numbers.
- 2026-11-30 — **Extension observations are stored for any viewed product**, not only tracked ones. At most one snapshot per product per hour; the observer id is kept for abuse control. — This builds price history for products before anyone tracks them. The privacy policy must say so.
- 2026-11-30 — **The server identifies itself honestly** with its own User-Agent on static CDN requests and does not pretend to be a browser.
- 2026-11-30 — Stack as in the brief: **Postgres 16 + TimescaleDB extension** (official `timescale/timescaledb` image), so no extra install pain; fallback is plain Postgres with (product_id, ts) indexes. **Celery + Redis** for jobs, because we need per-token rate limiting and retries.
