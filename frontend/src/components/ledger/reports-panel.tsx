"use client";

import { CheckCircleIcon, DownloadSimpleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Fragment, useState, type ReactNode } from "react";

import { BarList } from "@/components/charts/bar-list";
import { periodError, presetPeriod, type Period } from "@/components/finance/period";
import { PeriodPicker } from "@/components/finance/period-picker";
import { SectionTabs } from "@/components/staff/section-tabs";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, TFoot, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import {
  useLedgerAccounts,
  useLedgerBalanceSheet,
  useLedgerDownload,
  useLedgerGeneralLedger,
  useLedgerProfitLoss,
  useLedgerTrialBalance,
  type LedgerExport,
} from "@/lib/api/ledger";
import { useSurface } from "@/lib/surface";

import { useLedgerMoney } from "./use-ledger-money";

const TABS = ["pnl", "balance", "trial", "gl"] as const;
type Tab = (typeof TABS)[number];

/** The four ledger reports, each with a CSV export. The tab lives in the URL. */
export function LedgerReports() {
  const t = useTranslations("ledgerReports");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "pnl";
  return (
    <SectionTabs
      label={t("tabs")}
      active={tab}
      onChange={(key) => router.replace(`${pathname}?tab=${key}`, { scroll: false })}
      tabs={[
        { key: "pnl", label: t("tabPnl") },
        { key: "balance", label: t("tabBalance") },
        { key: "trial", label: t("tabTrial") },
        { key: "gl", label: t("tabGl") },
      ]}
    >
      {tab === "pnl" ? (
        <PnlReport />
      ) : tab === "balance" ? (
        <BalanceSheetReport />
      ) : tab === "trial" ? (
        <TrialReport />
      ) : (
        <GeneralLedgerReport />
      )}
    </SectionTabs>
  );
}

function ExportButton({ target, disabled }: { target: LedgerExport; disabled?: boolean }) {
  const t = useTranslations("ledgerReports");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const download = useLedgerDownload(location.id);
  return (
    <Button
      variant="secondary"
      disabled={disabled}
      loading={download.isPending}
      icon={<DownloadSimpleIcon aria-hidden className="size-4" />}
      onClick={() =>
        download.mutate(target, {
          onError: (e) =>
            toast({
              tone: "error",
              title: t("downloadFailed"),
              description: e instanceof ApiError ? e.message : tc("errorGeneric"),
            }),
        })
      }
    >
      {t("downloadCsv")}
    </Button>
  );
}

function BalancedBadge({
  balanced,
  label,
  unbalancedLabel,
}: {
  balanced: boolean;
  label: string;
  unbalancedLabel: string;
}) {
  return balanced ? (
    <Badge tone="success" icon={<CheckCircleIcon aria-hidden weight="fill" className="size-3.5" />}>
      {label}
    </Badge>
  ) : (
    <Badge tone="danger" icon={<WarningCircleIcon aria-hidden weight="fill" className="size-3.5" />}>
      {unbalancedLabel}
    </Badge>
  );
}

function AsOfPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const t = useTranslations("ledgerReports");
  const { today } = useBusinessDay();
  return <Input label={t("asOf")} type="date" value={value} max={today} onChange={(e) => onChange(e.target.value)} />;
}

/** A row of figures; ``strong`` rows are subtotals. */
function AmountRow({
  label,
  amount,
  strong,
  code,
}: {
  label: ReactNode;
  amount: number;
  strong?: boolean;
  code?: string;
}) {
  const money = useLedgerMoney();
  return (
    <Tr className={strong ? "bg-surface-sunken/50 font-semibold" : undefined}>
      <Td className="w-28 font-mono text-muted">{code}</Td>
      <Td>{label}</Td>
      <Td numeric>{money.full(amount)}</Td>
    </Tr>
  );
}

function SectionHead({ children, colSpan }: { children: ReactNode; colSpan: number }) {
  return (
    <tr className="border-b border-border">
      <th scope="colgroup" colSpan={colSpan} className="h-10 px-4 text-left text-label font-semibold">
        {children}
      </th>
    </tr>
  );
}

// --- Profit and loss -----------------------------------------------------------------------------

