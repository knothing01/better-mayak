"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { Button, Card, ErrorBox, Input, Spinner } from "@/components/ui";
import { ApiError, api, type Product } from "@/lib/api";
import { money, num } from "@/lib/format";
import { errorText, useI18n } from "@/lib/i18n";

export default function ProductsPage() {
  const { t } = useI18n();
  const router = useRouter();
  const { data, error, isLoading, mutate } = useSWR<Product[]>("/api/v1/products");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function lookup(e: React.FormEvent) {
    e.preventDefault();
    if (!ref.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const p = await api<Product>("/api/v1/lookup", { method: "POST", body: JSON.stringify({ ref: ref.trim() }) });
      router.push(`/products/${p.id}`);
    } catch (e) {
      setErr(e instanceof ApiError ? errorText(t, e.code) : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function untrack(id: number) {
    await api(`/api/v1/products/${id}`, { method: "DELETE" });
    mutate();
  }

  return (
    <div className="space-y-6">
      <Card title={t("products.lookup.title")}>
        <form onSubmit={lookup} className="flex flex-wrap gap-2">
          <Input value={ref} onChange={(e) => setRef(e.target.value)} placeholder={t("products.lookup.placeholder")} className="min-w-0 flex-1" />
          <Button type="submit" disabled={busy}>
            {t("products.lookup.submit")}
          </Button>
          {busy && (
            <span className="flex items-center gap-2 text-sm text-fg/55">
              <Spinner /> Собираем данные с WB…
            </span>
          )}
        </form>
        <p className="mt-2 text-xs text-fg/50">Например: 16001948 или https://www.wildberries.ru/catalog/16001948/detail.aspx</p>
        {err && <div className="mt-3"><ErrorBox>{err}</ErrorBox></div>}
      </Card>

      <Card title={t("products.tracked")}>
        {isLoading && <Spinner />}
        {error && <ErrorBox>{errorText(t, (error as ApiError).code)}</ErrorBox>}
        {data && data.length === 0 && <p className="text-sm text-fg/60">{t("products.empty")}</p>}
        {data && data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-fg/55">
                <tr>
                  <th className="py-2 pr-3">Товар</th>
                  <th className="py-2 pr-3">{t("products.seller")}</th>
                  <th className="py-2 pr-3 text-right">{t("products.rating")}</th>
                  <th className="py-2 pr-3 text-right">{t("products.price")}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.map((p) => (
                  <tr key={p.id} className="border-t border-fg/10">
                    <td className="py-2 pr-3">
                      <Link href={`/products/${p.id}`} className="font-medium text-violet-300 hover:underline">
                        {p.name ?? p.external_id}
                      </Link>
                      <div className="text-xs text-fg/50">
                        арт. {p.external_id} · {p.brand ?? "—"} · {p.subject ?? "—"}
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-fg/70">{p.seller_name ?? "—"}</td>
                    <td className="py-2 pr-3 text-right tabular">
                      {p.latest.rating !== null ? <><span className="text-amber-400">★</span> {num(p.latest.rating, 1)}</> : "—"}
                    </td>
                    <td className="py-2 pr-3 text-right tabular">
                      {p.latest.price_minor ? money(p.latest.price_minor, p.latest.currency ?? "RUB") : <span className="text-fg/40">—</span>}
                    </td>
                    <td className="py-2 text-right">
                      <button className="text-xs text-fg/50 hover:text-red-300" onClick={() => untrack(p.id)}>
                        {t("products.untrack")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
