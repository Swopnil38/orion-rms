"use client";

import { ClipboardTextIcon, PlusIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { usePurchaseOrders, type PurchaseOrderStatus } from "@/lib/api/inventory";
import { useCan, useMinor } from "@/lib/surface";

import { orderTotalMinor } from "./po-math";

export const PO_STATUS_TONE: Record<PurchaseOrderStatus, NonNullable<BadgeProps["tone"]>> = {
  draft: "neutral",
  sent: "info",
  partially_received: "warning",
  received: "success",
  canceled: "neutral",
};
const STATUSES: readonly PurchaseOrderStatus[] = ["draft", "sent", "partially_received", "received", "canceled"];

/** INV-04: purchase orders, newest first, with status and total. */
export function PurchaseOrderList({ locationId }: { locationId: string }) {
  const t = useTranslations("inventoryAdmin");
  const format = useFormatter();
  const minor = useMinor();
  const canPurchase = useCan("inventory.purchase");
  const orders = usePurchaseOrders(locationId);
  const [status, setStatus] = useState("");

  const action = canPurchase ? (
    <Button asChild variant="primary">
      <Link href={`/m/${locationId}/inventory/purchase-orders/new`}>
        <PlusIcon aria-hidden className="size-5" />
        {t("newPurchaseOrder")}
      </Link>
    </Button>
  ) : null;
  const visible = (orders.data ?? []).filter((o) => !status || o.status === status);

  return (
    <section>
      <SectionToolbar title={t("purchaseOrdersTitle")} description={t("purchaseOrdersHelp")} actions={action} />
      <div className="mb-4 max-w-xs">
        <SelectField
          label={t("status")}
          placeholder={t("allStatuses")}
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={STATUSES.map((s) => ({ value: s, label: t(`poStatus.${s}`) }))}
        />
      </div>
      {orders.isPending ? (
        <TableSkeleton />
      ) : orders.isError ? (
        <LoadError error={orders.error} onRetry={() => void orders.refetch()} />
      ) : orders.data.length === 0 ? (
        <EmptyState
          icon={<ClipboardTextIcon className="size-10" />}
          title={t("purchaseOrdersEmptyTitle")}
          body={t("purchaseOrdersEmptyBody")}
          action={action}
        />
      ) : visible.length === 0 ? (
        <p className="rounded-md border border-dashed border-border-strong p-6 text-center text-muted">
          {t("noMatches")}
        </p>
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("poNumber")}</Th>
              <Th>{t("supplier")}</Th>
              <Th>{t("status")}</Th>
              <Th>{t("expectedOn")}</Th>
              <Th numeric>{t("lines")}</Th>
              <Th numeric>{t("total")}</Th>
            </Tr>
          </THead>
          <TBody>
            {visible.map((o) => (
              <Tr key={o.id}>
                <Td className="font-medium">
                  <Link
                    href={`/m/${locationId}/inventory/purchase-orders/${o.id}`}
                    className="underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                  >
                    {t("poTitle", { number: o.number })}
                  </Link>
                </Td>
                <Td>{o.supplier_name}</Td>
                <Td>
                  <Badge tone={PO_STATUS_TONE[o.status]}>{t(`poStatus.${o.status}`)}</Badge>
                </Td>
                <Td className="text-muted">
                  {o.expected_on
                    ? format.dateTime(new Date(`${o.expected_on}T00:00:00`), { dateStyle: "medium" })
                    : "—"}
                </Td>
                <Td numeric>{o.lines.length}</Td>
                <Td numeric>
                  <MoneyText value={minor(orderTotalMinor(o))} />
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </section>
  );
}
