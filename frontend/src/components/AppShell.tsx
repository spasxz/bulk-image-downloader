"use client";

import clsx from "clsx";
import { Download, History, LayoutDashboard, ScanSearch, Settings } from "lucide-react";
import { motion, MotionConfig } from "framer-motion";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { SWRConfig } from "swr";
import { useHealth, useSettings } from "@/hooks/useApi";
import { ToastProvider } from "@/hooks/useToast";
import { applyTheme } from "@/lib/theme";
import { fetcher } from "@/services/api";

const links = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/scanner", label: "Scanner", icon: ScanSearch },
  { href: "/downloads", label: "Downloads", icon: Download },
  { href: "/history", label: "History", icon: History },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <SWRConfig value={{ fetcher, revalidateOnFocus: true, shouldRetryOnError: true, errorRetryInterval: 4000 }}>
      <MotionConfig reducedMotion="user">
        <ToastProvider>
          <Frame>{children}</Frame>
        </ToastProvider>
      </MotionConfig>
    </SWRConfig>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  // Exported builds use trailing slashes
  const pathname = usePathname().replace(/(.)\/$/, "$1");
  const { data: settings } = useSettings();
  const { data: health, error } = useHealth();
  const theme = settings?.theme;

  useEffect(() => {
    if (!theme) return;
    applyTheme(theme);
    if (theme !== "system") return;
    const query = matchMedia("(prefers-color-scheme: light)");
    const update = () => applyTheme("system");
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, [theme]);

  const state = error ? "Server offline" : !health ? "Connecting" : health.status === "ok" ? "All systems ready" : "Needs attention";
  const stateColor = error ? "text-bad" : !health ? "text-muted" : health.status === "ok" ? "text-good" : "text-warn";

  return (
    <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line px-4 py-6 lg:flex">
        <Link href="/" className="mb-8 flex items-center gap-3 rounded-lg px-2">
          <img src="/icon.svg" alt="" className="size-9" />
          <span className="font-display text-lg font-semibold leading-tight">Bulk Image<br />Downloader</span>
        </Link>
        <nav aria-label="Main" className="flex flex-col gap-1">
          {links.map(({ href, label, icon: Icon }) => {
            const active = pathname === href;
            return (
              <Link
                key={href} href={href} aria-current={active ? "page" : undefined}
                className={clsx("relative flex min-h-11 items-center gap-3 rounded-[0.625rem] px-3 font-medium transition-colors", active ? "text-ink" : "text-muted hover:text-ink")}
              >
                {active && <motion.span layoutId="nav" className="absolute inset-0 -z-10 rounded-[0.625rem] bg-raised" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
                <Icon className={clsx("size-[1.125rem]", active && "text-accent")} />
                {label}
              </Link>
            );
          })}
        </nav>
        <p className={clsx("mt-auto flex items-center gap-2 px-3 text-sm", stateColor)}>
          <span className="size-2 rounded-full bg-current" />
          {state}
        </p>
      </aside>

      <main className="mx-auto w-full max-w-[90rem] px-4 pb-28 pt-6 sm:px-6 lg:px-10 lg:pb-16 lg:pt-10">
        {children}
      </main>

      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:hidden">
        {links.map(({ href, label, icon: Icon }) => {
          const active = pathname === href;
          return (
            <Link
              key={href} href={href} aria-current={active ? "page" : undefined}
              className={clsx("flex min-h-15 flex-col items-center justify-center gap-1 text-xs font-medium", active ? "text-accent" : "text-muted")}
            >
              <Icon className="size-5" />
              {label}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
