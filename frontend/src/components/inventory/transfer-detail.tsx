"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { FormLevelError } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { formatQuantity } from "@/lib/backoffice/decimal";
import { useCancelTransfer, useReceiveTransfer, useSendTransfer, type Transfer } from "@/lib/api/transfers";
import { useCan, useSurface } from "@/lib/surface";

import { TRANSFER_TONE } from "./transfer-tone";
import { TransferForm } from "./transfer-form";
import { isShort, lineVariance, receiveComplete, varianceLineCount } from "./transfer-math";

/** One transfer: its lines and what can be done next on this side (INV-07). */
export function TransferDetail({ transfer, onClose }: { transfer: Transfer | null; onClose: () => void }) {
  const t = useTranslations("inventoryTransfers");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={transfer !== null}
      onOpenChange={(next) => !next && onClose()}
      title={transfer ? t("transferTitle", { number: transfer.number }) : ""}
      description={
        transfer ? t("route", { from: transfer.from_location.name, to: transfer.to_location.name }) : undefined
      }
      closeLabel={tc("close")}
    >
      {transfer ? <Body key={transfer.id} transfer={transfer} onClose={onClose} /> : null}
    </Dialog>
  );
}

function Body({ transfer, onClose }: { transfer: Transfer; onClose: () => void }) {
  const t = useTranslations("inventoryTransfers");
  const tc = useTranslations("common");
  const ti = useTranslations("inventoryAdmin");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const canTransfer = useCan("inventory.transfer");
  const outgoing = transfer.from_location.id === location.id;
  const [mode, setMode] = useState<"view" | "receive">("view");
  const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState<"send" | "cancel" | null>(null);
  const send = useSendTransfer(location.id);
  const cancel = useCancelTransfer(location.id);
  const showReceived = transfer.status === "received";
  const unit = (u: string) => ti(`units.${u as "g"}`);

  const canSend = canTransfer && outgoing && transfer.status === "draft";
  const canCancel = canTransfer && outgoing && (transfer.status === "draft" || transfer.status === "sent");
  const canReceive = canTransfer && !outgoing && transfer.status === "sent";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={TRANSFER_TONE[transfer.status]}>{t(`status_${transfer.status}`)}</Badge>
        {transfer.sent_at ? (
          <span className="text-caption text-muted">{t("sentAt", { when: fmt.dateTime(transfer.sent_at) })}</span>
        ) : null}
        {transfer.received_at ? (
          <span className="text-caption text-muted">
            {t("receivedAt", { when: fmt.dateTime(transfer.received_at) })}
          </span>
        ) : null}
      </div>
      {transfer.notes ? <p className="text-body">{transfer.notes}</p> : null}

      {mode === "receive" ? (
        <ReceiveForm transfer={transfer} onDone={onClose} onBack={() => setMode("view")} />
      ) : (
        <>
          <Table>
            <caption className="sr-only">{t("linesCaption")}</caption>
            <THead>
              <Tr>
                <Th>{t("ingredient")}</Th>
                <Th numeric>{t("sent")}</Th>
                {showReceived ? <Th numeric>{t("received")}</Th> : null}
                {showReceived ? <Th numeric>{t("difference")}</Th> : null}
                {transfer.status !== "draft" ? <Th numeric>{t("value")}</Th> : null}
              </Tr>
            </THead>
            <TBody>
              {transfer.lines.map((l) => {
                const diff = l.received_quantity === null ? null : l.variance;
                const short = l.received_quantity !== null && isShort(l.quantity, l.received_quantity);
                return (
                  <Tr key={l.id}>
                    <Td className="font-medium">{l.ingredient_name}</Td>
                    <Td numeric>
                      {formatQuantity(l.quantity, fmt.locale)} {unit(l.base_unit)}
                    </Td>
                    {showReceived ? (
                      <Td numeric>
                        {l.received_quantity === null
                          ? "—"
                          : `${formatQuantity(l.received_quantity, fmt.locale)} ${unit(l.base_unit)}`}
                      </Td>
                    ) : null}
                    {showReceived ? (
                      <Td numeric className={short ? "text-danger" : undefined}>
                        {diff === null ? "—" : formatQuantity(diff, fmt.locale)}
                        {short ? <span className="block text-caption">{t("short")}</span> : null}
                      </Td>
                    ) : null}
                    {transfer.status !== "draft" ? (
                      <Td numeric>
                        <MoneyText value={l.value} />
                      </Td>
                    ) : null}
                  </Tr>
                );
              })}
            </TBody>
          </Table>
          {showReceived && transfer.receive_notes ? (
            <p className="text-label text-muted">{t("receiveNotes", { notes: transfer.receive_notes })}</p>
          ) : null}
          {transfer.status === "sent" && outgoing ? <p className="text-label text-muted">{t("sentHelp")}</p> : null}
          <div className="flex flex-wrap justify-end gap-2">
            {canCancel ? (
              <Button variant="ghost" onClick={() => setConfirm("cancel")}>
                {t("cancelTransfer")}
              </Button>
            ) : null}
            {canSend ? (
              <>
                <Button variant="secondary" onClick={() => setEditing(true)}>
                  {t("editDraft")}
                </Button>
                <Button variant="primary" onClick={() => setConfirm("send")}>
                  {t("send")}
                </Button>
              </>
            ) : null}
            {canReceive ? (
              <Button variant="primary" onClick={() => setMode("receive")}>
                {t("receive")}
              </Button>
            ) : null}
            <Button variant="ghost" onClick={onClose}>
              {tc("close")}
            </Button>
          </div>
        </>
      )}

      <TransferForm open={editing} draft={transfer} onClose={() => setEditing(false)} />
      <ConfirmDialog
        open={confirm === "send"}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={t("sendTitle", { number: transfer.number })}
        body={t("sendBody", { from: transfer.from_location.name, to: transfer.to_location.name })}
        confirmLabel={t("send")}
        pending={send.isPending}
        error={send.error}
        onConfirm={() =>
          send.mutate(transfer.id, {
            onSuccess: () => {
              setConfirm(null);
              toast({ tone: "success", title: t("sentToast", { number: transfer.number }) });
            },
          })
        }
      />
      <ConfirmDialog
        open={confirm === "cancel"}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={t("cancelTitle", { number: transfer.number })}
        body={transfer.status === "sent" ? t("cancelSentBody") : t("cancelDraftBody")}
        confirmLabel={t("cancelTransfer")}
        destructive
        pending={cancel.isPending}
        error={cancel.error}
        onConfirm={() =>
          cancel.mutate(transfer.id, {
            onSuccess: () => {
              setConfirm(null);
              toast({ tone: "success", title: t("cancelledToast", { number: transfer.number }) });
            },
          })
        }
      />
    </div>
  );
}

