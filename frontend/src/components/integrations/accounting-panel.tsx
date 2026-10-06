"use client";

import { LinkSimpleIcon, PlugsConnectedIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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
  ACCOUNTING_PROVIDERS,
  useAccountingConnection,
  useAccountingMapping,
  useAuthorizeUrl,
  useConnectAccounting,
  useDisconnectAccounting,
  useExternalAccounts,
  useJournalPreview,
  useJournalSync,
  useJournalSyncs,
  usePushDay,
  useRetrySync,
  useSaveAccountingMapping,
  type AccountingConnection,
  type AccountingProvider,
  type JournalSync,
} from "@/lib/api/accounting";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

import { addDays, changedMapping, isDay, mappingProgress, syncTone } from "./logic";
import { useMinorMoney } from "./use-minor-money";

/** FIN-06: connect the books, map ORION's posting keys to accounts, push days and read the sync log. */
export function AccountingPanel({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const connection = useAccountingConnection(locationId);
  return (
    <div className="flex flex-col gap-10">
      <p role="note" className="rounded-md bg-info-bg p-3 text-label text-info">
        {t("ownBooksNote")}
      </p>
      <section aria-label={t("connectionTitle")}>
        <SectionToolbar title={t("connectionTitle")} description={t("connectionHelp")} />
        <QueryState query={connection}>{(c) => <ConnectionCard locationId={locationId} connection={c} />}</QueryState>
      </section>
      {connection.data?.connected ? (
        <>
          <MappingEditor locationId={locationId} />
          <SyncSection locationId={locationId} />
        </>
      ) : null}
    </div>
  );
}

function ConnectionCard({ locationId, connection }: { locationId: string; connection: AccountingConnection }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const canManage = useCan("accounting.manage");
  const disconnect = useDisconnectAccounting(locationId);
  const [connecting, setConnecting] = useState(false);
  const [confirming, setConfirming] = useState(false);

  if (!connection.connected || connection.needs_reauth) {
    return (
      <div className="flex flex-col gap-4">
        {connection.needs_reauth ? (
          <p role="alert" className="rounded-md bg-warning-bg p-3 text-body text-warning">
            {t("needsReauth", { provider: t(`provider_${connection.provider}`) })}
          </p>
        ) : null}
        {!connection.connected ? (
          <EmptyState
            icon={<PlugsConnectedIcon className="size-10" />}
            title={t("notConnectedTitle")}
            body={canManage ? t("notConnectedBody") : t("notConnectedViewer")}
            action={
              canManage ? (
                <Button variant="primary" onClick={() => setConnecting(true)}>
                  {t("connect")}
                </Button>
              ) : null
            }
          />
        ) : canManage ? (
          <div>
            <Button variant="primary" onClick={() => setConnecting(true)}>
              {t("reconnect")}
            </Button>
          </div>
        ) : null}
        <Sheet open={connecting} onOpenChange={setConnecting} title={t("connect")} closeLabel={tc("close")}>
          {connecting ? (
            <ConnectForm
              locationId={locationId}
              initialProvider={(connection.provider as AccountingProvider) || "qbo"}
              onDone={() => setConnecting(false)}
            />
          ) : null}
        </Sheet>
      </div>
    );
  }

  return (
    <Card className="flex flex-wrap items-center justify-between gap-6">
      <div className="flex items-center gap-4">
        <span
          aria-hidden
          className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-success-bg text-success"
        >
          <PlugsConnectedIcon className="size-6" />
        </span>
        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-label text-muted">
          <div className="flex w-full flex-col">
            <dt className="sr-only">{t("provider")}</dt>
            <dd className="flex items-center gap-2 text-h3 font-semibold tracking-tight text-text">
              {t(`provider_${connection.provider}`)}
              <Badge tone="success">{t("connected")}</Badge>
            </dd>
          </div>
          {connection.tenant_id ? (
            <div className="flex gap-1">
              <dt>{t("tenantId")}</dt>
              <dd className="font-mono text-text">{connection.tenant_id}</dd>
            </div>
          ) : null}
          {connection.connected_at ? (
            <div className="flex gap-1">
              <dt>{t("connectedAt")}</dt>
              <dd className="text-text">{fmt.dateTime(connection.connected_at)}</dd>
            </div>
          ) : null}
        </dl>
      </div>
      {canManage ? <Button onClick={() => setConfirming(true)}>{t("disconnect")}</Button> : null}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t("disconnectTitle")}
        body={t("disconnectBody")}
        confirmLabel={t("disconnect")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={disconnect.isPending}
        onConfirm={() =>
          // Disconnecting swaps this branch out while the queries refetch; mutateAsync keeps the
          // follow-up alive where mutate() callbacks would be dropped on unmount.
          void disconnect.mutateAsync().then(
            () => {
              setConfirming(false);
              toast({ tone: "success", title: t("disconnected") });
            },
            () => toast({ tone: "error", title: tc("errorGeneric") }),
          )
        }
      />
    </Card>
  );
}

/**
 * The OAuth hand-off: ORION issues a sign-in link and a state value, the owner signs in at the
 * provider, and the provider returns a code that is exchanged for tokens on the server. Tokens
 * never reach the browser.
 */
function ConnectForm({
  locationId,
  initialProvider,
  onDone,
}: {
  locationId: string;
  initialProvider: AccountingProvider;
  onDone: () => void;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const authorize = useAuthorizeUrl(locationId);
  const connect = useConnectAccounting(locationId);
  const [provider, setProvider] = useState<AccountingProvider>(initialProvider);
  const [code, setCode] = useState("");
  const [tenant, setTenant] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const link = authorize.data;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!link) return;
    const next: Record<string, string> = {};
    if (!code.trim()) next.code = t("codeRequired");
    if (provider === "xero" && !tenant.trim()) next.tenant = t("tenantRequired");
    setErrors(next);
    if (Object.keys(next).length) return;
    try {
      // Connecting flips the card to its connected state, which unmounts this form while the
      // queries refetch, so the follow-up cannot hang off a mutate() callback (dropped on unmount).
      await connect.mutateAsync({ provider, code: code.trim(), state: link.state, tenant_id: tenant.trim() });
      toast({ tone: "success", title: t("connectedToast", { provider: t(`provider_${provider}`) }) });
      onDone();
    } catch {
      // The failure is shown by the form error below. The server spends the sign-in state on any
      // attempt, so a retry needs a fresh link: lock the code field until one is issued.
      authorize.reset();
      setCode("");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <ol className="flex flex-col gap-4">
        <li className="flex flex-col gap-2">
          <h3 className="text-h3 font-semibold">{t("connectStep1")}</h3>
          <SelectField
            label={t("provider")}
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value as AccountingProvider);
              authorize.reset();
            }}
            options={ACCOUNTING_PROVIDERS.map((p) => ({ value: p, label: t(`provider_${p}`) }))}
          />
          <div>
            <Button
              icon={<LinkSimpleIcon aria-hidden className="size-4" />}
              loading={authorize.isPending}
              onClick={() => authorize.mutate(provider)}
            >
              {t("getSignInLink")}
            </Button>
          </div>
          <FormError
            error={authorize.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
          {link ? (
            <p className="text-body">
              <a
                href={link.url}
                target="_blank"
                rel="noreferrer noopener"
                className="font-medium text-primary underline underline-offset-2"
              >
                {t("openProvider", { provider: t(`provider_${provider}`) })}
              </a>
            </p>
          ) : null}
        </li>
        <li className="flex flex-col gap-2">
          <h3 className="text-h3 font-semibold">{t("connectStep2")}</h3>
          <form onSubmit={(event) => void submit(event)} noValidate className="flex flex-col gap-4">
            <fieldset disabled={!link} className="flex flex-col gap-4">
              <Input
                label={t("authCode")}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                helper={link ? t("authCodeHelp") : t("authCodeLocked")}
                error={errors.code ?? fieldError(connect.error, "code")}
              />
              {provider === "xero" ? (
                <Input
                  label={t("tenantId")}
                  value={tenant}
                  onChange={(e) => setTenant(e.target.value)}
                  autoComplete="off"
                  helper={t("tenantHelp")}
                  error={errors.tenant ?? fieldError(connect.error, "tenant_id")}
                />
              ) : null}
            </fieldset>
            <FormError
              error={connect.error}
              fallback={tc("errorGeneric")}
              referenceLabel={(id) => tc("reference", { id })}
            />
            <div className="flex justify-end gap-2">
              <Button onClick={onDone} disabled={connect.isPending}>
                {tc("cancel")}
              </Button>
              <Button type="submit" variant="primary" disabled={!link} loading={connect.isPending}>
                {t("connect")}
              </Button>
            </div>
          </form>
        </li>
      </ol>
    </div>
  );
}

