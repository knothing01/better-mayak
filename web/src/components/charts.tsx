"use client";

import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type Point = Record<string, string | number | null>;

const COLORS = ["#6d28d9", "#0ea5e9", "#f59e0b", "#10b981"];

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
  if (!data.length) return <div className="flex h-24 items-center justify-center text-sm text-black/40">—</div>;
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#eee" vertical={false} />
          <XAxis dataKey={x} tickFormatter={shortDate} tick={{ fontSize: 11 }} minTickGap={24} />
          <YAxis tick={{ fontSize: 11 }} width={60} tickFormatter={yFormatter} domain={["auto", "auto"]} />
          <Tooltip labelFormatter={(l) => shortDate(String(l))} formatter={(v) => (yFormatter && typeof v === "number" ? yFormatter(v) : v)} />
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
  if (!data.length) return <div className="flex h-24 items-center justify-center text-sm text-black/40">—</div>;
  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 5, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#eee" vertical={false} />
          <XAxis dataKey={x} tickFormatter={shortDate} tick={{ fontSize: 11 }} minTickGap={24} />
          <YAxis tick={{ fontSize: 11 }} width={40} allowDecimals={false} />
          <Tooltip labelFormatter={(l) => shortDate(String(l))} />
          <Bar dataKey={y} name={name} fill={COLORS[0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
