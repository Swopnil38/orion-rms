"use client";

import { ChatCenteredTextIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CellInput } from "@/components/ui/cell-input";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import { REASON_KINDS, useReasonCodes, useSaveReasonCode, type ReasonCode, type ReasonKind } from "@/lib/api/settings";
import { useCan } from "@/lib/surface";

/** POS-05: reason codes staff pick for voids, comps, discounts, refunds and pay-outs. */
export function ReasonCodeSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const tc = useTranslations("common");
  const canEdit = useCan("orders.manage_settings");
  const codes = useReasonCodes(locationId);
  const save = useSaveReasonCode(locationId);
  const [kind, setKind] = useState<ReasonKind>("void");
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | undefined>();

  const add = (event: FormEvent) => {
    event.preventDefault();
    if (!label.trim()) {
      setError(t("labelRequired"));
      return;
    }
    setError(undefined);
    save.mutate(
      { body: { kind, label: label.trim(), is_active: true } },
      {
        onSuccess: (saved) => {
          setLabel("");
          toast({ tone: "success", title: t("reasonSaved", { label: saved.label }) });
        },
      },
    );
  };

  const toggle = (code: ReasonCode) =>
    save.mutate(
      { id: code.id, body: { kind: code.kind, label: code.label, is_active: !code.is_active } },
      { onError: (e) => toast({ tone: "error", title: e.message }) },
    );

  return (
    <section className="flex flex-col gap-4">
      <SectionToolbar title={t("reasonCodesTitle")} description={t("reasonCodesHelp")} />
      {codes.isPending ? (
        <TableSkeleton rows={4} />
      ) : codes.isError ? (
        <LoadError error={codes.error} onRetry={() => void codes.refetch()} />
      ) : codes.data.length === 0 ? (
        <EmptyState
          icon={<ChatCenteredTextIcon className="size-10" />}
          title={t("reasonCodesEmptyTitle")}
          body={t("reasonCodesEmptyBody")}
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {REASON_KINDS.map((k) => {
            const list = codes.data.filter((c) => c.kind === k);
            return (
              <div key={k} className="rounded-md border border-border bg-surface p-4">
                <h3 className="mb-2 text-h3 font-semibold">{t(`reasonKinds.${k}`)}</h3>
                {list.length === 0 ? <p className="text-label text-muted">{t("noReasons")}</p> : null}
                <ul className="flex flex-col gap-1">
                  {list.map((c) => (
                    <li key={c.id} className="flex min-h-10 items-center justify-between gap-2">
                      <span className={c.is_active ? "" : "text-muted line-through"}>{c.label}</span>
                      <span className="flex items-center gap-2">
                        {!c.is_active ? <Badge>{t("inactive")}</Badge> : null}
                        {canEdit ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={
                              c.is_active
                                ? t("deactivateNamed", { name: c.label })
                                : t("activateNamed", { name: c.label })
                            }
                            loading={save.isPending && save.variables?.id === c.id}
                            onClick={() => toggle(c)}
                          >
                            {c.is_active ? t("deactivate") : t("activate")}
                          </Button>
                        ) : null}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}
      {canEdit ? (
        <form
          onSubmit={add}
          noValidate
          className="flex flex-wrap items-start gap-2 rounded-md border border-border bg-surface p-4"
        >
          <div className="w-44">
            <SelectField
              label={t("reasonKind")}
              hideLabel
              value={kind}
              onChange={(e) => setKind(e.target.value as ReasonKind)}
              options={REASON_KINDS.map((k) => ({ value: k, label: t(`reasonKinds.${k}`) }))}
            />
          </div>
          <div className="min-w-48 flex-1">
            <CellInput
              label={t("reasonLabel")}
              placeholder={t("reasonLabelPlaceholder")}
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              maxLength={80}
              error={error}
            />
          </div>
          <Button
            type="submit"
            icon={<PlusIcon aria-hidden className="size-4" />}
            loading={save.isPending && !save.variables?.id}
          >
            {t("addReason")}
          </Button>
        </form>
      ) : null}
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
    </section>
  );
}
