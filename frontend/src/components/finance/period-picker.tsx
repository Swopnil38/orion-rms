"use client";

import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

import { periodError, presetOf, presetPeriod, type Period } from "./period";

/** Presets plus a custom start and end; the report keeps its last good period while a range is invalid. */
export function PeriodPicker({
  period,
  onChange,
  today,
}: {
  period: Period;
  onChange: (period: Period) => void;
  today: string;
}) {
  const t = useTranslations("financeCommon");
  const active = presetOf(period, today);
  const error = periodError(period);
  const presets = [
    { key: "month", label: t("monthToDate") },
    { key: "lastMonth", label: t("lastMonth") },
    { key: "last30", label: t("last30") },
  ] as const;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <div role="group" aria-label={t("presets")} className="flex flex-wrap gap-2">
          {presets.map((p) => (
            <Button
              key={p.key}
              size="md"
              variant={active === p.key ? "primary" : "secondary"}
              aria-pressed={active === p.key}
              onClick={() => onChange(presetPeriod(p.key, today))}
            >
              {p.label}
            </Button>
          ))}
        </div>
        <Input
          label={t("from")}
          type="date"
          value={period.start}
          max={today}
          onChange={(e) => onChange({ ...period, start: e.target.value })}
        />
        <Input
          label={t("to")}
          type="date"
          value={period.end}
          max={today}
          onChange={(e) => onChange({ ...period, end: e.target.value })}
        />
      </div>
      {error ? (
        <p role="alert" className="text-label text-danger">
          {t(`periodError.${error}`)}
        </p>
      ) : null}
    </div>
  );
}
