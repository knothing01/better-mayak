"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/components/providers";
import { Button, Card, ErrorBox, Input } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { errorText, useI18n } from "@/lib/i18n";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const { t } = useI18n();
  const { login, register } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await (mode === "login" ? login : register)(email.trim(), password);
      router.replace("/products");
    } catch (e) {
      setErr(e instanceof ApiError ? errorText(t, e.code === "validation" ? "invalid_credentials" : e.code) : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-1 items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center text-xl font-semibold text-violet-800">{t("app.name")}</div>
        <Card title={t(mode === "login" ? "auth.login" : "auth.register")}>
          <form onSubmit={submit} className="space-y-3">
            <label className="block text-sm">
              {t("auth.email")}
              <Input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full" />
            </label>
            <label className="block text-sm">
              {t("auth.password")}
              <Input
                type="password"
                required
                minLength={8}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full"
              />
              {mode === "register" && <span className="text-xs text-black/50">{t("auth.passwordHint")}</span>}
            </label>
            {err && <ErrorBox>{err}</ErrorBox>}
            <Button type="submit" disabled={busy} className="w-full">
              {t(mode === "login" ? "auth.submit.login" : "auth.submit.register")}
            </Button>
          </form>
          <p className="mt-4 text-center text-sm text-black/60">
            {mode === "login" ? t("auth.noAccount") : t("auth.haveAccount")}{" "}
            <Link className="text-violet-700 underline" href={mode === "login" ? "/register" : "/login"}>
              {t(mode === "login" ? "auth.register" : "auth.login")}
            </Link>
          </p>
        </Card>
      </div>
    </div>
  );
}
