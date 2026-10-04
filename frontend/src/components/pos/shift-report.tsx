"use client";

import { ArrowLeftIcon, ChartBarIcon, WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import { useShiftReport } from "@/lib/api/payments";

import { usePos } from "./pos-context";

/** Server shift report (J-04 close): sales, tips and the cash the server owes the house. */
export function ShiftReportScreen({ onBack }: { onBack: () => void }) {
  const t = useTranslations("pos.shift");
  const tc = useTranslations("common");
  const { loc, online } = usePos();
  const report = useShiftReport(loc);
  const r = report.data;

  return (
    <div className="flex flex-1 justify-center overflow-y-auto p-6">
      <div className="flex w-full max-w-3xl flex-col gap-6">
        <div className="flex items-center gap-3">
          <Button
            variant="ghost"
            icon={<ArrowLeftIcon aria-hidden weight="bold" className="size-5" />}
            onClick={onBack}
          >
            {t("back")}
          </Button>
          <h1 className="text-h1 font-bold">{t("title")}</h1>
        </div>
        {report.isPending ? (
          !online ? (
            <p className="rounded-md bg-warning-bg p-4 text-warning">{t("offline")}</p>
          ) : (
            <div className="flex justify-center p-10">
              <Spinner label={tc("loading")} className="size-8" />
            </div>
          )
        ) : report.isError || !r ? (
          <EmptyState
            icon={<ChartBarIcon className="size-10" />}
            title={t("loadError")}
            body={t("loadErrorBody")}
            action={<Button onClick={() => void report.refetch()}>{tc("retry")}</Button>}
          />
        ) : (
          <>
            <p className="text-muted">{t("subtitle", { name: r.name, day: r.business_day })}</p>
            {r.open_checks ? (
              <p role="status" className="flex items-center gap-2 rounded-md bg-warning-bg p-3 text-warning">
                <WarningIcon aria-hidden weight="bold" className="size-5" />
                {t("openChecks", { count: r.open_checks })}
              </p>
            ) : null}
            <dl className="grid grid-cols-3 gap-4">
              <Stat label={t("checks")} value={<span className="tabular">{r.checks}</span>} />
              <Stat label={t("covers")} value={<span className="tabular">{r.covers}</span>} />
              <Stat label={t("netSales")} value={<MoneyText value={r.net} />} />
              <Stat label={t("tips")} value={<MoneyText value={r.tips} />} />
              <Stat label={t("cardTips")} value={<MoneyText value={r.card_tips} />} />
              <Stat label={t("cashCollected")} value={<MoneyText value={r.cash_collected} />} />
            </dl>
            <Card className="flex items-center justify-between">
              <div>
                <p className="text-h3 font-semibold">{t("cashOwed")}</p>
                <p className="text-label text-muted">{t("cashOwedHelp")}</p>
              </div>
              <MoneyText value={r.cash_owed} className="text-display font-bold" />
            </Card>
          </>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <Card className="flex flex-col gap-1 p-4">
      <dt className="text-label text-muted">{label}</dt>
      <dd className="text-h2 font-semibold">{value}</dd>
    </Card>
  );
}