function MappingEditor({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const canManage = useCan("accounting.manage");
  const mapping = useAccountingMapping(locationId);
  const accounts = useExternalAccounts(locationId, true);
  const save = useSaveAccountingMapping(locationId);
  const [draft, setDraft] = useState<Record<string, string>>({});

  const rows = mapping.data;
  const changes = useMemo(() => (rows ? changedMapping(rows, draft) : []), [rows, draft]);
  const progress = rows ? mappingProgress(rows.map((r) => ({ account_id: draft[r.key] ?? r.account_id }))) : null;

  return (
    <section aria-label={t("mappingTitle")}>
      <SectionToolbar
        title={t("mappingTitle")}
        description={t("mappingHelp")}
        actions={
          progress ? (
            <Badge tone={progress.mapped === progress.total ? "success" : "warning"}>
              {t("mappedCount", { mapped: progress.mapped, total: progress.total })}
            </Badge>
          ) : null
        }
      />
      {mapping.isPending || accounts.isPending ? (
        <TableSkeleton />
      ) : mapping.isError ? (
        <LoadError error={mapping.error} onRetry={() => void mapping.refetch()} />
      ) : accounts.isError ? (
        <LoadError error={accounts.error} onRetry={() => void accounts.refetch()} />
      ) : (
        <form
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate(changes, {
              onSuccess: () => {
                setDraft({});
                toast({ tone: "success", title: t("mappingSaved") });
              },
            });
          }}
          className="flex flex-col gap-4"
        >
          <Table aria-label={t("mappingTitle")}>
            <THead>
              <Tr>
                <Th>{t("postingKey")}</Th>
                <Th>{t("account")}</Th>
              </Tr>
            </THead>
            <TBody>
              {mapping.data.map((row) => {
                const value = draft[row.key] ?? row.account_id;
                const known = accounts.data.some((a) => a.id === value);
                const options = [
                  ...accounts.data.map((a) => ({ value: a.id, label: `${a.code ? `${a.code} · ` : ""}${a.name}` })),
                  // A saved account the provider no longer lists stays selectable so it is not silently lost.
                  ...(value && !known ? [{ value, label: row.account_name || value }] : []),
                ];
                return (
                  <Tr key={row.key}>
                    <Td className="font-medium">{row.title}</Td>
                    <Td className="min-w-64">
                      <SelectField
                        label={t("accountFor", { key: row.title })}
                        hideLabel
                        value={value}
                        disabled={!canManage}
                        placeholder={t("notMapped")}
                        options={options}
                        onChange={(e) => setDraft((d) => ({ ...d, [row.key]: e.target.value }))}
                      />
                    </Td>
                  </Tr>
                );
              })}
            </TBody>
          </Table>
          <FormError error={save.error} fallback={t("saveFailed")} referenceLabel={(id) => tc("reference", { id })} />
          {canManage ? (
            <div className="flex items-center justify-end gap-3">
              {changes.length > 0 ? (
                <span className="text-label text-muted">{t("unsaved", { count: changes.length })}</span>
              ) : null}
              <Button type="submit" variant="primary" disabled={changes.length === 0} loading={save.isPending}>
                {t("saveMapping")}
              </Button>
            </div>
          ) : null}
        </form>
      )}
    </section>
  );
}

