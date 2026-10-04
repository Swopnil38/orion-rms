"use client";

import { DeviceRotateIcon, MapPinIcon, UserIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { ConnectivityIndicator } from "@/components/ui/connectivity";
import { OutboxIndicator } from "@/components/ui/outbox-indicator";
import { Toaster } from "@/components/ui/toast";
import { DensityProvider } from "@/lib/density";
import { useClock } from "@/lib/hooks/use-clock";

/**
 * Touch shell for POS, KDS and Host: a 48 px status strip with location, user, connectivity and
 * clock (Design System §3.2). Tablet-only surfaces show a rotate prompt below 1024 px wide.
 */
export function TouchShell({
  locationName,
  timeZone,
  userName,
  actions,
  children,
}: {
  locationName?: string;
  timeZone?: string;
  userName?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const t = useTranslations("device");
  const tc = useTranslations("common");
  const format = useFormatter();
  const now = useClock();
  return (
    <DensityProvider value="touch">
      <div className="flex min-h-dvh flex-col bg-bg">
        <header className="flex h-12 items-center gap-6 border-b border-border bg-surface px-4 text-label">
          {locationName ? (
            <span className="flex items-center gap-2 font-semibold">
              <MapPinIcon aria-hidden weight="bold" className="size-5" />
              {locationName}
            </span>
          ) : (
            <span className="font-bold tracking-wide">{tc("appName")}</span>
          )}
          {userName ? (
            <span className="flex items-center gap-2 text-muted">
              <UserIcon aria-hidden weight="bold" className="size-5" />
              {userName}
            </span>
          ) : null}
          <div className="ml-auto flex items-center gap-6">
            <OutboxIndicator />
            <ConnectivityIndicator />
            {now ? (
              <time className="tabular font-semibold" dateTime={now.toISOString()}>
                {format.dateTime(now, { hour: "numeric", minute: "2-digit", timeZone })}
              </time>
            ) : null}
            {actions}
          </div>
        </header>
        <main className="flex flex-1 flex-col">{children}</main>
      </div>
      <div className="fixed inset-0 z-60 flex flex-col items-center justify-center gap-4 bg-bg p-6 text-center lg:hidden">
        <DeviceRotateIcon aria-hidden weight="bold" className="size-16 text-muted" />
        <p className="text-h3 font-semibold">{t("rotate")}</p>
      </div>
      <Toaster closeLabel={tc("close")} />
    </DensityProvider>
  );
}
