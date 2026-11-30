# DATA_SOURCES.md — Phase 0: data source verification

Checked: **2026-11-30**. Public pages were inspected in a real browser (desktop, Yerevan IP).
The official seller APIs were researched from documentation, the official Ozon changelog channel and recent developer write-ups. **No seller credentials were used**, so no seller API call has been run yet.

Legend:
- ✅ **Observed**: seen live in the browser on 2026-11-30
- 📄 **Documented**: official docs or a reliable write-up, not called by us
- ⚠️ **Unverified**: third-party report only, or not tested
- ❌ **Not available**: blocked, removed, or never public

---

## 1. Headline findings (these change the architecture)

1. **WB moved its storefront APIs behind its own origin and anti-bot.** Search and product detail now load from `www.wildberries.ru/__internal/u-search/...` and `/__internal/u-card/cards/v4/detail`. When the browser re-sent the same URL from the page context, it got **HTTP 403**. The page's own request (which carries anti-bot state) got 200. **We will not bypass this.** So live price, current stock and search results cannot be fetched server-side. Our options are reading what the page already loaded (in the extension) or static CDN files.
2. **WB static CDN files are public, CORS-open and not challenged** (✅). These are `card.json`, `sellers.json`, `price-history.json` and the review lists. But they **contain no current price**, and `price-history.json` **stopped updating after 2026-09-20** (checked on 4 products). So the server alone can track only metadata, seller, rating and review count. **Live price history must be built from our own snapshots, taken by the extension.**
3. **WB public stock is capped at 100** since mid-Sept 2025 (Kommersant, retail.ru). WB said the change followed seller complaints. Any visible stock number is at best "≥ N". It must **never** be shown or used as real stock.
4. **Since 14–15 Aug 2026, WB no longer tells sellers which Russian warehouse holds their stock.** Most reports show one aggregate column, "Склад WB РФ". This directly limits the Phase 3 "days of stock per warehouse" and "where to send" features.
5. **Ozon serves region-specific storefronts.** From an Armenian IP, `ozon.ru` redirects to `am.ozon.com` with prices in **AMD**. The first page load returns **403** and a JS challenge, which a normal browser clears on its own. Server-side Ozon scraping is not viable without bypassing this, so **Ozon public data is extension-only**.
6. **Both seller APIs changed their finance methods in 2026:**
   - WB: `reportDetailByPeriod` v5 was disabled on **2026-07-15**. The replacement is `finance-api` v1, which allows **1 request/min**.
   - Ozon: `/v3/finance/transaction/list` and `/totals` were disabled on **2026-09-08**. The replacement is `/v1/finance/accrual/by-day`, which returns **one day per request**.
   - Ozon API keys issued from **2026-09-03 expire after 3 months**.

---

## 2. Wildberries — public storefront

`dest` = delivery region id. The browser session used `dest=1259570991` (Moscow address). Prices vary by `dest`, so the tracker must pin one region per product.

