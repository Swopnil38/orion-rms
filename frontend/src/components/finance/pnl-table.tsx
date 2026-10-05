"use client";

import { useTranslations } from "next-intl";

import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { cn } from "@/lib/cn";
import type { Money } from "@/lib/format";
import type { PnL } from "@/lib/api/finance";

export interface PnlFormat {
  money: (value: Money) => string;
  percent: (bp: number | null | undefined) => string;
}

interface Row {
  key: string;
  label: string;
  value: (p: PnL) => { money: Money; bp?: number | null };
  strong?: boolean;
  indent?: boolean;
}

/**
 * The P&L lite statement (FIN-05): revenue to net operating income, with prime cost (COGS plus
 * labor) highlighted. One column per P&L given, so the org roll-up reuses it (location columns plus
 * the total). Formatting comes from the caller, since the org page has no single location.
 */
export function PnlTable({
  columns,
  format,
  withExpenseLines = true,
  caption,
}: {
  columns: readonly { id: string; label: string; pnl: PnL }[];
  format: PnlFormat;
  withExpenseLines?: boolean;
  caption: string;
}) {
  const t = useTranslations("financePnl");
  const te = useTranslations("financeExpenses");
  const rows: Row[] = [
    { key: "revenue", label: t("revenue"), value: (p) => ({ money: p.revenue }), strong: true },
    { key: "cogs", label: t("cogs"), value: (p) => ({ money: p.cogs, bp: p.cogs_percent_bp }), indent: true },
    { key: "gross", label: t("grossProfit"), value: (p) => ({ money: p.gross_profit }), strong: true },
    { key: "labor", label: t("labor"), value: (p) => ({ money: p.labor, bp: p.labor_percent_bp }), indent: true },
    {
      key: "prime",
      label: t("primeCost"),
      value: (p) => ({ money: p.prime_cost, bp: p.prime_cost_percent_bp }),
      strong: true,
    },
  ];
  const categories = withExpenseLines
    ? [...new Map(columns.flatMap((c) => c.pnl.expenses.map((e) => [e.category, e.label] as const))).entries()]
    : [];
  for (const [category] of categories) {
    rows.push({
      key: `exp-${category}`,
      label: te(`categories.${category as "rent"}`),
      indent: true,
      value: (p) => ({
        money: p.expenses.find((e) => e.category === category)?.amount ?? { amount: 0, currency: p.currency },
      }),
    });
  }
  rows.push(
    {
      key: "opex",
      label: t("operatingExpenses"),
      value: (p) => ({ money: p.operating_expenses, bp: p.operating_expenses_percent_bp }),
      strong: true,
    },
    {
      key: "net",
      label: t("netOperatingIncome"),
      value: (p) => ({ money: p.net_operating_income, bp: p.net_operating_income_percent_bp }),
      strong: true,
    },
  );
  return (
    <Table>
      <caption className="sr-only">{caption}</caption>
      <THead>
        <Tr>
          <Th>{t("line")}</Th>
          {columns.map((c) => (
            <Th key={c.id} numeric>
              {c.label}
            </Th>
          ))}
        </Tr>
      </THead>
      <TBody>
        {rows.map((row) => (
          <Tr key={row.key} className={cn(row.key === "prime" && "bg-surface-sunken")}>
            <Td className={cn(row.strong ? "font-semibold" : "text-muted", row.indent && "pl-8")}>{row.label}</Td>
            {columns.map((c) => {
              const v = row.value(c.pnl);
              return (
                <Td key={c.id} numeric className={cn(row.strong && "font-semibold")}>
                  <span>{format.money(v.money)}</span>
                  {v.bp !== undefined ? (
                    <span className="ml-2 text-caption font-normal text-muted">{format.percent(v.bp)}</span>
                  ) : null}
                </Td>
              );
            })}
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}
