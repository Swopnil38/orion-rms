"use client";

import { CookingPotIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField, CheckboxGroup } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  STATION_ROUTES,
  useKitchenStations,
  useSaveKitchenStation,
  type KitchenStation,
  type StationRoute,
} from "@/lib/api/settings";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

/** Aging thresholds are edited in whole minutes and stored in seconds; each must be later than the last. */
export function validateThresholds(
  amber: string,
  orange: string,
  red: string,
): { seconds: [number, number, number] | null } {
  const values = [amber, orange, red].map((v) => (/^\d+$/.test(v.trim()) ? Number(v) : NaN));
  const [a, o, r] = values as [number, number, number];
  if (values.some((v) => Number.isNaN(v) || v < 1) || !(a < o && o < r)) return { seconds: null };
  return { seconds: [a * 60, o * 60, r * 60] };
}

/** KDS-01 / KDS-03: kitchen stations, which item routes they show, and ticket aging colours. */
export function StationSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const tm = useTranslations("menuAdmin");
  const canManage = useCan("kitchen.manage_stations");
  const stations = useKitchenStations(locationId);
  const [editing, setEditing] = useState<KitchenStation | "new" | null>(null);
  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newStation")}
    </Button>
  ) : null;

  return (
    <section>
      <SectionToolbar title={t("stationsTitle")} description={t("stationsHelp")} actions={action} />
      {stations.isPending ? (
        <TableSkeleton rows={3} />
      ) : stations.isError ? (
        <LoadError error={stations.error} onRetry={() => void stations.refetch()} />
      ) : stations.data.length === 0 ? (
        <EmptyState
          icon={<CookingPotIcon className="size-10" />}
          title={t("stationsEmptyTitle")}
          body={t("stationsEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("routes")}</Th>
              <Th>{t("aging")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {stations.data.map((s) => (
              <Tr key={s.id}>
                <Td className="font-medium">
                  {s.name} {s.is_expo ? <Badge tone="info">{t("expo")}</Badge> : null}
                </Td>
                <Td className="text-muted">
                  {s.is_expo ? t("allTickets") : (s.routes ?? []).map((r) => tm(`stations.${r}`)).join(", ") || "—"}
                </Td>
                <Td className="text-muted tabular">
                  {t("agingSummary", { amber: s.amber_after / 60, orange: s.orange_after / 60, red: s.red_after / 60 })}
                </Td>
                <Td className="text-right">
                  {canManage ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("editNamed", { name: s.name })}
                      onClick={() => setEditing(s)}
                    >
                      {t("edit")}
                    </Button>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newStation") : (editing?.name ?? "")}
        closeLabel={t("close")}
      >
        {editing !== null ? (
          <StationForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            station={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

function StationForm({
  locationId,
  station,
  onDone,
}: {
  locationId: string;
  station: KitchenStation | null;
  onDone: () => void;
}) {
  const t = useTranslations("settingsAdmin");
  const tm = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const save = useSaveKitchenStation(locationId);
  const [name, setName] = useState(station?.name ?? "");
  const [routes, setRoutes] = useState<StationRoute[]>(station?.routes ?? []);
  const [isExpo, setIsExpo] = useState(station?.is_expo ?? false);
  const [amber, setAmber] = useState(String((station?.amber_after ?? 300) / 60));
  const [orange, setOrange] = useState(String((station?.orange_after ?? 600) / 60));
  const [red, setRed] = useState(String((station?.red_after ?? 900) / 60));
  const [errors, setErrors] = useState<{ name?: string; aging?: string }>({});

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const { seconds } = validateThresholds(amber, orange, red);
    const next = { name: name.trim() ? undefined : t("nameRequired"), aging: seconds ? undefined : t("agingInvalid") };
    setErrors(next);
    if (next.name || !seconds) return;
    save.mutate(
      {
        id: station?.id,
        body: {
          name: name.trim(),
          routes: isExpo ? [] : routes,
          is_expo: isExpo,
          sort_order: station?.sort_order ?? 0,
          amber_after: seconds[0],
          orange_after: seconds[1],
          red_after: seconds[2],
        },
      },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("stationSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <Input
        label={t("name")}
        value={name}
        maxLength={40}
        onChange={(e) => setName(e.target.value)}
        error={errors.name ?? fieldError(save.error, "name")}
      />
      <CheckboxField
        label={t("isExpo")}
        description={t("isExpoHelp")}
        checked={isExpo}
        onChange={(e) => setIsExpo(e.target.checked)}
      />
      {!isExpo ? (
        <CheckboxGroup
          legend={t("routes")}
          options={STATION_ROUTES.map((r) => ({ value: r, label: tm(`stations.${r}`) }))}
          value={routes}
          onChange={setRoutes}
        />
      ) : null}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-label font-medium">{t("agingLegend")}</legend>
        <div className="grid grid-cols-3 gap-2">
          <Input label={t("amberAfter")} inputMode="numeric" value={amber} onChange={(e) => setAmber(e.target.value)} />
          <Input
            label={t("orangeAfter")}
            inputMode="numeric"
            value={orange}
            onChange={(e) => setOrange(e.target.value)}
          />
          <Input label={t("redAfter")} inputMode="numeric" value={red} onChange={(e) => setRed(e.target.value)} />
        </div>
        {errors.aging ? (
          <p role="alert" className="text-caption text-danger">
            {errors.aging}
          </p>
        ) : (
          <p className="text-caption text-muted">{t("agingHelp")}</p>
        )}
      </fieldset>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {station ? t("save") : t("createStation")}
        </Button>
      </div>
    </form>
  );
}
