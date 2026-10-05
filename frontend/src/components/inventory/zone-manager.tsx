"use client";

import { ArchiveIcon, MapTrifoldIcon, PencilSimpleIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { CellInput } from "@/components/ui/cell-input";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { toast } from "@/components/ui/toast";
import { useArchiveZone, useSaveZone, useZones } from "@/lib/api/inventory";
import { useCan } from "@/lib/surface";

/** Storage zones (walk-in, freezer, dry store…) that ingredients live in and counts walk through. */
export function ZoneManager({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const canEdit = useCan("inventory.edit");
  const zones = useZones(locationId);
  const save = useSaveZone(locationId);
  const archive = useArchiveZone(locationId);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [renaming, setRenaming] = useState<{ id: string; name: string; sort_order: number } | null>(null);

  const add = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setError(t("nameRequired"));
      return;
    }
    setError(undefined);
    save.mutate(
      { name: name.trim(), sort_order: zones.data?.length ?? 0 },
      {
        onSuccess: (zone) => {
          setName("");
          toast({ tone: "success", title: t("zoneSaved", { name: zone.name }) });
        },
      },
    );
  };

  return (
    <section className="max-w-2xl">
      <SectionToolbar title={t("zonesTitle")} description={t("zonesHelp")} />
      {zones.isPending ? (
        <TableSkeleton rows={4} />
      ) : zones.isError ? (
        <LoadError error={zones.error} onRetry={() => void zones.refetch()} />
      ) : zones.data.length === 0 ? (
        <EmptyState
          icon={<MapTrifoldIcon className="size-10" />}
          title={t("zonesEmptyTitle")}
          body={t("zonesEmptyBody")}
        />
      ) : (
        <ul className="mb-4 flex flex-col divide-y divide-border rounded-lg border border-border bg-surface shadow-1">
          {zones.data.map((z) => (
            <li key={z.id} className="flex min-h-11 items-center justify-between gap-2 px-4 py-1">
              {renaming?.id === z.id ? (
                <form
                  className="flex flex-1 items-start gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!renaming.name.trim()) return;
                    save.mutate(
                      { id: renaming.id, name: renaming.name.trim(), sort_order: renaming.sort_order },
                      { onSuccess: () => setRenaming(null) },
                    );
                  }}
                >
                  <div className="flex-1">
                    <CellInput
                      label={t("zoneName")}
                      value={renaming.name}
                      onChange={(e) => setRenaming({ ...renaming, name: e.target.value })}
                      autoFocus
                    />
                  </div>
                  <Button size="sm" type="submit" variant="primary" loading={save.isPending}>
                    {t("save")}
                  </Button>
                  <Button size="sm" onClick={() => setRenaming(null)}>
                    {tc("cancel")}
                  </Button>
                </form>
              ) : (
                <>
                  <span className="font-medium">{z.name}</span>
                  {canEdit ? (
                    <span className="flex gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("renameZone", { name: z.name })}
                        icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                        onClick={() => setRenaming({ id: z.id ?? "", name: z.name, sort_order: z.sort_order ?? 0 })}
                      />
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={t("archiveZone", { name: z.name })}
                        icon={<ArchiveIcon aria-hidden className="size-4" />}
                        loading={archive.isPending && archive.variables === z.id}
                        onClick={() =>
                          archive.mutate(z.id ?? "", {
                            onSuccess: () => toast({ tone: "success", title: t("zoneArchived", { name: z.name }) }),
                            onError: (e) => toast({ tone: "error", title: e.message }),
                          })
                        }
                      />
                    </span>
                  ) : null}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {canEdit ? (
        <form onSubmit={add} noValidate className="flex items-start gap-2">
          <div className="flex-1">
            <CellInput
              label={t("newZone")}
              placeholder={t("newZonePlaceholder")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={error}
            />
          </div>
          <Button
            type="submit"
            icon={<PlusIcon aria-hidden className="size-4" />}
            loading={save.isPending && !renaming}
          >
            {t("addZone")}
          </Button>
        </form>
      ) : null}
      <div className="mt-3">
        <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      </div>
    </section>
  );
}
