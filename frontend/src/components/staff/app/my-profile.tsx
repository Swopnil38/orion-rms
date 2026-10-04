"use client";

import { DesktopIcon, SignOutIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { ShiftReportCard } from "@/components/reports/shift-report";
import { ThemeToggle } from "@/components/shell/theme-toggle";
import { QueryState } from "@/components/staff/query-state";
import { addDays } from "@/components/staff/time";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { useLogout } from "@/lib/api/hooks";
import { useShiftReport } from "@/lib/api/reports";
import { useCan, useSurface } from "@/lib/surface";

import { AvailabilityEditor } from "./availability-editor";

/** "Me" tab: my shift report (J-04 close), availability (STF-02), theme and sign-out. */
export function MyProfile() {
  const t = useTranslations("staffApp");
  const tc = useTranslations("common");
  const { location, user } = useSurface();
  const router = useRouter();
  const logout = useLogout();
  const canReports = useCan("reports.view");
  const canSchedule = useCan("staff.schedule");
  const canDesk = canReports || canSchedule;
  return (
    <>
      <h1 className="text-h2 font-bold">{user?.name}</h1>
      <MyShiftReport />
      <AvailabilityEditor />
      <Card className="flex flex-col gap-4 p-4">
        <CardHeader title={t("settingsTitle")} className="mb-0" />
        <div className="flex items-center justify-between gap-3">
          <span className="text-body">{t("theme")}</span>
          <ThemeToggle />
        </div>
        {canDesk ? (
          <Button asChild variant="secondary" fullWidth>
            <Link href={`/m/${location.id}`}>
              <DesktopIcon aria-hidden className="size-5" />
              {t("openDesk")}
            </Link>
          </Button>
        ) : null}
        <Button
          variant="secondary"
          fullWidth
          loading={logout.isPending}
          icon={<SignOutIcon aria-hidden className="size-5" />}
          onClick={() => logout.mutate(undefined, { onSuccess: () => router.replace("/login") })}
        >
          {tc("signOut")}
        </Button>
      </Card>
    </>
  );
}

function MyShiftReport() {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const { today } = useBusinessDay();
  const [day, setDay] = useState(today);
  const query = useShiftReport(location.id, day, null);
  return (
    <section aria-labelledby="my-shift-report" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="my-shift-report" className="text-h3 font-semibold">
          {t("shiftReportTitle")}
        </h2>
        <div className="flex gap-1" role="group" aria-label={t("shiftReportDay")}>
          <Button
            size="sm"
            variant={day === today ? "primary" : "secondary"}
            aria-pressed={day === today}
            onClick={() => setDay(today)}
          >
            {t("today")}
          </Button>
          <Button
            size="sm"
            variant={day !== today ? "primary" : "secondary"}
            aria-pressed={day !== today}
            onClick={() => setDay(addDays(today, -1))}
          >
            {t("yesterday")}
          </Button>
        </div>
      </div>
      <p className="text-label text-muted">{fmt.dayLong(day)}</p>
      <QueryState query={query} rows={3}>
        {(report) => <ShiftReportCard report={report} compact />}
      </QueryState>
    </section>
  );
}
