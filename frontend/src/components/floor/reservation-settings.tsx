"use client";

import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { useReservationSettings, useUpdateReservationSettings, type ReservationSettings } from "@/lib/api/floor";
import { useSurface } from "@/lib/surface";

type DurationRow = { size: string; minutes: string };

/** Duration brackets (party size → minutes) as editable rows, smallest party first. */
export function durationRows(durations: Record<string, number>): DurationRow[] {
  return Object.entries(durations)
    .map(([size, minutes]) => ({ size, minutes: String(minutes) }))
    .sort((a, b) => Number(a.size) - Number(b.size));
}

export function rowsToDurations(rows: readonly DurationRow[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const row of rows) {
    const size = Math.trunc(Number(row.size));
    const minutes = Math.trunc(Number(row.minutes));
    if (size >= 1 && minutes > 0) out[String(size)] = minutes;
  }
  return out;
}

/** FOH-03 booking rules the API exposes: slot capacity, durations, reminders, lateness. */
export function ReservationSettingsForm({ canSave, onDone }: { canSave: boolean; onDone: () => void }) {
  const tc = useTranslations("common");
  const { location } = useSurface();
  const settings = useReservationSettings(location.id);
  if (settings.isPending) return <Spinner label={tc("loading")} />;
  if (settings.isError) {
    return (
      <FormError
        error={settings.error}
        fallback={tc("errorGeneric")}
        referenceLabel={(id) => tc("reference", { id })}
      />
    );
  }
  return <SettingsFields initial={settings.data} canSave={canSave} onDone={onDone} />;
}

function SettingsFields({
  initial,
  canSave,
  onDone,
}: {
  initial: ReservationSettings;
  canSave: boolean;
  onDone: () => void;
}) {
  const t = useTranslations("fohSettings");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const update = useUpdateReservationSettings(location.id);
  const [values, setValues] = useState({
    max_covers_per_slot: String(initial.max_covers_per_slot),
    default_duration_minutes: String(initial.default_duration_minutes),
    reminder_hours: String(initial.reminder_hours),
    late_after_minutes: String(initial.late_after_minutes),
    upcoming_window_minutes: String(initial.upcoming_window_minutes),
  });
  const [rows, setRows] = useState<DurationRow[]>(durationRows(initial.durations));
  const fields = update.error instanceof ApiError ? update.error.fields : {};
  const err = (key: string) => fields[key]?.join(" ");
  const set = (key: keyof typeof values) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [key]: e.target.value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    update.mutate(
      {
        max_covers_per_slot: Number(values.max_covers_per_slot),
        default_duration_minutes: Number(values.default_duration_minutes),
        reminder_hours: Number(values.reminder_hours),
        late_after_minutes: Number(values.late_after_minutes),
        upcoming_window_minutes: Number(values.upcoming_window_minutes),
        durations: rowsToDurations(rows),
      },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("savedToast") });
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <fieldset disabled={!canSave} className="flex flex-col gap-4">
        {!canSave ? <p className="text-muted">{t("readOnly")}</p> : null}
        {Object.keys(fields).length === 0 ? (
          <FormError
            error={update.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
        ) : null}
        <Input
          label={t("maxCovers")}
          type="number"
          min={0}
          max={1000}
          value={values.max_covers_per_slot}
          onChange={set("max_covers_per_slot")}
          helper={t("maxCoversHelp")}
          error={err("max_covers_per_slot")}
        />
        <Input
          label={t("defaultDuration")}
          type="number"
          min={15}
          max={600}
          step={15}
          value={values.default_duration_minutes}
          onChange={set("default_duration_minutes")}
          error={err("default_duration_minutes")}
        />
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-label font-semibold">{t("durations")}</legend>
          <p className="text-caption text-muted">{t("durationsHelp")}</p>
          {rows.map((row, index) => (
            <div key={index} className="flex items-end gap-2">
              <Input
                label={t("upToGuests")}
                type="number"
                min={1}
                value={row.size}
                onChange={(e) => setRows((r) => r.map((x, i) => (i === index ? { ...x, size: e.target.value } : x)))}
              />
              <Input
                label={t("minutes")}
                type="number"
                min={15}
                max={600}
                step={15}
                value={row.minutes}
                onChange={(e) => setRows((r) => r.map((x, i) => (i === index ? { ...x, minutes: e.target.value } : x)))}
              />
              <Button
                variant="ghost"
                aria-label={t("removeBracket", { size: row.size })}
                icon={<TrashIcon aria-hidden className="size-4" />}
                onClick={() => setRows((r) => r.filter((_, i) => i !== index))}
              />
            </div>
          ))}
          {err("durations") ? <p className="text-caption text-danger">{err("durations")}</p> : null}
          <Button
            size="sm"
            variant="ghost"
            icon={<PlusIcon aria-hidden className="size-4" />}
            onClick={() => setRows((r) => [...r, { size: "", minutes: "" }])}
          >
            {t("addBracket")}
          </Button>
        </fieldset>
        <Input
          label={t("reminderHours")}
          type="number"
          min={1}
          max={72}
          value={values.reminder_hours}
          onChange={set("reminder_hours")}
          error={err("reminder_hours")}
        />
        <Input
          label={t("lateAfter")}
          type="number"
          min={0}
          max={120}
          value={values.late_after_minutes}
          onChange={set("late_after_minutes")}
          error={err("late_after_minutes")}
        />
        <Input
          label={t("upcomingWindow")}
          type="number"
          min={0}
          max={240}
          value={values.upcoming_window_minutes}
          onChange={set("upcoming_window_minutes")}
          helper={t("upcomingWindowHelp")}
          error={err("upcoming_window_minutes")}
        />
      </fieldset>
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{canSave ? tc("cancel") : tc("close")}</Button>
        {canSave ? (
          <Button type="submit" variant="primary" loading={update.isPending}>
            {t("save")}
          </Button>
        ) : null}
      </div>
    </form>
  );
}
