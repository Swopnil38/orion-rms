"use client";

import { BellSimpleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { SelectField } from "@/components/ui/select-field";
import { QueryState } from "@/components/ui/query-state";
import { ALERT_DOMAINS, useAlerts, type AlertSeverity, type AlertStatus } from "@/lib/api/intelligence";
import { useSurface } from "@/lib/surface";

import { AlertCard } from "./alert-card";

const STATUSES: readonly AlertStatus[] = ["open", "snoozed", "approved", "dismissed", "expired", "all"];
const SEVERITIES: readonly AlertSeverity[] = ["critical", "warning", "info"];

/**
 * The alerts feed (PLT-07): what the server says this person may see, newest first, with the
 * recommendation cards that carry each alert's explanation, evidence and actions.
 * `fixedDomain` narrows it to one intelligence domain (the Vault and Vanguard screens).
 */
export function AlertsFeed({
  fixedDomain,
  emptyTitle,
  emptyBody,
}: {
  fixedDomain?: string;
  emptyTitle?: string;
  emptyBody?: string;
}) {
  const t = useTranslations("intelligence");
  const { location } = useSurface();
  const [status, setStatus] = useState<AlertStatus>("open");
  const [domain, setDomain] = useState("");
  const [severity, setSeverity] = useState<AlertSeverity | "">("");
  const query = useAlerts(location.id, {
    status,
    domain: fixedDomain ?? (domain || undefined),
    severity: severity || undefined,
  });

  return (
    <div className="flex flex-col gap-6">
      <div
        className="grid grid-cols-1 gap-4 rounded-lg border border-border bg-surface p-4 shadow-1 sm:grid-cols-3"
        role="group"
        aria-label={t("filters")}
      >
        <SelectField
          label={t("filterStatus")}
          value={status}
          onChange={(e) => setStatus(e.target.value as AlertStatus)}
          options={STATUSES.map((s) => ({ value: s, label: t(`statusFilter.${s}`) }))}
        />
        {fixedDomain ? null : (
          <SelectField
            label={t("filterDomain")}
            value={domain}
            placeholder={t("allDomains")}
            onChange={(e) => setDomain(e.target.value)}
            options={ALERT_DOMAINS.map((d) => ({ value: d, label: t(`domain.${d}`) }))}
          />
        )}
        <SelectField
          label={t("filterSeverity")}
          value={severity}
          placeholder={t("allSeverities")}
          onChange={(e) => setSeverity(e.target.value as AlertSeverity | "")}
          options={SEVERITIES.map((s) => ({ value: s, label: t(`severity.${s}`) }))}
        />
      </div>
      <QueryState query={query}>
        {(data) => {
          const rows = data.pages.flatMap((page) => page.results);
          if (rows.length === 0) {
            return (
              <EmptyState
                icon={<BellSimpleIcon className="size-10" />}
                title={emptyTitle ?? t("emptyTitle")}
                body={emptyBody ?? t("emptyBody")}
              />
            );
          }
          return (
            <>
              <ul className="flex flex-col gap-5" aria-label={t("feedLabel")}>
                {rows.map((rec) => (
                  <li key={rec.id}>
                    <AlertCard rec={rec} />
                  </li>
                ))}
              </ul>
              {query.hasNextPage ? (
                <Button
                  className="self-start"
                  loading={query.isFetchingNextPage}
                  onClick={() => void query.fetchNextPage()}
                >
                  {t("loadMore")}
                </Button>
              ) : null}
            </>
          );
        }}
      </QueryState>
    </div>
  );
}
