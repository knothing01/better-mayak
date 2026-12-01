"use client";

import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type Point = Record<string, string | number | null>;

const COLORS = ["#8b5cf6", "#38bdf8", "#f59e0b", "#34d399"];

// Dark theme chart chrome (recharts takes plain colours, not CSS classes).
const GRID = "rgba(255,255,255,0.06)";
const TICK = { fontSize: 11, fill: "rgba(236,236,241,0.45)" };
const AXIS = { stroke: "rgba(255,255,255,0.12)" };
const TOOLTIP = {
  contentStyle: { background: "#1b1d22", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 8, fontSize: 12 },
  labelStyle: { color: "rgba(236,236,241,0.6)" },
  itemStyle: { color: "#ececf1" },
  cursor: { stroke: "rgba(255,255,255,0.15)", fill: "rgba(255,255,255,0.04)" },
};

function shortDate(v: string): string {
  return typeof v === "string" && v.length >= 10 ? `${v.slice(8, 10)}.${v.slice(5, 7)}` : String(v);
}

export function LineSeries({
  data,
  x,
  series,
  height = 220,
  yFormatter,
}: {
  data: Point[];
  x: string;
  series: { key: string; name: string; dashed?: boolean }[];
  height?: number;
  yFormatter?: (v: number) => string;
}) {
  if (!data.length) return <div className="flex h-24 items-center justify-center text-sm text-fg/40">—</div>;
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey={x} tickFormatter={shortDate} tick={TICK} axisLine={AXIS} tickLine={false} minTickGap={24} />
          <YAxis tick={TICK} axisLine={AXIS} tickLine={false} width={60} tickFormatter={yFormatter} domain={["auto", "auto"]} />
          <Tooltip {...TOOLTIP} labelFormatter={(l) => shortDate(String(l))} formatter={(v) => (yFormatter && typeof v === "number" ? yFormatter(v) : v)} />
          {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
          {series.map((s, i) => (
            <Line
              key={s.key}
              type="monotone"
              dataKey={s.key}
              name={s.name}
              stroke={COLORS[i % COLORS.length]}
              strokeWidth={2}
              strokeDasharray={s.dashed ? "5 4" : undefined}
              dot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Bars({ data, x, y, name, height = 200 }: { data: Point[]; x: string; y: string; name: string; height?: number }) {
  if (!data.length) return <div className="flex h-24 items-center justify-center text-sm text-fg/40">—</div>;
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey={x} tickFormatter={shortDate} tick={TICK} axisLine={AXIS} tickLine={false} minTickGap={24} />
          <YAxis tick={TICK} axisLine={AXIS} tickLine={false} width={40} allowDecimals={false} />
          <Tooltip {...TOOLTIP} labelFormatter={(l) => shortDate(String(l))} />
          <Bar dataKey={y} name={name} fill={COLORS[0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Estimated sales per bucket: shaded low–high band + mid line. */
export function RangeSeries({ data, height = 260, name }: { data: { label: string; low: number; mid: number; high: number }[]; height?: number; name: string }) {
  if (!data.length) return <div className="flex h-24 items-center justify-center text-sm text-fg/40">—</div>;
  const rows = data.map((d) => ({ ...d, band: [d.low, d.high] as [number, number] }));
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <ComposedChart data={rows} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="label" tick={TICK} axisLine={AXIS} tickLine={false} minTickGap={16} />
          <YAxis tick={TICK} axisLine={AXIS} tickLine={false} width={60} tickFormatter={(v: number) => new Intl.NumberFormat("ru-RU", { notation: "compact" }).format(v)} />
          <Tooltip
            {...TOOLTIP}
            formatter={(v, n) => {
              const f = (x: number) => new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(x);
              return Array.isArray(v) ? [`${f(Number(v[0]))} – ${f(Number(v[1]))}`, "диапазон"] : [f(Number(v)), String(n)];
            }}
          />
          <Area dataKey="band" stroke="none" fill="#8b5cf6" fillOpacity={0.12} isAnimationActive={false} name="диапазон" />
          <Line dataKey="mid" stroke="#a78bfa" strokeWidth={2} dot={{ r: 2, fill: "#a78bfa" }} isAnimationActive={false} name={name} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Horizontal star distribution 5★..1★ with percentages. */
export function StarBars({ dist }: { dist: Record<string, number> }) {
  const total = Object.values(dist).reduce((a, b) => a + b, 0) || 1;
  const rows = [5, 4, 3, 2, 1].map((s) => ({ s: `${s}★`, n: dist[String(s)] ?? 0, pct: ((dist[String(s)] ?? 0) / total) * 100 }));
  return (
    <div className="space-y-1.5">
      {rows.map((r) => (
        <div key={r.s} className="flex items-center gap-2 text-xs">
          <span className="w-6 text-right text-fg/60">{r.s}</span>
          <div className="h-3 flex-1 overflow-hidden rounded bg-fg/5">
            <div className={r.s.startsWith("5") || r.s.startsWith("4") ? "h-full bg-violet-500" : "h-full bg-amber-500"} style={{ width: `${r.pct}%` }} />
          </div>
          <span className="w-24 text-right tabular text-fg/60">
            {new Intl.NumberFormat("ru-RU").format(r.n)} · {r.pct.toFixed(1)}%
          </span>
        </div>
      ))}
    </div>
  );
}
