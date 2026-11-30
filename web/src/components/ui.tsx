"use client";

import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from "react";

export function cx(...c: (string | false | null | undefined)[]): string {
  return c.filter(Boolean).join(" ");
}

export function Card({ title, children, actions, className }: { title?: ReactNode; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-xl border border-black/10 bg-white p-5 shadow-sm", className)}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-semibold">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function Button({ variant = "primary", className, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" }) {
  const styles = {
    primary: "bg-violet-700 text-white hover:bg-violet-800 disabled:bg-violet-300",
    secondary: "border border-black/15 bg-white hover:bg-black/5 disabled:opacity-50",
    danger: "border border-red-300 bg-white text-red-700 hover:bg-red-50 disabled:opacity-50",
  }[variant];
  return <button {...props} className={cx("rounded-lg px-4 py-2 text-sm font-medium transition-colors", styles, className)} />;
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className={cx("rounded-lg border border-black/15 bg-white px-3 py-2 text-sm outline-none focus:border-violet-600 focus:ring-2 focus:ring-violet-200", props.className)}
    />
  );
}

export function Badge({ children, tone = "gray" }: { children: ReactNode; tone?: "gray" | "violet" | "green" | "yellow" | "red" | "blue" }) {
  const tones = {
    gray: "bg-gray-100 text-gray-700",
    violet: "bg-violet-100 text-violet-800",
    green: "bg-green-100 text-green-800",
    yellow: "bg-amber-100 text-amber-800",
    red: "bg-red-100 text-red-800",
    blue: "bg-blue-100 text-blue-800",
  }[tone];
  return <span className={cx("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium", tones)}>{children}</span>;
}

export function Stat({ label, value, hint }: { label: ReactNode; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-lg bg-black/[0.03] p-3">
      <div className="text-xs text-black/55">{label}</div>
      <div className="mt-1 text-lg font-semibold tabular">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-black/50">{hint}</div>}
    </div>
  );
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{children}</div>;
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="text-xs leading-relaxed text-black/55">{children}</p>;
}

export function Spinner() {
  return <div className="h-5 w-5 animate-spin rounded-full border-2 border-violet-600 border-t-transparent" aria-label="loading" />;
}
