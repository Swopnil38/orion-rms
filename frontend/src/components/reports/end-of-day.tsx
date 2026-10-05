"use client";

import { WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { DayPicker } from "@/components/staff/date-pickers";
import { QueryState } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { MoneyText } from "@/components/ui/money";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useEndOfDay, type EndOfDay, type EodSection, type SalesRow } from "@/lib/api/reports";
import type { Money } from "@/lib/format";
import { cn } from "@/lib/cn";
import { useSurface } from "@/lib/surface";

import { DownloadButton } from "./download-button";

/** End-of-day report (FIN-01) with a CSV per section and the PDF (FIN-03). */
export function EndOfDayReport({
  day,
  onDayChange,
  today,
}: {
  day: string;
  onDayChange: (d: string) => void;
  today: string;
}) {
  const t = useTranslations("reportsEod");
  const { location } = useSurface();
  const query = useEndOfDay(location.id, day);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <DayPicker day={day} onChange={onDayChange} today={today} label={t("dayPicker")} />
        <DownloadButton target={{ kind: "eod-pdf", day }} label={t("downloadPdf")} variant="primary" />
      </div>
      <QueryState query={query} rows={8}>
        {(report) => <EndOfDayBody report={report} />}
      </QueryState>
    </div>
  );
}

function Section({
  title,
  description,
  section,
  day,
  children,
}: {
  title: string;
  description?: string;
  section: EodSection;
  day: string;
  children: ReactNode;
}) {
  const t = useTranslations("reportsEod");
  return (
    <Card className="p-4 md:p-6">
      <CardHeader
        title={title}
        description={description}
        actions={
          <DownloadButton
            target={{ kind: "eod-csv", day, section }}
            label={t("csv")}
            accessibleLabel={t("downloadCsv", { section: title })}
            variant="ghost"
          />
        }
      />
      {children}
    </Card>
  );
}

function Headline({ label, children, tone }: { label: string; children: ReactNode; tone?: "brand" }) {
  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-lg border p-5 shadow-1",
        tone === "brand" ? "border-transparent bg-brand text-brand-fg" : "border-border bg-surface",
      )}
    >
      <p className={cn("text-label font-medium", tone === "brand" ? "text-brand-fg/80" : "text-muted")}>{label}</p>
      <p className="tabular text-display font-bold tracking-tight">{children}</p>
    </div>
  );
}

function MetricGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-caption font-semibold tracking-wider text-muted uppercase">{title}</h3>
      <dl className="flex flex-col">{children}</dl>
    </div>
  );
}

function Metric({ label, children, tone }: { label: string; children: ReactNode; tone?: "danger" | "success" }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-border py-2.5 last:border-b-0">
      <dt className="text-body text-muted">{label}</dt>
      <dd className={cn("tabular text-body font-semibold", tone === "danger" && "text-danger")}>{children}</dd>
    </div>
  );
}

