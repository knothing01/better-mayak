"use client";

import { useState } from "react";
import useSWR from "swr";
import { RangeSeries, StarBars } from "@/components/charts";
import { Badge, Card, Input, Note, Spinner, cx } from "@/components/ui";
import type { Analysis, Measured, RunRate, ScopeAnalysis } from "@/lib/api";
import { date, dateTime, money, num, sourceLabel } from "@/lib/format";

const WARN: Record<string, string> = {
  short_window:
    "WB публикует только ~1000 последних отзывов карточки — для популярных товаров это несколько дней. Темп продаж посчитан по этому окну и пересчитан на 30 дней. С каждым днём отслеживания окно растёт.",
  written_share_unknown: "Неизвестна доля отзывов с текстом — использовано допущение 30%.",
  no_price: "Цена неизвестна: укажите цену, чтобы увидеть выручку.",
  no_review_data: "Нет данных об отзывах — оценка невозможна.",
};

function fmtDay(day: string): string {
  const [, m, d] = day.split("-");
  return `${d}.${m}`;
}

type Pace = Pick<
  RunRate,
  | "units_per_day_low" | "units_per_day_mid" | "units_per_day_high"
  | "units_30d_low" | "units_30d_mid" | "units_30d_high"
  | "revenue_30d_low_minor" | "revenue_30d_mid_minor" | "revenue_30d_high_minor"
>;

function fmtBucket(start: string, bucket: "day" | "week"): string {
  const d = new Date(Date.parse(start) + 3 * 3600_000); // buckets are Moscow calendar days
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  return bucket === "day" ? `${dd}.${mm}` : `нед. с ${dd}.${mm}`;
}

function MeasureNote({ a, m }: { a: Analysis; m: Measured | null }) {
  if (!a.tracked && !a.measured_since) {
    return <Note>Товар не отслеживается — ежедневный замер по приросту оценок не ведётся. Нажмите «Отслеживать».</Note>;
  }
  if (m?.stable) return null;
  const since = a.measured_since ? dateTime(a.measured_since) : "сейчас";
  return (
    <Note>
      ⏱ Ежедневный замер идёт с {since}
      {m ? `: ${num(m.days, 1)} дн. из 7, предварительно ≈ ${num(m.units_per_day_mid)} выкупов/день (${num(m.units_per_day_low)} – ${num(m.units_per_day_high)})` : ""}. Сервер
      сохраняет число оценок каждого цвета каждые 6 часов. Через неделю цифры выше будут считаться по приросту всех оценок — это точнее, чем по отзывам с
      текстом. Пока компьютер выключен, замер не идёт: сайт должен быть запущен.
    </Note>
  );
}

