import { Suspense } from "react";
import { AppShell } from "@/components/shell";

// Every page under (app) is client-rendered and user-specific: stream it after the static shell.
export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <Suspense fallback={<div className="flex flex-1 items-center justify-center text-sm text-black/40">…</div>}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
