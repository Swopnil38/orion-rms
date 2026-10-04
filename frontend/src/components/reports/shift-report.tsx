"use client";

import { WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DayPicker } from "@/components/staff/date-pickers";
import { QueryState } from "@/components/staff/query-state";
import { SelectField } from "@/components/staff/select-field";
import { Card } from "@/components/ui/card";
import { MoneyText } from "@/components/ui/money";
import { useShiftReport, type ShiftReport } from "@/lib/api/reports";
import { useEmployees, useMe } from "@/lib/api/staff";
import { cn } from "@/lib/cn";
import { useCan, useSurface } from "@/lib/surface";

/** One person's shift report (J-04 close): sales, tips and the cash they owe the house. */
export function ShiftReportCard({ report, compact = false }: { report: ShiftReport; compact?: boolean }) {
  const t = useTranslations("reportsShift");
  const owes = report.cash_owed.amount;
  return (
    <Card className={cn("flex flex-col gap-4", compact && "p-4")}>
      <div className="flex flex-col gap-1">
        <h3 className="text-h3 font-semibold">{report.name}</h3>
        <p className="text-label text-muted">{t("summary", { checks: report.checks, covers: report.covers })}</p>
      </div>
      {report.open_checks > 0 ? (
        <p role="status" className="flex items-center gap-2 rounded-sm bg-warning-bg p-3 text-label text-warning">
          <WarningIcon aria-hidden weight="bold" className="size-5 shrink-0" />
          {t("openChecks", { count: report.open_checks })}
        </p>
      ) : null}
      <dl className="grid grid-cols-2 gap-3">
        <Figure label={t("net")}>
          <MoneyText value={report.net} />
        </Figure>
        <Figure label={t("tips")}>
          <MoneyText value={report.tips} />
        </Figure>
        <Figure label={t("cardTips")}>
          <MoneyText value={report.card_tips} />
        </Figure>
        <Figure label={t("cashCollected")}>
          <MoneyText value={report.cash_collected} />
        </Figure>
      </dl>
      <div
        className={cn(
          "flex items-center justify-between gap-3 rounded-md border p-4",
          owes > 0 ? "border-warning bg-warning-bg" : "border-border bg-surface-sunken",
        )}
      >
        <span className="text-body font-semibold">{owes >= 0 ? t("cashOwed") : t("houseOwes")}</span>
        <MoneyText
          className="text-h2 font-bold"
          value={{ amount: Math.abs(owes), currency: report.cash_owed.currency }}
        />
      </div>
    </Card>
  );
}

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-caption text-muted">{label}</dt>
      <dd className="tabular text-h3 font-semibold">{children}</dd>
    </div>
  );
}

/** Managers look up anyone's shift report for a day (J-04 close). */
export function ShiftReportLookup({ today }: { today: string }) {
  const t = useTranslations("reportsShift");
  const { location, user } = useSurface();
  const canSeeTeam = useCan("staff.view");
  const employees = useEmployees(location.id, canSeeTeam);
  const me = useMe(location.id);
  const [day, setDay] = useState(today);
  const [userId, setUserId] = useState<number | null>(null);
  const query = useShiftReport(location.id, day, userId);
  const options = [
    { value: "", label: t("me", { name: user?.name ?? "" }) },
    ...(employees.data ?? [])
      .filter((e) => e.user_id !== me.data?.user_id)
      .map((e) => ({ value: String(e.user_id), label: e.name })),
  ];
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end gap-4">
        <DayPicker day={day} onChange={setDay} today={today} label={t("dayPicker")} />
        {canSeeTeam ? (
          <div className="w-64">
            <SelectField
              label={t("person")}
              value={userId === null ? "" : String(userId)}
              onChange={(e) => setUserId(e.target.value ? Number(e.target.value) : null)}
              options={options}
              disabled={employees.isPending}
            />
          </div>
        ) : null}
      </div>
      <div className="max-w-xl">
        <QueryState query={query} rows={4}>
          {(report) => <ShiftReportCard report={report} />}
        </QueryState>
      </div>
    </div>
  );
}