export function AnalysisBlock({ productId }: { productId: number }) {
  const [scope, setScope] = useState<"card" | "nm">("card");
  const [price, setPrice] = useState("");
  const priceMinor = Math.round(Number(price.replace(",", ".").replace(/\s/g, "")) * 100);
  const q = price && priceMinor > 0 ? `?price_minor=${priceMinor}` : "";
  const { data: a, isLoading } = useSWR<Analysis>(`/api/v1/products/${productId}/analysis${q}`, { keepPreviousData: true });

  if (!a) return <Card>{isLoading ? <Spinner /> : null}</Card>;
  const s: ScopeAnalysis = scope === "card" ? a.card : a.nm;
  const rr = s.run_rate;
  const m: Measured | null = a.measured?.[scope] ?? null;
  const useMeasured = !!m?.stable;
  const pace: Pace | null = useMeasured ? m : rr;
  const colors = a.group_size ?? 1;
  const reviewChart = s.series.map((b) => ({ label: fmtBucket(b.start, s.bucket), low: b.units_low, mid: b.units_mid, high: b.units_high }));
  const measuredChart = (m?.series ?? []).map((d) => ({ label: fmtDay(d.day), low: d.units_low, mid: d.units_mid, high: d.units_high }));
  const showMeasuredChart = measuredChart.length >= 3;

  return (
    <div className="space-y-6">
      <Card
        title={
          <span className="flex items-center gap-2">
            Продажи <Badge tone="yellow">оценка</Badge>
            {useMeasured ? <Badge tone="green">замер {num(m!.days, 0)} дн.</Badge> : null}
          </span>
        }
        actions={
          <div className="flex rounded-lg bg-black/5 p-0.5 text-sm">
            {(
              [
                ["card", `Вся карточка${colors > 1 ? ` · ${colors} цв.` : ""}`],
                ["nm", "Этот цвет (артикул)"],
              ] as const
            ).map(([k, label]) => (
              <button key={k} onClick={() => setScope(k)} className={cx("rounded-md px-3 py-1", scope === k ? "bg-white shadow-sm" : "text-black/60")}>
                {label}
              </button>
            ))}
          </div>
        }
      >
        {!pace || !rr ? (
          <Note>{WARN.no_review_data}</Note>
        ) : (
          <>
            <div className="grid gap-3 md:grid-cols-3">
              <div className="rounded-xl bg-violet-50 p-4">
                <div className="text-xs text-violet-900/70">Выкупов в день</div>
                <div className="mt-1 text-3xl font-semibold tabular text-violet-900">≈ {num(pace.units_per_day_mid)}</div>
                <div className="mt-1 text-xs text-black/55">
                  диапазон {num(pace.units_per_day_low)} – {num(pace.units_per_day_high)}
                </div>
              </div>
              <div className="rounded-xl bg-violet-50 p-4">
                <div className="text-xs text-violet-900/70">Выкупов за 30 дней</div>
                <div className="mt-1 text-3xl font-semibold tabular text-violet-900">≈ {num(pace.units_30d_mid)}</div>
                <div className="mt-1 text-xs text-black/55">
                  диапазон {num(pace.units_30d_low)} – {num(pace.units_30d_high)}
                </div>
              </div>
              <div className="rounded-xl bg-violet-50 p-4">
                <div className="text-xs text-violet-900/70">Выручка за 30 дней</div>
                <div className="mt-1 text-3xl font-semibold tabular text-violet-900">
                  {pace.revenue_30d_mid_minor !== null ? `≈ ${money(pace.revenue_30d_mid_minor)}` : "—"}
                </div>
                <div className="mt-1 text-xs text-black/55">
                  {pace.revenue_30d_low_minor !== null
                    ? `диапазон ${money(pace.revenue_30d_low_minor)} – ${money(pace.revenue_30d_high_minor)}`
                    : "укажите цену ниже"}
                </div>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-black/60">
              <span>
                Цена для расчёта:{" "}
                {a.price_minor ? (
                  <b>
                    {money(a.price_minor)} ({sourceLabel(a.price_source)}
                    {a.price_source?.includes(":") ? ` · ${date(a.price_source.split(":")[1])}` : ""})
                  </b>
                ) : (
                  "нет"
                )}
              </span>
              <Input inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} placeholder="ваша цена, ₽" className="w-36 py-1" />
            </div>
            <div className="mt-4">
              {showMeasuredChart ? (
                <>
                  <div className="mb-1 text-sm font-medium">Продажи по дням — замер по приросту оценок (оценка, шт.)</div>
                  <RangeSeries data={measuredChart} name="выкупы, замер" />
                </>
              ) : (
                <>
                  <div className="mb-1 text-sm font-medium">Продажи по {s.bucket === "day" ? "дням" : "неделям"} — по отзывам с текстом (оценка, шт.)</div>
                  <RangeSeries data={reviewChart} name="выкупы, оценка" />
                </>
              )}
            </div>
            <div className="mt-3 space-y-1.5">
              <MeasureNote a={a} m={m} />
              {useMeasured && (
                <Note>
                  Основа цифр выше: прирост оценок {scope === "card" ? "всех цветов карточки" : "этого артикула"} — {num(m!.ratings)} за {num(m!.days, 1)} дн. (≈{" "}
                  {num(m!.ratings_per_day, 1)} в день), {num(m!.snapshots)} замеров. Учитываются все оценки, включая оценки без текста.
                </Note>
              )}
              <Note>
                {useMeasured ? "Для сравнения, по отзывам с текстом: " : "Основа: "}
                {num(rr.written_reviews)} отзывов с текстом за {num(rr.window_days, 1)} дн. → ≈ {num(rr.ratings_per_day, 1)} оценок/день (доля отзывов с текстом{" "}
                {(a.written_share * 100).toFixed(1)}%{a.written_share_assumed ? ", допущение" : ""}). Оценку ставят {(a.rate_low * 100).toFixed(0)}–
                {(a.rate_high * 100).toFixed(0)}% покупателей ({a.rate_source === "default" ? "допущение, ещё не откалибровано" : a.rate_source}).
              </Note>
              {a.warnings
                .filter((w) => WARN[w] && !(w === "no_price" && pace.revenue_30d_mid_minor !== null) && !(w === "short_window" && useMeasured))
                .map((w) => (
                  <Note key={w}>⚠ {WARN[w]}</Note>
                ))}
              <Note>Точные продажи конкурентов WB не публикует с сентября 2025. Это оценка; диапазон честно показывает неопределённость.</Note>
            </div>
          </>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Оценки этого артикула">
          {a.rating_distribution ? <StarBars dist={a.rating_distribution} /> : <Note>—</Note>}
          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            <Badge>Оценок у артикула: {num(a.product.latest.review_count)}</Badge>
            {a.group_rating_count && <Badge>У всей карточки: {num(a.group_rating_count)}</Badge>}
            <Badge>Отзывов с текстом: {(a.written_share * 100).toFixed(1)}%</Badge>
          </div>
        </Card>
        <Card title="Окно данных">
          <div className="space-y-2 text-sm">
            <div>
              Отзывы учтены полностью с: <b>{a.covered_since && new Date(a.covered_since).getUTCFullYear() > 2010 ? date(a.covered_since) : "начала продаж"}</b>
            </div>
            <div>
              Окно для темпа продаж: <b>{useMeasured ? `${num(m!.days, 1)} дн. замера` : rr ? `${num(rr.window_days, 1)} дн. отзывов` : "—"}</b>
            </div>
            <div>
              Замер по приросту оценок: <b>{a.measured_since ? `с ${dateTime(a.measured_since)}` : "не ведётся"}</b>
            </div>
            <Note>
              Каждые 6 часов сервер сохраняет число оценок каждого цвета отслеживаемых товаров. Через неделю оценка опирается на прирост всех оценок
              (точнее, чем по отзывам с текстом), а график показывает продажи по дням.
            </Note>
          </div>
        </Card>
      </div>
    </div>
  );
}
