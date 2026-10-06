"use client";

import { BookOpenTextIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { PairedColumnChart } from "@/components/charts/paired-column-chart";
import { monthEnd } from "@/components/finance/period";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, QueryState, TableSkeleton } from "@/components/ui/query-state";
import { StatStrip, StatTile } from "@/components/ui/stat-strip";
import { toast } from "@/components/ui/toast";
import {
  useLedgerAccounts,
  useLedgerEntries,
  useLedgerMonthlyProfitLoss,
  useLedgerProfitLoss,
  useLedgerTrialBalance,
  usePostLedgerDay,
} from "@/lib/api/ledger";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan, useSurface } from "@/lib/surface";

import { EntriesTable } from "./entry-parts";
import { lastMonths, yesterday } from "./logic";
import { PeriodCard } from "./period-card";
import { useLedgerMoney } from "./use-ledger-money";

/** The books at a glance: the month's result, six months of revenue against costs, recent entries, the lock. */
export function LedgerOverview() {
  const t = useTranslations("ledgerOverview");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const money = useLedgerMoney();
  const [month, setMonth] = useState(today.slice(0, 7));
  const validMonth = /^\d{4}-(0[1-9]|1[0-2])$/.test(month) ? month : today.slice(0, 7);
  const range = useMemo(() => {
    const start = `${validMonth}-01`;
    const end = monthEnd(start);
    return { start, end: end > today ? today : end };
  }, [validMonth, today]);
  const pnl = useLedgerProfitLoss(location.id, range, range.start <= today);
  const accounts = useLedgerAccounts(location.id);
  const trial = useLedgerTrialBalance(location.id, today);
  const cashAccount = accounts.data?.find((a) => a.system_key === "tender:cash");
  const cashRow = trial.data?.rows.find((r) => r.account_id === cashAccount?.id);
  const cash = cashRow ? cashRow.debit - cashRow.credit : 0;
  const ready = pnl.data && trial.data && accounts.data;

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <Input
          label={t("month")}
          type="month"
          value={month}
          max={today.slice(0, 7)}
          onChange={(e) => setMonth(e.target.value)}
        />
      </div>

      {pnl.isError || trial.isError || accounts.isError ? (
        <LoadError
          error={pnl.error ?? trial.error ?? accounts.error}
          onRetry={() => {
            void pnl.refetch();
            void trial.refetch();
            void accounts.refetch();
          }}
        />
      ) : !ready ? (
        <TableSkeleton rows={2} />
      ) : (
        <StatStrip label={t("headline")} className="mb-0">
          <StatTile label={t("revenue")} value={money.full(pnl.data.total_revenue)} hint={t("revenueHint")} />
          <StatTile
            label={t("expenses")}
            value={money.full(pnl.data.total_cogs + pnl.data.total_expenses)}
            hint={t("expensesHint", { cogs: money.full(pnl.data.total_cogs) })}
          />
          <StatTile
            label={t("netIncome")}
            value={money.full(pnl.data.net_income)}
            tone={pnl.data.net_income < 0 ? "danger" : undefined}
            hint={pnl.data.net_income < 0 ? t("netLoss") : t("netHint")}
          />
          <StatTile
            label={t("cash")}
            value={money.full(cash)}
            hint={cashAccount ? t("cashHint", { code: cashAccount.code, name: cashAccount.name }) : t("cashMissing")}
          />
        </StatStrip>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card>
          <CardHeader title={t("trendTitle")} description={t("trendHelp", { currency: location.currency })} />
          <Trend />
        </Card>
        <div className="flex flex-col gap-6">
          <PeriodCard />
          <PostDayCard />
        </div>
      </div>

      <RecentEntries />
    </div>
  );
}

function Trend() {
  const t = useTranslations("ledgerOverview");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const money = useLedgerMoney();
  const months = useMemo(() => lastMonths(today, 6), [today]);
  const results = useLedgerMonthlyProfitLoss(
    location.id,
    months.map(({ start, end }) => ({ start, end })),
  );
  if (results.some((r) => r.isPending)) return <TableSkeleton rows={4} />;
  const failed = results.find((r) => r.isError);
  if (failed) return <LoadError error={failed.error} onRetry={() => results.forEach((r) => void r.refetch())} />;
  const data = months.map((m, i) => {
    const row = results[i]?.data;
    return {
      label: new Intl.DateTimeFormat(fmt.locale, { timeZone: "UTC", month: "short" }).format(
        new Date(`${m.month}-15T12:00:00Z`),
      ),
      a: row?.total_revenue ?? 0,
      b: (row?.total_cogs ?? 0) + (row?.total_expenses ?? 0),
    };
  });
  const revenue = data.reduce((sum, d) => sum + d.a, 0);
  const costs = data.reduce((sum, d) => sum + d.b, 0);
  if (revenue === 0 && costs === 0) {
    return (
      <EmptyState
        icon={<BookOpenTextIcon className="size-10" />}
        title={t("trendEmptyTitle")}
        body={t("trendEmptyBody")}
      />
    );
  }
  return (
    <PairedColumnChart
      data={data}
      format={money.full}
      formatAxis={money.axis}
      labelA={t("revenue")}
      labelB={t("expenses")}
      summary={t("trendSummary", { revenue: money.full(revenue), expenses: money.full(costs), months: data.length })}
      caption={t("month")}
    />
  );
}

function PostDayCard() {
  const t = useTranslations("ledgerOverview");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const canPost = useCan("accounting.post");
  const post = usePostLedgerDay(location.id);
  const last = yesterday(today);
  const [day, setDay] = useState(last);
  if (!canPost) return null;
  return (
    <Card>
      <CardHeader title={t("postTitle")} description={t("postHelp")} />
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          post.mutate(day, {
            onSuccess: (result) =>
              toast({
                tone: result.posted ? "success" : "info",
                title: result.posted
                  ? t("posted", { date: fmt.date(day) })
                  : t("nothingToPost", { date: fmt.date(day) }),
              }),
          });
        }}
      >
        <Input
          label={t("postDay")}
          type="date"
          value={day}
          max={last}
          error={fieldError(post.error, "business_day")}
          onChange={(e) => setDay(e.target.value)}
        />
        <Button type="submit" variant="primary" loading={post.isPending} disabled={day === "" || day > last}>
          {t("postAction")}
        </Button>
      </form>
      <div className="mt-3">
        <FormError error={post.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      </div>
    </Card>
  );
}

function RecentEntries() {
  const t = useTranslations("ledgerOverview");
  const { location } = useSurface();
  const router = useRouter();
  const query = useLedgerEntries(location.id, { page: 1, pageSize: 8 });
  const base = `/m/${location.id}/accounting/journal`;
  return (
    <section aria-label={t("recentTitle")} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-h3 font-semibold tracking-tight">{t("recentTitle")}</h2>
        <Link
          href={base}
          className="rounded-sm text-label font-medium underline underline-offset-4 hover:text-muted focus-visible:outline-2 focus-visible:outline-focus"
        >
          {t("viewJournal")}
        </Link>
      </div>
      <QueryState query={query}>
        {(page) =>
          page.results.length === 0 ? (
            <EmptyState
              icon={<BookOpenTextIcon className="size-10" />}
              title={t("recentEmptyTitle")}
              body={t("recentEmptyBody")}
            />
          ) : (
            <EntriesTable
              entries={page.results}
              caption={t("recentTitle")}
              onOpen={(entry) => router.push(`${base}?entry=${entry.id}`)}
            />
          )
        }
      </QueryState>
    </section>
  );
}
