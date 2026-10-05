"use client";

import { CoffeeIcon, MapPinIcon, SignInIcon, SignOutIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { useApproval } from "@/components/approval/approval-dialog";
import { ErrorPanel, QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { SelectField } from "@/components/staff/select-field";
import { toZoned } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { toast } from "@/components/ui/toast";
import { useClock as useMinuteClock } from "@/lib/hooks/use-clock";
import { useClock, useMe, type ClockAction, type Me } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

import { workedMinutes } from "../timesheets/entry-math";

/** Location for the geofence (STF-05), or nulls when the browser cannot or may not tell us. */
export function currentPosition(timeoutMs = 10_000): Promise<{ lat: string; lng: string } | null> {
  if (typeof navigator === "undefined" || !("geolocation" in navigator)) return Promise.resolve(null);
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({ lat: pos.coords.latitude.toFixed(6), lng: pos.coords.longitude.toFixed(6) }),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: timeoutMs, maximumAge: 60_000 },
    );
  });
}

/** Time clock (STF-05, J-09): clock in with location, breaks, clock out. */
export function TimeClock() {
  const { location } = useSurface();
  const me = useMe(location.id);
  return (
    <QueryState query={me} rows={4}>
      {(data) => <ClockBody me={data} />}
    </QueryState>
  );
}

function ClockBody({ me }: { me: Me }) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const clock = useClock(location.id);
  const approval = useApproval();
  const now = useMinuteClock();
  const roles = me.roles.filter((r) => r !== "owner");
  const nextShift = me.upcoming_shifts[0];
  const [role, setRole] = useState(() =>
    nextShift && roles.includes(nextShift.role) ? nextShift.role : (roles[0] ?? ""),
  );
  const [busy, setBusy] = useState<ClockAction | null>(null);
  const [error, setError] = useState<unknown>(null);
  const entry = me.clocked_in;
  const openBreak = entry?.breaks.find((b) => !b.ended_at);

  const run = async (action: ClockAction, extra: { paid?: boolean } = {}) => {
    setBusy(action);
    setError(null);
    try {
      if (action === "in") {
        const position = await currentPosition();
        const result = await approval.run(
          "staff.approve_time",
          (token) =>
            clock.mutateAsync({
              action: "in",
              role,
              lat: position?.lat ?? null,
              lng: position?.lng ?? null,
              paid: false,
              ...(token ? { approval_token: token } : {}),
            }),
          t("earlyApproval"),
        );
        if (result) toast({ tone: "success", title: t("clockedIn") });
      } else {
        await clock.mutateAsync({ action, paid: extra.paid ?? false });
        const titles = { out: t("clockedOut"), break_start: t("breakStarted"), break_end: t("breakEnded") } as const;
        toast({ tone: "success", title: titles[action] });
      }
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const nowIso = (now ?? new Date()).toISOString();
  const worked = entry ? workedMinutes(entry, nowIso) : 0;

  return (
    <>
      <h1 className="text-h1 font-bold tracking-tight">{t("clockTitle")}</h1>
      <Card className="flex flex-col gap-5 p-6">
        <div role="status" aria-live="polite" className="flex flex-col gap-2">
          {entry ? (
            <>
              <Badge tone={openBreak ? "warning" : "success"} className="self-start">
                {openBreak ? t("statusOnBreak") : t("statusOnClock")}
              </Badge>
              <p className="text-body">
                {openBreak
                  ? t("onBreakSince", { time: fmt.time(openBreak.started_at) })
                  : t("onClockSince", { time: fmt.time(entry.clock_in), role: roleLabel(entry.role) })}
              </p>
              <p className="tabular text-display font-bold tracking-tight">{fmt.clock(worked)}</p>
              <p className="text-caption text-muted">{t("workedSoFar")}</p>
            </>
          ) : (
            <>
              <Badge className="self-start">{t("statusOff")}</Badge>
              <p className="tabular text-display font-bold tracking-tight">{fmt.time(nowIso)}</p>
              <p className="text-body text-muted">
                {nextShift
                  ? t("nextShift", {
                      day: fmt.dayLong(toZoned(nextShift.starts_at, fmt.timeZone).date),
                      time: fmt.timeRange(nextShift.starts_at, nextShift.ends_at),
                    })
                  : t("noUpcoming")}
              </p>
            </>
          )}
        </div>

        {!entry ? (
          <>
            {roles.length > 1 ? (
              <SelectField
                label={t("clockRole")}
                value={role}
                onChange={(e) => setRole(e.target.value)}
                options={roles.map((r) => ({ value: r, label: roleLabel(r) }))}
              />
            ) : null}
            <Button
              size="xl"
              variant="primary"
              fullWidth
              className="h-20 text-h2"
              loading={busy === "in"}
              disabled={busy !== null || !role}
              icon={<SignInIcon aria-hidden className="size-6" />}
              onClick={() => void run("in")}
            >
              {t("clockIn")}
            </Button>
            <p className="flex items-start gap-2 text-caption text-muted">
              <MapPinIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
              {t("geoNote")}
            </p>
          </>
        ) : openBreak ? (
          <Button
            size="xl"
            variant="primary"
            fullWidth
            loading={busy === "break_end"}
            disabled={busy !== null}
            icon={<CoffeeIcon aria-hidden className="size-6" />}
            onClick={() => void run("break_end")}
          >
            {t("endBreak")}
          </Button>
        ) : (
          <div className="flex flex-col gap-3">
            <div className="grid grid-cols-2 gap-3">
              <Button
                size="lg"
                loading={busy === "break_start"}
                disabled={busy !== null}
                icon={<CoffeeIcon aria-hidden className="size-5" />}
                onClick={() => void run("break_start", { paid: false })}
              >
                {t("startBreak")}
              </Button>
              <Button size="lg" disabled={busy !== null} onClick={() => void run("break_start", { paid: true })}>
                {t("startPaidBreak")}
              </Button>
            </div>
            <Button
              size="xl"
              variant="danger"
              fullWidth
              loading={busy === "out"}
              disabled={busy !== null}
              icon={<SignOutIcon aria-hidden className="size-6" />}
              onClick={() => void run("out")}
            >
              {t("clockOut")}
            </Button>
          </div>
        )}
        {error ? <ErrorPanel error={error} /> : null}
      </Card>
      {entry && entry.breaks.length > 0 ? (
        <Card className="p-4">
          <h2 className="mb-2 text-h3 font-semibold">{t("breaksTitle")}</h2>
          <ul className="flex flex-col gap-1 text-body">
            {entry.breaks.map((b) => (
              <li key={b.started_at} className="flex justify-between gap-2">
                <span>{b.paid ? t("paidBreak") : t("unpaidBreak")}</span>
                <span className="tabular text-muted">
                  {b.ended_at
                    ? fmt.timeRange(b.started_at, b.ended_at)
                    : t("breakRunning", { time: fmt.time(b.started_at) })}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
      {approval.dialog}
    </>
  );
}
