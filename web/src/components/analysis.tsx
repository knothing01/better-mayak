"use client";

import { useState } from "react";
import useSWR from "swr";
import { RangeSeries } from "@/components/charts";
import { Badge, Button, Input, Spinner, cx } from "@/components/ui";
import { api, type Analysis, type Measured, type RunRate, type ScopeAnalysis } from "@/lib/api";
import { date, dateTime, money, num, sourceLabel } from "@/lib/format";

const WARN: Record<string, string> = {
  short_window:
    "WB публикует только ~1000 последних отзывов карточки — для популярных товаров это несколько дней. Темп посчитан по этому окну и пересчитан на 30 дней.",
  written_share_unknown: "Неизвестна доля отзывов с текстом — использовано допущение 30%.",
  no_review_data: "Нет данных об отзывах — оценка невозможна.",
};

type Pace = Pick<
  RunRate,
  | "units_per_day_low" | "units_per_day_mid" | "units_per_day_high"
  | "units_30d_low" | "units_30d_mid" | "units_30d_high"
  | "revenue_30d_low_minor" | "revenue_30d_mid_minor" | "revenue_30d_high_minor"
>;

function fmtDay(day: string): string {
  const [, m, d] = day.split("-");
  return `${d}.${m}`;
}

function fmtBucket(start: string, bucket: "day" | "week"): string {
  const d = new Date(Date.parse(start) + 3 * 3600_000); // buckets are Moscow calendar days
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  return bucket === "day" ? `${dd}.${mm}` : `нед. ${dd}.${mm}`;
}

function Tile({ label, value, range }: { label: string; value: string; range: string }) {
  return (
    <div className="rounded-xl bg-raised p-4">
      <div className="text-xs text-fg/50">{label}</div>
      <div className="mt-1 text-3xl font-semibold tabular tracking-tight">{value}</div>
      <div className="mt-1 text-xs text-fg/40">{range}</div>
    </div>
  );
}

export function AnalysisBlock({ productId, externalId, onPriceSaved }: { productId: number; externalId: string; onPriceSaved: () => void }) {
  const [scope, setScope] = useState<"nm" | "card">("nm");
  const { data: a, mutate } = useSWR<Analysis>(`/api/v1/products/${productId}/analysis`, { keepPreviousData: true });

  if (!a) {
    return (
      <section className="flex justify-center rounded-2xl border border-fg/10 bg-surface p-10">
        <Spinner />
      </section>
    );
  }
  const s: ScopeAnalysis = scope === "card" ? a.card : a.nm;
  const rr = s.run_rate;
  const m: Measured | null = a.measured?.[scope] ?? null;
  const useMeasured = !!m?.stable;
  const pace: Pace | null = useMeasured ? m : rr;
  const colors = a.group_size ?? 1;
  const measuredChart = (m?.series ?? []).map((d) => ({ label: fmtDay(d.day), low: d.units_low, mid: d.units_mid, high: d.units_high }));
  const showMeasured = measuredChart.length >= 3;
  const chart = showMeasured ? measuredChart : s.series.map((b) => ({ label: fmtBucket(b.start, s.bucket), low: b.units_low, mid: b.units_mid, high: b.units_high }));
  const warnings = a.warnings.filter((w) => WARN[w] && !(w === "short_window" && useMeasured));

  return (
    <section className="rounded-2xl border border-fg/10 bg-surface p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">Продажи</h2>
          <Badge tone="yellow">оценка</Badge>
          {useMeasured && <Badge tone="green">замер {num(m!.days, 0)} дн.</Badge>}
        </div>
        <div className="flex rounded-lg bg-fg/5 p-0.5 text-sm">
          {(
            [
              ["nm", "Этот артикул"],
              ["card", `Вся карточка${colors > 1 ? ` · ${colors} цв.` : ""}`],
            ] as const
          ).map(([k, label]) => (
            <button key={k} onClick={() => setScope(k)} className={cx("rounded-md px-3 py-1", scope === k ? "bg-raised text-fg" : "text-fg/50 hover:text-fg/80")}>
              {label}
            </button>
          ))}
        </div>
      </div>

      {!pace ? (
        <p className="text-sm text-fg/50">{WARN.no_review_data}</p>
      ) : (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <Tile label="В день" value={`≈ ${num(pace.units_per_day_mid)}`} range={`${num(pace.units_per_day_low)} – ${num(pace.units_per_day_high)}`} />
            <Tile label="За 30 дней" value={`≈ ${num(pace.units_30d_mid)}`} range={`${num(pace.units_30d_low)} – ${num(pace.units_30d_high)}`} />
            <Tile
              label="Выручка за 30 дней"
              value={pace.revenue_30d_mid_minor !== null ? `≈ ${money(pace.revenue_30d_mid_minor)}` : "—"}
              range={
                pace.revenue_30d_low_minor !== null ? `${money(pace.revenue_30d_low_minor)} – ${money(pace.revenue_30d_high_minor)}` : "укажите цену"
              }
            />
          </div>

          <PriceRow a={a} externalId={externalId} onSaved={() => { mutate(); onPriceSaved(); }} />

          <div className="mt-5">
            <div className="mb-2 text-sm text-fg/60">Продажи по {showMeasured || s.bucket === "day" ? "дням" : "неделям"}, шт.</div>
            <RangeSeries data={chart} name="продажи" />
          </div>

          <Status a={a} m={m} />

          <details className="mt-4 rounded-lg bg-fg/[0.03] px-4 py-3 text-xs leading-relaxed text-fg/55">
            <summary className="text-fg/70">Как считаем ▾</summary>
            <div className="mt-2 space-y-1.5">
              {useMeasured ? (
                <p>
                  Прирост оценок {scope === "card" ? "всех цветов карточки" : "этого артикула"}: {num(m!.ratings)} за {num(m!.days, 1)} дн. (≈{" "}
                  {num(m!.ratings_per_day, 1)} в день, {num(m!.snapshots)} замеров). Учитываются все оценки, включая оценки без текста.
                </p>
              ) : rr ? (
                <p>
                  {num(rr.written_reviews)} отзывов с текстом за {num(rr.window_days, 1)} дн. → ≈ {num(rr.ratings_per_day, 1)} оценок в день (доля отзывов с
                  текстом {(a.written_share * 100).toFixed(1)}%).
                </p>
              ) : null}
              <p>
                Продажи = оценки ÷ доля покупателей, которые ставят оценку: {(a.rate_low * 100).toFixed(0)}–{(a.rate_high * 100).toFixed(0)}% (
                {a.rate_source === "default" ? "допущение, ещё не откалибровано на реальных продажах" : a.rate_source}). Отсюда диапазон.
              </p>
              {warnings.map((w) => (
                <p key={w}>⚠ {WARN[w]}</p>
              ))}
              <p>WB не публикует продажи конкурентов. Все цифры — оценка.</p>
            </div>
          </details>
        </>
      )}
    </section>
  );
}

