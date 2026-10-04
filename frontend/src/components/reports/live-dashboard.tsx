"use client";

import {
  ArrowDownRightIcon,
  ArrowRightIcon,
  ArrowUpRightIcon,
  CalendarBlankIcon,
  ForkKnifeIcon,
  ProhibitIcon,
} from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { QueryState } from "@/components/staff/query-state";
import { weekdayOf } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useDashboard, type Dashboard } from "@/lib/api/reports";
import { cn } from "@/lib/cn";
import { useCan, useMoney, useSurface } from "@/lib/surface";

import { barPercent, compare, type Delta } from "./compare";

/** Today page (FIN-02): live numbers for managers, a way into the staff app for everyone. */
export function TodayPage() {
  const t = useTranslations("reportsToday");
  const { location } = useSurface();
  const canReports = useCan("reports.view");
  const staffLink = (
    <Button asChild variant={canReports ? "secondary" : "primary"}>
      <Link href={`/me/${location.id}`}>
        <CalendarBlankIcon aria-hidden className="size-5" />
        {t("openStaffApp")}
      </Link>
    </Button>
  );
  if (!canReports) {
    return (
      <>
        <PageHeader title={t("title")} description={t("description", { location: location.name })} />
        <EmptyState
          icon={<CalendarBlankIcon className="size-10" />}
          title={t("staffTitle")}
          body={t("staffBody")}
          action={staffLink}
        />
      </>
    );
  }
  return <LiveDashboard action={staffLink} />;
}

function LiveDashboard({ action }: { action: ReactNode }) {
  const t = useTranslations("reportsToday");
  const { location } = useSurface();
  const query = useDashboard(location.id);
  const fmt = useLocationFormat();
  return (
    <>
      <PageHeader
        title={t("title")}
        description={
          query.data
            ? t("asOf", { location: location.name, time: fmt.time(query.data.as_of) })
            : t("description", { location: location.name })
        }
        action={action}
      />
      <QueryState query={query} rows={6}>
        {(data) => <DashboardBody data={data} />}
      </QueryState>
    </>
  );
}

function DashboardBody({ data }: { data: Dashboard }) {
  const t = useTranslations("reportsToday");
  const fmt = useLocationFormat();
  const money = useMoney();
  const { today, last_week: last } = data;
  const lastDay = fmt.weekday(weekdayOf(data.business_day));
  const minutes = (v: number | null) => (v == null ? "—" : t("minutes", { value: fmt.number(v) }));
  const maxQty = Math.max(0, ...data.top_items.map((i) => i.quantity));
  return (
    <div className="flex flex-col gap-6">
      <p className="text-label text-muted">{t("refreshNote", { day: lastDay })}</p>
      <section aria-label={t("statsLabel")} className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard
          label={t("netSales")}
          value={money(today.net_sales)}
          previous={money(last.net_sales)}
          delta={compare(today.net_sales.amount, last.net_sales.amount, "higher-better")}
          day={lastDay}
          footnote={t("openSales", { amount: money(today.open_sales) })}
        />
        <StatCard
          label={t("covers")}
          value={fmt.number(today.covers)}
          previous={fmt.number(last.covers)}
          delta={compare(today.covers, last.covers, "higher-better")}
          day={lastDay}
          footnote={t("checksClosed", { count: today.checks })}
        />
        <StatCard
          label={t("openChecks")}
          value={fmt.number(today.open_checks)}
          previous={fmt.number(last.open_checks)}
          delta={compare(today.open_checks, last.open_checks, "neutral")}
          day={lastDay}
        />
        <StatCard
          label={t("ticketTime")}
          value={minutes(today.average_ticket_minutes)}
          previous={minutes(last.average_ticket_minutes)}
          delta={compare(today.average_ticket_minutes, last.average_ticket_minutes, "lower-better")}
          day={lastDay}
        />
        <StatCard
          label={t("laborPercent")}
          value={fmt.percentBp(today.labor_percent_bp)}
          previous={fmt.percentBp(last.labor_percent_bp)}
          delta={compare(today.labor_percent_bp, last.labor_percent_bp, "lower-better")}
          day={lastDay}
          footnote={t("laborCost", { amount: money(today.labor_cost) })}
        />
      </section>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title={t("topItems")} description={t("topItemsHint")} />
          {data.top_items.length === 0 ? (
            <EmptyState
              icon={<ForkKnifeIcon className="size-10" />}
              title={t("noItemsTitle")}
              body={t("noItemsBody")}
            />
          ) : (
            <Table>
              <caption className="sr-only">{t("topItems")}</caption>
              <THead>
                <Tr>
                  <Th>{t("item")}</Th>
                  <Th className="w-2/5">{t("sold")}</Th>
                  <Th numeric>{t("net")}</Th>
                </Tr>
              </THead>
              <TBody>
                {data.top_items.map((item) => (
                  <Tr key={item.name}>
                    <Td className="font-medium">{item.name}</Td>
                    <Td>
                      <div className="flex items-center gap-2">
                        <span aria-hidden className="h-2 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                          <span
                            className="block h-full rounded-full bg-primary"
                            style={{ width: `${barPercent(item.quantity, maxQty)}%` }}
                          />
                        </span>
                        <span className="tabular w-10 text-right">{item.quantity}</span>
                      </div>
                    </Td>
                    <Td numeric>
                      <MoneyText value={item.net} />
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )}
        </Card>

        <Card>
          <CardHeader title={t("eightySix")} description={t("eightySixHint")} />
          {data.eighty_sixed.length === 0 ? (
            <p className="text-body text-muted">{t("nothing86")}</p>
          ) : (
            <ul className="flex flex-col gap-2" aria-label={t("eightySix")}>
              {data.eighty_sixed.map((name) => (
                <li key={name} className="flex items-center justify-between gap-2 border-b border-border pb-2">
                  <span>{name}</span>
                  <Badge tone="danger" icon={<ProhibitIcon aria-hidden className="size-3.5" />}>
                    {t("eightySixBadge")}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

const DELTA_ICON = { up: ArrowUpRightIcon, down: ArrowDownRightIcon, flat: ArrowRightIcon } as const;
const DELTA_TONE = { success: "text-success", danger: "text-danger", neutral: "text-muted" } as const;

/** Stat card: label, big value, and change vs last week with arrow, colour and text (§4.3). */
export function StatCard({
  label,
  value,
  previous,
  delta,
  day,
  footnote,
}: {
  label: string;
  value: string;
  previous: string;
  delta: Delta;
  day: string;
  footnote?: string;
}) {
  const t = useTranslations("reportsToday");
  const fmt = useLocationFormat();
  const Icon = DELTA_ICON[delta.direction];
  const change =
    delta.percent === null
      ? delta.direction === "flat"
        ? t("deltaSame", { day })
        : t("deltaNoBase", { day, previous })
      : t("delta", { percent: fmt.signedPercent(delta.percent), day });
  return (
    <Card className="flex flex-col gap-2 p-4">
      <h2 className="text-label font-medium text-muted">{label}</h2>
      <p className="tabular text-display font-bold">{value}</p>
      <p className={cn("flex items-center gap-1 text-label font-medium", DELTA_TONE[delta.tone])}>
        <Icon aria-hidden weight="bold" className="size-4 shrink-0" />
        <span>{change}</span>
      </p>
      <p className="text-caption text-muted">{t("previous", { day, value: previous })}</p>
      {footnote ? <p className="text-caption text-muted">{footnote}</p> : null}
    </Card>
  );
}
