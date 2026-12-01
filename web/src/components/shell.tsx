"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useAuth } from "@/components/providers";
import { Spinner, cx } from "@/components/ui";
import { useI18n } from "@/lib/i18n";

export function AppShell({ children }: { children: ReactNode }) {
  const { ready, token, me, logout } = useAuth();
  const { t, locale, setLocale } = useI18n();
  const router = useRouter();
  const path = usePathname();

  useEffect(() => {
    if (ready && !token) router.replace("/login");
  }, [ready, token, router]);

  if (!ready || !token) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner />
      </div>
    );
  }
  const nav = [
    { href: "/products", label: t("nav.products") },
    { href: "/store", label: t("nav.store") },
    { href: "/settings", label: t("nav.settings") },
  ];
  return (
    <div className="flex flex-1 flex-col">
      <header className="border-b border-fg/10 bg-surface">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-6 px-4 py-3">
          <Link href="/products" className="font-semibold text-violet-300">
            {t("app.name")}
          </Link>
          <nav className="flex gap-1">
            {nav.map((n) => (
              <Link
                key={n.href}
                href={n.href}
                className={cx("rounded-lg px-3 py-1.5 text-sm", path?.startsWith(n.href) ? "bg-violet-500/15 text-violet-200" : "text-fg/70 hover:bg-fg/5")}
              >
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm text-fg/60">
            <button className="rounded px-2 py-1 hover:bg-fg/5" onClick={() => setLocale(locale === "ru" ? "en" : "ru")}>
              {locale === "ru" ? "EN" : "RU"}
            </button>
            <span className="hidden sm:inline">{me?.email}</span>
            <button
              className="rounded px-2 py-1 hover:bg-fg/5"
              onClick={() => {
                logout();
                router.replace("/login");
              }}
            >
              {t("nav.logout")}
            </button>
          </div>
        </div>
        {me?.is_demo && <div className="bg-amber-500/15 px-4 py-1.5 text-center text-xs text-amber-200">{t("demo.banner")}</div>}
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">{children}</main>
    </div>
  );
}