| Data | Source | Status | Fields / notes |
|---|---|---|---|
| Search results (page 1) | `GET www.wildberries.ru/__internal/u-search/exactmatch/ru/common/v18/search?query=…&resultset=catalog&dest=…&spp=30&sort=popular` | ✅ page's own call returned 200; ❌ **our replay returned 403** | Same-origin and anti-bot protected. Server-side use is not allowed. |
| Search result cards (DOM) | `article[data-nm-id][data-card-index]` | ✅ | nmId, position index, price, old price, brand, name, rating, rating count ("115 034 оценки"), delivery ("Послезавтра", "3 декабря"), promo labels. 100 items per page; 80 rendered at first, more on scroll. |
| Product detail (price, sizes, stock, rating) | `GET /__internal/u-card/cards/v4/detail?…&nm=<nmId>` | ✅ page call 200; ❌ **replay 403** | Same as search: readable only by passively observing the page's own response (extension). See §6. |
| Product detail (DOM) | product page | ✅ | Price with WB Wallet (456 ₽), price without wallet (471 ₽), old price (2 099 ₽), product rating, rating count, delivery ("Послезавтра, склад WB"), seller name and seller rating, nmId. |
| Static card | `https://{host}/vol{⌊nm/1e5⌋}/part{⌊nm/1e3⌋}/{nm}/info/ru/card.json` | ✅ 200, CORS ok | `imt_id`, `nm_id`, `imt_name`, `subj_name`, `subj_root_name`, `vendor_code`, `description`, options. **No price, rating or stock.** |
| Price history | `…/{nm}/info/price-history.json` | ⚠️ **looks frozen**: 200 for 4 older products, 404 for 4 newer ones | `[{dt: unix, price: {RUB: kopecks}}]`, weekly. **In every file checked, the last point is 2026-09-13 or 2026-09-20; nothing since.** Use only as a one-time backfill, never as a current price. |
| Seller | `…/{nm}/info/sellers.json` | ✅ | `supplierId`, `supplierName`, `inn`, `ogrn`, `trademark`, legal address |
| Reviews: aggregate + recent list | `GET https://feedbacks1.wb.ru/feedbacks/v1/{imtId}` (also `feedbacks2.wb.ru/feedbacks/v2/{imtId}`) | ✅ 200 | `valuation`, `feedbackCount`, `valuationDistribution`, per-nm distribution, `feedbacks[]`. A third-party report says the list is capped at about 1 000. |
| Reviews: full recent list | `https://feedback01.wbbasket.ru/vol…/part…/…/reviews/v1/ru/ru/imt/list/date/{imtId}.json` | ✅ 200, **768 KB** | 1 010 latest reviews with `createdDate`. For a popular item this covered only **8 days**. The path scheme is **not derivable** from imtId by the rule above, so do not use it server-side. |
| Basket host for a product | `mow-basket-cdn-NN.geobasket.ru` or `basket-NN.wbbasket.ru` | ✅ | The host number varies by vol. Resolve and cache it (probe a few hosts). `basket-02.wbbasket.ru` and `mow-basket-cdn-01.geobasket.ru` both served vol160, while `basket-01` returned 404. |
| Legacy `card.wb.ru/cards/v4/detail`, `search.wb.ru/.../v4/search` | — | ⚠️ not tested | One third-party write-up says they worked in July 2026 but were throttled, with proof-of-work headers and TLS fingerprinting. **Not used.** The storefront no longer calls them. |
| Stock quantity | detail JSON | ❌ **as real stock** | Capped at 100 since Sept 2025. Display "≥ N" or hide. |
| Sales / orders of other sellers | — | ❌ | Never public. Any number we show is an **estimate** (Phase 4). |
| Ad bids / ad placement | — | ❌ | WB closed access to ad bids in Sept 2025, at the same time as stock. Search ads can still be spotted in the page, but are not reliably labeled in the DOM. Still to be checked in Phase 2. |
| Search position | from search results DOM / page response | ✅ only in the user's browser | Server-side keyword position tracking is **blocked** (see §6, decision D3). |

**Observed rate behaviour:** no throttling on static CDN files at about 10 requests in total. A third-party write-up reports `search.wb.ru` returning 429 at about 4 RPS and quality degrading per IP. Our policy is ≤ 1 request/s per host, everything cached, with backoff on 429/403.

---

## 3. Ozon — public storefront

| Data | Source | Status | Notes |
|---|---|---|---|
| First page load | `ozon.ru/...` | ✅ **403 + JS challenge** at first, then cleared by the browser | Geo-redirected to `am.ozon.com` (AMD). The user's region decides currency and assortment. |
| Search results | `[id^=state-tileGridDesktop]` `data-state` JSON embedded in the page | ✅ | `items[].sku`, price as **display text** ("3 504 ֏", "30 744 ֏"), discount, name, rating and review text, stock hint ("1 ед осталось"), delivery, an `advertLite` tracking field (ad signal, to be confirmed). Numbers come as text and need locale parsing. |
| Page data API | `GET /api/entrypoint-api.bx/page/json/v2?url=…` and `/api/composer-api.bx/...` | ✅ page calls seen | Same-origin and challenge-protected. **Not replayed.** |
| Product JSON-LD | `<script type="application/ld+json">` @type Product | ✅ **most stable source** | `sku`, `offers.price`, `offers.priceCurrency` (AMD here), `availability`, `aggregateRating.ratingValue`, `aggregateRating.reviewCount`, brand, breadcrumbs (category). |
| Product widgets | `state-webPrice-*`, `state-webReviewProductScore-*`, `state-webCurrentSeller-*` | ✅ | Price text, original price, `reviewsCount`, `totalScore`, `sellerId`. The delivery widget was empty at read time and is loaded later. |
| Stock | product page "в наличии — осталась 1 шт" | ⚠️ low-stock hints only | No real stock number. |
| Sales / orders | — | ❌ | Estimate only. |
| Price history | — | ❌ no public endpoint found | Must be built from our own snapshots. |

