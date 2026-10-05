"use client";

import { CheckCircleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { QueryState } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { usePartnerJobs, useRetryPartnerJob } from "@/lib/api/partners";
import { useCan } from "@/lib/surface";

import { jobTone } from "./logic";

type Filter = "attention" | "pending" | "dead" | "done";
const FILTERS: readonly Filter[] = ["attention", "pending", "dead", "done"];

/**
 * The failure queue: every call to a partner is a job that retries with backoff. Waiting jobs
 * will try again by themselves; failed-for-good jobs stay here until someone retries them.
 */
export function FailuresPanel({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const canOperate = useCan("partners.operate");
  const [filter, setFilter] = useState<Filter>("attention");
  const jobs = usePartnerJobs(locationId, filter === "attention" ? "" : filter);
  const retry = useRetryPartnerJob(locationId);

  return (
    <section aria-label={t("failuresTitle")}>
      <SectionToolbar title={t("failuresTitle")} description={t("failuresHelp")} />
      <div className="mb-4 max-w-xs">
        <SelectField
          label={t("show")}
          value={filter}
          onChange={(e) => setFilter(e.target.value as Filter)}
          options={FILTERS.map((f) => ({ value: f, label: t(`jobFilter_${f}`) }))}
        />
      </div>
      <QueryState query={jobs}>
        {(all) => {
          const rows = filter === "attention" ? all.filter((j) => j.status !== "done") : all;
          if (rows.length === 0) {
            return (
              <EmptyState
                icon={<CheckCircleIcon className="size-10" />}
                title={t("failuresEmptyTitle")}
                body={t("failuresEmptyBody")}
              />
            );
          }
          return (
            <Table aria-label={t("failuresTitle")}>
              <THead>
                <Tr>
                  <Th>{t("when")}</Th>
                  <Th>{t("provider")}</Th>
                  <Th>{t("jobKind")}</Th>
                  <Th>{t("status")}</Th>
                  <Th numeric>{t("attempts")}</Th>
                  <Th>{t("lastError")}</Th>
                  <Th>
                    <span className="sr-only">{t("actions")}</span>
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {rows.map((j) => (
                  <Tr key={j.id}>
                    <Td className="text-muted">{fmt.dateTime(j.created_at)}</Td>
                    <Td>{t(`provider_${j.provider}`)}</Td>
                    <Td>{t(`jobKind_${j.kind}`)}</Td>
                    <Td>
                      <div className="flex flex-col gap-1">
                        <Badge tone={jobTone(j.status)}>{t(`job_${j.status}`)}</Badge>
                        {j.status === "pending" ? (
                          <span className="text-caption text-muted">
                            {t("retriesAt", { time: fmt.dateTime(j.next_attempt_at) })}
                          </span>
                        ) : null}
                      </div>
                    </Td>
                    <Td numeric>{j.attempts}</Td>
                    <Td className="max-w-72 break-words text-muted">{j.last_error || "—"}</Td>
                    <Td className="text-right">
                      {canOperate && j.status !== "done" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          loading={retry.isPending && retry.variables === j.id}
                          onClick={() =>
                            retry.mutate(j.id, {
                              onSuccess: () => toast({ tone: "success", title: t("jobRetried") }),
                              onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
                            })
                          }
                        >
                          {t("retryNow")}
                          <span className="sr-only">
                            {" "}
                            {t(`jobKind_${j.kind}`)} {fmt.dateTime(j.created_at)}
                          </span>
                        </Button>
                      ) : null}
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          );
        }}
      </QueryState>
    </section>
  );
}
