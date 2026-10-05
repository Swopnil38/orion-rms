"use client";

import { CaretDownIcon, CaretRightIcon, FunnelIcon, ListChecksIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { Fragment, useState, type FormEvent } from "react";

import { ErrorPanel, Skeleton } from "@/components/staff/query-state";
import { SelectField } from "@/components/staff/select-field";
import { addDays, fromZoned } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { AvatarInitials } from "@/components/ui/avatar-initials";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useAuditLog, type AuditEntry, type AuditFilters } from "@/lib/api/audit";
import { useEmployees } from "@/lib/api/staff";
import { cn } from "@/lib/cn";
import { useCan, useSurface } from "@/lib/surface";

import { diffEntries } from "./diff";

const EMPTY = { action: "", actorId: "", objectType: "", objectId: "", since: "", until: "" };

/** Read-only, filterable audit log (PLT-05). There is deliberately no edit or delete. */
export function AuditLogPage() {
  const t = useTranslations("auditLog");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const canSeeTeam = useCan("staff.view");
  const employees = useEmployees(location.id, canSeeTeam);
  const [form, setForm] = useState(EMPTY);
  const [filters, setFilters] = useState<AuditFilters>({});
  const query = useAuditLog(location.id, filters);
  const entries = query.data?.pages.flatMap((p) => p.results) ?? [];
  const set = (key: keyof typeof EMPTY) => (value: string) => setForm((f) => ({ ...f, [key]: value }));

  const apply = (event: FormEvent) => {
    event.preventDefault();
    const next: AuditFilters = {};
    if (form.action.trim()) next.action = form.action.trim();
    if (form.actorId) next.actor_id = Number(form.actorId);
    if (form.objectType.trim()) next.object_type = form.objectType.trim();
    if (form.objectId.trim()) next.object_id = form.objectId.trim();
    // Dates are whole days in the location's time zone; "until" includes that day.
    if (form.since) next.since = fromZoned(form.since, "00:00", fmt.timeZone);
    if (form.until) next.until = fromZoned(addDays(form.until, 1), "00:00", fmt.timeZone);
    setFilters(next);
  };
  const clear = () => {
    setForm(EMPTY);
    setFilters({});
  };

  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <form
        onSubmit={apply}
        aria-label={t("filters")}
        className="mb-8 grid grid-cols-1 gap-x-4 gap-y-4 rounded-lg border border-border bg-surface p-6 shadow-1 sm:grid-cols-2 xl:grid-cols-4"
      >
        <Input
          label={t("action")}
          value={form.action}
          onChange={(e) => set("action")(e.target.value)}
          helper={t("actionHelp")}
        />
        {canSeeTeam ? (
          <SelectField
            label={t("actor")}
            value={form.actorId}
            onChange={(e) => set("actorId")(e.target.value)}
            options={[
              { value: "", label: t("anyone") },
              ...(employees.data ?? []).map((e) => ({ value: String(e.user_id), label: e.name })),
            ]}
          />
        ) : null}
        <Input label={t("since")} type="date" value={form.since} onChange={(e) => set("since")(e.target.value)} />
        <Input label={t("until")} type="date" value={form.until} onChange={(e) => set("until")(e.target.value)} />
        <Input
          label={t("objectType")}
          value={form.objectType}
          onChange={(e) => set("objectType")(e.target.value)}
          helper={t("objectTypeHelp")}
        />
        <Input label={t("objectId")} value={form.objectId} onChange={(e) => set("objectId")(e.target.value)} />
        <div className="flex gap-2 sm:col-span-2 xl:col-span-4">
          <Button
            type="submit"
            variant="primary"
            icon={<FunnelIcon aria-hidden className="size-4" />}
            loading={query.isFetching && !query.isFetchingNextPage}
          >
            {t("apply")}
          </Button>
          <Button variant="ghost" onClick={clear}>
            {t("clear")}
          </Button>
        </div>
      </form>

      {query.isPending ? (
        <Skeleton rows={8} />
      ) : query.isError ? (
        <ErrorPanel error={query.error} onRetry={() => void query.refetch()} />
      ) : entries.length === 0 ? (
        <EmptyState icon={<ListChecksIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <div className="flex flex-col gap-4">
          <Table>
            <caption className="sr-only">{t("caption")}</caption>
            <THead>
              <Tr>
                <Th className="w-10">
                  <span className="sr-only">{t("details")}</span>
                </Th>
                <Th>{t("when")}</Th>
                <Th>{t("who")}</Th>
                <Th>{t("action")}</Th>
                <Th className="hidden md:table-cell">{t("object")}</Th>
                <Th>{t("reason")}</Th>
              </Tr>
            </THead>
            <TBody>
              {entries.map((entry) => (
                <AuditRow key={entry.id} entry={entry} />
              ))}
            </TBody>
          </Table>
          <div className="flex items-center gap-3">
            {query.hasNextPage ? (
              <Button loading={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
                {t("loadMore")}
              </Button>
            ) : (
              <span className="text-label text-muted">{t("end", { count: entries.length })}</span>
            )}
          </div>
        </div>
      )}
    </>
  );
}

function AuditRow({ entry }: { entry: AuditEntry }) {
  const t = useTranslations("auditLog");
  const fmt = useLocationFormat();
  const [open, setOpen] = useState(false);
  const id = `audit-${entry.id}`;
  const rows = open ? diffEntries(entry.before, entry.after) : [];
  return (
    <Fragment>
      <Tr>
        <Td>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={id}
            aria-label={t("toggleDetails", { action: entry.action })}
            onClick={() => setOpen((o) => !o)}
            className="flex size-8 items-center justify-center rounded-sm hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
          >
            {open ? (
              <CaretDownIcon aria-hidden className="size-4" />
            ) : (
              <CaretRightIcon aria-hidden className="size-4" />
            )}
          </button>
        </Td>
        <Td className="tabular whitespace-nowrap" title={entry.created_at}>
          {fmt.dateTime(entry.created_at)}
        </Td>
        <Td>
          <span className="flex items-center gap-2">
            {entry.actor_name ? <AvatarInitials name={entry.actor_name} className="size-7 text-caption" /> : null}
            {entry.actor_name || (entry.device_id ? t("device") : t("system"))}
          </span>
        </Td>
        <Td>
          <code className="rounded-sm bg-surface-sunken px-2 py-1 font-mono text-label">{entry.action}</code>
        </Td>
        <Td className="hidden font-mono text-caption text-muted md:table-cell">
          {entry.object_type} · {entry.object_id.slice(0, 8)}
        </Td>
        <Td className="max-w-64 truncate" title={entry.reason}>
          {entry.reason || "—"}
        </Td>
      </Tr>
      {open ? (
        <tr id={id} className="border-b border-border bg-surface-sunken">
          <td colSpan={6} className="px-4 py-3">
            <dl className="mb-3 grid grid-cols-1 gap-2 text-caption sm:grid-cols-3">
              <div>
                <dt className="text-muted">{t("exactTime")}</dt>
                <dd className="tabular">{fmt.dateTimeFull(entry.created_at)}</dd>
              </div>
              <div>
                <dt className="text-muted">{t("object")}</dt>
                <dd className="font-mono break-all">
                  {entry.object_type} {entry.object_id}
                </dd>
              </div>
              <div>
                <dt className="text-muted">{t("requestId")}</dt>
                <dd className="font-mono break-all select-all">{entry.request_id || "—"}</dd>
              </div>
            </dl>
            {rows.length === 0 ? (
              <p className="text-label text-muted">{t("noValues")}</p>
            ) : (
              <table className="w-full table-fixed border-collapse text-label">
                <caption className="sr-only">{t("diffCaption", { action: entry.action })}</caption>
                <thead>
                  <tr className="text-left text-muted">
                    <th scope="col" className="w-1/4 py-1 pr-2 font-medium">
                      {t("field")}
                    </th>
                    <th scope="col" className="py-1 pr-2 font-medium">
                      {t("before")}
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      {t("after")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.key} className="border-t border-border align-top">
                      <th scope="row" className="py-1 pr-2 text-left font-mono font-normal break-all">
                        {r.key}
                        {r.kind !== "same" ? <span className="sr-only"> ({t(`kind_${r.kind}`)})</span> : null}
                      </th>
                      <td
                        className={cn(
                          "py-1 pr-2 font-mono break-all",
                          (r.kind === "changed" || r.kind === "removed") && "bg-danger-bg text-danger line-through",
                          r.kind === "same" && "text-muted",
                        )}
                      >
                        {r.before || "—"}
                      </td>
                      <td
                        className={cn(
                          "py-1 font-mono break-all",
                          (r.kind === "changed" || r.kind === "added") && "bg-success-bg text-success",
                          r.kind === "same" && "text-muted",
                        )}
                      >
                        {r.after || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}
