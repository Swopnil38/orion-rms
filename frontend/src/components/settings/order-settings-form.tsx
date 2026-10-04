"use client";

import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { toast } from "@/components/ui/toast";
import { useOrderSettings, useSaveOrderSettings, type OrderSettings } from "@/lib/api/settings";
import { bpToPercentText, percentTextToBp } from "@/lib/backoffice/decimal";
import { fieldError, rowKey } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

export interface OrderSettingsDraft {
  partySize: string;
  gratuity: string;
  serviceChargeTaxable: boolean;
  discountLimit: string;
  tipPresets: { key: string; value: string }[];
}

export type OrderSettingsErrors = Partial<Record<"partySize" | "gratuity" | "discountLimit" | "tipPresets", string>> & {
  presets: Record<string, string>;
};

export function settingsToDraft(s: OrderSettings): OrderSettingsDraft {
  return {
    partySize: String(s.auto_gratuity_party_size),
    gratuity: bpToPercentText(s.auto_gratuity_bp),
    serviceChargeTaxable: s.service_charge_taxable,
    discountLimit: bpToPercentText(s.discount_limit_without_approval_bp),
    tipPresets: s.tip_presets_bp.map((bp) => ({ key: rowKey(), value: bpToPercentText(bp) })),
  };
}

/** Validates percentages (≤ 100, 2 decimals), party size (0–100) and up to 6 tip presets. */
export function validateOrderSettings(
  d: OrderSettingsDraft,
  msg: { percent: string; partySize: string; tooManyPresets: string },
): { errors: OrderSettingsErrors; body: OrderSettings | null } {
  const errors: OrderSettingsErrors = { presets: {} };
  const pct = (text: string) => {
    const bp = percentTextToBp(text);
    return bp === null || bp > 10_000 ? null : bp;
  };
  const partySize = /^\d+$/.test(d.partySize.trim()) ? Number(d.partySize) : null;
  if (partySize === null || partySize > 100) errors.partySize = msg.partySize;
  const gratuity = pct(d.gratuity);
  if (gratuity === null) errors.gratuity = msg.percent;
  const limit = pct(d.discountLimit);
  if (limit === null) errors.discountLimit = msg.percent;
  if (d.tipPresets.length > 6) errors.tipPresets = msg.tooManyPresets;
  const presets: number[] = [];
  for (const p of d.tipPresets) {
    const bp = pct(p.value);
    if (bp === null) errors.presets[p.key] = msg.percent;
    else presets.push(bp);
  }
  const bad =
    errors.partySize ||
    errors.gratuity ||
    errors.discountLimit ||
    errors.tipPresets ||
    Object.keys(errors.presets).length;
  if (bad || partySize === null || gratuity === null || limit === null) return { errors, body: null };
  return {
    errors,
    body: {
      auto_gratuity_party_size: partySize,
      auto_gratuity_bp: gratuity,
      service_charge_taxable: d.serviceChargeTaxable,
      discount_limit_without_approval_bp: limit,
      tip_presets_bp: presets,
    },
  };
}

