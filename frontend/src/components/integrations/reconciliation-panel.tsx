"use client";

import { CheckCircleIcon, WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useAccountingConnection, usePushDay, useReconciliation, type ReconRow } from "@/lib/api/accounting";
import { useCan } from "@/lib/surface";

import { firstOfMonth, rangeProblem, reconState, reconTone, varianceEntries, MAX_RECON_DAYS } from "./logic";
import { useMinorMoney } from "./use-minor-money";

const num = (record: Readonly<Record<string, unknown>> | null | undefined, key: string): number | null => {
  const v = record?.[key];
  return typeof v === "number" ? v : null;
};

/** FIN-06: each business day's ORION figures beside what was pushed to the books. */
export function ReconciliationPanel({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const { today } = useBusinessDay();
  const connection = useAccountingConnection(locationId);
  const [start, setStart] = useState(() => firstOfMonth(today));
  const [end, setEnd] = useState(today);
  const problem = rangeProblem(start, end);
  const recon = useReconciliation(locationId, start, end, problem === null);
  const canSync = useCan("accounting.sync");
  const push = usePushDay(locationId);
  const fmt = useLocationFormat();
  const money = useMinorMoney();

  const connected = connection.data?.connected === true;
  const rangeError = problem ? t(`rangeProblem_${problem}`, { max: MAX_RECON_DAYS }) : undefined;

  return (
    <section aria-label={t("reconTitle")}>
      <p role="note" className="mb-6 rounded-md bg-info-bg p-3 text-label text-info">
        {t("ownBooksNote")}
      </p>
      <SectionToolbar title={t("reconTitle")} description={t("reconHelp")} />
      <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 md:max-w-xl">
        <Input label={t("from")} type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
        <Input label={t("to")} type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
      </div>
      {rangeError ? (
        <p role="alert" className="mb-4 rounded-md bg-danger-bg p-3 text-label text-danger">
          {rangeError}
        </p>
      ) : null}
      {connection.data && !connected ? (
        <p role="status" className="mb-4 rounded-md bg-info-bg p-3 text-label text-info">
          {t("reconNotConnected")}
        </p>
      ) : null}
      <FormError error={push.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />

      {problem ? null : (
        <QueryState query={recon}>
          {(rows) => {
            const states = rows.map((r) => reconState(r));
            const counts = {
              matched: states.filter((s) => s === "matched").length,
              attention: states.filter((s) => s === "variance" || s === "failed").length,
              notSynced: states.filter((s) => s === "not_synced").length,
            };
            if (rows.length === 0) {
              return (
                <EmptyState
                  icon={<CheckCircleIcon className="size-10" />}
                  title={t("reconEmptyTitle")}
                  body={t("reconEmptyBody")}
                />
              );
            }
            return (
              <div className="flex flex-col gap-3">
                <p role="status" className="text-body text-muted" data-testid="recon-summary">
                  {t("reconSummary", {
                    matched: counts.matched,
                    attention: counts.attention,
                    notSynced: counts.notSynced,
                  })}
                </p>
                <Table aria-label={t("reconTitle")}>
                  <THead>
                    <Tr>
                      <Th>{t("businessDay")}</Th>
                      <Th>{t("status")}</Th>
                      <Th numeric>{t("orionNetSales")}</Th>
                      <Th numeric>{t("syncedNetSales")}</Th>
                      <Th>{t("differences")}</Th>
                      <Th>
                        <span className="sr-only">{t("actions")}</span>
                      </Th>
                    </Tr>
                  </THead>
                  <TBody>
                    {rows.map((row: ReconRow) => {
                      const state = reconState(row);
                      const diffs = varianceEntries(row.variance);
                      const orion = num(row.orion, "net_sales");
                      const synced = num(row.synced, "net_sales");
                      return (
                        <Tr key={row.business_day}>
                          <Td className="font-medium">{fmt.date(row.business_day)}</Td>
                          <Td>
                            <Badge
                              tone={reconTone(state)}
                              icon={
                                state === "variance" || state === "failed" ? (
                                  <WarningIcon aria-hidden className="size-3.5" />
                                ) : undefined
                              }
                            >
                              {t(`recon_${state}`)}
                            </Badge>
                          </Td>
                          <Td numeric>{orion === null ? "—" : money(orion)}</Td>
                          <Td numeric>{synced === null ? "—" : money(synced)}</Td>
                          <Td>
                            {diffs.length === 0 ? (
                              <span className="text-muted">—</span>
                            ) : (
                              <ul className="flex flex-col gap-0.5 text-label">
                                {diffs.map(([key, amount]) => (
                                  <li key={key}>
                                    {t(`variance_${key}`)}:{" "}
                                    <span className="tabular font-medium text-warning">
                                      {amount > 0 ? "+" : "−"}
                                      {money(Math.abs(amount))}
                                    </span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </Td>
                          <Td className="text-right">
                            {canSync && connected && state !== "matched" && row.business_day < today ? (
                              <Button
                                size="sm"
                                variant="ghost"
                                loading={push.isPending && push.variables === row.business_day}
                                onClick={() =>
                                  push.mutate(row.business_day, {
                                    onSuccess: (s) =>
                                      toast({
                                        tone: s.status === "synced" ? "success" : "info",
                                        title: t(`pushResult_${s.status}`),
                                      }),
                                  })
                                }
                              >
                                {state === "variance" ? t("pushAgain") : t("pushDayShort")}
                                <span className="sr-only"> {fmt.date(row.business_day)}</span>
                              </Button>
                            ) : null}
                          </Td>
                        </Tr>
                      );
                    })}
                  </TBody>
                </Table>
              </div>
            );
          }}
        </QueryState>
      )}
    </section>
  );
}
