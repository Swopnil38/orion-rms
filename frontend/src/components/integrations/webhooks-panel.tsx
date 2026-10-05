"use client";

import { PlusIcon, WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { useLocationFormat, type LocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField, CheckboxGroup } from "@/components/ui/checkbox-field";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, QueryState, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  WEBHOOK_DELIVERY_STATUSES,
  WEBHOOK_EVENT_TYPES,
  useCreateWebhookEndpoint,
  useDeleteWebhookEndpoint,
  useRedeliverWebhook,
  useRotateWebhookSecret,
  useTestWebhookEndpoint,
  useUpdateWebhookEndpoint,
  useWebhookDelivery,
  useWebhookDeliveries,
  useWebhookEndpoints,
  type WebhookDelivery,
  type WebhookEndpoint,
  type WebhookEventType,
} from "@/lib/api/integrations";
import { fieldError } from "@/lib/backoffice/forms";

import { deliveryTone, msgKey, webhookUrlProblem } from "./logic";
import { SecretDialog } from "./secret-dialog";

/** INT-10: webhook endpoints (signed with a secret shown once) and the delivery log. */
export function WebhooksPanel({ locationId }: { locationId: string }) {
  return (
    <div className="flex flex-col gap-10">
      <EndpointsSection locationId={locationId} />
      <DeliveryLog locationId={locationId} />
    </div>
  );
}

