"use client";

import { KeyIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { CheckboxGroup } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  API_SCOPES,
  useApiKeys,
  useCreateApiKey,
  useRevokeApiKey,
  type ApiKey,
  type ApiScope,
} from "@/lib/api/integrations";
import { fieldError } from "@/lib/backoffice/forms";

import { apiKeyState, maskedKey, msgKey } from "./logic";
import { SecretDialog } from "./secret-dialog";

const MAX_RATE = 6000;

/** INT-10: keys for the public read API. The plaintext is shown once, at creation. */
export function ApiKeysPanel({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const keys = useApiKeys(locationId);
  const revoke = useRevokeApiKey(locationId);
  const [creating, setCreating] = useState(false);
  const [issued, setIssued] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);
  const now = new Date();

  const action = (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setCreating(true)}>
      {t("newKey")}
    </Button>
  );

  return (
    <section aria-label={t("tabApi")}>
      <SectionToolbar title={t("keysTitle")} description={t("keysHelp")} actions={action} />
      {keys.isPending ? (
        <TableSkeleton />
      ) : keys.isError ? (
        <LoadError error={keys.error} onRetry={() => void keys.refetch()} />
      ) : keys.data.length === 0 ? (
        <EmptyState
          icon={<KeyIcon className="size-10" />}
          title={t("keysEmptyTitle")}
          body={t("keysEmptyBody")}
          action={action}
        />
      ) : (
        <Table aria-label={t("keysTitle")}>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("key")}</Th>
              <Th>{t("scopes")}</Th>
              <Th numeric>{t("rateLimit")}</Th>
              <Th>{t("lastUsed")}</Th>
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {keys.data.map((k) => {
              const state = apiKeyState(k, now);
              return (
                <Tr key={k.id}>
                  <Td className="font-medium">{k.name}</Td>
                  <Td>
                    <code className="rounded-sm bg-surface-sunken px-2 py-1 font-mono text-label">
                      {maskedKey(k.prefix)}
                    </code>
                  </Td>
                  <Td>
                    <span className="flex flex-wrap gap-1 py-2">
                      {k.scopes.map((s) => (
                        <Badge key={s}>{t(`scope_${msgKey(s)}`)}</Badge>
                      ))}
                    </span>
                  </Td>
                  <Td numeric>{t("perMinute", { count: k.rate_limit_per_minute })}</Td>
                  <Td className="text-muted">{k.last_used_at ? fmt.dateTime(k.last_used_at) : t("never")}</Td>
                  <Td>
                    <Badge tone={state === "active" ? "success" : state === "expired" ? "warning" : "neutral"}>
                      {t(`keyState_${state}`)}
                      {state === "active" && k.expires_at
                        ? ` · ${t("expiresOn", { date: fmt.dateTime(k.expires_at) })}`
                        : ""}
                    </Badge>
                  </Td>
                  <Td className="text-right">
                    {state === "revoked" ? null : (
                      <Button size="sm" variant="ghost" onClick={() => setRevoking(k)}>
                        {t("revoke")}
                        <span className="sr-only"> {k.name}</span>
                      </Button>
                    )}
                  </Td>
                </Tr>
              );
            })}
          </TBody>
        </Table>
      )}

      <Sheet open={creating} onOpenChange={setCreating} title={t("newKey")} closeLabel={tc("close")}>
        {creating ? (
          <KeyForm
            locationId={locationId}
            onCancel={() => setCreating(false)}
            onCreated={(plaintext) => {
              setCreating(false);
              setIssued(plaintext);
            }}
          />
        ) : null}
      </Sheet>

      <SecretDialog
        title={t("keyIssuedTitle")}
        description={t("keyIssuedBody")}
        secretLabel={t("apiKeySecret")}
        secret={issued}
        onClose={() => setIssued(null)}
      />

      <ConfirmDialog
        open={revoking !== null}
        onOpenChange={(open) => !open && setRevoking(null)}
        title={t("revokeTitle", { name: revoking?.name ?? "" })}
        body={t("revokeBody")}
        confirmLabel={t("revoke")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={revoke.isPending}
        onConfirm={() => {
          if (!revoking) return;
          revoke.mutate(revoking.id, {
            onSuccess: () => {
              toast({ tone: "success", title: t("keyRevoked", { name: revoking.name }) });
              setRevoking(null);
            },
            onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
          });
        }}
      />
    </section>
  );
}

function KeyForm({
  locationId,
  onCancel,
  onCreated,
}: {
  locationId: string;
  onCancel: () => void;
  onCreated: (plaintext: string) => void;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const create = useCreateApiKey(locationId);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<ApiScope[]>([]);
  const [rate, setRate] = useState("60");
  const [expires, setExpires] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (!name.trim()) next.name = t("nameRequired");
    if (scopes.length === 0) next.scopes = t("scopesRequired");
    if (!/^\d+$/.test(rate.trim()) || Number(rate) < 1 || Number(rate) > MAX_RATE) {
      next.rate = t("rateInvalid", { max: MAX_RATE });
    }
    let expiresAt: string | null = null;
    if (expires) {
      const at = new Date(`${expires}T23:59:59`);
      if (Number.isNaN(at.getTime()) || at <= new Date()) next.expires = t("expiresFuture");
      else expiresAt = at.toISOString();
    }
    setErrors(next);
    if (Object.keys(next).length) return;
    create.mutate(
      { name: name.trim(), scopes, rate_limit_per_minute: Number(rate), expires_at: expiresAt },
      { onSuccess: (created) => onCreated(created.key) },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("name")}
        value={name}
        onChange={(e) => setName(e.target.value)}
        helper={t("keyNameHelp")}
        error={errors.name ?? fieldError(create.error, "name")}
      />
      <div className="flex flex-col gap-1">
        <CheckboxGroup
          legend={t("scopes")}
          columns={1}
          options={API_SCOPES.map((s) => ({ value: s, label: t(`scope_${msgKey(s)}`) }))}
          value={scopes}
          onChange={setScopes}
        />
        {errors.scopes ? (
          <p role="alert" className="text-caption text-danger">
            {errors.scopes}
          </p>
        ) : null}
      </div>
      <Input
        label={t("rateLimit")}
        inputMode="numeric"
        value={rate}
        onChange={(e) => setRate(e.target.value)}
        helper={t("rateHelp")}
        error={errors.rate ?? fieldError(create.error, "rate_limit_per_minute")}
      />
      <Input
        label={t("expiresOptional")}
        type="date"
        value={expires}
        onChange={(e) => setExpires(e.target.value)}
        error={errors.expires ?? fieldError(create.error, "expires_at")}
      />
      <FormError error={create.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel} disabled={create.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={create.isPending}>
          {t("createKey")}
        </Button>
      </div>
    </form>
  );
}
