"use client";

import { QrCodeIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { toast } from "@/components/ui/toast";
import { useDecideGuestOrder, useGuestOrders, type StaffGuestOrder } from "@/lib/api/public";
import { useClock } from "@/lib/hooks/use-clock";
import { useCan } from "@/lib/surface";

import { usePos } from "./pos-context";

/** Ids that are new since the last look; the first look only sets the baseline (nothing to announce). */
export function newOrderIds(previous: ReadonlySet<string> | null, current: readonly StaffGuestOrder[]): string[] {
  if (previous === null) return [];
  return current.filter((o) => !previous.has(o.id)).map((o) => o.id);
}

/** Minutes a guest order has been waiting, never negative. */
export function waitingMinutes(createdAt: string, now: Date): number {
  return Math.max(0, Math.floor((now.getTime() - new Date(createdAt).getTime()) / 60000));
}

/**
 * Guest orders placed from a table QR wait here for a server to confirm (FOH-06). Confirming sends the
 * items to the kitchen; declining removes them from the check. A badge on the button counts what waits.
 */
export function GuestOrdersButton() {
  const t = useTranslations("guestOrders");
  const { loc } = usePos();
  const canView = useCan("orders.view");
  const [open, setOpen] = useState(false);
  const orders = useGuestOrders(loc, canView);
  const rows = orders.data ?? [];
  const seen = useRef<Set<string> | null>(null);

  useEffect(() => {
    if (!orders.data) return;
    for (const id of newOrderIds(seen.current, orders.data)) {
      const order = orders.data.find((o) => o.id === id);
      if (order) toast({ tone: "info", title: t("newOrder", { table: order.table_name }) });
    }
    seen.current = new Set(orders.data.map((o) => o.id));
  }, [orders.data, t]);

  if (!canView) return null;
  return (
    <>
      <Button icon={<QrCodeIcon aria-hidden weight="bold" className="size-5" />} onClick={() => setOpen(true)}>
        {t("button")}
        {rows.length > 0 ? (
          <Badge tone="warning" aria-label={t("waitingCount", { count: rows.length })}>
            {rows.length}
          </Badge>
        ) : null}
      </Button>
      <GuestOrdersDialog open={open} onOpenChange={setOpen} orders={orders} />
    </>
  );
}

function GuestOrdersDialog({
  open,
  onOpenChange,
  orders,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  orders: ReturnType<typeof useGuestOrders>;
}) {
  const t = useTranslations("guestOrders");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("title")}
      description={t("description")}
      closeLabel={tc("close")}
    >
      {orders.isPending ? (
        <TableSkeleton rows={3} />
      ) : orders.isError && !orders.data ? (
        <LoadError error={orders.error} onRetry={() => void orders.refetch()} />
      ) : (orders.data ?? []).length === 0 ? (
        <EmptyState icon={<QrCodeIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <GuestOrderList rows={orders.data ?? []} />
      )}
    </Dialog>
  );
}

function GuestOrderList({ rows }: { rows: StaffGuestOrder[] }) {
  const t = useTranslations("guestOrders");
  const { loc, fail } = usePos();
  const canAct = useCan("orders.create");
  const decide = useDecideGuestOrder(loc);
  const now = useClock();
  const [busy, setBusy] = useState<string | null>(null);

  const act = (order: StaffGuestOrder, decision: "confirm" | "reject") => {
    setBusy(`${order.id}:${decision}`);
    decide.mutate(
      { orderId: order.id, decision },
      {
        onSuccess: () =>
          toast({
            tone: "success",
            title: t(decision === "confirm" ? "confirmed" : "declined", { table: order.table_name }),
          }),
        onError: fail,
        onSettled: () => setBusy(null),
      },
    );
  };

  return (
    <ul className="flex max-h-[60dvh] flex-col gap-3 overflow-y-auto">
      {rows.map((order) => (
        <li key={order.id} className="flex flex-col gap-2 rounded-md border border-border bg-surface p-4">
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-h3 font-semibold">{t("table", { name: order.table_name })}</span>
            <span className="text-label text-muted">
              {t("waiting", { minutes: waitingMinutes(order.created_at, now ?? new Date(order.created_at)) })}
            </span>
          </div>
          <ul className="flex flex-col gap-1">
            {order.items.map((item) => (
              <li key={item.id} className="flex flex-col">
                <span className="text-body">
                  {item.quantity} × {item.name}
                </span>
                {item.modifiers.length > 0 ? (
                  <span className="text-caption text-muted">{item.modifiers.join(", ")}</span>
                ) : null}
                {item.allergy ? (
                  <Badge tone="danger" className="mt-1 self-start">
                    {t("allergy", { note: item.allergy })}
                  </Badge>
                ) : null}
                {item.notes ? <span className="text-caption text-muted">{item.notes}</span> : null}
              </li>
            ))}
          </ul>
          {order.note ? <p className="text-label text-muted">{t("note", { note: order.note })}</p> : null}
          <div className="flex justify-end gap-2">
            <Button
              variant="danger"
              disabled={!canAct || busy !== null}
              loading={busy === `${order.id}:reject`}
              onClick={() => act(order, "reject")}
              aria-label={t("declineFor", { name: order.table_name })}
            >
              {t("decline")}
            </Button>
            <Button
              variant="primary"
              disabled={!canAct || busy !== null}
              loading={busy === `${order.id}:confirm`}
              onClick={() => act(order, "confirm")}
              aria-label={t("confirmFor", { name: order.table_name })}
            >
              {t("confirm")}
            </Button>
          </div>
        </li>
      ))}
    </ul>
  );
}