function EndpointsSection({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const endpoints = useWebhookEndpoints(locationId);
  const test = useTestWebhookEndpoint(locationId);
  const rotate = useRotateWebhookSecret(locationId);
  const remove = useDeleteWebhookEndpoint(locationId);
  const [editing, setEditing] = useState<WebhookEndpoint | "new" | null>(null);
  const [issued, setIssued] = useState<string | null>(null);
  const [rotating, setRotating] = useState<WebhookEndpoint | null>(null);
  const [deleting, setDeleting] = useState<WebhookEndpoint | null>(null);

  const action = (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newEndpoint")}
    </Button>
  );

  const sendTest = (endpoint: WebhookEndpoint) =>
    test.mutate(endpoint.id, {
      onSuccess: (delivery) =>
        toast({
          tone: delivery.status === "delivered" ? "success" : "info",
          title: t(`testResult_${delivery.status}`),
        }),
      onError: () => toast({ tone: "error", title: t("testFailed") }),
    });

  return (
    <section aria-label={t("endpointsTitle")}>
      <SectionToolbar title={t("endpointsTitle")} description={t("endpointsHelp")} actions={action} />
      {endpoints.isPending ? (
        <TableSkeleton />
      ) : endpoints.isError ? (
        <LoadError error={endpoints.error} onRetry={() => void endpoints.refetch()} />
      ) : endpoints.data.length === 0 ? (
        <EmptyState
          icon={<WarningIcon className="size-10" />}
          title={t("endpointsEmptyTitle")}
          body={t("endpointsEmptyBody")}
          action={action}
        />
      ) : (
        <Table aria-label={t("endpointsTitle")}>
          <THead>
            <Tr>
              <Th>{t("url")}</Th>
              <Th>{t("events")}</Th>
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {endpoints.data.map((e) => (
              <Tr key={e.id}>
                <Td className="min-w-64 py-3">
                  <div className="flex flex-col gap-1">
                    <code className="font-mono text-label break-all">{e.url}</code>
                    {e.description ? <span className="text-caption text-muted">{e.description}</span> : null}
                  </div>
                </Td>
                <Td>
                  <span className="flex flex-wrap gap-1">
                    {e.event_types.map((x) => (
                      <Badge key={x}>{t(`event_${msgKey(x)}`)}</Badge>
                    ))}
                  </span>
                </Td>
                <Td>
                  {e.is_active ? (
                    <Badge tone={e.consecutive_failures > 0 ? "warning" : "success"}>
                      {e.consecutive_failures > 0
                        ? t("endpointFailing", { count: e.consecutive_failures })
                        : t("endpointActive")}
                    </Badge>
                  ) : (
                    <div className="flex flex-col gap-1">
                      <Badge tone="danger" icon={<WarningIcon aria-hidden className="size-3.5" />}>
                        {t("endpointPaused")}
                      </Badge>
                      {e.disabled_reason ? <span className="text-caption text-muted">{e.disabled_reason}</span> : null}
                    </div>
                  )}
                </Td>
                <Td className="text-right">
                  <div className="flex justify-end gap-1 whitespace-nowrap">
                    <Button size="sm" variant="ghost" onClick={() => setEditing(e)}>
                      {t("edit")}
                      <span className="sr-only"> {e.url}</span>
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => sendTest(e)}
                      loading={test.isPending && test.variables === e.id}
                    >
                      {t("sendTest")}
                      <span className="sr-only"> {e.url}</span>
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setRotating(e)}>
                      {t("rotateSecret")}
                      <span className="sr-only"> {e.url}</span>
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setDeleting(e)}>
                      {t("delete")}
                      <span className="sr-only"> {e.url}</span>
                    </Button>
                  </div>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}

      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newEndpoint") : t("editEndpoint")}
        closeLabel={tc("close")}
      >
        {editing !== null ? (
          <EndpointForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            endpoint={editing === "new" ? null : editing}
            onCancel={() => setEditing(null)}
            onSaved={(secret) => {
              setEditing(null);
              if (secret) setIssued(secret);
              else toast({ tone: "success", title: t("endpointSaved") });
            }}
          />
        ) : null}
      </Sheet>

      <SecretDialog
        title={t("secretIssuedTitle")}
        description={t("secretIssuedBody")}
        secretLabel={t("signingSecret")}
        secret={issued}
        onClose={() => setIssued(null)}
      />

      <ConfirmDialog
        open={rotating !== null}
        onOpenChange={(open) => !open && setRotating(null)}
        title={t("rotateTitle")}
        body={t("rotateBody", { url: rotating?.url ?? "" })}
        confirmLabel={t("rotateSecret")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        tone="primary"
        pending={rotate.isPending}
        onConfirm={() => {
          if (!rotating) return;
          rotate.mutate(rotating.id, {
            onSuccess: (done) => {
              setRotating(null);
              setIssued(done.secret);
            },
            onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
          });
        }}
      />

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("deleteTitle")}
        body={t("deleteBody", { url: deleting?.url ?? "" })}
        confirmLabel={t("delete")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={remove.isPending}
        onConfirm={() => {
          if (!deleting) return;
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast({ tone: "success", title: t("endpointDeleted") });
              setDeleting(null);
            },
            onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
          });
        }}
      />
    </section>
  );
}

