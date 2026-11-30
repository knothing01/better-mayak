"use client";

import { createContext, useCallback, useContext, type ReactNode } from "react";
import useSWR, { SWRConfig } from "swr";
import { TOKEN_KEY, api, fetcher, setToken, type Me } from "@/lib/api";
import { I18nProvider } from "@/lib/i18n";
import { useStored } from "@/lib/storage";

type AuthCtx = {
  ready: boolean;
  token: string | null;
  me: Me | undefined;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthCtx | null>(null);

function AuthProvider({ children }: { children: ReactNode }) {
  const stored = useStored(TOKEN_KEY); // a 401 from the API clears it (see api.ts)
  const ready = stored !== undefined;
  const token = stored ?? null;
  // Key includes the token so a new login never reuses (or dedupes against) the previous user's data.
  const { data: me } = useSWR<Me>(token ? ["/api/v1/auth/me", token] : null, ([path]: [string]) => api<Me>(path));

  const finish = useCallback((t: string) => setToken(t), []);
  const login = useCallback(
    async (email: string, password: string) => {
      const r = await api<{ access_token: string }>("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      finish(r.access_token);
    },
    [finish],
  );
  const register = useCallback(
    async (email: string, password: string) => {
      const r = await api<{ access_token: string }>("/api/v1/auth/register", { method: "POST", body: JSON.stringify({ email, password }) });
      finish(r.access_token);
    },
    [finish],
  );
  const logout = useCallback(() => {
    setToken(null);
  }, []);
  return (
    <AuthContext.Provider value={{ ready, token, me, login, register, logout }}>
      {/* Fresh SWR cache per signed-in user: nothing leaks between accounts. */}
      <SWRConfig key={token ?? "anon"} value={{ provider: () => new Map(), fetcher, revalidateOnFocus: false, shouldRetryOnError: false }}>
        {children}
      </SWRConfig>
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthCtx {
  const c = useContext(AuthContext);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <I18nProvider>
      <AuthProvider>{children}</AuthProvider>
    </I18nProvider>
  );
}
