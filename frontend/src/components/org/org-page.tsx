"use client";

import { ArrowLeftIcon, BuildingsIcon, LockKeyIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { PeriodPicker } from "@/components/finance/period-picker";
import { periodError, presetPeriod, type Period } from "@/components/finance/period";
import { PnlTable } from "@/components/finance/pnl-table";
import { businessDayIn } from "@/components/staff/time";
import { ErrorPanel, Skeleton } from "@/components/staff/query-state";
import { SelectField } from "@/components/staff/select-field";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Spinner } from "@/components/ui/spinner";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { DensityProvider } from "@/lib/density";
import { useOrgOverview, useOrgPnl } from "@/lib/api/finance";
import type { LocationAccess } from "@/lib/api/hooks";
import { formatMoney, type Money } from "@/lib/format";
import { useRequireSession } from "@/lib/hooks/use-require-session";

interface Org {
  id: string;
  name: string;
  locations: LocationAccess[];
}

/** Organizations the person can see numbers for: any location with reports or P&L access. */
export function organizationsOf(access: readonly LocationAccess[]): Org[] {
  const orgs = new Map<string, Org>();
  for (const a of access) {
    if (!a.permissions.includes("reports.view") && !a.permissions.includes("finance.view")) continue;
    const org = orgs.get(a.location.organization_id) ?? {
      id: a.location.organization_id,
      name: a.location.organization_name,
      locations: [],
    };
    org.locations.push(a);
    orgs.set(org.id, org);
  }
  return [...orgs.values()];
}

/** All locations at a glance and the org P&L across them (R2 multi-location, FIN-05). */
export function OrgPage() {
  const t = useTranslations("financeOrg");
  const tc = useTranslations("common");
  const { data: session, isPending } = useRequireSession();
  const orgs = useMemo(() => organizationsOf(session?.locations ?? []), [session]);
  const [orgId, setOrgId] = useState<string | null>(null);
  const org = orgs.find((o) => o.id === orgId) ?? orgs[0];

  return (
    <DensityProvider value="desk">
      <main className="mx-auto flex min-h-dvh w-full max-w-360 flex-col gap-6 p-4 md:p-6">
        <Link
          href="/locations"
          className="flex w-fit items-center gap-1 text-label font-medium text-text underline underline-offset-4"
        >
          <ArrowLeftIcon aria-hidden className="size-4" />
          {t("backToLocations")}
        </Link>
        {isPending || !session ? (
          <div className="flex justify-center p-10">
            <Spinner label={tc("loading")} />
          </div>
        ) : !org ? (
          <EmptyState icon={<LockKeyIcon className="size-10" />} title={t("noAccessTitle")} body={t("noAccessBody")} />
        ) : (
          <>
            <PageHeader
              title={t("title")}
              description={t("description", { org: org.name })}
              action={
                orgs.length > 1 ? (
                  <div className="min-w-56">
                    <SelectField
                      label={t("organization")}
                      value={org.id}
                      onChange={(e) => setOrgId(e.target.value)}
                      options={orgs.map((o) => ({ value: o.id, label: o.name }))}
                    />
                  </div>
                ) : undefined
              }
            />
            <Overview org={org} multi={orgs.length > 1} />
            {org.locations.some((l) => l.permissions.includes("finance.view")) ? (
              <OrgPnlSection org={org} multi={orgs.length > 1} />
            ) : null}
          </>
        )}
      </main>
    </DensityProvider>
  );
}

function localeOf(org: Org): string {
  return org.locations[0]?.location.locale || "en-US";
}

