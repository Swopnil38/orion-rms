"use client";

import { WifiSlashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { DensityProvider } from "@/lib/density";
import { useOnline } from "@/lib/hooks/use-online";

/**
 * Shell for the customer-facing display: full screen, no status strip, no staff controls, no
 * rotate prompt (the screen may sit in portrait). Only an offline notice can appear, so a dead
 * connection is visible to staff walking past; customers see nothing but their order.
 */
export function DisplayShell({ children }: { children: ReactNode }) {
  const t = useTranslations("common");
  const online = useOnline();
  return (
    <DensityProvider value="touch">
      <div className="flex min-h-dvh flex-col bg-bg">
        {online ? null : (
          <div
            role="status"
            className="flex items-center justify-center gap-2 bg-warning-bg px-4 py-2 text-body font-medium text-warning"
          >
            <WifiSlashIcon aria-hidden weight="bold" className="size-5" />
            {t("offline")}
          </div>
        )}
        <main className="flex flex-1 flex-col">{children}</main>
      </div>
    </DensityProvider>
  );
}
