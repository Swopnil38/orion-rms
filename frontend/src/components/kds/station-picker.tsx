"use client";

import { ChefHatIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/cn";
import type { Station } from "@/lib/api/kitchen";

/** KDS-01: which station this screen shows; the choice is remembered on the device. */
export function StationPicker({
  stations,
  currentId,
  onPick,
}: {
  stations: Station[];
  currentId: string | null;
  onPick: (station: Station) => void;
}) {
  const t = useTranslations("kds");
  return (
    <div className="flex flex-1 flex-col items-center gap-6 p-6">
      <div className="flex flex-col items-center gap-2 text-center">
        <span
          aria-hidden
          className="flex size-20 items-center justify-center rounded-full bg-surface-raised text-primary shadow-2"
        >
          <ChefHatIcon weight="bold" className="size-10" />
        </span>
        <h1 className="text-display font-bold tracking-tight">{t("pickStationTitle")}</h1>
        <p className="text-h3 text-muted">{t("pickStationDescription")}</p>
      </div>
      <ul className="grid w-full max-w-4xl grid-cols-2 gap-4 xl:grid-cols-3">
        {stations.map((station) => (
          <li key={station.id}>
            <button
              type="button"
              onClick={() => onPick(station)}
              aria-current={station.id === currentId || undefined}
              className={cn(
                "flex min-h-32 w-full flex-col items-start justify-center gap-3 rounded-lg border-2 bg-surface px-6 py-5 text-left shadow-1",
                "hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                station.id === currentId ? "border-primary" : "border-border-strong",
              )}
            >
              <span className="text-h1 font-bold tracking-tight">{station.name}</span>
              {station.is_expo ? <Badge tone="info">{t("expoBadge")}</Badge> : null}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
