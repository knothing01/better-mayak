const nf0 = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

export function money(minor: number | null | undefined, currency = "RUB"): string {
  if (minor === null || minor === undefined) return "—";
  const sym = currency === "RUB" ? "₽" : currency;
  const rub = Math.round(minor / 100) || 0; // avoid "-0 ₽"
  return `${nf0.format(rub)} ${sym}`;
}

export function num(v: number | null | undefined, digits: 0 | 1 | 2 = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return (digits === 0 ? nf0 : digits === 1 ? nf1 : nf2).format(v);
}

export function pct(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return `${nf1.format(v * 100)}%`;
}

export function date(v: string | null | undefined): string {
  if (!v) return "—";
  const d = new Date(v.length === 10 ? `${v}T00:00:00Z` : v);
  return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" });
}

export function dateTime(v: string | null | undefined): string {
  if (!v) return "—";
  return new Date(v).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });
}

export function isoDay(d: Date): string {
  return d.toISOString().slice(0, 10);
}

export function daysAgo(n: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - n);
  return isoDay(d);
}

const SOURCE_LABELS: Record<string, string> = {
  server: "WB (публичные данные)",
  extension: "наблюдение в браузере",
  manual: "введено вручную",
  backfill: "архив цен WB",
  user: "введено вручную",
};

export function sourceLabel(src: string | null | undefined): string {
  if (!src) return "—";
  const [k] = src.split(":");
  return SOURCE_LABELS[k] ?? src;
}
