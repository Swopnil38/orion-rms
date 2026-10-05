"use client";

import { ArrowLeftIcon, DownloadSimpleIcon, PackageIcon, PaperPlaneTiltIcon, XCircleIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MoneyText } from "@/components/ui/money";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import {
  useCancelPurchaseOrder,
  useDownloadPurchaseOrderPdf,
  usePurchaseOrder,
  useReceive,
  useSendPurchaseOrder,
  useSuppliers,
  type PurchaseOrder,
} from "@/lib/api/inventory";
import { formatMinorForInput, formatQuantity, parseMoneyInput } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { uuid7 } from "@/lib/ids";
import { useCan, useMinor } from "@/lib/surface";

import {
  isPositiveQuantity,
  lineTotalMinor,
  orderTotalMinor,
  priceChanged,
  remainingQuantity,
  type ReceiveLineDraft,
} from "./po-math";
import { PO_STATUS_TONE } from "./purchase-order-list";

/** INV-04 / J-07: one purchase order: send (email PDF), download PDF, cancel, receive. */
export function PurchaseOrderDetail({ locationId, orderId }: { locationId: string; orderId: string }) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const format = useFormatter();
  const minor = useMinor();
  const { locale } = useLocationMoney();
  const canPurchase = useCan("inventory.purchase");
  const canReceive = useCan("inventory.receive");
  const order = usePurchaseOrder(locationId, orderId);
  const suppliers = useSuppliers(locationId);
  const send = useSendPurchaseOrder(locationId);
  const cancel = useCancelPurchaseOrder(locationId);
  const download = useDownloadPurchaseOrderPdf(locationId);
  const [confirm, setConfirm] = useState<"send" | "cancel" | null>(null);
  const [receiving, setReceiving] = useState(false);

  const back = (
    <Button asChild variant="ghost" size="sm">
      <Link href={`/m/${locationId}/inventory/purchase-orders`}>
        <ArrowLeftIcon aria-hidden className="size-4" />
        {t("backToPurchaseOrders")}
      </Link>
    </Button>
  );

  if (order.isPending) return <TableSkeleton rows={6} />;
  if (order.isError) return <LoadError error={order.error} onRetry={() => void order.refetch()} />;
  const po = order.data;
  const supplier = suppliers.data?.find((s) => s.id === po.supplier_id);
  const canSend = canPurchase && po.status === "draft";
  const canCancel = canPurchase && (po.status === "draft" || po.status === "sent");
  const openForReceipt = canReceive && ["draft", "sent", "partially_received"].includes(po.status);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          {back}
          <h2 className="text-h1 font-bold tracking-tight">{t("poTitle", { number: po.number })}</h2>
          <Badge tone={PO_STATUS_TONE[po.status]}>{t(`poStatus.${po.status}`)}</Badge>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            icon={<DownloadSimpleIcon aria-hidden className="size-5" />}
            loading={download.isPending}
            onClick={() =>
              download.mutate(
                { orderId: po.id, number: po.number },
                { onError: (e) => toast({ tone: "error", title: e.message }) },
              )
            }
          >
            {t("downloadPdf")}
          </Button>
          {canCancel ? (
            <Button
              variant="ghost"
              icon={<XCircleIcon aria-hidden className="size-5" />}
              onClick={() => setConfirm("cancel")}
            >
              {t("cancelOrder")}
            </Button>
          ) : null}
          {canSend ? (
            <Button
              variant={openForReceipt && !receiving ? "secondary" : "primary"}
              icon={<PaperPlaneTiltIcon aria-hidden className="size-5" />}
              onClick={() => setConfirm("send")}
            >
              {t("sendToSupplier")}
            </Button>
          ) : null}
          {openForReceipt && !receiving ? (
            <Button
              variant="primary"
              icon={<PackageIcon aria-hidden className="size-5" />}
              onClick={() => setReceiving(true)}
            >
              {t("receiveDelivery")}
            </Button>
          ) : null}
        </div>
      </div>

      <dl className="grid gap-4 rounded-lg border border-border bg-surface p-6 shadow-1 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-label text-muted">{t("supplier")}</dt>
          <dd className="font-semibold">{po.supplier_name}</dd>
          {supplier?.email ? <dd className="text-label text-muted">{supplier.email}</dd> : null}
        </div>
        <div>
          <dt className="text-label text-muted">{t("expectedOn")}</dt>
          <dd>
            {po.expected_on ? format.dateTime(new Date(`${po.expected_on}T00:00:00`), { dateStyle: "medium" }) : "—"}
          </dd>
        </div>
        <div>
          <dt className="text-label text-muted">{t("sentAt")}</dt>
          <dd>
            {po.sent_at
              ? format.dateTime(new Date(po.sent_at), { dateStyle: "medium", timeStyle: "short" })
              : t("notSent")}
          </dd>
        </div>
        <div>
          <dt className="text-label text-muted">{t("total")}</dt>
          <dd className="text-h3 font-semibold">
            <MoneyText value={minor(orderTotalMinor(po))} />
          </dd>
        </div>
        {po.notes ? (
          <div className="sm:col-span-2 lg:col-span-4">
            <dt className="text-label text-muted">{t("notes")}</dt>
            <dd className="whitespace-pre-line">{po.notes}</dd>
          </div>
        ) : null}
      </dl>

      {receiving ? (
        <ReceiveForm locationId={locationId} order={po} onDone={() => setReceiving(false)} />
      ) : (
        <Card>
          <CardHeader title={t("lines")} />
          <Table>
            <THead>
              <Tr>
                <Th>{t("ingredient")}</Th>
                <Th numeric>{t("ordered")}</Th>
                <Th numeric>{t("received")}</Th>
                <Th numeric>{t("unitPrice")}</Th>
                <Th numeric>{t("lineTotal")}</Th>
              </Tr>
            </THead>
            <TBody>
              {po.lines.map((l) => (
                <Tr key={l.id}>
                  <Td className="font-medium">{l.ingredient_name}</Td>
                  <Td numeric>{t("qtyUnit", { qty: formatQuantity(l.quantity, locale), unit: l.unit_name })}</Td>
                  <Td numeric>
                    {t("qtyUnit", { qty: formatQuantity(l.received_quantity, locale), unit: l.unit_name })}
                  </Td>
                  <Td numeric>
                    <MoneyText value={l.unit_price} />
                  </Td>
                  <Td numeric>
                    <MoneyText value={minor(lineTotalMinor(l.quantity, l.unit_price.amount))} />
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        </Card>
      )}

      <ConfirmDialog
        open={confirm === "send"}
        onOpenChange={(open) => !open && setConfirm(null)}
        tone="primary"
        title={t("sendConfirmTitle", { number: po.number })}
        body={supplier?.email ? t("sendConfirmBody", { email: supplier.email }) : t("sendConfirmNoEmail")}
        confirmLabel={t("sendToSupplier")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={send.isPending}
        onConfirm={() =>
          send.mutate(po.id, {
            onSuccess: () => {
              setConfirm(null);
              toast({ tone: "success", title: t("poSent", { number: po.number }) });
            },
            onError: (e) => toast({ tone: "error", title: e.message }),
          })
        }
      />
      <ConfirmDialog
        open={confirm === "cancel"}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={t("cancelConfirmTitle", { number: po.number })}
        body={t("cancelConfirmBody")}
        confirmLabel={t("cancelOrder")}
        cancelLabel={t("keepOrder")}
        closeLabel={tc("close")}
        pending={cancel.isPending}
        onConfirm={() =>
          cancel.mutate(po.id, {
            onSuccess: () => {
              setConfirm(null);
              toast({ tone: "success", title: t("poCanceled", { number: po.number }) });
            },
            onError: (e) => toast({ tone: "error", title: e.message }),
          })
        }
      />
    </div>
  );
}

/** J-07: actual quantities and unit prices for this delivery; partial receipts allowed. */
function ReceiveForm({ locationId, order, onDone }: { locationId: string; order: PurchaseOrder; onDone: () => void }) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const minor = useMinor();
  const { currency, symbol, locale } = useLocationMoney();
  const receive = useReceive(locationId);
  // One key per attempt: a retry after a lost response is applied once (J-07). A request the
  // server rejected (4xx) changed nothing, so the corrected form gets a fresh key.
  const [idempotencyKey, setIdempotencyKey] = useState(uuid7);
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<(ReceiveLineDraft & { name: string; unitName: string })[]>(() =>
    order.lines.map((l) => {
      const remaining = remainingQuantity(l);
      return {
        orderLineId: l.id,
        ingredientId: l.ingredient_id,
        purchaseUnitId: l.purchase_unit_id,
        include: remaining !== "0",
        quantity: remaining,
        unitPrice: formatMinorForInput(l.unit_price.amount, currency),
        orderedPriceMinor: l.unit_price.amount,
        name: l.ingredient_name,
        unitName: l.unit_name,
      };
    }),
  );
  const [showErrors, setShowErrors] = useState(false);
  const update = (id: string, patch: Partial<ReceiveLineDraft>) =>
    setLines((ls) => ls.map((l) => (l.orderLineId === id ? { ...l, ...patch } : l)));

  const errorsFor = (l: ReceiveLineDraft) =>
    !l.include
      ? {}
      : {
          quantity: isPositiveQuantity(l.quantity) ? undefined : t("quantityInvalid"),
          price: parseMoneyInput(l.unitPrice, currency) === null ? t("moneyInvalid") : undefined,
        };
  const included = lines.filter((l) => l.include);
  const total = included.reduce(
    (sum, l) => sum + lineTotalMinor(l.quantity, parseMoneyInput(l.unitPrice, currency) ?? 0),
    0,
  );

  const submit = () => {
    setShowErrors(true);
    if (included.length === 0 || included.some((l) => Object.values(errorsFor(l)).some(Boolean))) return;
    receive.mutate(
      {
        idempotencyKey,
        body: {
          order_id: order.id,
          notes: notes.trim(),
          lines: included.map((l) => ({
            order_line_id: l.orderLineId,
            ingredient_id: l.ingredientId,
            purchase_unit_id: l.purchaseUnitId,
            quantity: l.quantity,
            unit_price: { amount: parseMoneyInput(l.unitPrice, currency) ?? 0, currency },
          })),
        },
      },
      {
        onSuccess: () => {
          toast({
            tone: "success",
            title: t("receivedToast", { number: order.number }),
            description: t("receivedDetail"),
          });
          onDone();
        },
        onError: (error) => {
          if (error instanceof ApiError && error.status < 500 && error.status !== 409) setIdempotencyKey(uuid7());
        },
      },
    );
  };

  return (
    <Card>
      <CardHeader title={t("receiveTitle")} description={t("receiveHelp")} />
      {showErrors && included.length === 0 ? (
        <p role="alert" className="mb-3 text-caption text-danger">
          {t("receiveNothing")}
        </p>
      ) : null}
      <Table className="mb-4">
        <THead>
          <Tr>
            <Th>{t("receiveLine")}</Th>
            <Th>{t("ingredient")}</Th>
            <Th numeric>{t("stillToCome")}</Th>
            <Th>{t("receivedQuantity")}</Th>
            <Th>{t("actualUnitPrice")}</Th>
            <Th numeric>{t("lineTotal")}</Th>
          </Tr>
        </THead>
        <TBody>
          {lines.map((l, index) => {
            const errors: { quantity?: string; price?: string } = showErrors ? errorsFor(l) : {};
            const parsed = parseMoneyInput(l.unitPrice, currency);
            const source = order.lines[index]!;
            return (
              <Tr key={l.orderLineId} className="align-top">
                <Td className="py-3">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    aria-label={t("receiveLineN", { name: l.name })}
                    checked={l.include}
                    onChange={(e) => update(l.orderLineId, { include: e.target.checked })}
                  />
                </Td>
                <Td className="py-2 pt-3 font-medium">{l.name}</Td>
                <Td numeric className="py-2 pt-3">
                  {t("qtyUnit", { qty: formatQuantity(remainingQuantity(source), locale), unit: l.unitName })}
                </Td>
                <Td className="min-w-32 py-2">
                  <CellInput
                    label={t("receivedQuantityN", { name: l.name })}
                    inputMode="decimal"
                    value={l.quantity}
                    disabled={!l.include}
                    suffix={l.unitName}
                    onChange={(e) => update(l.orderLineId, { quantity: e.target.value })}
                    error={errors.quantity}
                  />
                </Td>
                <Td className="min-w-36 py-2">
                  <CellInput
                    label={t("actualUnitPriceN", { name: l.name })}
                    leading={symbol}
                    inputMode="decimal"
                    value={l.unitPrice}
                    disabled={!l.include}
                    onChange={(e) => update(l.orderLineId, { unitPrice: e.target.value })}
                    error={errors.price}
                  />
                  {l.include && priceChanged(l, parsed) ? (
                    <p className="mt-1 text-caption text-warning">
                      {t("priceChangedFrom")} <MoneyText value={minor(l.orderedPriceMinor)} />
                    </p>
                  ) : null}
                </Td>
                <Td numeric className="py-2 pt-3">
                  {l.include ? <MoneyText value={minor(lineTotalMinor(l.quantity, parsed ?? 0))} /> : "—"}
                </Td>
              </Tr>
            );
          })}
        </TBody>
      </Table>
      <div className="mb-4 max-w-xl">
        <TextareaField label={t("deliveryNotes")} value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />
      </div>
      <FormError error={receive.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-h3 font-semibold">
          {t("deliveryTotal")}: <MoneyText value={minor(total)} />
        </p>
        <div className="flex gap-2">
          <Button onClick={onDone} disabled={receive.isPending}>
            {tc("cancel")}
          </Button>
          <Button variant="primary" loading={receive.isPending} onClick={submit}>
            {t("confirmReceipt")}
          </Button>
        </div>
      </div>
    </Card>
  );
}
