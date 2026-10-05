"use client";

import { BicycleIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { QueryState } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { useDeliveryOrderAction, useDeliveryOrders, type DeliveryAction, type DeliveryOrder } from "@/lib/api/partners";
import { useCan, useMoney } from "@/lib/surface";

import { ORDER_FILTERS, orderActions, orderInFilter, orderTone, type OrderFilter } from "./logic";

/**
 * INT-07: the delivery order list. Orders from Uber Eats and DoorDash wait here for a decision
 * (unless the store auto-accepts); accepting injects the check and tells the provider, rejecting
 * tells the provider the restaurant cannot take it.
 */
export function OrdersPanel({ locationId }: { locationId: string }) {
  const t = useTranslations("integrations");
  const fmt = useLocationFormat();
  const money = useMoney();
  const canOperate = useCan("partners.operate");
  const orders = useDeliveryOrders(locationId);
  const act = useDeliveryOrderAction(locationId);
  const [filter, setFilter] = useState<OrderFilter>("attention");
  const [rejecting, setRejecting] = useState<DeliveryOrder | null>(null);
  const [reason, setReason] = useState("");

  const run = (order: DeliveryOrder, action: DeliveryAction, onDone?: () => void) =>
    act.mutate(
      { id: order.id, action, reason: action === "reject" ? reason.trim() : "" },
      {
        onSuccess: () => {
          toast({
            tone: "success",
            title:
              action === "accept" ? t("orderAccepted") : action === "reject" ? t("orderRejected") : t("orderUpdated"),
          });
          onDone?.();
        },
        onError: (error) =>
          toast({
            tone: "error",
            title: error instanceof Error && error.message ? error.message : t("orderActionFailed"),
          }),
      },
    );

  const pendingFor = (order: DeliveryOrder, action: DeliveryAction) =>
    act.isPending && act.variables?.id === order.id && act.variables.action === action;

  return (
    <section aria-label={t("ordersTitle")}>
      <SectionToolbar title={t("ordersTitle")} description={t("ordersHelp")} />
      <div className="mb-4 max-w-xs">
        <SelectField
          label={t("show")}
          value={filter}
          onChange={(e) => setFilter(e.target.value as OrderFilter)}
          options={ORDER_FILTERS.map((f) => ({ value: f, label: t(`ordersFilter_${f}`) }))}
        />
      </div>
      <QueryState query={orders}>
        {(all) => {
          const rows = all.filter((o) => orderInFilter(o.status, filter));
          if (rows.length === 0) {
            return (
              <EmptyState
                icon={<BicycleIcon className="size-10" />}
                title={t("ordersEmptyTitle")}
                body={t("ordersEmptyBody")}
              />
            );
          }
          return (
            <Table aria-label={t("ordersTitle")}>
              <THead>
                <Tr>
                  <Th>{t("orderReceived")}</Th>
                  <Th>{t("provider")}</Th>
                  <Th>{t("orderCustomer")}</Th>
                  <Th>{t("orderItems")}</Th>
                  <Th numeric>{t("orderTotal")}</Th>
                  <Th>{t("status")}</Th>
                  <Th>
                    <span className="sr-only">{t("actions")}</span>
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {rows.map((o) => {
                  const { primary, reject } = orderActions(o.status);
                  const id = o.display_id || o.external_id;
                  return (
                    <Tr key={o.id}>
                      <Td className="text-muted">{fmt.dateTime(o.created_at)}</Td>
                      <Td>
                        <div className="flex flex-col">
                          <span className="font-medium">{t(`provider_${o.provider}`)}</span>
                          <span className="font-mono text-caption text-muted">{t("orderNumber", { id })}</span>
                        </div>
                      </Td>
                      <Td>{o.customer_name || "—"}</Td>
                      <Td className="max-w-72">
                        <div className="flex flex-col">
                          <span className="text-muted">{t("orderItemCount", { count: o.lines.length })}</span>
                          <ul className="text-caption">
                            {o.lines.map((l) => (
                              <li key={`${l.external_id}-${l.name}`}>
                                {l.quantity} × {l.name}
                              </li>
                            ))}
                          </ul>
                        </div>
                      </Td>
                      <Td numeric>
                        <div className="flex flex-col items-end">
                          {o.check_id ? (
                            <>
                              <MoneyText value={o.check_total} />
                              <span className="text-caption text-muted">
                                {t("orderCheck", { number: o.check_number })}
                              </span>
                            </>
                          ) : (
                            <span className="text-caption text-muted">
                              {t("orderProviderTotal", { amount: money(o.provider_total) })}
                            </span>
                          )}
                        </div>
                      </Td>
                      <Td>
                        <div className="flex max-w-64 flex-col items-start gap-1">
                          <Badge tone={orderTone(o.status)}>{t(`orderStatus_${o.status}`)}</Badge>
                          {o.problem ? <span className="text-caption break-words text-muted">{o.problem}</span> : null}
                        </div>
                      </Td>
                      <Td className="text-right">
                        {canOperate ? (
                          <div className="flex flex-wrap items-center justify-end gap-1">
                            {o.status === "needs_mapping" ? (
                              <Link
                                href={`/m/${locationId}/integrations/delivery`}
                                className="text-label font-medium text-primary underline"
                              >
                                {t("matchItemsFirst")}
                              </Link>
                            ) : null}
                            {primary ? (
                              <Button
                                size="sm"
                                variant={primary === "accept" ? "primary" : "secondary"}
                                loading={pendingFor(o, primary)}
                                disabled={act.isPending}
                                onClick={() => run(o, primary)}
                              >
                                {t(
                                  primary === "accept"
                                    ? "acceptOrder"
                                    : primary === "ready"
                                      ? "markReady"
                                      : "markPickedUp",
                                )}
                                <span className="sr-only"> {t("orderNumber", { id })}</span>
                              </Button>
                            ) : null}
                            {reject ? (
                              <Button
                                size="sm"
                                variant="ghost"
                                disabled={act.isPending}
                                onClick={() => {
                                  setReason("");
                                  setRejecting(o);
                                }}
                              >
                                {t("rejectOrder")}
                                <span className="sr-only"> {t("orderNumber", { id })}</span>
                              </Button>
                            ) : null}
                          </div>
                        ) : null}
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
          );
        }}
      </QueryState>
      <RejectDialog
        order={rejecting}
        reason={reason}
        onReason={setReason}
        pending={act.isPending}
        onClose={() => setRejecting(null)}
        onConfirm={(order) => run(order, "reject", () => setRejecting(null))}
      />
    </section>
  );
}

function RejectDialog({
  order,
  reason,
  onReason,
  pending,
  onClose,
  onConfirm,
}: {
  order: DeliveryOrder | null;
  reason: string;
  onReason: (value: string) => void;
  pending: boolean;
  onClose: () => void;
  onConfirm: (order: DeliveryOrder) => void;
}) {
  const t = useTranslations("integrations");
  const tc = useTranslations("common");
  return (
    <ConfirmDialog
      open={order !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("rejectTitle", { id: order ? order.display_id || order.external_id : "" })}
      body={t("rejectBody")}
      confirmLabel={t("rejectConfirm")}
      cancelLabel={tc("cancel")}
      closeLabel={tc("close")}
      pending={pending}
      onConfirm={() => order && onConfirm(order)}
    >
      <TextareaField
        label={t("rejectReason")}
        helper={t("rejectReasonHelp")}
        value={reason}
        maxLength={200}
        onChange={(e) => onReason(e.target.value)}
      />
    </ConfirmDialog>
  );
}
