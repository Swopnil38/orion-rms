"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import {
  useCreatePartnerConnection,
  useUpdatePartnerConnection,
  type PartnerConnection,
  type PartnerProvider,
} from "@/lib/api/partners";
import { fieldError } from "@/lib/backoffice/forms";

/**
 * Create or edit one partner store connection (INT-07, INT-09). Credentials are write-only: a
 * stored secret is never sent back, so the field is blank on edit and only what is typed replaces it.
 */
export function ConnectionForm({
  locationId,
  connection,
  providers,
  autoAccept,
  onDone,
}: {
  locationId: string;
  connection: PartnerConnection | null;
  providers: readonly PartnerProvider[];
  /** Delivery stores can auto-accept orders; Google Reserve has no such thing. */
  autoAccept: boolean;
  onDone: () => void;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const create = useCreatePartnerConnection(locationId);
  const update = useUpdatePartnerConnection(locationId);
  const mutation = connection ? update : create;
  const [provider, setProvider] = useState<PartnerProvider>(connection?.provider ?? providers[0] ?? "ubereats");
  const [storeId, setStoreId] = useState(connection?.store_id ?? "");
  const [secret, setSecret] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [enabled, setEnabled] = useState(connection?.enabled ?? false);
  const [auto, setAuto] = useState(connection?.auto_accept ?? false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const isDelivery = provider !== "google_reserve";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next: Record<string, string> = {};
    if (!storeId.trim()) next.storeId = t("storeIdRequired");
    // A connection can only be switched on once a webhook secret is stored.
    if (enabled && !secret.trim() && !connection?.has_credentials) next.secret = t("secretRequiredToEnable");
    setErrors(next);
    if (Object.keys(next).length) return;
    const credentials: Record<string, string> = {};
    if (secret.trim()) credentials.webhook_secret = secret.trim();
    if (isDelivery && clientId.trim()) credentials.client_id = clientId.trim();
    if (isDelivery && clientSecret.trim()) credentials.client_secret = clientSecret.trim();
    try {
      // The list refetch can unmount this form (a first connection swaps the empty state out), so
      // the follow-up cannot hang off a mutate() callback, which is dropped on unmount.
      if (connection) {
        await update.mutateAsync({
          id: connection.id,
          body: {
            store_id: storeId.trim(),
            enabled,
            ...(autoAccept ? { auto_accept: auto } : {}),
            ...(Object.keys(credentials).length ? { credentials } : {}),
          },
        });
      } else {
        await create.mutateAsync({
          provider,
          store_id: storeId.trim(),
          enabled,
          auto_accept: autoAccept ? auto : false,
          ...(Object.keys(credentials).length ? { credentials } : {}),
        });
      }
      toast({ tone: "success", title: t("storeSaved") });
      onDone();
    } catch {
      // The failure is shown by the form error below.
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="flex flex-col gap-4">
      {connection === null && providers.length > 1 ? (
        <SelectField
          label={t("provider")}
          value={provider}
          onChange={(e) => setProvider(e.target.value as PartnerProvider)}
          options={providers.map((p) => ({ value: p, label: t(`provider_${p}`) }))}
        />
      ) : (
        <p className="text-body">
          <span className="text-muted">{t("provider")}: </span>
          <span className="font-medium">{t(`provider_${provider}`)}</span>
        </p>
      )}
      <Input
        label={t("storeId")}
        value={storeId}
        onChange={(e) => setStoreId(e.target.value)}
        helper={t("storeIdHelp")}
        autoComplete="off"
        error={errors.storeId ?? fieldError(mutation.error, "store_id")}
      />
      <Input
        label={t("webhookSecret")}
        type="password"
        value={secret}
        onChange={(e) => setSecret(e.target.value)}
        autoComplete="new-password"
        helper={connection?.has_credentials ? t("secretStoredHelp") : t("secretHelp")}
        error={errors.secret ?? fieldError(mutation.error, "credentials")}
      />
      {isDelivery ? (
        <>
          <Input
            label={t("clientId")}
            value={clientId}
            onChange={(e) => setClientId(e.target.value)}
            autoComplete="off"
            helper={t("credentialOptionalHelp")}
          />
          <Input
            label={t("clientSecret")}
            type="password"
            value={clientSecret}
            onChange={(e) => setClientSecret(e.target.value)}
            autoComplete="new-password"
          />
        </>
      ) : null}
      <CheckboxField
        label={t("storeEnabled")}
        description={t("storeEnabledHelp")}
        checked={enabled}
        onChange={(e) => setEnabled(e.target.checked)}
      />
      {autoAccept ? (
        <CheckboxField
          label={t("autoAccept")}
          description={t("autoAcceptHelp")}
          checked={auto}
          onChange={(e) => setAuto(e.target.checked)}
        />
      ) : null}
      <FormError
        error={mutation.error}
        fallback={tc("errorGeneric")}
        referenceLabel={(id) => tc("reference", { id })}
      />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone} disabled={mutation.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={mutation.isPending}>
          {connection ? t("saveStore") : t("addStore")}
        </Button>
      </div>
    </form>
  );
}
