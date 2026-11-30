"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { LineSeries } from "@/components/charts";
import { Badge, Button, Card, ErrorBox, Input, Note, Spinner, Stat, cx } from "@/components/ui";
import type { ApiError, ForecastResp, PnlLine, SellerStatus, Summary, Supply, SupplyItem } from "@/lib/api";
import { dateTime, daysAgo, money, num, pct } from "@/lib/format";
import { errorText, useI18n, type MsgKey } from "@/lib/i18n";

type Tab = "pnl" | "supply" | "forecast";

export default function StorePage() {
  const { t } = useI18n();
  const { data: status } = useSWR<SellerStatus>("/api/v1/seller/status");
  const [tab, setTab] = useState<Tab>("pnl");
  const [start, setStart] = useState(daysAgo(30));
  const [end, setEnd] = useState(daysAgo(1));

  if (!status) return <Spinner />;
  if (!status.connected) {
    return (
      <Card title={t("store.title")}>
        <p className="text-sm text-black/70">{t("store.notConnected")}</p>
        <Link href="/settings" className="mt-3 inline-block">
          <Button>{t("store.goSettings")}</Button>
        </Link>
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {(["pnl", "supply", "forecast"] as Tab[]).map((k) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={cx("rounded-lg px-3 py-1.5 text-sm", tab === k ? "bg-violet-700 text-white" : "bg-white text-black/70 hover:bg-black/5")}
          >
            {t(`store.tab.${k}` as MsgKey)}
          </button>
        ))}
        <span className="ml-auto text-xs text-black/50">
          {t("store.lastSync")}: {status.last_sync_at ? dateTime(status.last_sync_at) : t("common.never")}
          {status.status && status.status !== "ok" && <Badge tone="yellow">{status.status}</Badge>}
        </span>
      </div>
      {tab === "pnl" && (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-xs text-black/60">
              {t("estimate.from")}
              <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="mt-1 block" />
            </label>
            <label className="text-xs text-black/60">
              {t("estimate.to")}
              <Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="mt-1 block" />
            </label>
          </div>
          <PnlView start={start} end={end} />
        </>
      )}
      {tab === "supply" && <SupplyView />}
      {tab === "forecast" && <ForecastView />}
    </div>
  );
}

