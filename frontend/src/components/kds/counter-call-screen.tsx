"use client";

import { useTranslations } from "next-intl";

import { useKitchenSync } from "@/lib/api/kitchen";
import { useSurface } from "@/lib/surface";

import { CounterCall } from "./counter-call";
import { useOutboxSync } from "./kds-screen";

/**
 * A screen dedicated to calling counter-order numbers (J-02), for a counter display or a tablet
 * that is not tied to a kitchen station. The expo station's own screen has the same board as a tab.
 */
export function CounterCallScreen() {
  const t = useTranslations("kds.counter");
  const { location } = useSurface();
  useKitchenSync(location.id);
  useOutboxSync(location.id);
  return (
    <div className="flex flex-1 flex-col">
      <div className="flex h-14 items-center gap-3 border-b border-border bg-surface px-4">
        <h1 className="text-h2 font-bold">{t("title")}</h1>
      </div>
      <CounterCall locationId={location.id} />
    </div>
  );
}