function PnlReport() {
  const t = useTranslations("ledgerReports");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const money = useLedgerMoney();
  const [period, setPeriod] = useState<Period>(() => presetPeriod("month", today));
  const invalid = periodError(period) !== null;
  const effective = invalid ? presetPeriod("month", today) : period;
  const query = useLedgerProfitLoss(location.id, effective);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PeriodPicker period={period} onChange={setPeriod} today={today} />
        <ExportButton target={{ report: "profit-loss", range: effective }} disabled={invalid} />
      </div>
      {invalid ? null : (
        <QueryState query={query}>
          {(r) => (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <Table>
                <caption className="sr-only">
                  {t("pnlCaption", { start: fmt.date(r.start), end: fmt.date(r.end) })}
                </caption>
                <THead>
                  <tr>
                    <Th>{t("colCode")}</Th>
                    <Th>{t("colAccount")}</Th>
                    <Th numeric>{t("colAmount")}</Th>
                  </tr>
                </THead>
                <TBody>
                  <SectionHead colSpan={3}>{t("revenue")}</SectionHead>
                  {r.revenue.map((row) => (
                    <AmountRow key={row.account_id} code={row.code} label={row.name} amount={row.amount} />
                  ))}
                  <AmountRow strong label={t("totalRevenue")} amount={r.total_revenue} />
                  <SectionHead colSpan={3}>{t("cogs")}</SectionHead>
                  {r.cogs.map((row) => (
                    <AmountRow key={row.account_id} code={row.code} label={row.name} amount={row.amount} />
                  ))}
                  <AmountRow strong label={t("totalCogs")} amount={r.total_cogs} />
                  <AmountRow strong label={t("grossProfit")} amount={r.gross_profit} />
                  <SectionHead colSpan={3}>{t("expenses")}</SectionHead>
                  {r.expenses.map((row) => (
                    <AmountRow key={row.account_id} code={row.code} label={row.name} amount={row.amount} />
                  ))}
                  <AmountRow strong label={t("totalExpenses")} amount={r.total_expenses} />
                </TBody>
                <TFoot>
                  <AmountRow strong label={t("netIncome")} amount={r.net_income} />
                </TFoot>
              </Table>
              <Card className="self-start">
                <CardHeader title={t("pnlChartTitle")} description={t("pnlChartHelp")} />
                {r.total_revenue === 0 && r.total_cogs === 0 && r.total_expenses === 0 ? (
                  <p className="text-body text-muted">{t("pnlEmpty")}</p>
                ) : (
                  <BarList
                    label={t("pnlChartTitle")}
                    rows={[
                      {
                        key: "revenue",
                        name: t("revenue"),
                        amount: Math.abs(r.total_revenue),
                        display: money.full(r.total_revenue),
                      },
                      {
                        key: "cogs",
                        name: t("cogs"),
                        amount: Math.abs(r.total_cogs),
                        display: money.full(r.total_cogs),
                      },
                      {
                        key: "expenses",
                        name: t("expenses"),
                        amount: Math.abs(r.total_expenses),
                        display: money.full(r.total_expenses),
                      },
                      {
                        key: "net",
                        name: t("netIncome"),
                        amount: Math.abs(r.net_income),
                        display: money.full(r.net_income),
                      },
                    ]}
                  />
                )}
              </Card>
            </div>
          )}
        </QueryState>
      )}
    </div>
  );
}

// --- Balance sheet -------------------------------------------------------------------------------

