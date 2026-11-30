"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { Bars, LineSeries } from "@/components/charts";
import { AnalysisBlock } from "@/components/analysis";
import { EstimateBlock } from "@/components/estimate";
import { Badge, Button, Card, ErrorBox, Input, Note, Spinner, Stat } from "@/components/ui";
import { ApiError, api, type History, type Product } from "@/lib/api";
import { date, money, num, sourceLabel } from "@/lib/format";
import { errorText, useI18n } from "@/lib/i18n";

export default function ProductPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params?.id);
  const { t } = useI18n();
  const { data: p, error, mutate } = useSWR<Product>(id ? `/api/v1/products/${id}` : null);
  const { data: h } = useSWR<History>(id ? `/api/v1/products/${id}/history?days=180` : null);
  const [busy, setBusy] = useState(false);

  if (error) return <ErrorBox>{errorText(t, (error as ApiError).code)}</ErrorBox>;
  if (!p) return <Spinner />;

  async function toggleTrack() {
    if (!p) return;
    setBusy(true);
    try {
      if (p.tracked) await api(`/api/v1/products/${p.id}`, { method: "DELETE" });
      else await api(`/api/v1/products`, { method: "POST", body: JSON.stringify({ ref: p.external_id }) });
      await mutate();
    } finally {
      setBusy(false);
    }
  }

  const ratings = (h?.ratings ?? []).map((r) => ({ ts: r.ts.slice(0, 10), count: r.review_count, rating: r.rating }));
  const prices = (h?.prices ?? []).map((r) => ({ ts: r.ts.slice(0, 10), price: r.price_minor ? r.price_minor / 100 : null }));
  const rd = h?.reviews_daily ?? [];

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="text-xs text-black/50">
              {p.brand ?? "—"} · {p.subject_root ?? "—"} / {p.subject ?? "—"} · арт. {p.external_id}
            </div>
            <h1 className="mt-1 text-xl font-semibold">{p.name ?? p.external_id}</h1>
            <div className="mt-1 text-sm text-black/60">
              {t("products.seller")}: {p.seller_name ?? "—"}
              {p.seller_inn && ` · ${t("products.inn")} ${p.seller_inn}`}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <a href={p.url} target="_blank" rel="noreferrer" className="text-sm text-violet-700 underline">
              {t("products.openOnWb")}
            </a>
            <Button variant={p.tracked ? "secondary" : "primary"} onClick={toggleTrack} disabled={busy}>
              {p.tracked ? t("products.untrack") : t("products.track")}
            </Button>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label={t("products.rating")} value={num(p.latest.rating, 2)} hint={date(p.latest.rating_observed_at)} />
          <Stat label={t("products.reviews")} value={num(p.latest.review_count)} />
          <Stat
            label={t("products.velocity")}
            value={num(p.review_velocity_per_day, 1)}
            hint={p.review_velocity_per_day === null ? "точно — после 1-го дня отслеживания" : "по ежедневным замерам"}
          />
          <Stat
            label={t("products.writtenReviews30")}
            value={p.reviews_last_30d ? `${p.reviews_last_30d.complete ? "" : "≥ "}${num(p.reviews_last_30d.reviews)}` : "—"}
          />
          <Stat
            label={t("products.price")}
            value={p.latest.price_minor ? money(p.latest.price_minor, p.latest.currency ?? "RUB") : t("products.noPrice")}
            hint={p.latest.price_minor ? `${sourceLabel(p.latest.price_source)} · ${date(p.latest.price_observed_at)}` : undefined}
          />
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <Note>{t("products.priceNote")}</Note>
          <ManualPrice externalId={p.external_id} onSaved={() => mutate()} />
        </div>
      </Card>

      <AnalysisBlock productId={p.id} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={t("products.charts.ratings")}>
          <LineSeries data={ratings} x="ts" series={[{ key: "count", name: t("products.reviews") }]} />
        </Card>
        <Card
          title={t("products.charts.reviewsDaily")}
          actions={h?.reviews_covered_from && <Badge>{`${t("products.coverage")} ${date(h.reviews_covered_from)}`}</Badge>}
        >
          <Bars data={rd} x="date" y="count" name={t("products.charts.reviewsDaily")} />
        </Card>
        <Card title={t("products.charts.price")} className="lg:col-span-2">
          <LineSeries data={prices} x="ts" series={[{ key: "price", name: t("products.price") }]} yFormatter={(v) => num(v)} />
        </Card>
      </div>

      <EstimateBlock productId={p.id} />
    </div>
  );
}

function ManualPrice({ externalId, onSaved }: { externalId: string; onSaved: () => void }) {
  const { t } = useI18n();
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  async function save() {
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
  return (
    <div className="flex items-center gap-2">
      <Input inputMode="decimal" value={v} onChange={(e) => setV(e.target.value)} placeholder={t("products.manualPrice")} className="w-52" />
      <Button variant="secondary" onClick={save} disabled={busy || !v}>
        {t("common.save")}
      </Button>
    </div>
  );
}
