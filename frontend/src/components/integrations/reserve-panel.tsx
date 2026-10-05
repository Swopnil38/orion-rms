"use client";

import { CalendarCheckIcon, PlugsConnectedIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, QueryState, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  useGoogleBookings,
  usePartnerConnections,
  useUpdatePartnerConnection,
  type PartnerConnection,
} from "@/lib/api/partners";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

import { ConnectionForm } from "./connection-form";
import {
  readReserveOptions,
  reserveFromForm,
  reserveProblems,
  slotsPerDay,
  type ReserveField,
  type ReserveOptions,
} from "./logic";

/** INT-09: Reserve with Google. Which times Google may offer, and the guests who booked that way. */
export function ReservePanel({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const canManage = useCan("partners.manage");
  const connections = usePartnerConnections(locationId);
  const [editing, setEditing] = useState(false);

  if (connections.isPending) return <TableSkeleton rows={3} />;
  if (connections.isError) return <LoadError error={connections.error} onRetry={() => void connections.refetch()} />;
  const connection = connections.data.find((c) => c.provider === "google_reserve") ?? null;

  const sheet = (
    <Sheet
      open={editing}
      onOpenChange={setEditing}
      title={connection ? t("editStore") : t("connectReserve")}
      closeLabel={tc("close")}
    >
      {editing ? (
        <ConnectionForm
          key={connection?.id ?? "new"}
          locationId={locationId}
          connection={connection}
          providers={["google_reserve"]}
          autoAccept={false}
          onDone={() => setEditing(false)}
        />
      ) : null}
    </Sheet>
  );

  if (!connection) {
    return (
      <section aria-label={t("reserveTitle")}>
        <SectionToolbar title={t("reserveTitle")} description={t("reserveHelp")} />
        <EmptyState
          icon={<PlugsConnectedIcon className="size-10" />}
          title={t("reserveEmptyTitle")}
          body={canManage ? t("reserveEmptyBody") : t("reserveEmptyViewer")}
          action={
            canManage ? (
              <Button variant="primary" onClick={() => setEditing(true)}>
                {t("connectReserve")}
              </Button>
            ) : null
          }
        />
        {sheet}
      </section>
    );
  }

  return (
    <div className="flex flex-col gap-10">
      <section aria-label={t("reserveTitle")}>
        <SectionToolbar
          title={t("reserveTitle")}
          description={t("reserveHelp")}
          actions={canManage ? <Button onClick={() => setEditing(true)}>{t("editStore")}</Button> : null}
        />
        <ReserveStatus connection={connection} />
        {sheet}
      </section>
      <ReserveOptionsForm
        // Remount when the saved options change so the form never shows stale values.
        key={JSON.stringify(connection.options)}
        locationId={locationId}
        connection={connection}
        canManage={canManage}
      />
      <BookingsSection locationId={locationId} />
    </div>
  );
}

function ReserveStatus({ connection }: { connection: PartnerConnection }) {
  const t = useTranslations("integrations");
  const fmt = useLocationFormat();
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 rounded-md border border-border bg-surface p-4 text-body">
      <dt className="text-muted">{t("status")}</dt>
      <dd className="flex flex-wrap gap-1">
        <Badge tone={connection.enabled ? "success" : "neutral"}>{connection.enabled ? t("on") : t("off")}</Badge>
        {!connection.has_credentials ? <Badge tone="warning">{t("noSecret")}</Badge> : null}
      </dd>
      <dt className="text-muted">{t("storeId")}</dt>
      <dd className="font-mono text-label">{connection.store_id}</dd>
      <dt className="text-muted">{t("requestsPath")}</dt>
      <dd>
        <code className="font-mono text-label break-all">{connection.webhook_path}</code>
        <p className="text-caption text-muted">{t("requestsPathHelp")}</p>
      </dd>
      <dt className="text-muted">{t("lastFeed")}</dt>
      <dd>{connection.last_feed_at ? fmt.dateTime(connection.last_feed_at) : t("never")}</dd>
    </dl>
  );
}

const FIELDS: readonly { key: ReserveField; type: "number" | "time"; helper?: true }[] = [
  { key: "slot_minutes", type: "number", helper: true },
  { key: "service_start", type: "time" },
  { key: "service_end", type: "time" },
  { key: "max_party_size", type: "number", helper: true },
  { key: "lead_minutes", type: "number", helper: true },
  { key: "horizon_days", type: "number", helper: true },
];

