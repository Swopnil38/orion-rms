"use client";

import { useTranslations } from "next-intl";

import type { AllDayRow } from "@/lib/kds/board-model";

/** KDS-05: "all day" counts per item across this station's open tickets. */
export function AllDayPanel({ rows, stationName }: { rows: AllDayRow[]; stationName: string }) {
  const t = useTranslations("kds");
  return (
    <aside
      aria-labelledby="kds-all-day-title"
      className="flex w-80 shrink-0 flex-col border-l border-border bg-surface"
    >
      <h2 id="kds-all-day-title" className="border-b border-border px-4 py-3 text-kds-item font-bold">
        {t("allDayTitle", { station: stationName })}
      </h2>
      {rows.length === 0 ? (
        <p className="p-4 text-kds-item text-muted">{t("allDayEmpty")}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-border overflow-y-auto" data-testid="kds-all-day">
          {rows.map((row) => (
            <li key={row.name} className="flex items-center justify-between gap-4 px-4 py-3 text-kds-item">
              <span className="font-semibold">{row.name}</span>
              <span className="tabular text-kds-header font-bold">{row.quantity}</span>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