---

## 4. Wildberries — official Seller API (seller's own token)

Token from the seller cabinet (Профиль → Настройки → Доступ к API). Each token has category scopes. Domains are `*.wildberries.ru`; WB stopped supporting the `*.wb.ru` API subdomains.

| Need | Endpoint | Limit | Notes | Status |
|---|---|---|---|---|
| Orders | `GET statistics-api.wildberries.ru/api/v1/supplier/orders?dateFrom=&flag=` | 1 req/min | Updated every 30 min, kept 90 days, `srid` = id, about 80k rows per page; paginate by `lastChangeDate` | 📄 |
| Sales + returns | `GET …/api/v1/supplier/sales` | 1 req/min | Same as orders. One row is a sale or a return. | 📄 |
| Stocks (FBO, now) | `GET …/api/v1/supplier/stocks` | 1 req/min | **No history: real-time only**, so we must snapshot daily ourselves | 📄 |
| Stocks (report) | `seller-analytics-api…/api/v1/warehouse_remains` (create → status → download) | create 1/min, status 1/5 s | Report kept 2 h. **Russian warehouses aggregated as "Склад WB РФ" since Aug 2026** | 📄 + news |
| Incomes (supplies) | `…/api/v1/supplier/incomes` | 1 req/min | | 📄 |
| Realization report: commission, logistics, storage, penalties, acquiring, payout | `POST finance-api.wildberries.ru/api/finance/v1/sales-reports/detailed` (+ `/list`, `/detailed/{reportId}`) | **1 req/min** | Replaced v5 `reportDetailByPeriod` (disabled 2026-07-15). Cursor `rrdId`; money as **strings**; camelCase; about 70 fields per row, 1:1 with v5 (`forPay`, `retailAmount`, `acquiringFee`, …). Needs a Personal or Service token. `period=weekly|daily`. | 📄 (SDK doc), field list ⚠️ |
| Paid storage | `seller-analytics-api…/api/v1/paid_storage` (async) | 1/min | Max 8 days per report | 📄 |
| Paid acceptance | `…/api/v1/acceptance_report` (async) | 1/min | Max 31 days | 📄 |
| Deductions | `…/analytics/antifraud-details`, `incorrect-attachments`, `goods-labeling`, `characteristics-change` | 1/min … 10 per 100 min | | 📄 |
| Returns to seller | `…/api/v1/analytics/goods-return` | 1/min | Max 31 days | 📄 |
| Sales funnel (views, cart, orders, buyouts) | Analytics v3 sales-funnel methods (v2 `nm-report/detail` returns 404) | ⚠️ | Exact paths to be confirmed in Phase 3 | ⚠️ |
| Ad spend | `advert-api.wildberries.ru` `/adv/v2/fullstats` (and newer v3) | ⚠️ | Max 7 days per request, updated hourly; plus campaign list, balance and expense history | 📄 / version ⚠️ |
| Commission % by category | `common-api…/api/v1/tariffs/commission` | | `kgvpMarketplace`, `kgvpSupplier`, … by subject | 📄 |
| Logistics / storage tariffs | `…/api/v1/tariffs/box`, `/tariffs/pallet` | | Per warehouse | 📄 |
| Content (own cards) | `content-api…` | 100 req/min | | 📄 |

**Reliability:** WB renames and replaces methods often (v5 → v1 finance, v2 → v3 funnel, orderType removed). Every client gets a contract test, and every job tracks the freshness of its latest data.

---

## 5. Ozon — official Seller API (Client-Id + Api-Key)

Base `https://api-seller.ozon.ru`. Every method is a POST with a JSON body.

**Limits:** 50 RPS per Client-Id overall. A 429 response comes with `Ratelimit-Remaining` and `Retry-After`. Ozon may block access when requests are repetitive or erroneous.
**Keys issued from 2026-09-03 live 3 months.** `/v1/roles` returns `expires_at`. The UI must warn before a key expires.

