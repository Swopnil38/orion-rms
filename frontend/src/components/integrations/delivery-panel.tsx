"use client";

import { PlusIcon, StorefrontIcon, TreeStructureIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useMenuItems, useModifierGroups } from "@/lib/api/menu";
import {
  DELIVERY_PROVIDERS,
  usePartnerConnections,
  usePartnerMappings,
  useSetPartnerMapping,
  useSyncPartnerMenu,
  type PartnerConnection,
  type PartnerMapping,
} from "@/lib/api/partners";
import { useCan } from "@/lib/surface";

import { ConnectionForm } from "./connection-form";

/** INT-07: delivery stores (Uber Eats, DoorDash) and the mapping of their menu to ORION's. */
export function DeliveryPanel({ locationId }: { locationId: string }) {
  return (
    <div className="flex flex-col gap-10">
      <StoresSection locationId={locationId} />
      <MappingSection locationId={locationId} />
    </div>
  );
}

function StoresSection({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  const canManage = useCan("partners.manage");
  const connections = usePartnerConnections(locationId);
  const sync = useSyncPartnerMenu(locationId);
  const [editing, setEditing] = useState<PartnerConnection | "new" | null>(null);

  const stores = (connections.data ?? []).filter((c) => c.provider !== "google_reserve");
  const action = canManage ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("addStore")}
    </Button>
  ) : null;

  return (
    <section aria-label={t("storesTitle")}>
      <SectionToolbar title={t("storesTitle")} description={t("storesHelp")} actions={action} />
      {connections.isPending ? (
        <TableSkeleton rows={3} />
      ) : connections.isError ? (
        <LoadError error={connections.error} onRetry={() => void connections.refetch()} />
      ) : stores.length === 0 ? (
        <EmptyState
          icon={<StorefrontIcon className="size-10" />}
          title={t("storesEmptyTitle")}
          body={t("storesEmptyBody")}
          action={action}
        />
      ) : (
        <Table aria-label={t("storesTitle")}>
          <THead>
            <Tr>
              <Th>{t("provider")}</Th>
              <Th>{t("storeId")}</Th>
              <Th>{t("status")}</Th>
              <Th>{t("lastMenuSync")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {stores.map((c) => (
              <Tr key={c.id}>
                <Td className="font-medium">{t(`provider_${c.provider}`)}</Td>
                <Td className="font-mono text-label">{c.store_id}</Td>
                <Td>
                  <div className="flex flex-wrap gap-1">
                    <Badge tone={c.enabled ? "success" : "neutral"}>{c.enabled ? t("on") : t("off")}</Badge>
                    {c.auto_accept ? <Badge tone="info">{t("autoAcceptBadge")}</Badge> : null}
                    {!c.has_credentials ? <Badge tone="warning">{t("noSecret")}</Badge> : null}
                  </div>
                </Td>
                <Td className="text-muted">{c.last_menu_sync_at ? fmt.dateTime(c.last_menu_sync_at) : t("never")}</Td>
                <Td className="text-right">
                  <div className="flex flex-wrap justify-end gap-1">
                    {canManage ? (
                      <>
                        <Button size="sm" variant="ghost" onClick={() => setEditing(c)}>
                          {t("edit")}
                          <span className="sr-only"> {t(`provider_${c.provider}`)}</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={!c.enabled}
                          loading={sync.isPending && sync.variables === c.id}
                          onClick={() =>
                            sync.mutate(c.id, {
                              onSuccess: () => toast({ tone: "success", title: t("menuSyncQueued") }),
                              onError: () => toast({ tone: "error", title: tc("errorGeneric") }),
                            })
                          }
                        >
                          {t("syncMenu")}
                          <span className="sr-only"> {t(`provider_${c.provider}`)}</span>
                        </Button>
                      </>
                    ) : null}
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
        title={editing === "new" ? t("addStore") : t("editStore")}
        closeLabel={tc("close")}
      >
        {editing !== null ? (
          <ConnectionForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            connection={editing === "new" ? null : editing}
            providers={DELIVERY_PROVIDERS}
            autoAccept
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

interface TargetOption {
  value: string;
  label: string;
}

function MappingSection({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const canOperate = useCan("partners.operate");
  const [unmappedOnly, setUnmappedOnly] = useState(false);
  const mappings = usePartnerMappings(locationId, unmappedOnly);
  const items = useMenuItems(locationId);
  const groups = useModifierGroups(locationId);
  const setMapping = useSetPartnerMapping(locationId);

  const itemOptions = useMemo<TargetOption[]>(
    () => (items.data ?? []).map((i) => ({ value: i.id, label: i.name })),
    [items.data],
  );
  const optionOptions = useMemo<TargetOption[]>(
    () => (groups.data ?? []).flatMap((g) => g.options.map((o) => ({ value: o.id, label: `${g.name} · ${o.name}` }))),
    [groups.data],
  );

  const assign = (row: PartnerMapping, target: string) =>
    setMapping.mutate(
      {
        id: row.id,
        itemId: row.kind === "item" && target ? target : null,
        optionId: row.kind === "option" && target ? target : null,
      },
      {
        onSuccess: () =>
          toast({
            tone: "success",
            title: target
              ? t("mappingSavedFor", { name: row.external_name })
              : t("mappingCleared", { name: row.external_name }),
          }),
        onError: () => toast({ tone: "error", title: t("saveFailed") }),
      },
    );

  return (
    <section aria-label={t("deliveryMappingTitle")}>
      <SectionToolbar
        title={t("deliveryMappingTitle")}
        description={t("deliveryMappingHelp")}
        actions={
          <CheckboxField
            label={t("unmappedOnly")}
            checked={unmappedOnly}
            onChange={(e) => setUnmappedOnly(e.target.checked)}
          />
        }
      />
      {mappings.isPending || items.isPending || groups.isPending ? (
        <TableSkeleton />
      ) : mappings.isError ? (
        <LoadError error={mappings.error} onRetry={() => void mappings.refetch()} />
      ) : items.isError || groups.isError ? (
        <LoadError
          error={items.error ?? groups.error}
          onRetry={() => {
            void items.refetch();
            void groups.refetch();
          }}
        />
      ) : mappings.data.length === 0 ? (
        <EmptyState
          icon={<TreeStructureIcon className="size-10" />}
          title={unmappedOnly ? t("mappingAllDoneTitle") : t("mappingEmptyTitle")}
          body={unmappedOnly ? t("mappingAllDoneBody") : t("mappingEmptyBody")}
        />
      ) : (
        <Table aria-label={t("deliveryMappingTitle")}>
          <THead>
            <Tr>
              <Th>{t("partnerItem")}</Th>
              <Th>{t("provider")}</Th>
              <Th>{t("kind")}</Th>
              <Th>{t("mapsTo")}</Th>
            </Tr>
          </THead>
          <TBody>
            {mappings.data.map((row) => {
              const value = (row.kind === "item" ? row.item_id : row.option_id) ?? "";
              const options = row.kind === "item" ? itemOptions : optionOptions;
              return (
                <Tr key={row.id}>
                  <Td>
                    <div className="flex flex-col">
                      <span className="font-medium">{row.external_name || row.external_id}</span>
                      <span className="font-mono text-caption text-muted">{row.external_id}</span>
                    </div>
                  </Td>
                  <Td className="text-muted">{t(`provider_${row.provider}`)}</Td>
                  <Td className="text-muted">{row.kind === "item" ? t("kindItem") : t("kindOption")}</Td>
                  <Td className="min-w-64">
                    <SelectField
                      label={t("mapsToFor", { name: row.external_name || row.external_id })}
                      hideLabel
                      value={value}
                      disabled={!canOperate || (setMapping.isPending && setMapping.variables?.id === row.id)}
                      placeholder={t("notMapped")}
                      options={options}
                      onChange={(e) => assign(row, e.target.value)}
                    />
                  </Td>
                </Tr>
              );
            })}
          </TBody>
        </Table>
      )}
    </section>
  );
}
