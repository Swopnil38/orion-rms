"use client";

import { CrosshairIcon, ScalesIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent, type ReactNode } from "react";

import { formatScaled, parseScaled } from "@/components/staff/money-input";
import { fieldError, FormLevelError, QueryState } from "@/components/staff/query-state";
import { SCHEDULABLE_ROLES, useRoleLabel } from "@/components/staff/roles";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import { useLaborSettings, useUpdateLaborSettings, type LaborSettings } from "@/lib/api/staff";
import { useCan, useSurface } from "@/lib/surface";

const DECIMAL = /^\d{1,3}(\.\d{1,2})?$/;
const COORD = /^-?\d{1,3}(\.\d{1,6})?$/;
const METHODS = ["none", "hours", "points"] as const;

/** Labor rules per location (STF-03/05/06): overtime, rest, clock-in grace, geofence, tip pool. */
export function LaborSettingsForm() {
  const { location } = useSurface();
  const query = useLaborSettings(location.id);
  return (
    <QueryState query={query} rows={8}>
      {(settings) => <SettingsForm key={JSON.stringify(settings)} settings={settings} />}
    </QueryState>
  );
}

function SettingsForm({ settings }: { settings: LaborSettings }) {
  const t = useTranslations("staffTeam");
  const { location } = useSurface();
  const canManage = useCan("staff.manage");
  const roleLabel = useRoleLabel();
  const save = useUpdateLaborSettings(location.id);
  const [v, setV] = useState({
    weekly: settings.weekly_overtime_hours,
    daily: settings.daily_overtime_hours ?? "",
    multiplier: formatScaled(settings.overtime_multiplier_bp, 4),
    rest: settings.min_rest_hours,
    grace: String(settings.early_clock_in_grace_minutes),
    lat: settings.geofence_lat ?? "",
    lng: settings.geofence_lng ?? "",
    radius: String(settings.geofence_radius_m),
    method: settings.tip_pool_method as (typeof METHODS)[number],
    points: Object.fromEntries(SCHEDULABLE_ROLES.map((r) => [r, String(settings.tip_pool_role_points[r] ?? 0)])),
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [locating, setLocating] = useState(false);
  const set = (key: Exclude<keyof typeof v, "points" | "method">) => (value: string) =>
    setV((s) => ({ ...s, [key]: value }));

  const locateHere = () => {
    if (!("geolocation" in navigator)) {
      toast({ tone: "error", title: t("geoUnavailable") });
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        setV((s) => ({ ...s, lat: pos.coords.latitude.toFixed(6), lng: pos.coords.longitude.toFixed(6) }));
      },
      () => {
        setLocating(false);
        toast({ tone: "error", title: t("geoDenied") });
      },
      { enableHighAccuracy: true, timeout: 15_000 },
    );
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const e: Record<string, string> = {};
    if (!DECIMAL.test(v.weekly)) e.weekly_overtime_hours = t("hoursInvalid");
    if (v.daily && !DECIMAL.test(v.daily)) e.daily_overtime_hours = t("hoursInvalid");
    if (!DECIMAL.test(v.rest)) e.min_rest_hours = t("hoursInvalid");
    const multiplier = parseScaled(v.multiplier, 4);
    if (multiplier === null || multiplier < 10_000 || multiplier > 30_000)
      e.overtime_multiplier_bp = t("multiplierInvalid");
    const grace = Number(v.grace);
    if (!/^\d+$/.test(v.grace) || grace > 120) e.early_clock_in_grace_minutes = t("graceInvalid");
    if ((v.lat || v.lng) && !(COORD.test(v.lat) && COORD.test(v.lng))) e.geofence_lat = t("coordInvalid");
    const radius = Number(v.radius);
    if (!/^\d+$/.test(v.radius) || radius < 20 || radius > 5000) e.geofence_radius_m = t("radiusInvalid");
    const points: Record<string, number> = {};
    for (const [role, raw] of Object.entries(v.points)) {
      if (!/^\d+$/.test(raw)) e[`points_${role}`] = t("pointsInvalid");
      else if (Number(raw) > 0) points[role] = Number(raw);
    }
    setErrors(e);
    if (Object.keys(e).length || multiplier === null) return;
    save.mutate(
      {
        weekly_overtime_hours: v.weekly,
        daily_overtime_hours: v.daily || null,
        overtime_multiplier_bp: multiplier,
        min_rest_hours: v.rest,
        early_clock_in_grace_minutes: grace,
        geofence_lat: v.lat || null,
        geofence_lng: v.lng || null,
        geofence_radius_m: radius,
        tip_pool_method: v.method,
        tip_pool_role_points: points,
        labor_standards: settings.labor_standards,
      },
      { onSuccess: () => toast({ tone: "success", title: t("settingsSaved") }) },
    );
  };
  const err = (field: string) => errors[field] ?? fieldError(save.error, field);
  const ro = !canManage;

  return (
    <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
      <div role="note" className="flex gap-3 rounded-md border border-info bg-info-bg p-4 text-body text-info">
        <ScalesIcon aria-hidden className="mt-0.5 size-6 shrink-0" />
        <div className="flex flex-col gap-1">
          <strong className="font-semibold">{t("legalTitle")}</strong>
          <span>{t("legalBody")}</span>
        </div>
      </div>

      <Group title={t("overtime")} hint={t("overtimeHint")}>
        <Input
          label={t("weeklyOvertime")}
          inputMode="decimal"
          value={v.weekly}
          onChange={(e) => set("weekly")(e.target.value)}
          error={err("weekly_overtime_hours")}
          readOnly={ro}
        />
        <Input
          label={t("dailyOvertime")}
          inputMode="decimal"
          value={v.daily}
          onChange={(e) => set("daily")(e.target.value)}
          helper={t("dailyOvertimeHelp")}
          error={err("daily_overtime_hours")}
          readOnly={ro}
        />
        <Input
          label={t("multiplier")}
          inputMode="decimal"
          value={v.multiplier}
          onChange={(e) => set("multiplier")(e.target.value)}
          helper={t("multiplierHelp")}
          error={err("overtime_multiplier_bp")}
          readOnly={ro}
        />
        <Input
          label={t("minRest")}
          inputMode="decimal"
          value={v.rest}
          onChange={(e) => set("rest")(e.target.value)}
          helper={t("minRestHelp")}
          error={err("min_rest_hours")}
          readOnly={ro}
        />
      </Group>

      <Group title={t("clock")} hint={t("clockHint")}>
        <Input
          label={t("grace")}
          inputMode="numeric"
          value={v.grace}
          onChange={(e) => set("grace")(e.target.value)}
          helper={t("graceHelp")}
          error={err("early_clock_in_grace_minutes")}
          readOnly={ro}
        />
        <Input
          label={t("radius")}
          inputMode="numeric"
          value={v.radius}
          onChange={(e) => set("radius")(e.target.value)}
          helper={t("radiusHelp")}
          error={err("geofence_radius_m")}
          readOnly={ro}
        />
        <Input
          label={t("latitude")}
          inputMode="decimal"
          value={v.lat}
          onChange={(e) => set("lat")(e.target.value)}
          error={err("geofence_lat")}
          readOnly={ro}
        />
        <Input
          label={t("longitude")}
          inputMode="decimal"
          value={v.lng}
          onChange={(e) => set("lng")(e.target.value)}
          helper={t("geofenceHelp")}
          error={err("geofence_lng")}
          readOnly={ro}
        />
        {canManage ? (
          <div className="flex flex-wrap gap-2 md:col-span-2">
            <Button
              size="sm"
              icon={<CrosshairIcon aria-hidden className="size-4" />}
              loading={locating}
              onClick={locateHere}
            >
              {t("useHere")}
            </Button>
            {v.lat || v.lng ? (
              <Button size="sm" variant="ghost" onClick={() => setV((s) => ({ ...s, lat: "", lng: "" }))}>
                {t("clearGeofence")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </Group>

      <Group title={t("tipPool")} hint={t("tipPoolHint")}>
        <fieldset className="flex flex-col gap-2 md:col-span-2">
          <legend className="mb-1 text-label font-medium">{t("tipMethod")}</legend>
          {METHODS.map((m) => (
            <label key={m} className="flex items-start gap-2 text-body">
              <input
                type="radio"
                name="tip_pool_method"
                value={m}
                checked={v.method === m}
                disabled={ro}
                onChange={() => setV((s) => ({ ...s, method: m }))}
                className="mt-1 size-4 accent-primary"
              />
              <span className="flex flex-col">
                <span className="font-medium">{t(`method_${m}`)}</span>
                <span className="text-caption text-muted">{t(`method_${m}_help`)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {v.method === "points" ? (
          <div className="grid grid-cols-2 gap-3 md:col-span-2 md:grid-cols-4">
            {SCHEDULABLE_ROLES.map((role) => (
              <Input
                key={role}
                label={t("pointsFor", { role: roleLabel(role) })}
                inputMode="numeric"
                value={v.points[role]}
                onChange={(e) => setV((s) => ({ ...s, points: { ...s.points, [role]: e.target.value } }))}
                error={errors[`points_${role}`]}
                readOnly={ro}
              />
            ))}
          </div>
        ) : null}
      </Group>

      <FormLevelError
        error={save.error}
        shownFields={[
          "weekly_overtime_hours",
          "daily_overtime_hours",
          "overtime_multiplier_bp",
          "min_rest_hours",
          "early_clock_in_grace_minutes",
          "geofence_lat",
          "geofence_lng",
          "geofence_radius_m",
        ]}
      />
      {canManage ? (
        <Button type="submit" variant="primary" className="self-end" loading={save.isPending}>
          {t("saveSettings")}
        </Button>
      ) : (
        <p className="text-label text-muted">{t("readOnly")}</p>
      )}
    </form>
  );
}

function Group({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <Card className="p-4 md:p-6">
      <CardHeader title={title} description={hint} />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">{children}</div>
    </Card>
  );
}
