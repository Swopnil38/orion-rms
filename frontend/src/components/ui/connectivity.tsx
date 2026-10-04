"use client";

import { WifiSlashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { useOnline } from "@/lib/hooks/use-online";

/** Green dot "Online", or the full-width amber offline banner (Design System §4.7). */
export function ConnectivityIndicator() {
  const online = useOnline();
  const t = useTranslations("common");
  if (online) {
    return (
      <span className="flex items-center gap-2 text-label text-muted">
        <span aria-hidden className="size-2 rounded-full bg-success" />
        {t("online")}
      </span>
    );
  }
  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-x-0 top-0 z-60 flex items-center justify-center gap-2 bg-warning-bg px-4 py-2 text-body font-medium text-warning"
    >
      <WifiSlashIcon aria-hidden weight="bold" className="size-5" />
      {t("offline")}
    </div>
  );
}
