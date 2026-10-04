"use client";

import { CaretLeftIcon, CaretRightIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";

import { addDays } from "./time";
import { useLocationFormat } from "./use-location-format";

/** Previous / next week with the week's Monday as label. */
export function WeekPicker({
  week,
  onChange,
  thisWeek,
}: {
  week: string;
  onChange: (week: string) => void;
  thisWeek: string;
}) {
  const t = useTranslations("staffCommon");
  const fmt = useLocationFormat();
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t("weekPicker")}>
      <Button
        size="sm"
        variant="secondary"
        aria-label={t("previousWeek")}
        icon={<CaretLeftIcon aria-hidden className="size-4" />}
        onClick={() => onChange(addDays(week, -7))}
      />
      <span className="min-w-40 text-center text-body font-semibold" aria-live="polite">
        {t("weekOf", { date: fmt.date(week) })}
      </span>
      <Button
        size="sm"
        variant="secondary"
        aria-label={t("nextWeek")}
        icon={<CaretRightIcon aria-hidden className="size-4" />}
        onClick={() => onChange(addDays(week, 7))}
      />
      {week !== thisWeek ? (
        <Button size="sm" variant="ghost" onClick={() => onChange(thisWeek)}>
          {t("thisWeek")}
        </Button>
      ) : null}
    </div>
  );
}

/** Business-day picker: previous / next and a date field. */
export function DayPicker({
  day,
  onChange,
  today,
  label,
}: {
  day: string;
  onChange: (day: string) => void;
  today: string;
  label: string;
}) {
  const t = useTranslations("staffCommon");
  return (
    <div className="flex flex-wrap items-end gap-2" role="group" aria-label={label}>
      <Button
        size="sm"
        variant="secondary"
        aria-label={t("previousDay")}
        icon={<CaretLeftIcon aria-hidden className="size-4" />}
        onClick={() => onChange(addDays(day, -1))}
      />
      <label className="flex items-center gap-2 text-label font-medium">
        <span className="sr-only">{label}</span>
        <input
          type="date"
          value={day}
          max={today}
          onChange={(e) => e.target.value && onChange(e.target.value)}
          className="h-8 rounded-sm border border-border-strong bg-surface px-2 text-body text-text focus-visible:outline-2 focus-visible:outline-focus"
        />
      </label>
      <Button
        size="sm"
        variant="secondary"
        aria-label={t("nextDay")}
        disabled={day >= today}
        icon={<CaretRightIcon aria-hidden className="size-4" />}
        onClick={() => onChange(addDays(day, 1))}
      />
      {day !== today ? (
        <Button size="sm" variant="ghost" onClick={() => onChange(today)}>
          {t("today")}
        </Button>
      ) : null}
    </div>
  );
}
