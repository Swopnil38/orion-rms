"use client";

import { PrinterIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { Button, type ButtonProps } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { printGroup, queuePrint } from "@/lib/api/printing";
import { useOnline } from "@/lib/hooks/use-online";
import { discard, onSynced, retry, useOutbox } from "@/lib/offline/outbox";
import { useCan } from "@/lib/surface";

import { printState } from "./print-state";

/**
 * "Print receipt" / "Print chit" (POS-07, INT-04). Queues the request through the offline outbox
 * with its own Idempotency-Key, so a retry or a reload never prints twice and a lost connection
 * only delays it. Shows sending, sent, offline-queued and error states; hidden without `print.use`.
 * "Sent" means the job reached the print queue; the bridge prints it within a couple of seconds.
 */
export function PrintButton({
  locationId,
  kind,
  documentId,
  queueLabel,
  size = "md",
  variant = "secondary",
}: {
  locationId: string;
  kind: "receipt" | "chit";
  documentId: string;
  /** Outbox description, e.g. "Print receipt for check 12". */
  queueLabel: string;
  size?: ButtonProps["size"];
  variant?: ButtonProps["variant"];
}) {
  const t = useTranslations("printing.button");
  const tc = useTranslations("common");
  const can = useCan("print.use");
  const online = useOnline();
  const group = printGroup(kind, documentId);
  const { entries } = useOutbox(group);
  const [justSent, setJustSent] = useState(false);

  useEffect(
    () =>
      onSynced((entry) => {
        if (entry.group !== group) return;
        setJustSent(true);
        toast({ tone: "success", title: t(kind === "receipt" ? "sentReceipt" : "sentChit") });
      }),
    [group, kind, t],
  );

  if (!can) return null;
  const state = printState(entries, online, justSent);

  return (
    <div className="flex flex-col gap-1">
      <Button
        size={size}
        variant={variant}
        loading={state.kind === "sending"}
        disabled={state.kind === "offline" || state.kind === "error"}
        icon={<PrinterIcon aria-hidden weight="bold" className="size-5" />}
        onClick={() => {
          setJustSent(false);
          queuePrint(locationId, kind, documentId, queueLabel);
        }}
      >
        {t(kind === "receipt" ? "printReceipt" : "printChit")}
      </Button>
      <div role="status" aria-live="polite" className="text-caption">
        {state.kind === "offline" ? <p className="text-warning">{t("offline")}</p> : null}
        {state.kind === "sent" ? <p className="text-success">{t("sent")}</p> : null}
      </div>
      {state.kind === "error" ? (
        <div role="alert" className="flex flex-col gap-1 text-caption text-danger">
          <p>{state.message || t("failed")}</p>
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => retry(state.entryId)}>
              {tc("retry")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => discard(state.entryId)}>
              {t("discard")}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
