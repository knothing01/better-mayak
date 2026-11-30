"use client";

import { useState } from "react";
import { ApiError, api, type Estimate } from "@/lib/api";
import { daysAgo, money, num } from "@/lib/format";
import { errorText, useI18n, type MsgKey } from "@/lib/i18n";
import { Badge, Button, Card, ErrorBox, Input, Note, Spinner } from "./ui";

export function EstimateBlock({ productId }: { productId: number }) {
  const { t } = useI18n();
  const [start, setStart] = useState(daysAgo(30));
  const [end, setEnd] = useState(daysAgo(1));
  const [price, setPrice] = useState("");
  const [res, setRes] = useState<Estimate | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      const q = new URLSearchParams({ start, end });
      const p = Number(price.replace(",", ".").replace(/\s/g, ""));
      if (price && p > 0) q.set("price_minor", String(Math.round(p * 100)));
      setRes(await api<Estimate>(`/api/v1/products/${productId}/estimate?${q}`));
    } catch (e) {
      setErr(e instanceof ApiError ? errorText(t, e.code) : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          {t("estimate.title")} <Badge tone="yellow">{t("estimate.badge")}</Badge>
        </span>
      }
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-black/60">
          {t("estimate.from")}
          <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="mt-1 block" />
        </label>
        <label className="text-xs text-black/60">
          {t("estimate.to")}
          <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="mt-1 block" />
        </label>
        <label className="text-xs text-black/60">
          {t("estimate.price")}
          <Input inputMode="decimal" value={price} placeholder={t("estimate.pricePlaceholder")} onChange={(e) => setPrice(e.target.value)} className="mt-1 block w-56" />
        </label>
        <Button onClick={run} disabled={busy}>
          {t("estimate.calc")}
        </Button>
        {busy && <Spinner />}
      </div>
      {err && <div className="mt-3"><ErrorBox>{err}</ErrorBox></div>}
      {res && (
        <div className="mt-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg bg-amber-50 p-3">
              <div className="text-xs text-amber-900/70">{t("estimate.units")} · {t("estimate.badge")}</div>
              <div className="mt-1 text-xl font-semibold tabular">
                {res.is_lower_bound ? "≥ " : ""}
                {num(res.units_low)} – {num(res.units_high)}
              </div>
              <div className="text-xs text-black/55">≈ {num(res.units_mid)}</div>
            </div>
            <div className="rounded-lg bg-amber-50 p-3">
              <div className="text-xs text-amber-900/70">{t("estimate.revenue")} · {t("estimate.badge")}</div>
              <div className="mt-1 text-xl font-semibold tabular">
                {res.revenue_low_minor === null ? "—" : `${money(res.revenue_low_minor)} – ${money(res.revenue_high_minor)}`}
              </div>
              {res.revenue_mid_minor !== null && <div className="text-xs text-black/55">≈ {money(res.revenue_mid_minor)}</div>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <Badge tone={res.confidence === "medium" ? "blue" : "gray"}>
              {t("estimate.confidence")}: {t(`estimate.conf.${res.confidence}` as MsgKey)}
            </Badge>
            <Badge>
              {t("estimate.method")}: {t(`estimate.method.${res.method}` as MsgKey)}
            </Badge>
          </div>
          {res.warnings.map((w) => (
            <Note key={w}>⚠ {t(`estimate.warn.${w}` as MsgKey)}</Note>
          ))}
          <Note>
            {`Оценок за период ≈ ${num(Number(res.basis.ratings_in_period), 1)}; отзывов с текстом: ${res.basis.written_reviews}; ` +
              `доля ставящих оценку: ${(Number(res.basis.rate_low) * 100).toFixed(1)}–${(Number(res.basis.rate_high) * 100).toFixed(1)}% (${res.basis.rate_source}).`}
          </Note>
        </div>
      )}
      <div className="mt-3">
        <Note>{t("estimate.disclaimer")}</Note>
      </div>
    </Card>
  );
}
