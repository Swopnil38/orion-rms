"use client";

import {
  CalendarBlankIcon,
  ClockIcon,
  MapPinIcon,
  PaperPlaneTiltIcon,
  StarFourIcon,
  UserCircleIcon,
} from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { ConnectivityIndicator } from "@/components/ui/connectivity";
import { Toaster } from "@/components/ui/toast";
import { cn } from "@/lib/cn";
import { DensityProvider } from "@/lib/density";

/**
 * Staff app shell (phone PWA, Design System §3.2): a slim top bar and a 64 px bottom tab bar
 * (Schedule, Time clock, Requests, Me) that respects the home-indicator safe area.
 */
export function StaffShell({
  locationId,
  locationName,
  children,
}: {
  locationId: string;
  locationName: string;
  children: ReactNode;
}) {
  const t = useTranslations("staffApp");
  const tc = useTranslations("common");
  const pathname = usePathname();
  const base = `/me/${locationId}`;
  const tabs = [
    { href: base, label: t("tabSchedule"), icon: CalendarBlankIcon },
    { href: `${base}/clock`, label: t("tabClock"), icon: ClockIcon },
    { href: `${base}/requests`, label: t("tabRequests"), icon: PaperPlaneTiltIcon },
    { href: `${base}/profile`, label: t("tabMe"), icon: UserCircleIcon },
  ];
  return (
    <DensityProvider value="touch">
      <div className="flex min-h-dvh flex-col bg-bg">
        <header className="sticky top-0 z-20 flex h-12 items-center gap-3 border-b border-border bg-surface px-4">
          <span className="flex items-center gap-1 text-body font-bold tracking-wide">
            <StarFourIcon aria-hidden weight="fill" className="size-4 text-primary" />
            {tc("appName")}
          </span>
          <span className="flex min-w-0 items-center gap-1 text-label text-muted">
            <MapPinIcon aria-hidden className="size-4 shrink-0" />
            <span className="truncate">{locationName}</span>
          </span>
          <div className="ml-auto">
            <ConnectivityIndicator />
          </div>
        </header>
        <main className="mx-auto flex w-full max-w-140 flex-1 flex-col gap-4 p-4 pb-28">{children}</main>
        <nav
          aria-label={t("tabsLabel")}
          className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-surface shadow-2 pb-[env(safe-area-inset-bottom)]"
        >
          <ul className="mx-auto grid h-18 max-w-140 grid-cols-4">
            {tabs.map(({ href, label, icon: Icon }) => {
              const active = href === base ? pathname === base : pathname.startsWith(href);
              return (
                <li key={href} className="flex">
                  <Link
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex flex-1 flex-col items-center justify-center gap-1 text-caption font-medium",
                      "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus",
                      active ? "font-semibold text-text" : "text-muted hover:text-text",
                    )}
                  >
                    <span
                      className={cn(
                        "flex h-8 w-14 items-center justify-center rounded-full transition-colors",
                        active && "bg-surface-sunken",
                      )}
                    >
                      <Icon
                        aria-hidden
                        weight={active ? "fill" : "regular"}
                        className={cn("size-6", active && "text-primary")}
                      />
                    </span>
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </div>
      <Toaster closeLabel={tc("close")} />
    </DensityProvider>
  );
}
