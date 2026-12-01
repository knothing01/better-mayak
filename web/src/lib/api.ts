"use client";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(code);
  }
}

import { readStored, writeStored } from "./storage";

export const TOKEN_KEY = "bm_token";

export function getToken(): string | null {
  return readStored(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  writeStored(TOKEN_KEY, token);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let resp: Response;
  try {
    resp = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(0, "network");
  }
  if (resp.status === 204) return undefined as T;
  const data = await resp.json().catch(() => null);
  if (!resp.ok) {
    const detail = data?.detail;
    const code =
      typeof detail === "string" ? detail
      : resp.status === 422 ? "validation"
      : resp.status >= 500 ? "server_error"
      : `http_${resp.status}`;
    if (resp.status === 401) setToken(null);
    throw new ApiError(resp.status, code);
  }
  return data as T;
}

export const fetcher = <T,>(path: string) => api<T>(path);

// ---- API types (mirror backend/app/schemas.py) ----------------------------------------------------

export type Latest = {
  price_minor: number | null;
  wallet_price_minor: number | null;
  old_price_minor: number | null;
  currency: string | null;
  price_observed_at: string | null;
  price_source: string | null;
  rating: number | null;
  review_count: number | null;
  rating_observed_at: string | null;
};

export type ReviewStats = {
  start: string;
  end: string;
  days: number;
  reviews: number;
  per_day: number;
  complete: boolean;
  covered_from: string | null;
};

export type Product = {
  id: number;
  external_id: string;
  url: string;
  name: string | null;
  brand: string | null;
  subject: string | null;
  subject_root: string | null;
  vendor_code: string | null;
  seller_id: string | null;
  seller_name: string | null;
  seller_inn: string | null;
  tracked: boolean;
  latest: Latest;
  reviews_last_30d: ReviewStats | null;
  review_velocity_per_day: number | null;
};

export type History = {
  prices: { ts: string; source: string; price_minor: number | null; currency: string | null }[];
  ratings: { ts: string; source: string; rating: number | null; review_count: number | null }[];
  reviews_daily: { date: string; count: number }[];
  reviews_covered_from: string | null;
};

export type Estimate = {
  start: string;
  end: string;
  units_low: number;
  units_mid: number;
  units_high: number;
  revenue_low_minor: number | null;
  revenue_mid_minor: number | null;
  revenue_high_minor: number | null;
  currency: string | null;
  confidence: "low" | "medium";
  is_lower_bound: boolean;
  method: string;
  estimator: string;
  basis: Record<string, string | number | null>;
  warnings: string[];
};

export type PnlLine = {
  nm_id: number | null;
  vendor_code: string | null;
  title: string | null;
  abc: "A" | "B" | "C" | null;
  units_sold: number;
  units_returned: number;
  units_net: number;
  revenue: number;
  payout: number;
  wb_fee: number;
  acquiring: number;
  logistics: number;
  storage: number;
  acceptance: number;
  penalties: number;
  deductions: number;
  additional_payments: number;
  ads: number;
  cogs: number;
  tax: number;
  profit: number;
  cost_missing_units: number;
  ratios: Record<string, number | null>;
};

export type Summary = {
  start: string;
  end: string;
  is_demo: boolean;
  last_sync_at: string | null;
  tax_percent: number;
  total: PnlLine;
  unallocated: PnlLine;
  lines: PnlLine[];
  skus_without_cost: number[];
  abc_counts: Record<string, number>;
};

export type SupplyItem = {
  nm_id: number;
  vendor_code: string | null;
  title: string | null;
  stock: number;
  incoming_returns: number;
  daily_demand: number;
  days_left: number | null;
  send: number;
  status: "out" | "critical" | "low" | "ok" | "overstock" | "no_demand";
  warehouses: { warehouse: string; quantity: number; daily_demand: number; days_left: number | null; send: number }[];
};

export type Supply = { stock_day: string | null; target_days: number; lead_days: number; is_demo: boolean; items: SupplyItem[] };

export type ForecastResp = {
  history: { date: string; value: number }[];
  forecast: { date: string; value: number }[];
  level: number;
  backtest: { holdout_days: number; wape: number | null; mae: number; bias: number; naive_wape: number | null } | null;
};

export type SellerStatus = {
  connected: boolean;
  token_hint: string | null;
  status: string | null;
  is_demo: boolean;
  last_sync_at: string | null;
  last_error: string | null;
  datasets: Record<string, { ok: boolean; rows: number; at: string; error: string | null }>;
};

export type Me = { id: number; email: string; data_sharing_consent: boolean; data_sharing_consent_at: string | null; tax_percent: number; is_demo: boolean };

export type CostRow = { nm_id: number; vendor_code: string | null; title: string | null; cost_minor: number | null; valid_from: string | null };

export type RunRate = {
  window_start: string;
  window_end: string;
  window_days: number;
  written_reviews: number;
  ratings_per_day: number;
  units_per_day_low: number;
  units_per_day_mid: number;
  units_per_day_high: number;
  units_30d_low: number;
  units_30d_mid: number;
  units_30d_high: number;
  revenue_30d_low_minor: number | null;
  revenue_30d_mid_minor: number | null;
  revenue_30d_high_minor: number | null;
};

export type SalesBucket = { start: string; end: string; days: number; written_reviews: number; units_low: number; units_mid: number; units_high: number; partial: boolean };

export type GrowthDay = { day: string; ratings: number; units_low: number; units_mid: number; units_high: number };

export type Measured = {
  since: string;
  until: string;
  days: number;
  snapshots: number;
  ratings: number;
  ratings_per_day: number;
  units_per_day_low: number;
  units_per_day_mid: number;
  units_per_day_high: number;
  units_30d_low: number;
  units_30d_mid: number;
  units_30d_high: number;
  revenue_30d_low_minor: number | null;
  revenue_30d_mid_minor: number | null;
  revenue_30d_high_minor: number | null;
  stable: boolean;
  series: GrowthDay[];
};

export type ScopeAnalysis = { scope: "nm" | "card"; run_rate: RunRate | null; series: SalesBucket[]; bucket: "day" | "week" };

export type Analysis = {
  product: Product;
  is_estimate: true;
  price_minor: number | null;
  price_source: string | null;
  rating_distribution: Record<string, number> | null;
  group_rating_count: number | null;
  group_size: number | null;
  covered_since: string | null;
  coverage_days: number;
  written_share: number;
  written_share_assumed: boolean;
  rate_low: number;
  rate_high: number;
  rate_source: string;
  nm: ScopeAnalysis;
  card: ScopeAnalysis;
  warnings: string[];
  tracked: boolean;
  measured_since: string | null;
  measured: { nm: Measured | null; card: Measured | null };
};