function EndpointForm({
  locationId,
  endpoint,
  onCancel,
  onSaved,
}: {
  locationId: string;
  endpoint: WebhookEndpoint | null;
  onCancel: () => void;
  /** Gets the signing secret when an endpoint was just created, otherwise null. */
  onSaved: (secret: string | null) => void;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const create = useCreateWebhookEndpoint(locationId);
  const update = useUpdateWebhookEndpoint(locationId);
  const mutation = endpoint ? update : create;
  const [url, setUrl] = useState(endpoint?.url ?? "");
  const [description, setDescription] = useState(endpoint?.description ?? "");
  const [events, setEvents] = useState<WebhookEventType[]>(
    (endpoint?.event_types ?? []).filter((e): e is WebhookEventType =>
      WEBHOOK_EVENT_TYPES.includes(e as WebhookEventType),
    ),
  );
  const [active, setActive] = useState(endpoint?.is_active ?? true);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    const problem = webhookUrlProblem(url);
    if (problem) next.url = t(`urlProblem_${problem}`);
    if (events.length === 0) next.events = t("eventsRequired");
    setErrors(next);
    if (Object.keys(next).length) return;
    const body = { url: url.trim(), description: description.trim(), event_types: events };
    if (endpoint) {
      update.mutate({ id: endpoint.id, body: { ...body, is_active: active } }, { onSuccess: () => onSaved(null) });
    } else {
      create.mutate(body, { onSuccess: (created) => onSaved(created.secret) });
    }
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("url")}
        type="url"
        inputMode="url"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        helper={t("urlHelp")}
        error={errors.url ?? fieldError(mutation.error, "url")}
      />
      <Input
        label={t("description")}
        value={description}
        onChange={(e) => setDescription(e.target.value)}
        error={fieldError(mutation.error, "description")}
      />
      <div className="flex flex-col gap-1">
        <CheckboxGroup
          legend={t("events")}
          columns={1}
          options={WEBHOOK_EVENT_TYPES.map((x) => ({ value: x, label: t(`event_${msgKey(x)}`) }))}
          value={events}
          onChange={setEvents}
        />
        {errors.events ? (
          <p role="alert" className="text-caption text-danger">
            {errors.events}
          </p>
        ) : null}
      </div>
      {endpoint ? (
        <CheckboxField
          label={t("endpointEnabled")}
          description={t("endpointEnabledHelp")}
          checked={active}
          onChange={(e) => setActive(e.target.checked)}
        />
      ) : null}
      <FormError
        error={mutation.error}
        fallback={tc("errorGeneric")}
        referenceLabel={(id) => tc("reference", { id })}
      />
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel} disabled={mutation.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={mutation.isPending}>
          {endpoint ? t("saveEndpoint") : t("createEndpoint")}
        </Button>
      </div>
    </form>
  );
}