function BalanceSheetReport() {
  const t = useTranslations("ledgerReports");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const [asOf, setAsOf] = useState(today);
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(asOf);
  const query = useLedgerBalanceSheet(location.id, valid ? asOf : today);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <AsOfPicker value={asOf} onChange={setAsOf} />
        <ExportButton target={{ report: "balance-sheet", asOf: valid ? asOf : today }} disabled={!valid} />
      </div>
      <QueryState query={query}>
        {(r) => (
          <Fragment>
            <Table>
              <caption className="sr-only">{t("balanceCaption", { date: fmt.date(r.as_of) })}</caption>
              <THead>
                <tr>
                  <Th>{t("colCode")}</Th>
                  <Th>{t("colAccount")}</Th>
                  <Th numeric>{t("colAmount")}</Th>
                </tr>
              </THead>
              <TBody>
                <SectionHead colSpan={3}>{t("assets")}</SectionHead>
                {r.assets.map((row) => (
                  <AmountRow key={row.account_id} code={row.code} label={row.name} amount={row.amount} />
                ))}
                <AmountRow strong label={t("totalAssets")} amount={r.total_assets} />
                <SectionHead colSpan={3}>{t("liabilities")}</SectionHead>
                {r.liabilities.map((row) => (
                  <AmountRow key={row.account_id} code={row.code} label={row.name} amount={row.amount} />
                ))}
                <AmountRow strong label={t("totalLiabilities")} amount={r.total_liabilities} />
                <SectionHead colSpan={3}>{t("equity")}</SectionHead>
                {r.equity.map((row) => (
                  <AmountRow key={row.account_id} code={row.code} label={row.name} amount={row.amount} />
                ))}
                <AmountRow label={t("currentEarnings")} amount={r.current_earnings} />
                <AmountRow strong label={t("totalEquity")} amount={r.total_equity} />
              </TBody>
              <TFoot>
                <AmountRow strong label={t("totalLiabilitiesEquity")} amount={r.total_liabilities_and_equity} />
              </TFoot>
            </Table>
            <p className="flex flex-wrap items-center gap-2 text-label text-muted">
              <BalancedBadge
                balanced={r.balanced}
                label={t("balanceBalanced")}
                unbalancedLabel={t("balanceUnbalanced")}
              />
              {t("balanceNote")}
            </p>
          </Fragment>
        )}
      </QueryState>
    </div>
  );
}

// --- Trial balance -------------------------------------------------------------------------------

function TrialReport() {
  const t = useTranslations("ledgerReports");
  const tl = useTranslations("ledgerAccounts");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const money = useLedgerMoney();
  const [asOf, setAsOf] = useState(today);
  const valid = /^\d{4}-\d{2}-\d{2}$/.test(asOf);
  const query = useLedgerTrialBalance(location.id, valid ? asOf : today);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <AsOfPicker value={asOf} onChange={setAsOf} />
        <ExportButton target={{ report: "trial-balance", asOf: valid ? asOf : today }} disabled={!valid} />
      </div>
      <QueryState query={query}>
        {(r) =>
          r.rows.length === 0 ? (
            <EmptyState
              icon={<CheckCircleIcon className="size-10" />}
              title={t("trialEmptyTitle")}
              body={t("trialEmptyBody")}
            />
          ) : (
            <Fragment>
              <Table>
                <caption className="sr-only">{t("trialCaption", { date: fmt.date(r.as_of) })}</caption>
                <THead>
                  <tr>
                    <Th>{t("colCode")}</Th>
                    <Th>{t("colAccount")}</Th>
                    <Th>{t("colType")}</Th>
                    <Th numeric>{t("colDebit")}</Th>
                    <Th numeric>{t("colCredit")}</Th>
                  </tr>
                </THead>
                <TBody>
                  {r.rows.map((row) => (
                    <Tr key={row.account_id}>
                      <Td className="w-28 font-mono text-muted">{row.code}</Td>
                      <Td className="font-medium">{row.name}</Td>
                      <Td className="text-muted">{tl(`type.${row.type}`)}</Td>
                      <Td numeric>{row.debit > 0 ? money.full(row.debit) : ""}</Td>
                      <Td numeric>{row.credit > 0 ? money.full(row.credit) : ""}</Td>
                    </Tr>
                  ))}
                </TBody>
                <TFoot>
                  <Tr className="font-semibold">
                    <Td colSpan={3}>{t("totals")}</Td>
                    <Td numeric data-testid="trial-debit">
                      {money.full(r.total_debit)}
                    </Td>
                    <Td numeric data-testid="trial-credit">
                      {money.full(r.total_credit)}
                    </Td>
                  </Tr>
                </TFoot>
              </Table>
              <p className="flex flex-wrap items-center gap-2 text-label text-muted">
                <BalancedBadge
                  balanced={r.balanced}
                  label={t("trialBalanced")}
                  unbalancedLabel={t("trialUnbalanced")}
                />
                {t("trialNote")}
              </p>
            </Fragment>
          )
        }
      </QueryState>
    </div>
  );
}

// --- General ledger ------------------------------------------------------------------------------