function PnlView({ start, end }: { start: string; end: string }) {
  const { t } = useI18n();
  const { data, error } = useSWR<Summary>(`/api/v1/store/summary?start=${start}&end=${end}`);
  if (error) return <ErrorBox>{errorText(t, (error as ApiError).code)}</ErrorBox>;
  if (!data) return <Spinner />;
  const tot = data.total;
  const rows: [MsgKey, number, boolean?][] = [
    ["store.revenue", tot.revenue],
    ["store.wbFee", -tot.wb_fee],
    ["store.payout", tot.payout, true],
    ["store.logistics", -tot.logistics],
    ["store.storage", -tot.storage],
    ["store.acceptance", -tot.acceptance],
    ["store.penalties", -tot.penalties],
    ["store.deductions", -tot.deductions],
    ["store.additional", tot.additional_payments],
    ["store.ads", -tot.ads],
    ["store.cogs", -tot.cogs],
    ["store.tax", -tot.tax],
    ["store.profit", tot.profit, true],
  ];
  return (
    <div className="space-y-4">
      {data.skus_without_cost.length > 0 && (
        <ErrorBox>
          {t("store.missingCost", { n: data.skus_without_cost.length })}{" "}
          <Link href="/settings" className="underline">
            {t("nav.settings")}
          </Link>
        </ErrorBox>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label={t("store.revenue")} value={money(tot.revenue)} />
        <Stat label={t("store.profit")} value={money(tot.profit)} />
        <Stat label={t("store.margin")} value={pct(tot.ratios.margin)} />
        <Stat label={t("store.roi")} value={pct(tot.ratios.roi)} />
        <Stat label={t("store.units")} value={num(tot.units_net)} hint={`${t("store.buyout")} ${pct(tot.ratios.buyout_share)}`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="P&L">
          <table className="w-full text-sm">
            <tbody>
              {rows.map(([k, v, bold]) => (
                <tr key={k} className={cx("border-t border-black/5", bold && "font-semibold")}>
                  <td className="py-1.5">{t(k)}</td>
                  <td className={cx("py-1.5 text-right tabular", v < 0 && "text-red-700")}>{money(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3">
            <Note>
              {t("store.unallocated")}: {money(-(data.unallocated.storage + data.unallocated.penalties + data.unallocated.deductions))}.{" "}
              {data.tax_percent > 0 ? `${t("store.tax")} ${data.tax_percent}%.` : ""}
            </Note>
          </div>
        </Card>
        <Card title={`${t("store.abc")}`} className="lg:col-span-2">
          <div className="mb-3 flex gap-2">
            {(["A", "B", "C"] as const).map((k) => (
              <Badge key={k} tone={k === "A" ? "green" : k === "B" ? "yellow" : "gray"}>
                {k}: {data.abc_counts[k] ?? 0}
              </Badge>
            ))}
          </div>
          <UnitTable lines={data.lines} />
        </Card>
      </div>
    </div>
  );
}

function UnitTable({ lines }: { lines: PnlLine[] }) {
  const { t } = useI18n();
  return (
    <div className="max-h-[520px] overflow-auto">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-white text-left text-black/55">
          <tr>
            <th className="py-2 pr-2">{t("store.sku")}</th>
            <th className="py-2 pr-2">{t("store.abc")}</th>
            <th className="py-2 pr-2 text-right">{t("store.units")}</th>
            <th className="py-2 pr-2 text-right">{t("store.revenue")}</th>
            <th className="py-2 pr-2 text-right">{t("store.avgPrice")}</th>
            <th className="py-2 pr-2 text-right">{t("store.wbFee")}</th>
            <th className="py-2 pr-2 text-right">{t("store.logisticsPerUnit")}</th>
            <th className="py-2 pr-2 text-right">{t("store.ads")}</th>
            <th className="py-2 pr-2 text-right">{t("store.profit")}</th>
            <th className="py-2 pr-2 text-right">{t("store.profitPerUnit")}</th>
            <th className="py-2 pr-2 text-right">{t("store.margin")}</th>
            <th className="py-2 text-right">{t("store.roi")}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l) => (
            <tr key={l.nm_id ?? "none"} className="border-t border-black/5">
              <td className="py-1.5 pr-2">
                <div className="font-medium">{l.title ?? l.vendor_code ?? l.nm_id}</div>
                <div className="text-black/45">
                  {l.nm_id} {l.vendor_code ? `· ${l.vendor_code}` : ""}
                  {l.cost_missing_units > 0 && <span className="ml-1 text-red-700">· нет себестоимости</span>}
                </div>
              </td>
              <td className="py-1.5 pr-2">{l.abc}</td>
              <td className="py-1.5 pr-2 text-right tabular">{num(l.units_net)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{money(l.revenue)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{money(l.ratios.avg_price)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{pct(l.ratios.wb_fee_share)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{money(l.ratios.logistics_per_unit)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{money(l.ads)}</td>
              <td className={cx("py-1.5 pr-2 text-right tabular font-medium", l.profit < 0 && "text-red-700")}>{money(l.profit)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{money(l.ratios.profit_per_unit)}</td>
              <td className="py-1.5 pr-2 text-right tabular">{pct(l.ratios.margin)}</td>
              <td className="py-1.5 text-right tabular">{pct(l.ratios.roi)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const STATUS_TONE: Record<SupplyItem["status"], "red" | "yellow" | "green" | "blue" | "gray"> = {
  out: "red",
  critical: "red",
  low: "yellow",
  ok: "green",
  overstock: "blue",
  no_demand: "gray",
};

function SupplyView() {
  const { t } = useI18n();
  const [target, setTarget] = useState(30);
  const [lead, setLead] = useState(7);
  const { data, error } = useSWR<Supply>(`/api/v1/store/supply?target_days=${target}&lead_days=${lead}`);
  if (error) return <ErrorBox>{errorText(t, (error as ApiError).code)}</ErrorBox>;
  return (
    <Card
      title={t("store.tab.supply")}
      actions={
        <div className="flex items-end gap-3">
          <label className="text-xs text-black/60">
            {t("store.supply.target")}
            <Input type="number" min={7} max={180} value={target} onChange={(e) => setTarget(Number(e.target.value) || 30)} className="mt-1 block w-24" />
          </label>
          <label className="text-xs text-black/60">
            {t("store.supply.lead")}
            <Input type="number" min={0} max={60} value={lead} onChange={(e) => setLead(Number(e.target.value) || 0)} className="mt-1 block w-24" />
          </label>
        </div>
      }
    >
      {!data ? (
        <Spinner />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-black/55">
                <tr>
                  <th className="py-2 pr-3">{t("store.sku")}</th>
                  <th className="py-2 pr-3">{t("store.supply.status")}</th>
                  <th className="py-2 pr-3 text-right">{t("store.supply.stock")}</th>
                  <th className="py-2 pr-3 text-right">{t("store.supply.demand")}</th>
                  <th className="py-2 pr-3 text-right">{t("store.supply.daysLeft")}</th>
                  <th className="py-2 pr-3 text-right">{t("store.supply.send")}</th>
                  <th className="py-2">Склады</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((i) => (
                  <tr key={i.nm_id} className="border-t border-black/5 align-top">
                    <td className="py-2 pr-3">
                      <div className="font-medium">{i.title ?? i.vendor_code ?? i.nm_id}</div>
                      <div className="text-xs text-black/45">{i.nm_id}</div>
                    </td>
                    <td className="py-2 pr-3">
                      <Badge tone={STATUS_TONE[i.status]}>{t(`store.supply.status.${i.status}` as MsgKey)}</Badge>
                    </td>
                    <td className="py-2 pr-3 text-right tabular">{num(i.stock)}</td>
                    <td className="py-2 pr-3 text-right tabular">{num(i.daily_demand, 1)}</td>
                    <td className="py-2 pr-3 text-right tabular">{i.days_left === null ? "∞" : num(i.days_left, 1)}</td>
                    <td className="py-2 pr-3 text-right font-semibold tabular">{num(i.send)}</td>
                    <td className="py-2 text-xs text-black/60">
                      {i.warehouses
                        .filter((w) => w.quantity > 0 || w.send > 0)
                        .map((w) => `${w.warehouse}: ${w.quantity} шт${w.send ? ` → +${w.send}` : ""}`)
                        .join("; ") || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3">
            <Note>{t("store.supply.note")}</Note>
          </div>
        </>
      )}
    </Card>
  );
}

function ForecastView() {
  const { t } = useI18n();
  const { data: summary } = useSWR<Summary>(`/api/v1/store/summary?start=${daysAgo(90)}&end=${daysAgo(1)}`);
  const [nm, setNm] = useState<string>("");
  const { data, error } = useSWR<ForecastResp>(`/api/v1/store/forecast?horizon=28${nm ? `&nm_id=${nm}` : ""}`);
  const chart = useMemo(() => {
    if (!data) return [];
    const hist = data.history.slice(-60).map((p) => ({ date: p.date, actual: p.value, forecast: null as number | null }));
    return [...hist, ...data.forecast.map((p) => ({ date: p.date, actual: null as number | null, forecast: p.value }))];
  }, [data]);
  return (
    <Card
      title={t("store.tab.forecast")}
      actions={
        <select className="rounded-lg border border-black/15 bg-white px-3 py-2 text-sm" value={nm} onChange={(e) => setNm(e.target.value)}>
          <option value="">{t("store.forecast.all")}</option>
          {summary?.lines
            .filter((l) => l.nm_id)
            .map((l) => (
              <option key={l.nm_id} value={String(l.nm_id)}>
                {l.title ?? l.vendor_code ?? l.nm_id}
              </option>
            ))}
        </select>
      }
    >
      {error && <ErrorBox>{errorText(t, (error as ApiError).code)}</ErrorBox>}
      {!data ? (
        <Spinner />
      ) : (
        <>
          <LineSeries
            data={chart}
            x="date"
            height={280}
            series={[
              { key: "actual", name: t("store.forecast.history") },
              { key: "forecast", name: t("store.forecast.forecast"), dashed: true },
            ]}
          />
          <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            {data.backtest ? (
              <>
                <Stat label={t("store.forecast.wape")} value={pct(data.backtest.wape)} hint={`${t("store.forecast.naive")}: ${pct(data.backtest.naive_wape)}`} />
                <Stat label={t("store.forecast.bias")} value={num(data.backtest.bias, 2)} />
                <Stat label="MAE" value={num(data.backtest.mae, 2)} />
                <Stat label={t("store.supply.demand")} value={num(data.level, 1)} />
              </>
            ) : (
              <Note>{t("store.forecast.tooShort")}</Note>
            )}
          </div>
        </>
      )}
    </Card>
  );
}