function DeliveryLog({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const endpoints = useWebhookEndpoints(locationId);
  const [endpointId, setEndpointId] = useState("");
  const [status, setStatus] = useState("");
  const deliveries = useWebhookDeliveries(locationId, endpointId, status);
  const [openId, setOpenId] = useState<string | null>(null);
  const urlOf = (id: string) => endpoints.data?.find((e) => e.id === id)?.url ?? "";

  return (
    <section aria-label={t("deliveriesTitle")}>
      <SectionToolbar title={t("deliveriesTitle")} description={t("deliveriesHelp")} />
      <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 md:max-w-xl">
        <SelectField
          label={t("filterEndpoint")}
          value={endpointId}
          onChange={(e) => setEndpointId(e.target.value)}
          placeholder={t("allEndpoints")}
          options={(endpoints.data ?? []).map((e) => ({ value: e.id, label: e.url }))}
        />
        <SelectField
          label={t("filterStatus")}
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          placeholder={t("allStatuses")}
          options={WEBHOOK_DELIVERY_STATUSES.map((s) => ({ value: s, label: t(`delivery_${s}`) }))}
        />
      </div>
      <QueryState query={deliveries}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState
              icon={<WarningIcon className="size-10" />}
              title={t("deliveriesEmptyTitle")}
              body={t("deliveriesEmptyBody")}
            />
          ) : (
            <Table aria-label={t("deliveriesTitle")}>
              <THead>
                <Tr>
                  <Th>{t("when")}</Th>
                  <Th>{t("event")}</Th>
                  <Th>{t("url")}</Th>
                  <Th>{t("status")}</Th>
                  <Th numeric>{t("attempts")}</Th>
                  <Th>
                    <span className="sr-only">{t("actions")}</span>
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {rows.map((d) => (
                  <Tr key={d.id}>
                    <Td className="text-muted">{fmt.dateTime(d.created_at)}</Td>
                    <Td>{eventLabel(t, d.event_type)}</Td>
                    <Td className="font-mono text-label break-all text-muted">{urlOf(d.endpoint_id) || "—"}</Td>
                    <Td>
                      <Badge tone={deliveryTone(d.status)}>{t(`delivery_${d.status}`)}</Badge>
                    </Td>
                    <Td numeric>{d.attempts}</Td>
                    <Td className="text-right">
                      <Button size="sm" variant="ghost" onClick={() => setOpenId(d.id)}>
                        {t("details")}
                        <span className="sr-only">
                          {" "}
                          {eventLabel(t, d.event_type)} {fmt.dateTime(d.created_at)}
                        </span>
                      </Button>
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )
        }
      </QueryState>
      <Sheet
        open={openId !== null}
        onOpenChange={(open) => !open && setOpenId(null)}
        title={t("deliveryDetail")}
        closeLabel={tc("close")}
      >
        {openId ? <DeliveryDetail locationId={locationId} id={openId} fmt={fmt} urlOf={urlOf} /> : null}
      </Sheet>
    </section>
  );
}

function eventLabel(t: ReturnType<typeof useTranslations>, type: string): string {
  const key = `event_${msgKey(type)}`;
  return t.has(key) ? t(key) : type;
}

function DeliveryDetail({
  locationId,
  id,
  fmt,
  urlOf,
}: {
  locationId: string;
  id: string;
  fmt: LocationFormat;
  urlOf: (id: string) => string;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const detail = useWebhookDelivery(locationId, id);
  const redeliver = useRedeliverWebhook(locationId);

  return (
    <QueryState query={detail}>
      {(d) => (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-body">
            <dt className="text-muted">{t("event")}</dt>
            <dd>{eventLabel(t, d.event_type)}</dd>
            <dt className="text-muted">{t("url")}</dt>
            <dd className="font-mono text-label break-all">{urlOf(d.endpoint_id) || "—"}</dd>
            <dt className="text-muted">{t("status")}</dt>
            <dd>
              <Badge tone={deliveryTone(d.status)}>{t(`delivery_${d.status}`)}</Badge>
            </dd>
            {d.next_attempt_at ? (
              <>
                <dt className="text-muted">{t("nextAttempt")}</dt>
                <dd>{fmt.dateTime(d.next_attempt_at)}</dd>
              </>
            ) : null}
            {d.last_error ? (
              <>
                <dt className="text-muted">{t("lastError")}</dt>
                <dd className="break-words text-danger">{d.last_error}</dd>
              </>
            ) : null}
          </dl>

          <div>
            <h3 className="mb-2 text-h3 font-semibold">{t("attemptLog")}</h3>
            {d.attempt_log.length === 0 ? (
              <p className="text-body text-muted">{t("noAttempts")}</p>
            ) : (
              <Table aria-label={t("attemptLog")}>
                <THead>
                  <Tr>
                    <Th numeric>{t("attemptNumber")}</Th>
                    <Th>{t("when")}</Th>
                    <Th>{t("response")}</Th>
                    <Th numeric>{t("duration")}</Th>
                  </Tr>
                </THead>
                <TBody>
                  {d.attempt_log.map((a) => (
                    <Tr key={a.number}>
                      <Td numeric>{a.number}</Td>
                      <Td className="text-muted">{fmt.dateTimeFull(a.created_at)}</Td>
                      <Td>{a.status_code ?? a.error ?? "—"}</Td>
                      <Td numeric>{t("milliseconds", { count: a.duration_ms })}</Td>
                    </Tr>
                  ))}
                </TBody>
              </Table>
            )}
          </div>

          <div>
            <h3 className="mb-2 text-h3 font-semibold">{t("payload")}</h3>
            <pre
              className="max-h-64 overflow-auto rounded-sm bg-surface-sunken p-3 font-mono text-caption"
              tabIndex={0}
            >
              {JSON.stringify(d.payload, null, 2)}
            </pre>
          </div>

          <FormError
            error={redeliver.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(x) => tc("reference", { id: x })}
          />
          <div className="flex justify-end">
            <Button
              variant="primary"
              loading={redeliver.isPending}
              onClick={() =>
                redeliver.mutate(d.id, {
                  onSuccess: (sent: WebhookDelivery) =>
                    toast({
                      tone: sent.status === "delivered" ? "success" : "info",
                      title: t(`testResult_${sent.status}`),
                    }),
                })
              }
            >
              {t("redeliver")}
            </Button>
          </div>
        </div>
      )}
    </QueryState>
  );
}