function EndOfDayBody({ report }: { report: EndOfDay }) {
  const t = useTranslations("reportsEod");
  const fmt = useLocationFormat();
  const day = report.business_day;
  const totals = report.totals;
  const negative = (m: Money) => (m.amount < 0 ? "danger" : undefined);
  return (
    <div className="flex flex-col gap-6">
      <h2 className="text-h2 font-semibold">
        {t("heading", { location: report.location_name, day: fmt.dayLong(day) })}
      </h2>
      {report.open_checks > 0 ? (
        <p role="status" className="flex items-center gap-2 rounded-sm bg-warning-bg p-3 text-body text-warning">
          <WarningIcon aria-hidden weight="bold" className="size-5 shrink-0" />
          {t("openChecksWarning", { count: report.open_checks })}
        </p>
      ) : null}

      <section aria-label={t("headlines")} className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <Headline label={t("net")} tone="brand">
          <MoneyText value={totals.net} />
        </Headline>
        <Headline label={t("covers")}>{fmt.number(totals.covers)}</Headline>
        <Headline label={t("averageCheck")}>
          <MoneyText value={totals.average_check} />
        </Headline>
        <Headline label={t("laborPercent")}>{fmt.percentBp(report.labor_percent_bp)}</Headline>
      </section>

      <Section title={t("summary")} description={t("summaryHint")} section="summary" day={day}>
        <div className="grid gap-6 lg:grid-cols-3">
          <MetricGroup title={t("groupSales")}>
            <Metric label={t("gross")}>
              <MoneyText value={totals.gross} />
            </Metric>
            <Metric label={t("discounts")}>
              <MoneyText value={totals.discounts} />
            </Metric>
            <Metric label={t("comps")}>
              <MoneyText value={totals.comps} />
            </Metric>
            <Metric label={t("serviceCharges")}>
              <MoneyText value={totals.service_charges} />
            </Metric>
            <Metric label={t("tax")}>
              <MoneyText value={totals.tax} />
            </Metric>
            <Metric label={t("tips")}>
              <MoneyText value={totals.tips} />
            </Metric>
          </MetricGroup>
          <MetricGroup title={t("groupGuests")}>
            <Metric label={t("checks")}>{fmt.number(totals.checks)}</Metric>
            <Metric label={t("averageCover")}>
              <MoneyText value={totals.average_cover} />
            </Metric>
          </MetricGroup>
          <MetricGroup title={t("groupLabor")}>
            <Metric label={t("laborHours")}>{fmt.hours(report.labor_minutes)}</Metric>
            <Metric label={t("laborCost")}>
              <MoneyText value={report.labor_cost} />
            </Metric>
            <Metric label={t("overShort")} tone={negative(report.over_short_total)}>
              <MoneyText value={report.over_short_total} />
            </Metric>
          </MetricGroup>
        </div>
      </Section>

      <Section title={t("byCategory")} section="category" day={day}>
        <SalesTable
          rows={report.by_category}
          labelHeader={t("category")}
          columns={["quantity", "gross", "discounts", "net", "tax"]}
        />
      </Section>
      <Section title={t("byItem")} section="item" day={day}>
        <SalesTable rows={report.by_item} labelHeader={t("item")} columns={["quantity", "gross", "discounts", "net"]} />
      </Section>
      <Section title={t("byServer")} section="server" day={day}>
        <SalesTable rows={report.by_server} labelHeader={t("server")} columns={["checks", "covers", "net", "tips"]} />
      </Section>
      <Section title={t("byChannel")} section="channel" day={day}>
        <SalesTable rows={report.by_channel} labelHeader={t("channel")} columns={["checks", "covers", "net"]} />
      </Section>

      <Section title={t("byTender")} section="tender" day={day}>
        {report.by_tender.length === 0 ? (
          <EmptyRow />
        ) : (
          <Table>
            <caption className="sr-only">{t("byTender")}</caption>
            <THead>
              <Tr>
                <Th>{t("tender")}</Th>
                <Th numeric>{t("count")}</Th>
                <Th numeric>{t("amount")}</Th>
                <Th numeric>{t("tips")}</Th>
                <Th numeric>{t("refunds")}</Th>
              </Tr>
            </THead>
            <TBody>
              {report.by_tender.map((r) => (
                <Tr key={r.tender}>
                  <Td className="font-medium">{r.tender}</Td>
                  <Td numeric>{r.count}</Td>
                  <Td numeric>
                    <MoneyText value={r.amount} />
                  </Td>
                  <Td numeric>
                    <MoneyText value={r.tips} />
                  </Td>
                  <Td numeric>
                    <MoneyText value={r.refunds} />
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Section>

      <Section
        title={t("voidsComps")}
        description={t("voidedChecks", { count: report.voided_checks })}
        section="voids"
        day={day}
      >
        <div className="flex flex-col gap-4">
          <h3 className="text-body font-semibold">{t("voids")}</h3>
          {report.voids.length === 0 ? (
            <EmptyRow />
          ) : (
            <Table>
              <caption className="sr-only">{t("voids")}</caption>
              <THead>
                <Tr>
                  <Th>{t("checkNumber")}</Th>
                  <Th>{t("item")}</Th>
                  <Th numeric>{t("quantity")}</Th>
                  <Th numeric>{t("amount")}</Th>
                  <Th>{t("reason")}</Th>
                  <Th>{t("wasMade")}</Th>
                  <Th>{t("server")}</Th>
                </Tr>
              </THead>
              <TBody>
                {report.voids.map((v, i) => (
                  <Tr key={`${v.check_number}-${v.name}-${i}`}>
                    <Td className="tabular">{v.check_number}</Td>
                    <Td>{v.name}</Td>
                    <Td numeric>{v.quantity}</Td>
                    <Td numeric>
                      <MoneyText value={v.amount} />
                    </Td>
                    <Td>{v.reason}</Td>
                    <Td>
                      {v.was_made === null ? (
                        "—"
                      ) : v.was_made ? (
                        <Badge tone="warning">{t("made")}</Badge>
                      ) : (
                        <Badge>{t("notMade")}</Badge>
                      )}
                    </Td>
                    <Td>{v.server}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )}
          <p className="text-label text-muted">
            {t("voidedChecksAmount", { count: report.voided_checks })} <MoneyText value={report.voided_checks_amount} />
          </p>
          <h3 className="text-body font-semibold">{t("comps")}</h3>
          <SalesTable rows={report.comps} labelHeader={t("item")} columns={["quantity", "gross"]} />
        </div>
      </Section>

      <Section title={t("drawers")} description={t("drawersHint")} section="drawers" day={day}>
        {report.drawers.length === 0 ? (
          <EmptyRow />
        ) : (
          <Table>
            <caption className="sr-only">{t("drawers")}</caption>
            <THead>
              <Tr>
                <Th>{t("drawer")}</Th>
                <Th>{t("openedBy")}</Th>
                <Th numeric>{t("expected")}</Th>
                <Th numeric>{t("counted")}</Th>
                <Th numeric>{t("overShort")}</Th>
              </Tr>
            </THead>
            <TBody>
              {report.drawers.map((d, i) => (
                <Tr key={`${d.drawer}-${i}`}>
                  <Td className="font-medium">{d.drawer}</Td>
                  <Td>{d.opened_by}</Td>
                  <Td numeric>
                    <MoneyText value={d.expected} />
                  </Td>
                  <Td numeric>{d.counted ? <MoneyText value={d.counted} /> : t("notCounted")}</Td>
                  <Td numeric className={cn(d.over_short && d.over_short.amount < 0 && "text-danger")}>
                    <MoneyText value={d.over_short} />
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </Section>
    </div>
  );
}

function EmptyRow() {
  const t = useTranslations("reportsEod");
  return <p className="text-body text-muted">{t("nothing")}</p>;
}

type SalesColumn = "quantity" | "checks" | "covers" | "gross" | "discounts" | "net" | "tax" | "tips";
const MONEY_COLUMNS = new Set<SalesColumn>(["gross", "discounts", "net", "tax", "tips"]);

function SalesTable({ rows, labelHeader, columns }: { rows: SalesRow[]; labelHeader: string; columns: SalesColumn[] }) {
  const t = useTranslations("reportsEod");
  if (rows.length === 0) return <EmptyRow />;
  return (
    <Table>
      <caption className="sr-only">{labelHeader}</caption>
      <THead>
        <Tr>
          <Th>{labelHeader}</Th>
          {columns.map((c) => (
            <Th key={c} numeric>
              {t(c)}
            </Th>
          ))}
        </Tr>
      </THead>
      <TBody>
        {rows.map((r) => (
          <Tr key={r.key}>
            <Td className="font-medium">{r.label}</Td>
            {columns.map((c) => (
              <Td key={c} numeric>
                {MONEY_COLUMNS.has(c) ? <MoneyText value={r[c] as Money} /> : (r[c] as number)}
              </Td>
            ))}
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}