| Need | Endpoint | Notes | Status |
|---|---|---|---|
| Orders FBO | `/v3/posting/fbo/list` | `/v2/...` disabled 2026-08-31 | 📄 (write-up) |
| Orders FBS/rFBS | `/v4/posting/fbs/list` | `/v3/...` disabled 2026-08-31 | 📄 (write-up) |
| Finance accruals (commission, logistics, services, acquiring) | `/v1/finance/accrual/by-day` (`{"date":"YYYY-MM-DD"}`, cursor `last_id`) + `/v1/finance/accrual/types` (dictionary) | Replaced `/v3/finance/transaction/list` (off 2026-09-08). `accrual_id` = old `operation_id`. Categories `POSTING` / `ITEM` / `NON_ITEM`. Services are nested; walk them recursively. | 📄 (official channel + Habr) |
| Accruals by posting | `/v1/finance/accrual/postings` (≤ 200 postings per call) | **Leaves out `ITEM` fees (acquiring)**, so totals come out about 1.2% low. Not for P&L. | 📄 |
| Realization report (monthly) | `/v2/finance/realization` | Ready by the 5th of the next month | 📄 |
| Balance | `/v1/finance/balance` | | 📄 |
| Stocks | `/v4/product/info/stocks`; per-warehouse FBO via analytics/report methods | Per-warehouse FBO method to be confirmed | ⚠️ |
| Returns | `/v1/returns/list` | | 📄 |
| Sales analytics | `/v1/analytics/data` | **1/min; without Premium Plus: 3 months of data, 50 req/day** | 📄 |
| Ad spend | **Performance API** `api-performance.ozon.ru` (separate OAuth client credentials) | Not part of Seller API. Without it, ad costs show only as unattributed `NON_ITEM` accruals. | 📄 |

---

## 6. Design consequences

| # | Decision |
|---|---|
| D1 | *(Superseded 2026-11-30: the product is now a website with no extension. Live price comes only from prices the user types in; see DECISIONS.md.)* Original decision: **the extension is the primary source of live public data.** It reads only what the page already received: DOM, embedded state, JSON-LD, plus a passive copy of the page's own XHR/fetch responses via a MAIN-world script at `document_start`. It never re-sends protected requests. Observations are sent to the backend (crowd-sourced snapshots). |
| D2 | **The server-side tracker uses only public static files**: card.json and sellers.json for metadata, feedbacks for rating and review count daily, and price-history.json once as a backfill. Rate: ≤ 1 req/s per host with a 24 h cache. **Price snapshots come only from extension observations**, so a tracked SKU gets a price point whenever any user with the extension opens it. Gaps are shown as gaps and never interpolated. If an endpoint starts returning 403 or a challenge, we stop and alert. We never retry around it. |
| D3 | *(With no extension, keyword positions have no data source; the API is kept for a future browser companion.)* **Daily keyword position tracking server-side is blocked.** Positions are recorded whenever a user's browser loads a WB search page (via the extension). A scheduled opt-in mode in the extension is possible but needs your approval (see PROGRESS.md open question 2). |
| D4 | Review velocity = Δ `feedbackCount` between daily snapshots (robust), cross-checked with `createdDate` in the recent review list. Ozon uses Δ `aggregateRating.reviewCount` from extension snapshots. |
| D5 | Stock from public data is stored as `stock_visible` with `is_capped = stock >= 100` and labeled "≥ 100" in the UI. It is never fed into the sales estimate as real stock. |
| D6 | WB per-warehouse "days of stock" applies only to warehouses WB still reports separately (non-RF). Russian stock is shown as one "Склад WB РФ" pool, and the supply plan answers **"how many"** for RF, not **"where"**. |
| D7 | Every money value is stored as integer minor units plus a currency code (RUB, AMD, …). Ozon prices depend on the user's region and are tagged with it. |
| D8 | Finance sync is built on the 2026 methods only (WB finance-api v1, Ozon accrual/by-day). Each job runs inside the documented limits through a per-token rate limiter. |

## 7. Not verified yet (carried into later phases)

- Real seller-API calls. These need your WB token and Ozon Client-Id/Api-Key, ideally a read-only Statistics/Analytics token.
- Whether the page's own `u-card/detail` and `u-search` responses can be read passively from a MAIN-world `document_start` hook. During testing the hook was installed after load, so nothing could be captured. Fallback: DOM, JSON-LD, embedded state.
- Exact field list of the WB finance v1 report; WB analytics v3 funnel paths; WB ad stats version (v2 vs v3); Ozon FBO per-warehouse stock method.
- Behaviour of the static CDN files from a VPS. The cloud workspace used for this work cannot reach WB/Ozon at all (outbound allowlist), so backend fetchers are tested with mocks only.