/** Check in what arrived: every line needs a quantity (0 if nothing came); differences are kept as variance. */
function ReceiveForm({ transfer, onDone, onBack }: { transfer: Transfer; onDone: () => void; onBack: () => void }) {
  const t = useTranslations("inventoryTransfers");
  const tc = useTranslations("common");
  const ti = useTranslations("inventoryAdmin");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const receive = useReceiveTransfer(location.id);
  const [received, setReceived] = useState<Record<string, string>>(() =>
    Object.fromEntries(transfer.lines.map((l) => [l.id, l.quantity])),
  );
  const [notes, setNotes] = useState("");
  const ids = transfer.lines.map((l) => l.id);
  const complete = receiveComplete(received, ids);
  const different = varianceLineCount(transfer.lines, received);

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!complete) return;
        receive.mutate(
          {
            transferId: transfer.id,
            body: {
              notes: notes.trim(),
              lines: transfer.lines.map((l) => ({ line_id: l.id, received_quantity: received[l.id].trim() })),
            },
          },
          {
            onSuccess: () => {
              toast({
                tone: different ? "info" : "success",
                title: different
                  ? t("receivedWithVariance", { count: different })
                  : t("receivedToast", { number: transfer.number }),
              });
              onDone();
            },
          },
        );
      }}
    >
      <p className="text-body text-muted">{t("receiveHelp")}</p>
      <div className="flex flex-col gap-3">
        {transfer.lines.map((l) => {
          const variance = lineVariance(l.quantity, received[l.id] ?? "");
          const short = isShort(l.quantity, received[l.id] ?? "");
          const unit = ti(`units.${l.base_unit as "g"}`);
          return (
            <div key={l.id} className="grid grid-cols-[1fr_8rem] items-start gap-3">
              <div className="flex flex-col pt-7">
                <span className="font-medium">{l.ingredient_name}</span>
                <span className="text-caption text-muted">
                  {t("expected", { qty: formatQuantity(l.quantity, fmt.locale), unit })}
                </span>
              </div>
              <Input
                label={t("receivedQty", { unit })}
                inputMode="decimal"
                value={received[l.id] ?? ""}
                onChange={(e) => setReceived((r) => ({ ...r, [l.id]: e.target.value }))}
                error={(received[l.id] ?? "") !== "" && variance === null ? t("quantityInvalid") : undefined}
                helper={
                  variance !== null && variance !== "0"
                    ? short
                      ? t("shortBy", { qty: formatQuantity(variance.replace("-", ""), fmt.locale) })
                      : t("overBy", { qty: formatQuantity(variance, fmt.locale) })
                    : undefined
                }
              />
            </div>
          );
        })}
      </div>
      {different > 0 ? (
        <p role="status" className="rounded-md bg-warning-bg p-3 text-label text-warning">
          {t("varianceWarning", { count: different })}
        </p>
      ) : null}
      <Input label={t("receiveNotesLabel")} value={notes} maxLength={2000} onChange={(e) => setNotes(e.target.value)} />
      <FormLevelError error={receive.error} shownFields={[]} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onBack} disabled={receive.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" disabled={!complete} loading={receive.isPending}>
          {t("confirmReceive")}
        </Button>
      </div>
    </form>
  );
}