function Overview({ org, multi }: { org: Org; multi: boolean }) {
  const t = useTranslations("financeOrg");
  const query = useOrgOverview(multi ? org.id : null);
  const locale = localeOf(org);
  const money = (m: Money) => formatMoney(m, locale);
  const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 });
  return (
    <section aria-labelledby="org-overview" className="flex flex-col gap-3">
      <h2 id="org-overview" className="text-h2 font-semibold">
        {t("overviewTitle")}
      </h2>
      {query.isPending ? (
        <Skeleton rows={3} />
      ) : query.isError ? (
        <ErrorPanel error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.length === 0 ? (
        <EmptyState icon={<BuildingsIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <Table>
          <caption className="sr-only">{t("overviewCaption")}</caption>
          <THead>
            <Tr>
              <Th>{t("location")}</Th>
              <Th numeric>{t("netSales")}</Th>
              <Th numeric>{t("openSales")}</Th>
              <Th numeric>{t("checks")}</Th>
              <Th numeric className="hidden md:table-cell">
                {t("covers")}
              </Th>
              <Th numeric>{t("labor")}</Th>
              <Th numeric>{t("alerts")}</Th>
            </Tr>
          </THead>
          <TBody>
            {query.data.map((row) => (
              <Tr key={row.location_id}>
                <Td>
                  <Link
                    href={`/m/${row.location_id}`}
                    className="font-semibold text-text underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                  >
                    {row.location_name}
                  </Link>
                  <span className="block text-caption text-muted">{row.business_day}</span>
                </Td>
                <Td numeric>{money(row.net_sales)}</Td>
                <Td numeric>{money(row.open_sales)}</Td>
                <Td numeric>
                  {row.checks}
                  {row.open_checks > 0 ? (
                    <span className="block text-caption text-muted">{t("openChecks", { count: row.open_checks })}</span>
                  ) : null}
                </Td>
                <Td numeric className="hidden md:table-cell">
                  {row.covers}
                </Td>
                <Td numeric>
                  {money(row.labor_cost)}
                  <span className="block text-caption text-muted">
                    {row.labor_percent_bp == null ? "—" : percent.format(row.labor_percent_bp / 10_000)}
                  </span>
                </Td>
                <Td numeric>
                  {row.open_alerts ? (
                    <Badge tone="warning">{t("alertCount", { count: row.open_alerts })}</Badge>
                  ) : (
                    <span className="text-muted">{row.open_alerts === null ? "—" : "0"}</span>
                  )}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </section>
  );
}

function OrgPnlSection({ org, multi }: { org: Org; multi: boolean }) {
  const t = useTranslations("financeOrg");
  const eligible = org.locations.filter((l) => l.permissions.includes("finance.view"));
  const today = useMemo(() => {
    const loc = eligible[0].location;
    return businessDayIn(loc.timezone || "UTC", loc.business_day_cutoff || "00:00");
  }, [eligible]);
  const [period, setPeriod] = useState<Period>(() => presetPeriod("month", today));
  const [excluded, setExcluded] = useState<ReadonlySet<string>>(new Set());
  const chosen = eligible.filter((l) => !excluded.has(l.location.id)).map((l) => l.location.id);
  const invalid = periodError(period) !== null || chosen.length === 0;
  const allChosen = chosen.length === eligible.length;
  const query = useOrgPnl(
    multi ? org.id : null,
    invalid ? presetPeriod("month", today) : period,
    // Sending the list only narrows the comparison; omitting it means every eligible location.
    allChosen ? [] : chosen,
    !invalid,
  );
  const locale = localeOf(org);
  const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 });
  const format = {
    money: (m: Money) => formatMoney(m, locale),
    percent: (bp: number | null | undefined) => (bp == null ? "—" : percent.format(bp / 10_000)),
  };
  const toggle = (id: string) =>
    setExcluded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  return (
    <section aria-labelledby="org-pnl" className="flex flex-col gap-4">
      <h2 id="org-pnl" className="text-h2 font-semibold">
        {t("pnlTitle")}
      </h2>
      <PeriodPicker period={period} onChange={setPeriod} today={today} />
      {eligible.length > 1 ? (
        <fieldset className="flex flex-wrap gap-x-5 gap-y-2">
          <legend className="mb-1 text-label font-medium">{t("compare")}</legend>
          {eligible.map((l) => (
            <label key={l.location.id} className="flex min-h-8 items-center gap-2 text-body">
              <input
                type="checkbox"
                className="size-4"
                checked={!excluded.has(l.location.id)}
                onChange={() => toggle(l.location.id)}
              />
              {l.location.name}
            </label>
          ))}
        </fieldset>
      ) : null}
      {chosen.length === 0 ? <p className="text-label text-danger">{t("pickOne")}</p> : null}
      {invalid ? null : query.isPending ? (
        <Skeleton rows={6} />
      ) : query.isError ? (
        <ErrorPanel error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <Card className="flex flex-wrap items-end gap-x-10 gap-y-2 p-4 md:p-6">
            <div className="flex flex-col">
              <span className="text-label text-muted">{t("totalPrimeCost")}</span>
              <span className="text-h1 font-bold tabular">{format.money(query.data.total.prime_cost)}</span>
              <span className="text-label text-muted">{format.percent(query.data.total.prime_cost_percent_bp)}</span>
            </div>
            <div className="flex flex-col">
              <span className="text-label text-muted">{t("totalNet")}</span>
              <span className="text-h1 font-bold tabular">{format.money(query.data.total.net_operating_income)}</span>
              <span className="text-label text-muted">
                {format.percent(query.data.total.net_operating_income_percent_bp)}
              </span>
            </div>
          </Card>
          <PnlTable
            caption={t("pnlCaption")}
            withExpenseLines={false}
            format={format}
            columns={[
              ...query.data.locations.map((p) => ({ id: p.location_id ?? p.name, label: p.name, pnl: p })),
              { id: "total", label: t("total"), pnl: query.data.total },
            ]}
          />
        </>
      )}
      <div className="flex">
        <Button variant="ghost" size="sm" onClick={() => setExcluded(new Set())} disabled={excluded.size === 0}>
          {t("selectAll")}
        </Button>
      </div>
    </section>
  );
}
