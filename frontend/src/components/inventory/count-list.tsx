"use client";

import { ClipboardTextIcon, PlusIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useCounts, useStartCount, useZones, type StockCount } from "@/lib/api/inventory";

export const COUNT_STATUS_TONE: Record<StockCount["status"], NonNullable<BadgeProps["tone"]>> = {
  open: "info",
  submitted: "warning",
  approved: "success",
  discarded: "neutral",
};

/** INV-05: count sessions by zone. */
export function CountList({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const format = useFormatter();
  const router = useRouter();
  const counts = useCounts(locationId);
  const zones = useZones(locationId);
  const start = useStartCount(locationId);
  const [open, setOpen] = useState(false);
  const [zoneId, setZoneId] = useState("");
  const zoneName = new Map((zones.data ?? []).map((z) => [z.id ?? "", z.name]));

  const action = (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setOpen(true)}>
      {t("startCount")}
    </Button>
  );

  return (
    <section>
      <SectionToolbar title={t("countsTitle")} description={t("countsHelp")} actions={action} />
      {counts.isPending ? (
        <TableSkeleton />
      ) : counts.isError ? (
        <LoadError error={counts.error} onRetry={() => void counts.refetch()} />
      ) : counts.data.length === 0 ? (
        <EmptyState
          icon={<ClipboardTextIcon className="size-10" />}
          title={t("countsEmptyTitle")}
          body={t("countsEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("started")}</Th>
              <Th>{t("zone")}</Th>
              <Th>{t("status")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {counts.data.map((c) => (
              <Tr key={c.id}>
                <Td>{format.dateTime(new Date(c.created_at), { dateStyle: "medium", timeStyle: "short" })}</Td>
                <Td>{c.storage_zone_id ? (zoneName.get(c.storage_zone_id) ?? "—") : t("allZones")}</Td>
                <Td>
                  <Badge tone={COUNT_STATUS_TONE[c.status]}>{t(`countStatus.${c.status}`)}</Badge>
                </Td>
                <Td className="text-right">
                  <Button asChild size="sm" variant="ghost">
                    <Link href={`/m/${locationId}/inventory/counts/${c.id}`}>
                      {c.status === "open" ? t("continueCount") : t("openCount")}
                    </Link>
                  </Button>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t("startCount")}
        description={t("startCountHelp")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>{tc("cancel")}</Button>
            <Button
              variant="primary"
              loading={start.isPending}
              onClick={() =>
                start.mutate(zoneId || null, {
                  onSuccess: (count) => router.push(`/m/${locationId}/inventory/counts/${count.id}`),
                })
              }
            >
              {t("startCount")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-3">
          <SelectField
            label={t("zone")}
            placeholder={t("allZones")}
            value={zoneId}
            onChange={(e) => setZoneId(e.target.value)}
            options={(zones.data ?? []).map((z) => ({ value: z.id ?? "", label: z.name }))}
          />
          <FormError
            error={start.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
        </div>
      </Dialog>
    </section>
  );
}