/** POS-04/05/06 order settings: tip presets, auto-gratuity, service charge tax, discount approval. */
export function OrderSettingsForm({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const settings = useOrderSettings(locationId);
  return (
    <section>
      <SectionToolbar title={t("ordersTitle")} description={t("ordersHelp")} />
      {settings.isPending ? (
        <TableSkeleton rows={5} />
      ) : settings.isError ? (
        <LoadError error={settings.error} onRetry={() => void settings.refetch()} />
      ) : (
        <Form key={JSON.stringify(settings.data)} locationId={locationId} settings={settings.data} />
      )}
    </section>
  );
}

function Form({ locationId, settings }: { locationId: string; settings: OrderSettings }) {
  const t = useTranslations("settingsAdmin");
  const tc = useTranslations("common");
  const canEdit = useCan("orders.manage_settings");
  const save = useSaveOrderSettings(locationId);
  const [draft, setDraft] = useState(() => settingsToDraft(settings));
  const [errors, setErrors] = useState<OrderSettingsErrors>({ presets: {} });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = validateOrderSettings(draft, {
      percent: t("percentInvalid"),
      partySize: t("partySizeInvalid"),
      tooManyPresets: t("tooManyPresets"),
    });
    setErrors(result.errors);
    if (!result.body) return;
    save.mutate(result.body, { onSuccess: () => toast({ tone: "success", title: t("ordersSaved") }) });
  };

  return (
    <form onSubmit={submit} noValidate className="flex max-w-3xl flex-col gap-6">
      <fieldset disabled={!canEdit} className="flex flex-col gap-6">
        <Card>
          <CardHeader title={t("tipsTitle")} description={t("tipsHelp")} />
          <ul className="flex flex-wrap gap-2">
            {draft.tipPresets.map((p, index) => (
              <li key={p.key} className="flex items-start gap-1">
                <div className="w-28">
                  <CellInput
                    label={t("tipPresetN", { n: index + 1 })}
                    inputMode="decimal"
                    value={p.value}
                    suffix="%"
                    onChange={(e) =>
                      setDraft((d) => ({
                        ...d,
                        tipPresets: d.tipPresets.map((x) => (x.key === p.key ? { ...x, value: e.target.value } : x)),
                      }))
                    }
                    error={errors.presets[p.key]}
                  />
                </div>
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-1"
                  aria-label={t("removeTipPreset", { n: index + 1 })}
                  icon={<TrashIcon aria-hidden className="size-4" />}
                  onClick={() => setDraft((d) => ({ ...d, tipPresets: d.tipPresets.filter((x) => x.key !== p.key) }))}
                />
              </li>
            ))}
          </ul>
          {errors.tipPresets ? (
            <p role="alert" className="mt-2 text-caption text-danger">
              {errors.tipPresets}
            </p>
          ) : null}
          <Button
            size="sm"
            className="mt-3"
            disabled={draft.tipPresets.length >= 6}
            icon={<PlusIcon aria-hidden className="size-4" />}
            onClick={() => setDraft((d) => ({ ...d, tipPresets: [...d.tipPresets, { key: rowKey(), value: "" }] }))}
          >
            {t("addTipPreset")}
          </Button>
        </Card>
        <Card>
          <CardHeader title={t("gratuityTitle")} description={t("gratuityHelp")} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Input
              label={t("partySize")}
              inputMode="numeric"
              helper={t("partySizeHelp")}
              value={draft.partySize}
              onChange={(e) => setDraft({ ...draft, partySize: e.target.value })}
              error={errors.partySize ?? fieldError(save.error, "auto_gratuity_party_size")}
            />
            <Input
              label={t("gratuityPercent")}
              inputMode="decimal"
              value={draft.gratuity}
              onChange={(e) => setDraft({ ...draft, gratuity: e.target.value })}
              error={errors.gratuity ?? fieldError(save.error, "auto_gratuity_bp")}
            />
            <div className="sm:col-span-2">
              <CheckboxField
                label={t("serviceChargeTaxable")}
                description={t("serviceChargeTaxableHelp")}
                checked={draft.serviceChargeTaxable}
                onChange={(e) => setDraft({ ...draft, serviceChargeTaxable: e.target.checked })}
              />
            </div>
          </div>
        </Card>
        <Card>
          <CardHeader title={t("discountApprovalTitle")} description={t("discountApprovalHelp")} />
          <div className="max-w-xs">
            <Input
              label={t("discountLimit")}
              inputMode="decimal"
              value={draft.discountLimit}
              onChange={(e) => setDraft({ ...draft, discountLimit: e.target.value })}
              error={errors.discountLimit ?? fieldError(save.error, "discount_limit_without_approval_bp")}
            />
          </div>
        </Card>
      </fieldset>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      {canEdit ? (
        <div className="flex justify-end">
          <Button type="submit" variant="primary" loading={save.isPending}>
            {t("saveSettings")}
          </Button>
        </div>
      ) : null}
    </form>
  );
}
