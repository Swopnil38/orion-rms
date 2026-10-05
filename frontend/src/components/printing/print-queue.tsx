"use client";

import { ArrowsClockwiseIcon, ListChecksIcon, WarningIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { JOB_STATUSES, usePrintJobs, useRetryJob, type PrintJobStatus } from "@/lib/api/printing";
import { useCan, useSurface } from "@/lib/surface";

export const STATUS_TONE: Record<PrintJobStatus, NonNullable<BadgeProps["tone"]>> = {
  queued: "neutral",
  claimed: "info",
  done: "success",
  dead: "danger",
};

/** Only a job that ran out of attempts can be retried, and only by someone with `print.manage`. */
export function canRetryJob(status: PrintJobStatus, canManage: boolean): boolean {
  return canManage && status === "dead";
}

/** INT-04: the print queue with each job's status; a manager retries dead jobs. */
export function PrintQueue({ locationId }: { locationId: string }) {
  const t = useTranslations("printing");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const canManage = useCan("print.manage");
  const [status, setStatus] = useState<PrintJobStatus | "">("");
  const jobs = usePrintJobs(locationId, status);
  const retry = useRetryJob(locationId);

  const retryJob = (id: string, title: string) =>
    retry.mutate(id, {
      onSuccess: () => toast({ tone: "success", title: t("retried", { title }) }),
      onError: (error) => toast({ tone: "error", title: error.message || tc("errorGeneric") }),
    });

  return (
    <section>
      <SectionToolbar
        title={t("queueTitle")}
        description={t("queueHelp")}
        actions={
          <div className="flex items-end gap-2">
            <SelectField
              label={t("filterStatus")}
              value={status}
              placeholder={t("allStatuses")}
              options={JOB_STATUSES.map((s) => ({ value: s, label: t(`status.${s}`) }))}
              onChange={(e) => setStatus(e.target.value as PrintJobStatus | "")}
            />
            <Button
              icon={<ArrowsClockwiseIcon aria-hidden className="size-5" />}
              loading={jobs.isFetching && !jobs.isPending}
              onClick={() => void jobs.refetch()}
            >
              {t("refresh")}
            </Button>
          </div>
        }
      />
      {jobs.isPending ? (
        <TableSkeleton rows={4} />
      ) : jobs.isError ? (
        <LoadError error={jobs.error} onRetry={() => void jobs.refetch()} />
      ) : jobs.data.length === 0 ? (
        <EmptyState
          icon={<ListChecksIcon className="size-10" />}
          title={t("queueEmptyTitle")}
          body={t("queueEmptyBody")}
        />
      ) : (
        <Table aria-label={t("queueTitle")}>
          <THead>
            <Tr>
              <Th>{t("job")}</Th>
              <Th>{t("printer")}</Th>
              <Th>{t("jobStatus")}</Th>
              <Th>{t("attempts")}</Th>
              <Th>{t("when")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {jobs.data.map((job) => (
              <Tr key={job.id}>
                <Td>
                  <span className="font-medium">{job.title || t(`jobKinds.${job.kind}`)}</span>
                  <span className="block text-caption text-muted">{t(`jobKinds.${job.kind}`)}</span>
                </Td>
                <Td>{job.printer_name}</Td>
                <Td>
                  <Badge
                    tone={STATUS_TONE[job.status]}
                    icon={job.status === "dead" ? <WarningIcon aria-hidden weight="bold" className="size-4" /> : null}
                  >
                    {t(`status.${job.status}`)}
                  </Badge>
                  {job.last_error && job.status !== "done" ? (
                    <span className="mt-1 block text-caption text-danger">{job.last_error}</span>
                  ) : null}
                </Td>
                <Td className="tabular">{job.attempts}</Td>
                <Td className="text-muted">
                  {format.dateTime(new Date(job.printed_at ?? job.created_at), {
                    dateStyle: "medium",
                    timeStyle: "short",
                    timeZone: location.timezone,
                  })}
                </Td>
                <Td className="text-right">
                  {canRetryJob(job.status, canManage) ? (
                    <Button
                      size="sm"
                      loading={retry.isPending && retry.variables === job.id}
                      aria-label={t("retryNamed", { title: job.title || t(`jobKinds.${job.kind}`) })}
                      onClick={() => retryJob(job.id, job.title)}
                    >
                      {tc("retry")}
                    </Button>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </section>
  );
}
