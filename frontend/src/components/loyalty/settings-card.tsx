"use client";

import { useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/staff/query-state";
import { toast } from "@/components/ui/toast";
import { fieldError } from "@/components/staff/query-state";
import { useLoyaltySettings, useSaveLoyaltySettings, type EngagementSettings } from "@/lib/api/engagement";
import { useCan, useSurface } from "@/lib/surface";

export type NumberField =
  "points_per_unit" | "quiet_hours_start" | "quiet_hours_end" | "feedback_delay_minutes" | "low_score_threshold";

const LIMITS: Record<NumberField, [number, number]> = {
  points_per_unit: [0, 100],
  quiet_hours_start: [0, 23],
  quiet_hours_end: [0, 23],
  feedback_delay_minutes: [0, 10_080],
  low_score_threshold: [1, 4],
};

/** A whole number inside the field's range, or null. */
export function parseSettingNumber(field: NumberField, text: string): number | null {
  if (!/^\d{1,5}$/.test(text.trim())) return null;
  const value = Number(text);
  const [min, max] = LIMITS[field];
  return value >= min && value <= max ? value : null;
}

/**
 * One slice of the program settings (earn rate, quiet hours, surveys). Only people who may manage
 * loyalty see the form; everyone else with access to the page sees the values as text.
 */
export function SettingsCard({
  title,
  description,
  numbers,
  feedbackToggle = false,
}: {
  title: string;
  description: string;
  numbers: readonly NumberField[];
  feedbackToggle?: boolean;
}) {
  const { location } = useSurface();
  const settings = useLoyaltySettings(location.id);
  return (
    <Card>
      <CardHeader title={title} description={description} />
      <QueryState query={settings} rows={2}>
        {(data) => (
          <SettingsForm key={JSON.stringify(data)} data={data} numbers={numbers} feedbackToggle={feedbackToggle} />
        )}
      </QueryState>
    </Card>
  );
}

function SettingsForm({
  data,
  numbers,
  feedbackToggle,
}: {
  data: EngagementSettings;
  numbers: readonly NumberField[];
  feedbackToggle: boolean;
}) {
  const t = useTranslations("engagementSettings");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const canManage = useCan("loyalty.manage");
  const save = useSaveLoyaltySettings(location.id);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(numbers.map((n) => [n, String(data[n])])),
  );
  const [enabled, setEnabled] = useState(data.feedback_enabled);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    const body: Partial<EngagementSettings> = {};
    for (const n of numbers) {
      const parsed = parseSettingNumber(n, values[n] ?? "");
      if (parsed === null) next[n] = t("invalid", { min: LIMITS[n][0], max: LIMITS[n][1] });
      else body[n] = parsed;
    }
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    if (feedbackToggle) body.feedback_enabled = enabled;
    save.mutate(body, { onSuccess: () => toast({ tone: "success", title: t("saved") }) });
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {numbers.map((n) => (
          <Input
            key={n}
            label={t(`field.${n}`)}
            helper={t(`help.${n}`)}
            inputMode="numeric"
            disabled={!canManage}
            value={values[n] ?? ""}
            onChange={(e) => setValues((v) => ({ ...v, [n]: e.target.value }))}
            error={errors[n] ?? fieldError(save.error, n)}
          />
        ))}
      </div>
      {feedbackToggle ? (
        <CheckboxField
          label={t("feedbackEnabled")}
          description={t("feedbackEnabledHelp")}
          disabled={!canManage}
          checked={enabled}
          onChange={(e) => setEnabled(e.target.checked)}
        />
      ) : null}
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      {canManage ? (
        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={save.isPending}>
            {t("save")}
          </Button>
        </div>
      ) : null}
    </form>
  );
}
