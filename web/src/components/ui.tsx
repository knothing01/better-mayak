"use client";

import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from "react";

export function cx(...c: (string | false | null | undefined)[]): string {
  return c.filter(Boolean).join(" ");
}

export function Card({ title, children, actions, className }: { title?: ReactNode; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={cx("rounded-xl border border-fg/10 bg-surface p-5 ", className)}>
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
    primary: "bg-violet-600 text-white hover:bg-violet-500 disabled:bg-violet-900 disabled:text-fg/40",
    secondary: "border border-fg/15 bg-surface hover:bg-fg/5 disabled:opacity-50",
    danger: "border border-red-500/30 bg-surface text-red-300 hover:bg-red-500/10 disabled:opacity-50",
  }[variant];
  return <button {...props} className={cx("rounded-lg px-4 py-2 text-sm font-medium transition-colors", styles, className)} />;
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className={cx("rounded-lg border border-fg/15 bg-surface px-3 py-2 text-sm outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/30", props.className)}
    />
  );
}

export function Badge({ children, tone = "gray" }: { children: ReactNode; tone?: "gray" | "violet" | "green" | "yellow" | "red" | "blue" }) {
  const tones = {
    gray: "bg-fg/10 text-fg/75",
    violet: "bg-violet-500/15 text-violet-300",
    green: "bg-emerald-500/15 text-emerald-300",
    yellow: "bg-amber-500/15 text-amber-200",
    red: "bg-red-500/15 text-red-300",
    blue: "bg-sky-500/15 text-sky-300",
  }[tone];
  return <span className={cx("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium", tones)}>{children}</span>;
}

export function Stat({ label, value, hint }: { label: ReactNode; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-lg bg-raised p-3">
      <div className="text-xs text-fg/55">{label}</div>
      <div className="mt-1 text-lg font-semibold tabular">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-fg/50">{hint}</div>}
    </div>
  );
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">{children}</div>;
}

export function Note({ children }: { children: ReactNode }) {
  return <p className="text-xs leading-relaxed text-fg/55">{children}</p>;
}

export function Spinner() {
  return <div className="h-5 w-5 animate-spin rounded-full border-2 border-violet-600 border-t-transparent" aria-label="loading" />;
}
