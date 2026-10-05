"use client";

import { ClockCounterClockwiseIcon, PencilSimpleIcon, PlusIcon } from "@phosphor-icons/react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DownloadButton } from "@/components/reports/download-button";
import { DayPicker, WeekPicker } from "@/components/staff/date-pickers";
import { QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { SectionTabs } from "@/components/staff/section-tabs";
import { SelectField } from "@/components/staff/select-field";
import { mondayOf, weekDays } from "@/components/staff/time";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { MetricCard } from "@/components/ui/metric-card";
import { PageHeader } from "@/components/ui/page-header";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { PAYROLL_PRESETS, type PayrollPreset } from "@/lib/api/reports";
import { useEmployees, useTimeEntries, useTimesheet } from "@/lib/api/staff";
import { useCan, useSurface } from "@/lib/surface";

import { breakMinutes, sumBy, workedMinutes } from "./entry-math";
import { EntrySheet, type EntryTarget } from "./entry-sheet";

/** Timesheets (STF-05, STF-06): day entries with audited edits, weekly totals, payroll export. */
export function TimesheetsPage() {
  const t = useTranslations("staffTimesheets");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { today, thisWeek } = useBusinessDay();
  const tab = params.get("tab") === "week" ? "week" : "day";
  const day = params.get("day") ?? today;
  const week = params.get("week") ? mondayOf(params.get("week")!) : thisWeek;
  const setParam = (next: Record<string, string>) => {
    const q = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) q.set(k, v);
    router.replace(`${pathname}?${q.toString()}`, { scroll: false });
  };
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <SectionTabs
        label={t("tabs")}
        active={tab}
        onChange={(key) => setParam({ tab: key })}
        tabs={[
          { key: "day", label: t("tabDay") },
          { key: "week", label: t("tabWeek") },
        ]}
      >
        {tab === "day" ? (
          <DayEntries day={day} today={today} onDayChange={(d) => setParam({ day: d })} />
        ) : (
          <WeeklyTimesheet week={week} thisWeek={thisWeek} onWeekChange={(w) => setParam({ week: w })} />
        )}
      </SectionTabs>
    </>
  );
}

function DayEntries({ day, today, onDayChange }: { day: string; today: string; onDayChange: (d: string) => void }) {
  const t = useTranslations("staffTimesheets");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const entries = useTimeEntries(location.id, day);
  const employees = useEmployees(location.id);
  const [target, setTarget] = useState<EntryTarget | null>(null);
  const [now] = useState(() => new Date().toISOString());
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <DayPicker day={day} onChange={onDayChange} today={today} label={t("dayPicker")} />
        <Button
          variant="primary"
          icon={<PlusIcon aria-hidden className="size-4" />}
          disabled={!employees.data}
          onClick={() => setTarget({ mode: "add", day })}
        >
          {t("addEntry")}
        </Button>
      </div>
      <QueryState query={entries} rows={6}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState
              icon={<ClockCounterClockwiseIcon className="size-10" />}
              title={t("noEntriesTitle")}
              body={t("noEntriesBody")}
            />
          ) : (
            <>
              <section aria-label={t("daySummary")} className="grid grid-cols-1 gap-6 sm:grid-cols-3">
                <MetricCard label={t("summaryPeople")} value={new Set(rows.map((e) => e.user_id)).size} />
                <MetricCard label={t("summaryHours")} value={fmt.hours(sumBy(rows, (e) => workedMinutes(e, now)))} />
                <MetricCard label={t("summaryOnClock")} value={rows.filter((e) => !e.clock_out).length} />
              </section>
              <Table>
                <caption className="sr-only">{t("entriesCaption", { day: fmt.dayLong(day) })}</caption>
                <THead>
                  <Tr>
                    <Th>{t("person")}</Th>
                    <Th>{t("role")}</Th>
                    <Th>{t("clockIn")}</Th>
                    <Th>{t("clockOut")}</Th>
                    <Th numeric>{t("breaks")}</Th>
                    <Th numeric>{t("hours")}</Th>
                    <Th>{t("source")}</Th>
                    <Th>
                      <span className="sr-only">{t("actions")}</span>
                    </Th>
                  </Tr>
                </THead>
                <TBody>
                  {rows.map((e) => {
                    const br = breakMinutes(e, now);
                    return (
                      <Tr key={e.id}>
                        <Td className="font-medium">
                          <span className="flex flex-wrap items-center gap-2">
                            {e.user_name}
                            {e.edited ? <Badge tone="info">{t("edited")}</Badge> : null}
                          </span>
                        </Td>
                        <Td>{roleLabel(e.role)}</Td>
                        <Td className="tabular">{fmt.time(e.clock_in)}</Td>
                        <Td className="tabular">
                          {e.clock_out ? fmt.time(e.clock_out) : <Badge tone="success">{t("onClock")}</Badge>}
                        </Td>
                        <Td numeric>
                          {e.breaks.length ? t("breakSummary", { unpaid: br.unpaid, paid: br.paid }) : "—"}
                        </Td>
                        <Td numeric>{fmt.hours(workedMinutes(e, now))}</Td>
                        <Td>
                          {t(`source_${e.source === "pos" ? "pos" : e.source === "manager" ? "manager" : "app"}`)}
                        </Td>
                        <Td>
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={t("editEntryFor", { name: e.user_name })}
                            icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                            disabled={!employees.data}
                            onClick={() => setTarget({ mode: "edit", entry: e })}
                          >
                            {t("edit")}
                          </Button>
                        </Td>
                      </Tr>
                    );
                  })}
                </TBody>
              </Table>
            </>
          )
        }
      </QueryState>
      <EntrySheet target={target} onClose={() => setTarget(null)} employees={employees.data ?? []} />
    </div>
  );
}