function SyncSection({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const money = useMinorMoney();
  const canSync = useCan("accounting.sync");
  const { today } = useBusinessDay();
  const [day, setDay] = useState(() => addDays(today, -1));
  const validDay = isDay(day) && day < today;
  const preview = useJournalPreview(locationId, validDay ? day : addDays(today, -1));
  const syncs = useJournalSyncs(locationId);
  const push = usePushDay(locationId);
  const retry = useRetrySync(locationId);
  const [openId, setOpenId] = useState<string | null>(null);

  const doPush = () =>
    push.mutate(day, {
      onSuccess: (s) => toast({ tone: s.status === "synced" ? "success" : "info", title: t(`pushResult_${s.status}`) }),
    });

  return (
    <section aria-label={t("syncTitle")}>
      <SectionToolbar title={t("syncTitle")} description={t("syncHelp")} />
      <div className="mb-4 max-w-xs">
        <Input
          label={t("businessDay")}
          type="date"
          value={day}
          max={addDays(today, -1)}
          onChange={(e) => setDay(e.target.value)}
          error={validDay ? undefined : t("dayInvalid")}
        />
      </div>

      {validDay ? (
        <QueryState query={preview}>
          {(p) => (
            <div className="mb-8 flex flex-col gap-3">
              <Table aria-label={t("journalPreview", { day: fmt.date(p.business_day) })}>
                <THead>
                  <Tr>
                    <Th>{t("line")}</Th>
                    <Th>{t("account")}</Th>
                    <Th numeric>{t("debit")}</Th>
                    <Th numeric>{t("credit")}</Th>
                  </Tr>
                </THead>
                <TBody>
                  {p.lines.map((l) => (
                    <Tr key={l.key}>
                      <Td>{l.description}</Td>
                      <Td className={l.account_name ? "text-muted" : "text-warning"}>
                        {l.account_name || t("notMapped")}
                      </Td>
                      <Td numeric>{l.debit ? money(l.debit) : ""}</Td>
                      <Td numeric>{l.credit ? money(l.credit) : ""}</Td>
                    </Tr>
                  ))}
                  <Tr>
                    <Th scope="row" colSpan={2}>
                      {t("totals")}
                    </Th>
                    <Td numeric className="font-semibold">
                      {money(p.debit_total)}
                    </Td>
                    <Td numeric className="font-semibold">
                      {money(p.credit_total)}
                    </Td>
                  </Tr>
                </TBody>
              </Table>
              {p.unmapped_keys.length > 0 ? (
                <p role="status" className="rounded-md bg-warning-bg p-3 text-label text-warning">
                  {t("unmappedWarning", { count: p.unmapped_keys.length })}
                </p>
              ) : null}
              <FormError
                error={push.error}
                fallback={tc("errorGeneric")}
                referenceLabel={(id) => tc("reference", { id })}
              />
              {canSync ? (
                <div className="flex justify-end">
                  <Button
                    variant="primary"
                    loading={push.isPending}
                    disabled={p.unmapped_keys.length > 0 || p.lines.length === 0}
                    onClick={doPush}
                  >
                    {t("pushDay", { day: fmt.date(p.business_day) })}
                  </Button>
                </div>
              ) : null}
            </div>
          )}
        </QueryState>
      ) : null}

      <h3 className="mb-2 text-h3 font-semibold">{t("syncLog")}</h3>
      {syncs.isPending ? (
        <TableSkeleton rows={3} />
      ) : syncs.isError ? (
        <LoadError error={syncs.error} onRetry={() => void syncs.refetch()} />
      ) : syncs.data.length === 0 ? (
        <EmptyState
          icon={<PlugsConnectedIcon className="size-10" />}
          title={t("syncEmptyTitle")}
          body={t("syncEmptyBody")}
        />
      ) : (
        <Table aria-label={t("syncLog")}>
          <THead>
            <Tr>
              <Th>{t("businessDay")}</Th>
              <Th>{t("status")}</Th>
              <Th numeric>{t("debit")}</Th>
              <Th numeric>{t("attempts")}</Th>
              <Th>{t("lastError")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {syncs.data.map((s: JournalSync) => (
              <Tr key={s.id}>
                <Td className="font-medium">{fmt.date(s.business_day)}</Td>
                <Td>
                  <Badge tone={syncTone(s.status)}>{t(`sync_${s.status}`)}</Badge>
                </Td>
                <Td numeric>{money(s.debit_total)}</Td>
                <Td numeric>{s.attempts}</Td>
                <Td className="max-w-64 truncate text-muted" title={s.last_error || undefined}>
                  {s.last_error || "—"}
                </Td>
                <Td className="text-right">
                  <div className="flex justify-end gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setOpenId(s.id)}>
                      {t("details")}
                      <span className="sr-only"> {fmt.date(s.business_day)}</span>
                    </Button>
                    {canSync && (s.status === "failed" || s.status === "blocked") ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        loading={retry.isPending && retry.variables === s.id}
                        onClick={() =>
                          retry.mutate(s.id, {
                            onSuccess: (r) =>
                              toast({
                                tone: r.status === "synced" ? "success" : "info",
                                title: t(`pushResult_${r.status}`),
                              }),
                            onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
                          })
                        }
                      >
                        {t("retry")}
                        <span className="sr-only"> {fmt.date(s.business_day)}</span>
                      </Button>
                    ) : null}
                  </div>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={openId !== null}
        onOpenChange={(open) => !open && setOpenId(null)}
        title={t("syncDetail")}
        closeLabel={tc("close")}
      >
        {openId ? <SyncDetail locationId={locationId} id={openId} /> : null}
      </Sheet>
    </section>
  );
}

function SyncDetail({ locationId, id }: { locationId: string; id: string }) {
  const t = useTranslations("integrations");
  const fmt = useLocationFormat();
  const money = useMinorMoney();
  const detail = useJournalSync(locationId, id);
  return (
    <QueryState query={detail}>
      {(d) => (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-body">
            <dt className="text-muted">{t("businessDay")}</dt>
            <dd>{fmt.date(d.business_day)}</dd>
            <dt className="text-muted">{t("status")}</dt>
            <dd>
              <Badge tone={syncTone(d.status)}>{t(`sync_${d.status}`)}</Badge>
            </dd>
            {d.reference ? (
              <>
                <dt className="text-muted">{t("syncReference")}</dt>
                <dd className="font-mono text-label break-all">{d.reference}</dd>
              </>
            ) : null}
            {d.external_id ? (
              <>
                <dt className="text-muted">{t("externalId")}</dt>
                <dd className="font-mono text-label break-all">{d.external_id}</dd>
              </>
            ) : null}
            {d.synced_at ? (
              <>
                <dt className="text-muted">{t("syncedAt")}</dt>
                <dd>{fmt.dateTime(d.synced_at)}</dd>
              </>
            ) : null}
          </dl>
          <Table aria-label={t("journalLines")}>
            <THead>
              <Tr>
                <Th>{t("line")}</Th>
                <Th numeric>{t("debit")}</Th>
                <Th numeric>{t("credit")}</Th>
              </Tr>
            </THead>
            <TBody>
              {d.lines.map((l) => (
                <Tr key={l.key}>
                  <Td>{l.description}</Td>
                  <Td numeric>{l.debit ? money(l.debit) : ""}</Td>
                  <Td numeric>{l.credit ? money(l.credit) : ""}</Td>
                </Tr>
              ))}
            </TBody>
          </Table>
          <h3 className="text-h3 font-semibold">{t("activity")}</h3>
          {d.log.length === 0 ? (
            <p className="text-body text-muted">{t("noActivity")}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {d.log.map((entry, i) => (
                <li
                  key={`${entry.created_at}-${i}`}
                  className="flex flex-col rounded-sm bg-surface-sunken p-2 text-label"
                >
                  <span className="flex items-center gap-2">
                    <Badge tone={entry.ok ? "success" : "danger"}>{entry.ok ? t("logOk") : t("logFailed")}</Badge>
                    <span className="font-medium">{entry.event}</span>
                    <span className="text-muted">{fmt.dateTimeFull(entry.created_at)}</span>
                  </span>
                  {entry.message ? <span className="mt-1 break-words">{entry.message}</span> : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </QueryState>
  );
}
