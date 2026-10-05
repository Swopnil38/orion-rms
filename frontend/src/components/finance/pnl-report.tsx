"use client";

import { DownloadSimpleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { QueryState } from "@/components/staff/query-state";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { MoneyText } from "@/components/ui/money";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { useFinanceDownload, usePnl } from "@/lib/api/finance";
import { useCan, useMoney, useSurface } from "@/lib/surface";

import { ExpensesPanel } from "./expenses-panel";
import { periodError, presetPeriod, type Period } from "./period";
import { PeriodPicker } from "./period-picker";
import { PnlTable } from "./pnl-table";

/** P&L lite for a month or any range, prime cost, and the operating expenses behind it (FIN-05). */
export function PnlReport() {
  const t = useTranslations("financePnl");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const fmt = useLocationFormat();
  const money = useMoney();
  const canExpenses = useCan("finance.expenses");
  const [period, setPeriod] = useState<Period>(() => presetPeriod("month", today));
  const invalid = periodError(period) !== null;
  const effective = invalid ? presetPeriod("month", today) : period;
  const query = usePnl(location.id, effective);
  const download = useFinanceDownload(location.id);
  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PeriodPicker period={period} onChange={setPeriod} today={today} />
        <Button
          variant="secondary"
          disabled={invalid}
          loading={download.isPending}
          icon={<DownloadSimpleIcon aria-hidden className="size-4" />}
          onClick={() =>
            download.mutate(
              { kind: "pnl", period },
              {
                onError: (e) =>
                  toast({
                    tone: "error",
                    title: t("downloadFailed"),
                    description: e instanceof ApiError ? e.message : tc("errorGeneric"),
                  }),
              },
            )
          }
        >
          {t("downloadCsv")}
        </Button>
      </div>
      {invalid ? null : (
        <QueryState query={query} rows={8}>
          {(pnl) => (
            <section className="flex flex-col gap-4" aria-label={t("title")}>
              <Card className="flex flex-wrap items-end gap-x-10 gap-y-3 p-4 md:p-6">
                <div className="flex flex-col">
                  <span className="text-label text-muted">{t("primeCost")}</span>
                  <span className="text-display font-bold" data-testid="prime-cost">
                    <MoneyText value={pnl.prime_cost} />
                  </span>
                  <span className="text-label text-muted">
                    {t("primeCostHint", { percent: fmt.percentBp(pnl.prime_cost_percent_bp) })}
                  </span>
                </div>
                <div className="flex flex-col">
                  <span className="text-label text-muted">{t("netOperatingIncome")}</span>
                  <span className="text-h1 font-bold">
                    <MoneyText value={pnl.net_operating_income} />
                  </span>
                  <span className="text-label text-muted">{fmt.percentBp(pnl.net_operating_income_percent_bp)}</span>
                </div>
                <p className="text-label text-muted">
                  {t("range", { start: fmt.date(pnl.start), end: fmt.date(pnl.end) })}
                </p>
              </Card>
              <PnlTable
                caption={t("tableCaption", { start: fmt.date(pnl.start), end: fmt.date(pnl.end) })}
                columns={[{ id: "this", label: pnl.name || location.name, pnl }]}
                format={{ money, percent: fmt.percentBp }}
              />
              <p className="text-caption text-muted">{t("note")}</p>
            </section>
          )}
        </QueryState>
      )}
      {canExpenses && !invalid ? <ExpensesPanel period={period} /> : null}
    </div>
  );
}
