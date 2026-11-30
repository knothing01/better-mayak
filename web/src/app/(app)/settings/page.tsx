"use client";

import { useRef, useState } from "react";
import useSWR from "swr";
import { useAuth } from "@/components/providers";
import { Badge, Button, Card, ErrorBox, Input, Note, Spinner } from "@/components/ui";
import { ApiError, api, type CostRow, type Me, type SellerStatus } from "@/lib/api";
import { date, dateTime, money } from "@/lib/format";
import { errorText, useI18n } from "@/lib/i18n";

export default function SettingsPage() {
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <WbTokenCard />
      <div className="space-y-6">
        <TaxCard />
        <ConsentCard />
      </div>
      <CostsCard />
    </div>
  );
}

function WbTokenCard() {
  const { t } = useI18n();
  const { data: s, mutate } = useSWR<SellerStatus>("/api/v1/seller/status", { refreshInterval: 15000 });
  const [token, setToken] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      await mutate();
    } catch (e) {
      setErr(e instanceof ApiError ? errorText(t, e.code) : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("settings.wb.title")}>
      <Note>{t("settings.wb.help")}</Note>
      {s?.connected && (
        <div className="mt-3 space-y-1 text-sm">
          <div className="flex items-center gap-2">
            <Badge tone={s.status === "ok" ? "green" : s.status === "invalid_token" ? "red" : "yellow"}>
              {t("settings.wb.connected")} {s.token_hint}
            </Badge>
            <span className="text-black/60">
              {t("settings.wb.status")}: {s.status}
            </span>
          </div>
          <div className="text-xs text-black/55">
            {t("store.lastSync")}: {s.last_sync_at ? dateTime(s.last_sync_at) : t("common.never")}
          </div>
          {Object.entries(s.datasets).map(([k, v]) => (
            <div key={k} className="text-xs text-black/55">
              {v.ok ? "✓" : "✗"} {k}: {v.ok ? `${v.rows} строк` : v.error}
            </div>
          ))}
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <Input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="eyJhbGciOi…" className="min-w-0 flex-1" autoComplete="off" />
        <Button
          disabled={busy || token.length < 20}
          onClick={() =>
            act(async () => {
              await api("/api/v1/seller/wb/connect", { method: "POST", body: JSON.stringify({ token }) });
              setToken("");
            })
          }
        >
          {t("settings.wb.connect")}
        </Button>
      </div>
      {s?.connected && !s.is_demo && (
        <div className="mt-3 flex gap-2">
          <Button variant="secondary" disabled={busy} onClick={() => act(() => api("/api/v1/seller/sync", { method: "POST" }))}>
            {t("settings.wb.sync")}
          </Button>
          <Button variant="danger" disabled={busy} onClick={() => confirm(t("settings.wb.confirmDisconnect")) && act(() => api("/api/v1/seller/wb", { method: "DELETE" }))}>
            {t("settings.wb.disconnect")}
          </Button>
        </div>
      )}
      {err && <div className="mt-3"><ErrorBox>{err}</ErrorBox></div>}
    </Card>
  );
}

function TaxCard() {
  const { me } = useAuth();
  if (!me) return null;
  return <TaxForm initial={me.tax_percent ?? 0} />;
}

function TaxForm({ initial }: { initial: number }) {
  const { t } = useI18n();
  const [tax, setTax] = useState(String(initial));
  const [saved, setSaved] = useState(false);
  return (
    <Card title={t("settings.tax.title")}>
      <Note>{t("settings.tax.help")}</Note>
      <div className="mt-3 flex gap-2">
        <Input type="number" min={0} max={30} step={0.5} value={tax} onChange={(e) => setTax(e.target.value)} className="w-28" />
        <Button
          onClick={async () => {
            await api("/api/v1/seller/settings", { method: "PUT", body: JSON.stringify({ tax_percent: Number(tax) || 0 }) });
            setSaved(true);
            setTimeout(() => setSaved(false), 2000);
          }}
        >
          {t("settings.save")}
        </Button>
        {saved && <span className="self-center text-sm text-green-700">{t("settings.saved")}</span>}
      </div>
    </Card>
  );
}

function ConsentCard() {
  const { t, locale, setLocale } = useI18n();
  const { data: me, mutate } = useSWR<Me>("/api/v1/auth/me");
  return (
    <Card title={t("settings.consent.title")}>
      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={!!me?.data_sharing_consent}
          onChange={async (e) => {
            await api("/api/v1/auth/me/consent", { method: "PUT", body: JSON.stringify({ data_sharing: e.target.checked }) });
            mutate();
          }}
        />
        <span>{t("settings.consent.text")}</span>
      </label>
      {me?.data_sharing_consent_at && <Note>✓ {date(me.data_sharing_consent_at)}</Note>}
      <div className="mt-4 flex items-center gap-2 text-sm">
        {t("settings.lang")}:
        <select className="rounded border border-black/15 px-2 py-1" value={locale} onChange={(e) => setLocale(e.target.value as "ru" | "en")}>
          <option value="ru">Русский</option>
          <option value="en">English</option>
        </select>
      </div>
    </Card>
  );
}

function CostsCard() {
  const { t } = useI18n();
  const { data, mutate } = useSWR<CostRow[]>("/api/v1/seller/cost-prices");
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [errors, setErrors] = useState<{ line: number; error: string }[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);

  async function saveEdits() {
    const items = Object.entries(edits)
      .map(([nm, v]) => ({ nm_id: Number(nm), cost_minor: Math.round(Number(v.replace(",", ".")) * 100) }))
      .filter((i) => Number.isFinite(i.cost_minor) && i.cost_minor >= 0);
    if (!items.length) return;
    await api("/api/v1/seller/cost-prices", { method: "PUT", body: JSON.stringify({ items }) });
    setEdits({});
    setMsg(t("settings.saved"));
    mutate();
  }

  async function upload(f: File) {
    const fd = new FormData();
    fd.append("file", f);
    const r = await api<{ imported: number; errors: { line: number; error: string }[] }>("/api/v1/seller/cost-prices/import", { method: "POST", body: fd });
    setMsg(t("settings.costs.imported", { n: r.imported }));
    setErrors(r.errors);
    mutate();
  }

  return (
    <Card
      title={t("settings.costs.title")}
      className="lg:col-span-2"
      actions={
        <div className="flex gap-2">
          <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <Button variant="secondary" onClick={() => fileRef.current?.click()}>
            {t("settings.costs.upload")}
          </Button>
          <Button onClick={saveEdits} disabled={!Object.keys(edits).length}>
            {t("common.save")}
          </Button>
        </div>
      }
    >
      <Note>{t("settings.costs.help")}</Note>
      {msg && <p className="mt-2 text-sm text-green-700">{msg}</p>}
      {errors.length > 0 && (
        <div className="mt-2">
          <ErrorBox>{errors.slice(0, 10).map((e) => `стр. ${e.line}: ${e.error}`).join("; ")}</ErrorBox>
        </div>
      )}
      {!data ? (
        <Spinner />
      ) : (
        <div className="mt-3 max-h-96 overflow-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-black/55">
              <tr>
                <th className="py-2 pr-3">{t("store.sku")}</th>
                <th className="py-2 pr-3">Артикул продавца</th>
                <th className="py-2 pr-3 text-right">Текущая</th>
                <th className="py-2 text-right">Новая, ₽</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.nm_id} className="border-t border-black/5">
                  <td className="py-1.5 pr-3">
                    {r.title ?? "—"} <span className="text-xs text-black/45">{r.nm_id}</span>
                  </td>
                  <td className="py-1.5 pr-3">{r.vendor_code ?? "—"}</td>
                  <td className="py-1.5 pr-3 text-right tabular">
                    {r.cost_minor === null ? <Badge tone="red">нет</Badge> : money(r.cost_minor)}
                    {r.valid_from && <div className="text-xs text-black/45">с {date(r.valid_from)}</div>}
                  </td>
                  <td className="py-1.5 text-right">
                    <Input inputMode="decimal" className="w-28 text-right" value={edits[r.nm_id] ?? ""} onChange={(e) => setEdits({ ...edits, [r.nm_id]: e.target.value })} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
