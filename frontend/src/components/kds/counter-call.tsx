"use client";

import { BellRingingIcon, CheckIcon, HourglassMediumIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useCallback, useState } from "react";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Spinner } from "@/components/ui/spinner";
import { useCounterOrders } from "@/lib/api/counter-orders";
import { kitchenActions } from "@/lib/api/kitchen";
import { formatElapsed } from "@/lib/kds/board-model";
import { itemsSummary, waitingSeconds, type CounterOrder } from "@/lib/kds/counter-orders";
import { useCan } from "@/lib/surface";

import { useNow } from "./use-now";

/**
 * Expo "call the number" board for counter orders (J-02): finished orders listed large so staff can
 * call them out, each with a "Mark collected" tap; orders still cooking are listed beside them.
 */
export function CounterCall({ locationId }: { locationId: string }) {
  const t = useTranslations("kds.counter");
  const tc = useTranslations("common");
  const canCollect = useCan("kitchen.bump");
  const now = useNow();
  const [announcement, setAnnouncement] = useState("");

  const onReady = useCallback(
    (orders: CounterOrder[]) =>
      setAnnouncement(orders.map((o) => t("callAnnouncement", { number: o.number })).join(". ")),
    [t],
  );
  const board = useCounterOrders(locationId, onReady);

  if (board.isPending) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner label={tc("loading")} className="size-10" />
      </div>
    );
  }
  if (board.isError) {
    return (
      <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
        <p className="text-h2 font-semibold">{t("loadError")}</p>
        <Button variant="primary" onClick={() => void board.refetch()} loading={board.isFetching}>
          {tc("retry")}
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col gap-6 p-4 lg:flex-row" data-testid="counter-call">
      <section aria-labelledby="counter-ready" className="flex min-w-0 flex-1 flex-col gap-3">
        <h2 id="counter-ready" className="flex items-baseline gap-3 text-kds-header font-bold">
          <BellRingingIcon aria-hidden weight="bold" className="size-6 self-center" />
          {t("readyTitle")}
          <span className="text-body-touch font-normal text-muted" data-testid="counter-ready-count">
            {t("readyCount", { count: board.ready.length })}
          </span>
        </h2>
        {board.ready.length === 0 ? (
          <EmptyState
            icon={<BellRingingIcon weight="bold" className="size-12" />}
            title={t("readyEmptyTitle")}
            body={t("readyEmptyBody")}
          />
        ) : (
          <ul className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            {board.ready.map((order) => (
              <li key={order.check_id}>
                <article
                  aria-label={t("orderNumber", { number: order.number })}
                  className="flex flex-col gap-3 rounded-md border-2 border-success bg-surface p-4"
                >
                  <div className="flex items-baseline justify-between gap-4">
                    <p className="tabular text-display font-bold" data-testid="counter-ready-number">
                      {t("number", { number: order.number })}
                    </p>
                    <p className="tabular text-body-touch text-muted">
                      {t("waiting", { time: formatElapsed(waitingSeconds(order, now, board.clockOffsetMs)) })}
                    </p>
                  </div>
                  <p className="text-kds-item">{itemsSummary(order)}</p>
                  {canCollect ? (
                    <Button
                      variant="primary"
                      size="xl"
                      fullWidth
                      icon={<CheckIcon aria-hidden weight="bold" className="size-6" />}
                      aria-label={t("collectLabel", { number: order.number })}
                      onClick={() =>
                        kitchenActions.collect(
                          locationId,
                          order.check_id,
                          t("outbox.collect", { number: order.number }),
                        )
                      }
                    >
                      {t("collect")}
                    </Button>
                  ) : null}
                </article>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="counter-preparing" className="flex flex-col gap-3 lg:w-80">
        <h2 id="counter-preparing" className="flex items-baseline gap-3 text-h3 font-semibold">
          <HourglassMediumIcon aria-hidden weight="bold" className="size-5 self-center" />
          {t("preparingTitle")}
          <span className="text-body font-normal text-muted">
            {t("preparingCount", { count: board.preparing.length })}
          </span>
        </h2>
        {board.preparing.length === 0 ? (
          <p className="text-body-touch text-muted">{t("preparingEmpty")}</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {board.preparing.map((order) => (
              <li
                key={order.check_id}
                className="flex items-baseline justify-between gap-3 rounded-md border border-border bg-surface px-4 py-3"
              >
                <span className="tabular text-h2 font-bold">{t("number", { number: order.number })}</span>
                <span className="text-body-touch text-muted">
                  {t("preparingItems", { count: order.items.reduce((sum, i) => sum + i.quantity, 0) })}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="sr-only" aria-live="polite" role="status">
        {announcement}
      </div>
    </div>
  );
}
