"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { AnalysisBlock } from "@/components/analysis";
import { ErrorBox, Spinner, cx } from "@/components/ui";
import { ApiError, api, type Product } from "@/lib/api";
import { num } from "@/lib/format";
import { errorText, useI18n } from "@/lib/i18n";

/** Product photo from WB's public static CDN (the same hosts that serve card.json). Hidden if missing. */
function photoUrl(nm: number): string {
  return `https://mow-basket-cdn-01.geobasket.ru/vol${Math.floor(nm / 1e5)}/part${Math.floor(nm / 1e3)}/${nm}/images/c246x328/1.webp`;
}

function Chip({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cx("inline-flex items-center gap-1 rounded-lg bg-fg/5 px-2.5 py-1 text-sm text-fg/75", className)}>{children}</span>;
}

export default function ProductPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params?.id);
  const { t } = useI18n();
  const { data: p, error, mutate } = useSWR<Product>(id ? `/api/v1/products/${id}` : null);
  const [busy, setBusy] = useState(false);
  const [photoOk, setPhotoOk] = useState(true);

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

  return (
    <div className="space-y-5">
      <section className="flex gap-4 rounded-2xl border border-fg/10 bg-surface p-5">
        {photoOk && (
          // eslint-disable-next-line @next/next/no-img-element -- external WB CDN image, no optimisation needed
          <img
            src={photoUrl(Number(p.external_id))}
            alt=""
            onError={() => setPhotoOk(false)}
            className="h-28 w-21 shrink-0 rounded-lg bg-raised object-cover"
          />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h1 className="text-xl font-semibold leading-snug">{p.name ?? p.external_id}</h1>
            <button
              onClick={toggleTrack}
              disabled={busy}
              className={cx(
                "rounded-lg px-3 py-1.5 text-sm transition-colors",
                p.tracked ? "bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25" : "bg-fg/5 text-fg/70 hover:bg-fg/10",
              )}
            >
              {p.tracked ? "● Отслеживается" : "Отслеживать"}
            </button>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <a href={p.url} target="_blank" rel="noreferrer">
              <Chip className="hover:bg-fg/10">арт. {p.external_id} ↗</Chip>
            </a>
            {p.brand && <Chip>{p.brand}</Chip>}
            {p.seller_name && <Chip>{p.seller_name}</Chip>}
            {p.latest.rating !== null && (
              <Chip>
                <span className="text-amber-400">★</span> {num(p.latest.rating, 1)} · {num(p.latest.review_count)} оценок
              </Chip>
            )}
            {p.subject && <Chip className="text-fg/50">{p.subject}</Chip>}
          </div>
        </div>
      </section>

      <AnalysisBlock productId={p.id} externalId={p.external_id} onPriceSaved={() => mutate()} />
    </div>
  );
}