function GeneralLedgerReport() {
  const t = useTranslations("ledgerReports");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const money = useLedgerMoney();
  const accounts = useLedgerAccounts(location.id, true);
  const [account, setAccount] = useState("");
  const [period, setPeriod] = useState<Period>(() => presetPeriod("month", today));
  const [page, setPage] = useState(1);
  const invalid = periodError(period) !== null;
  const effective = invalid ? presetPeriod("month", today) : period;
  const query = useLedgerGeneralLedger(location.id, account, effective, page);
  return (
    <div className="flex flex-col gap-6">
      <SectionToolbar
        title={t("glTitle")}
        description={t("glHelp")}
        actions={
          <ExportButton
            target={{ report: "general-ledger", account, range: effective }}
            disabled={invalid || account === ""}
          />
        }
      />
      <div className="flex flex-wrap items-start gap-4">
        <SelectField
          label={t("account")}
          value={account}
          placeholder={t("pickAccount")}
          options={(accounts.data ?? [])
            .slice()
            .sort((a, b) => a.code.localeCompare(b.code, "en", { numeric: true }))
            .map((a) => ({ value: a.id, label: `${a.code} · ${a.name}` }))}
          onChange={(e) => {
            setAccount(e.target.value);
            setPage(1);
          }}
        />
        <PeriodPicker
          period={period}
          today={today}
          onChange={(p) => {
            setPeriod(p);
            setPage(1);
          }}
        />
      </div>
      {account === "" ? (
        <EmptyState icon={<DownloadSimpleIcon className="size-10" />} title={t("glPickTitle")} body={t("glPickBody")} />
      ) : invalid ? null : (
        <QueryState query={query}>
          {(r) => {
            const pages = Math.max(1, Math.ceil(r.count / r.page_size));
            return (
              <div className="flex flex-col gap-3">
                <dl className="flex flex-wrap gap-x-8 gap-y-1 text-label">
                  <div className="flex gap-2">
                    <dt className="text-muted">{t("opening")}</dt>
                    <dd className="tabular font-semibold">{money.full(r.opening_balance)}</dd>
                  </div>
                  <div className="flex gap-2">
                    <dt className="text-muted">{t("closing")}</dt>
                    <dd className="tabular font-semibold">{money.full(r.closing_balance)}</dd>
                  </div>
                </dl>
                {r.rows.length === 0 ? (
                  <EmptyState
                    icon={<DownloadSimpleIcon className="size-10" />}
                    title={t("glEmptyTitle")}
                    body={t("glEmptyBody")}
                  />
                ) : (
                  <Table>
                    <caption className="sr-only">
                      {t("glCaption", { account: `${r.account.code} ${r.account.name}` })}
                    </caption>
                    <THead>
                      <tr>
                        <Th>{t("colDate")}</Th>
                        <Th>{t("colMemo")}</Th>
                        <Th numeric>{t("colDebit")}</Th>
                        <Th numeric>{t("colCredit")}</Th>
                        <Th numeric>{t("colBalance")}</Th>
                      </tr>
                    </THead>
                    <TBody>
                      {r.rows.map((row, i) => (
                        <Tr key={`${row.entry_id}-${i}`}>
                          <Td className="whitespace-nowrap">{fmt.date(row.entry_date)}</Td>
                          <Td className="max-w-md py-2">
                            <span className="font-medium">{row.line_memo || row.memo || row.reference}</span>
                            <span className="block truncate font-mono text-caption text-muted">{row.reference}</span>
                          </Td>
                          <Td numeric>{row.debit > 0 ? money.full(row.debit) : ""}</Td>
                          <Td numeric>{row.credit > 0 ? money.full(row.credit) : ""}</Td>
                          <Td numeric className="font-medium">
                            {money.full(row.balance)}
                          </Td>
                        </Tr>
                      ))}
                    </TBody>
                    <TFoot>
                      <Tr className="font-semibold">
                        <Td colSpan={2}>{t("totals")}</Td>
                        <Td numeric>{money.full(r.total_debit)}</Td>
                        <Td numeric>{money.full(r.total_credit)}</Td>
                        <Td />
                      </Tr>
                    </TFoot>
                  </Table>
                )}
                <nav aria-label={t("paging")} className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-label text-muted" aria-live="polite">
                    {t("pageOf", { page: r.page, pages, count: r.count })}
                  </span>
                  <span className="flex gap-2">
                    <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                      {t("previous")}
                    </Button>
                    <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                      {t("next")}
                    </Button>
                  </span>
                </nav>
              </div>
            );
          }}
        </QueryState>
      )}
    </div>
  );
}
