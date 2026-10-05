"use client";

import { CashRegisterIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { CellInput } from "@/components/ui/cell-input";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { toast } from "@/components/ui/toast";
import { useCashDrawers, useCreateCashDrawer } from "@/lib/api/settings";
import { useCan } from "@/lib/surface";

/** POS-08: the cash drawers at this location (opening, pay-ins and closing happen on the POS). */
export function DrawerSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const tc = useTranslations("common");
  const canCreate = useCan("payments.cash_variance");
  const drawers = useCashDrawers(locationId);
  const create = useCreateCashDrawer(locationId);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | undefined>();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setError(t("nameRequired"));
      return;
    }
    setError(undefined);
    create.mutate(name.trim(), {
      onSuccess: (drawer) => {
        setName("");
        toast({ tone: "success", title: t("drawerSaved", { name: drawer.name }) });
      },
    });
  };

  return (
    <section className="max-w-2xl">
      <SectionToolbar title={t("drawersTitle")} description={t("drawersHelp")} />
      {drawers.isPending ? (
        <TableSkeleton rows={2} />
      ) : drawers.isError ? (
        <LoadError error={drawers.error} onRetry={() => void drawers.refetch()} />
      ) : drawers.data.length === 0 ? (
        <EmptyState
          icon={<CashRegisterIcon className="size-10" />}
          title={t("drawersEmptyTitle")}
          body={t("drawersEmptyBody")}
        />
      ) : (
        <ul className="mb-6 flex flex-col divide-y divide-border rounded-lg border border-border bg-surface shadow-1">
          {drawers.data.map((d) => (
            <li key={d.id} className="flex min-h-14 items-center gap-3 px-4">
              <span
                aria-hidden
                className="flex size-9 items-center justify-center rounded-md bg-surface-sunken text-muted"
              >
                <CashRegisterIcon className="size-5" />
              </span>
              <span className="font-medium">{d.name}</span>
            </li>
          ))}
        </ul>
      )}
      {canCreate ? (
        <form
          onSubmit={submit}
          noValidate
          className="flex items-start gap-2 rounded-lg border border-border bg-surface p-4 shadow-1"
        >
          <div className="flex-1">
            <CellInput
              label={t("drawerName")}
              placeholder={t("drawerNamePlaceholder")}
              value={name}
              maxLength={40}
              onChange={(e) => setName(e.target.value)}
              error={error}
            />
          </div>
          <Button type="submit" icon={<PlusIcon aria-hidden className="size-4" />} loading={create.isPending}>
            {t("addDrawer")}
          </Button>
        </form>
      ) : null}
      <div className="mt-3">
        <FormError
          error={create.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
      </div>
    </section>
  );
}