function ReserveOptionsForm({
  locationId,
  connection,
  canManage,
}: {
  locationId: string;
  connection: PartnerConnection;
  canManage: boolean;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const update = useUpdatePartnerConnection(locationId);
  const saved: ReserveOptions = readReserveOptions(connection.options);
  const [form, setForm] = useState<Record<ReserveField, string>>({
    slot_minutes: String(saved.slot_minutes),
    service_start: saved.service_start,
    service_end: saved.service_end,
    max_party_size: String(saved.max_party_size),
    lead_minutes: String(saved.lead_minutes),
    horizon_days: String(saved.horizon_days),
  });
  const [shown, setShown] = useState(false);
  const problems = reserveProblems(form);
  const valid = Object.keys(problems).length === 0;
  const preview = valid ? slotsPerDay(reserveFromForm(form)) : null;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setShown(true);
    if (!valid) return;
    try {
      // The saved options change this form's key, which remounts it while the list refetches, so
      // the toast cannot hang off a mutate() callback (those are dropped on unmount).
      await update.mutateAsync({ id: connection.id, body: { options: { ...reserveFromForm(form) } } });
      toast({ tone: "success", title: t("reserveSaved") });
    } catch {
      // The failure is shown by the form error below.
    }
  };

  return (
    <section aria-label={t("reserveSettingsTitle")}>
      <SectionToolbar title={t("reserveSettingsTitle")} description={t("reserveSettingsHelp")} />
      <form
        onSubmit={(event) => void submit(event)}
        noValidate
        className="flex max-w-2xl flex-col gap-4 rounded-lg border border-border bg-surface p-6 shadow-1"
      >
        <fieldset disabled={!canManage} className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2">
          {FIELDS.map(({ key, type, helper }) => (
            <Input
              key={key}
              label={t(`reserve_${key}`)}
              type={type}
              inputMode={type === "number" ? "numeric" : undefined}
              value={form[key]}
              onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
              helper={helper ? t(`reserve_${key}_help`) : undefined}
              error={
                (shown || form[key] !== String(saved[key])) && problems[key]
                  ? t(`reserveProblem_${problems[key]}`)
                  : fieldError(update.error, "options")
              }
            />
          ))}
        </fieldset>
        {preview !== null ? (
          <p role="status" className="text-label text-muted">
            {t("slotsPreview", { count: preview })}
          </p>
        ) : null}
        <FormError
          error={update.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        {canManage ? (
          <div className="flex justify-end">
            <Button type="submit" variant="primary" loading={update.isPending}>
              {t("saveSettings")}
            </Button>
          </div>
        ) : null}
      </form>
    </section>
  );
}

function BookingsSection({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const fmt = useLocationFormat();
  const bookings = useGoogleBookings(locationId);
  return (
    <section aria-label={t("bookingsTitle")}>
      <SectionToolbar title={t("bookingsTitle")} description={t("bookingsHelp")} />
      <QueryState query={bookings}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState
              icon={<CalendarCheckIcon className="size-10" />}
              title={t("bookingsEmptyTitle")}
              body={t("bookingsEmptyBody")}
            />
          ) : (
            <Table aria-label={t("bookingsTitle")}>
              <THead>
                <Tr>
                  <Th>{t("bookedFor")}</Th>
                  <Th numeric>{t("partySize")}</Th>
                  <Th>{t("status")}</Th>
                  <Th>{t("bookedOn")}</Th>
                </Tr>
              </THead>
              <TBody>
                {rows.map((b) => (
                  <Tr key={b.booking_id}>
                    <Td className="font-medium">{fmt.dateTime(b.starts_at)}</Td>
                    <Td numeric>{b.party_size}</Td>
                    <Td>
                      <Badge tone={b.status === "canceled" || b.status === "no_show" ? "neutral" : "success"}>
                        {t.has(`bookingStatus_${b.status}`) ? t(`bookingStatus_${b.status}`) : b.status}
                      </Badge>
                    </Td>
                    <Td className="text-muted">{fmt.dateTime(b.created_at)}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )
        }
      </QueryState>
    </section>
  );
}
