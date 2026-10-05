"use client";

import {
  ArrowDownRightIcon,
  ArrowRightIcon,
  ArrowUpRightIcon,
  CalendarBlankIcon,
  CheckCircleIcon,
  ForkKnifeIcon,
  ProhibitIcon,
} from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, type ReactNode } from "react";

import { BarList } from "@/components/charts/bar-list";
import { ColumnChart } from "@/components/charts/column-chart";
import { MixBar } from "@/components/charts/mix-bar";
import { Sparkline } from "@/components/charts/sparkline";
import { TrendChart } from "@/components/charts/trend-chart";
import { QueryState } from "@/components/staff/query-state";
import { weekdayOf } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { useDashboard, useTrend, type Dashboard, type Trend } from "@/lib/api/reports";
import { cn } from "@/lib/cn";
import { formatMoney, minorUnitDigits } from "@/lib/format";
import { useCan, useMoney, useSurface } from "@/lib/surface";

import { compare, type Delta } from "./compare";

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
  const { location } = useSurface();
  const trend = useTrend(location.id);
  const { today, last_week: last } = data;
  const lastDay = fmt.weekday(weekdayOf(data.business_day));
  const minutes = (v: number | null) => (v == null ? "—" : t("minutes", { value: fmt.number(v) }));
  const series = trend.data?.days ?? [];
  const netSpark = series.map((d) => d.net_sales.amount);
  const coverSpark = series.map((d) => d.covers);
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
          spark={netSpark}
          sparkLabel={t("sparkNet", { days: series.length })}
        />
        <StatCard
          label={t("covers")}
          value={fmt.number(today.covers)}
          previous={fmt.number(last.covers)}
          delta={compare(today.covers, last.covers, "higher-better")}
          day={lastDay}
          footnote={t("checksClosed", { count: today.checks })}
          spark={coverSpark}
          sparkLabel={t("sparkCovers", { days: series.length })}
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
          <CardHeader title={t("trendTitle", { days: series.length || 14 })} description={t("trendHint")} />
          {trend.data ? <SalesTrend trend={trend.data} /> : <ChartSkeleton />}
        </Card>
        <Card>
          <CardHeader title={t("channelTitle")} description={t("channelHint")} />
          {trend.data ? <ChannelMix trend={trend.data} /> : <ChartSkeleton height="h-32" />}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title={t("hourlyTitle")} description={t("hourlyHint")} />
          {trend.data ? <HourlySales trend={trend.data} /> : <ChartSkeleton />}
        </Card>
        <Card>
          <CardHeader title={t("topItems")} description={t("topItemsHint")} />
          {data.top_items.length === 0 ? (
            <EmptyState icon={<ForkKnifeIcon className="size-8" />} title={t("noItemsTitle")} body={t("noItemsBody")} />
          ) : (
            <BarList
              label={t("topItems")}
              rows={data.top_items.map((item) => ({
                key: item.name,
                name: item.name,
                amount: item.quantity,
                display: <MoneyText value={item.net} />,
                detail: t("soldCount", { count: item.quantity }),
              }))}
            />
          )}
        </Card>
      </div>

      <Card>
        <CardHeader title={t("eightySix")} description={t("eightySixHint")} />
        {data.eighty_sixed.length === 0 ? (
          <p className="flex items-center gap-2 text-body text-muted">
            <CheckCircleIcon aria-hidden weight="fill" className="size-5 text-success" />
            {t("nothing86")}
          </p>
        ) : (
          <ul className="flex flex-wrap gap-2" aria-label={t("eightySix")}>
            {data.eighty_sixed.map((name) => (
              <li key={name}>
                <Badge
                  tone="danger"
                  icon={<ProhibitIcon aria-hidden className="size-3.5" />}
                  className="h-8 px-3 text-label"
                >
                  {name} · {t("eightySixBadge")}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function ChartSkeleton({ height = "h-60" }: { height?: string }) {
  return <div aria-hidden className={cn("w-full animate-pulse rounded-md bg-surface-sunken", height)} />;
}

/** Shared money formatting for charts: full for tooltips and tables, compact for the axis. */
function useChartMoney() {
  const { location } = useSurface();
  const locale = location.locale || "en-US";
  const currency = location.currency;
  return useMemo(() => {
    const digits = minorUnitDigits(currency);
    const compact = new Intl.NumberFormat(locale, {
      style: "currency",
      currency,
      notation: "compact",
      maximumFractionDigits: 0,
    });
    return {
      full: (amount: number) => formatMoney({ amount, currency }, locale),
      axis: (amount: number) => compact.format(amount / 10 ** digits),
    };
  }, [locale, currency]);
}

function SalesTrend({ trend }: { trend: Trend }) {
  const t = useTranslations("reportsToday");
  const fmt = useLocationFormat();
  const chart = useChartMoney();
  const points = trend.days.map((d) => ({ label: fmt.dayShort(d.business_day), value: d.net_sales.amount }));
  const total = trend.days.reduce((sum, d) => sum + d.net_sales.amount, 0);
  return (
    <TrendChart
      data={points}
      format={chart.full}
      formatAxis={chart.axis}
      valueLabel={t("netSales")}
      summary={t("trendSummary", { days: points.length, total: chart.full(total) })}
      caption={t("day")}
    />
  );
}

function HourlySales({ trend }: { trend: Trend }) {
  const t = useTranslations("reportsToday");
  const { location } = useSurface();
  const chart = useChartMoney();
  const hourLabel = useMemo(() => {
    const f = new Intl.DateTimeFormat(location.locale || "en-US", { hour: "numeric", timeZone: "UTC" });
    return (h: number) => f.format(new Date(Date.UTC(2024, 0, 1, h)));
  }, [location.locale]);
  const active = trend.hourly.filter((h) => h.net_sales.amount > 0 || h.checks > 0).map((h) => h.hour);
  // Show the service window: at least 10:00 to 22:00, wider if sales fall outside it.
  const from = Math.min(10, ...active);
  const to = Math.max(22, ...active);
  const rows = trend.hourly.filter((h) => h.hour >= from && h.hour <= to);
  const total = rows.reduce((sum, h) => sum + h.net_sales.amount, 0);
  return (
    <ColumnChart
      data={rows.map((h) => ({ label: hourLabel(h.hour), value: h.net_sales.amount }))}
      format={chart.full}
      formatAxis={chart.axis}
      valueLabel={t("netSales")}
      summary={t("hourlySummary", { total: chart.full(total) })}
      caption={t("hour")}
    />
  );
}

function ChannelMix({ trend }: { trend: Trend }) {
  const t = useTranslations("reportsToday");
  const chart = useChartMoney();
  if (trend.sales_by_channel.length === 0) {
    return <p className="text-body text-muted">{t("channelEmpty")}</p>;
  }
  return (
    <MixBar
      label={t("channelTitle")}
      parts={trend.sales_by_channel.map((c) => ({
        key: c.channel,
        name: t.has(`channel.${c.channel}`) ? t(`channel.${c.channel}`) : c.channel,
        amount: c.net_sales.amount,
        display: chart.full(c.net_sales.amount),
      }))}
    />
  );
}

const DELTA_ICON = { up: ArrowUpRightIcon, down: ArrowDownRightIcon, flat: ArrowRightIcon } as const;
const DELTA_TONE = {
  success: "bg-success-bg text-success",
  danger: "bg-danger-bg text-danger",
  neutral: "bg-surface-sunken text-muted",
} as const;

/** Stat card: label, big value, change vs last week as a chip, optional 14-day sparkline (§4.3). */
export function StatCard({
  label,
  value,
  previous,
  delta,
  day,
  footnote,
  spark,
  sparkLabel,
}: {
  label: string;
  value: string;
  previous: string;
  delta: Delta;
  day: string;
  footnote?: string;
  spark?: readonly number[];
  sparkLabel?: string;
}) {
  const t = useTranslations("reportsToday");
  const fmt = useLocationFormat();
  const Icon = DELTA_ICON[delta.direction];
  const change =
    delta.percent === null
      ? delta.direction === "flat"
        ? t("deltaSame", { day })
        : t("deltaNoBase", { day, direction: delta.direction })
      : t("delta", { percent: fmt.signedPercent(delta.percent), day });
  return (
    <Card className="flex flex-col gap-3 p-5">
      <h2 className="text-label font-medium text-muted">{label}</h2>
      <p className="tabular text-display font-bold tracking-tight">{value}</p>
      <p
        className={cn(
          "flex w-fit max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-caption font-semibold",
          DELTA_TONE[delta.tone],
        )}
      >
        <Icon aria-hidden weight="bold" className="size-3.5 shrink-0" />
        <span>{change}</span>
      </p>
      {spark && spark.length > 1 ? <Sparkline values={spark} label={sparkLabel ?? label} /> : null}
      <p className="text-caption text-muted">{t("previous", { day, value: previous })}</p>
      {footnote ? <p className="text-caption text-muted">{footnote}</p> : null}
    </Card>
  );
}