function WeeklyTimesheet({
  week,
  thisWeek,
  onWeekChange,
}: {
  week: string;
  thisWeek: string;
  onWeekChange: (w: string) => void;
}) {
  const t = useTranslations("staffTimesheets");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const canWages = useCan("staff.wages");
  const query = useTimesheet(location.id, week);
  const [preset, setPreset] = useState<PayrollPreset>("generic");
  const days = weekDays(week);
  const currency = location.currency;
  return (
    <div className="flex flex-col gap-6">
      <WeekPicker week={week} onChange={onWeekChange} thisWeek={thisWeek} />
      <QueryState query={query} rows={6}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState
              icon={<ClockCounterClockwiseIcon className="size-10" />}
              title={t("noWeekTitle")}
              body={t("noWeekBody")}
            />
          ) : (
            <>
              <section aria-label={t("weekSummary")} className="grid grid-cols-1 gap-6 sm:grid-cols-3">
                <MetricCard
                  label={t("summaryHours")}
                  value={fmt.hours(sumBy(rows, (r) => r.regular_minutes + r.overtime_minutes))}
                />
                <MetricCard label={t("overtime")} value={fmt.hours(sumBy(rows, (r) => r.overtime_minutes))} />
                <MetricCard
                  label={t("totalPay")}
                  value={<MoneyText value={{ amount: sumBy(rows, (r) => r.total_pay.amount), currency }} />}
                />
              </section>
              <Table>
                <caption className="sr-only">{t("weekCaption", { week: fmt.date(week) })}</caption>
                <THead>
                  <Tr>
                    <Th>{t("person")}</Th>
                    {days.map((d) => (
                      <Th key={d} numeric>
                        {fmt.dayShort(d)}
                      </Th>
                    ))}
                    <Th numeric>{t("regular")}</Th>
                    <Th numeric>{t("overtime")}</Th>
                    <Th numeric>{t("regularPay")}</Th>
                    <Th numeric>{t("overtimePay")}</Th>
                    <Th numeric>{t("totalPay")}</Th>
                  </Tr>
                </THead>
                <TBody>
                  {rows.map((r) => (
                    <Tr key={r.user_id}>
                      <Td className="font-medium">{r.name}</Td>
                      {days.map((d) => (
                        <Td key={d} numeric className="text-muted">
                          {r.days[d] ? fmt.hours(r.days[d]) : "—"}
                        </Td>
                      ))}
                      <Td numeric>{fmt.hours(r.regular_minutes)}</Td>
                      <Td numeric className={r.overtime_minutes ? "font-semibold text-warning" : undefined}>
                        {fmt.hours(r.overtime_minutes)}
                      </Td>
                      <Td numeric>
                        <MoneyText value={r.regular_pay} />
                      </Td>
                      <Td numeric>
                        <MoneyText value={r.overtime_pay} />
                      </Td>
                      <Td numeric className="font-semibold">
                        <MoneyText value={r.total_pay} />
                      </Td>
                    </Tr>
                  ))}
                  <Tr className="bg-surface-sunken font-semibold">
                    <Th scope="row" className="text-text">
                      {t("total")}
                    </Th>
                    {days.map((d) => (
                      <Td key={d} numeric>
                        {fmt.hours(sumBy(rows, (r) => r.days[d] ?? 0))}
                      </Td>
                    ))}
                    <Td numeric>{fmt.hours(sumBy(rows, (r) => r.regular_minutes))}</Td>
                    <Td numeric>{fmt.hours(sumBy(rows, (r) => r.overtime_minutes))}</Td>
                    <Td numeric>
                      <MoneyText value={{ amount: sumBy(rows, (r) => r.regular_pay.amount), currency }} />
                    </Td>
                    <Td numeric>
                      <MoneyText value={{ amount: sumBy(rows, (r) => r.overtime_pay.amount), currency }} />
                    </Td>
                    <Td numeric>
                      <MoneyText value={{ amount: sumBy(rows, (r) => r.total_pay.amount), currency }} />
                    </Td>
                  </Tr>
                </TBody>
              </Table>
            </>
          )
        }
      </QueryState>
      <p className="text-caption text-muted">{t("overtimeNote")}</p>
      {canWages ? (
        <Card className="p-4 md:p-6">
          <CardHeader title={t("payrollTitle")} description={t("payrollHint")} />
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-56">
              <SelectField
                label={t("preset")}
                value={preset}
                onChange={(e) => setPreset(e.target.value as PayrollPreset)}
                options={PAYROLL_PRESETS.map((p) => ({ value: p, label: t(`preset_${p}`) }))}
              />
            </div>
            <DownloadButton
              target={{ kind: "payroll-csv", week, preset }}
              label={t("downloadPayroll")}
              variant="primary"
            />
          </div>
        </Card>
      ) : null}
    </div>
  );
}