function PriceRow({ a, externalId, onSaved }: { a: Analysis; externalId: string; onSaved: () => void }) {
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    const rub = Number(v.replace(",", ".").replace(/\s/g, ""));
    if (!(rub > 0)) return;
    setBusy(true);
    try {
      await api("/api/v1/observations/products", {
        method: "POST",
        body: JSON.stringify({
          items: [{ external_id: externalId, observed_at: new Date().toISOString(), price_minor: Math.round(rub * 100), currency: "RUB", source: "manual" }],
        }),
      });
      setV("");
      onSaved();
    } finally {
      setBusy(false);
    }
  }
  const src = a.price_source;
  return (
    <form onSubmit={save} className="mt-3 flex flex-wrap items-center gap-2 text-sm">
      <span className="text-fg/50">Цена:</span>
      <span className="font-medium">{a.price_minor ? money(a.price_minor) : "нет"}</span>
      {src && (
        <span className="text-xs text-fg/40">
          {sourceLabel(src)}
          {src.includes(":") ? ` · ${date(src.split(":")[1])}` : ""}
        </span>
      )}
      <Input inputMode="decimal" value={v} onChange={(e) => setV(e.target.value)} placeholder="текущая цена, ₽" className="ml-auto w-40 py-1.5" />
      <Button type="submit" variant="secondary" disabled={busy || !v} className="py-1.5">
        Сохранить
      </Button>
    </form>
  );
}

function Status({ a, m }: { a: Analysis; m: Measured | null }) {
  if (m?.stable) return null;
  if (!a.tracked && !a.measured_since) {
    return <p className="mt-3 text-xs text-fg/45">Товар не отслеживается — ежедневный замер не ведётся.</p>;
  }
  return (
    <p className="mt-3 text-xs text-fg/45">
      ⏱ Замер по дням идёт с {a.measured_since ? dateTime(a.measured_since) : "сейчас"}
      {m ? ` · ${num(m.days, 1)} из 7 дн. · предварительно ≈ ${num(m.units_per_day_mid)} в день` : ""}. Через 7 дней цифры выше перейдут на замер.
    </p>
  );
}
