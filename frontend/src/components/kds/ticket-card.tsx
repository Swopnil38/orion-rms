"use client";

import {
  AlarmIcon,
  CheckCircleIcon,
  CheckIcon,
  ClockIcon,
  HourglassMediumIcon,
  PlayIcon,
  WarningIcon,
  WarningOctagonIcon,
} from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { memo, useCallback, useId } from "react";

import { PrintButton } from "@/components/printing/print-button";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import {
  changesDish,
  formatElapsed,
  groupByCourse,
  needsAcknowledgement,
  type AgingLevel,
  type Ticket,
  type TicketItem,
} from "@/lib/kds/board-model";

const AGING_STYLE: Record<AgingLevel, { header: string; Icon: typeof ClockIcon }> = {
  fresh: { header: "bg-ticket-fresh", Icon: ClockIcon },
  aging: { header: "bg-ticket-aging", Icon: HourglassMediumIcon },
  late: { header: "bg-ticket-late", Icon: WarningIcon },
  overdue: { header: "bg-ticket-overdue", Icon: AlarmIcon },
};

export interface TicketCardProps {
  locationId: string;
  ticket: Ticket;
  ageSeconds: number;
  aging: AgingLevel;
  isExpo: boolean;
  onBumpTicket: (ticket: Ticket) => void;
  onBumpItem: (ticket: Ticket, item: TicketItem) => void;
  onAcknowledge: (ticket: Ticket, item: TicketItem) => void;
  onStart: (ticket: Ticket) => void;
}

/** Ticket label for headers, toasts and announcements: "Table 12" or "Order #104". */
export function useTicketLabel() {
  const t = useTranslations("kds");
  return useCallback(
    (ticket: Pick<Ticket, "table_label" | "check_number">) =>
      ticket.table_label ? t("table", { label: ticket.table_label }) : t("order", { number: ticket.check_number }),
    [t],
  );
}

/**
 * One kitchen ticket (Design System §4.8): the whole header is the bump target and wears the
 * ticket-age colour with a text label and icon; items are 22 px, quantity first, each row bumps
 * that item; allergy items carry the red band that must be tapped before they can be bumped.
 */
export const TicketCard = memo(function TicketCard({
  locationId,
  ticket,
  ageSeconds,
  aging,
  isExpo,
  onBumpTicket,
  onBumpItem,
  onAcknowledge,
  onStart,
}: TicketCardProps) {
  const t = useTranslations("kds");
  const label = useTicketLabel()(ticket);
  const { header, Icon } = AGING_STYLE[aging];
  const metaId = useId();
  const live = ticket.items.filter((i) => i.status !== "voided");
  const readyCount = live.filter((i) => i.ready || i.status === "done").length;

  return (
    <article
      aria-label={label}
      data-testid="kds-ticket"
      data-aging={aging}
      className="relative flex w-80 shrink-0 flex-col self-start overflow-hidden rounded-lg border border-border-strong bg-surface shadow-2"
    >
      {aging === "overdue" ? (
        <span
          aria-hidden
          className="pointer-events-none absolute inset-0 z-10 rounded-lg border-4 border-ticket-overdue motion-safe:animate-pulse motion-reduce:border-8"
        />
      ) : null}
      <button
        type="button"
        onClick={() => onBumpTicket(ticket)}
        aria-label={t("bumpTicketLabel", { label })}
        aria-describedby={metaId}
        className={cn(
          "flex min-h-20 w-full flex-col gap-1 px-4 py-3 text-left text-inverse",
          "focus-visible:outline-4 focus-visible:-outline-offset-4 focus-visible:outline-focus",
          header,
        )}
      >
        <span className="flex items-center justify-between gap-2 text-kds-header font-bold">
          <span className="truncate text-kds-header">{label}</span>
          <span className="tabular text-display leading-none">{formatElapsed(ageSeconds)}</span>
        </span>
        <span id={metaId} className="flex items-center justify-between gap-2 text-kds-item font-bold">
          <span className="truncate">{ticket.server_name}</span>
          <span className="flex items-center gap-1">
            <Icon aria-hidden weight="bold" className="size-6" />
            {t(`aging.${aging}`)}
          </span>
        </span>
      </button>

      {ticket.recalled_at || ticket.status === "in_progress" || isExpo ? (
        <p className="flex flex-wrap gap-x-4 border-b border-border px-4 py-1 text-kds-item text-muted">
          {ticket.recalled_at ? <span className="font-semibold text-warning">{t("recalled")}</span> : null}
          {ticket.status === "in_progress" ? <span>{t("inProgress")}</span> : null}
          {isExpo ? <span>{t("readyCount", { ready: readyCount, total: live.length })}</span> : null}
        </p>
      ) : null}

      <div className="flex flex-col">
        {groupByCourse(ticket.items).map((group, index) => (
          <section key={`${group.course}-${index}`} aria-label={t("course", { course: group.course })}>
            <h3 className="border-y border-border bg-surface-sunken px-4 py-1 text-kds-item font-semibold tracking-wide text-muted uppercase">
              {t("course", { course: group.course })}
            </h3>
            <ul className="flex flex-col divide-y divide-border">
              {group.items.map((item) => (
                <li key={item.id}>
                  <ItemRow
                    item={item}
                    isExpo={isExpo}
                    onBump={() => onBumpItem(ticket, item)}
                    onAcknowledge={() => onAcknowledge(ticket, item)}
                  />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>

      <div className="border-t border-border p-2">
        <PrintButton
          locationId={locationId}
          kind="chit"
          documentId={ticket.id}
          queueLabel={t("printChitLabel", { label })}
          variant="ghost"
        />
      </div>

      {ticket.status === "new" ? (
        <div className="border-t border-border p-2">
          <Button
            variant="secondary"
            size="lg"
            fullWidth
            icon={<PlayIcon aria-hidden weight="bold" className="size-5" />}
            onClick={() => onStart(ticket)}
          >
            {t("start", { label })}
          </Button>
        </div>
      ) : null}
    </article>
  );
});

function ItemRow({
  item,
  isExpo,
  onBump,
  onAcknowledge,
}: {
  item: TicketItem;
  isExpo: boolean;
  onBump: () => void;
  onAcknowledge: () => void;
}) {
  const t = useTranslations("kds");
  const blocked = needsAcknowledgement(item);
  const finished = item.status !== "pending";
  const detailsId = useId();
  const name = { quantity: item.quantity, name: item.name, seat: item.seat };
  return (
    <div className="flex flex-col">
      {item.allergy ? (
        blocked ? (
          <button
            type="button"
            onClick={onAcknowledge}
            className="flex min-h-16 w-full items-center gap-2 bg-danger px-4 py-2 text-left text-kds-item font-bold text-inverse focus-visible:outline-4 focus-visible:-outline-offset-4 focus-visible:outline-focus"
          >
            <WarningOctagonIcon aria-hidden weight="fill" className="size-7 shrink-0" />
            <span className="flex flex-col">
              <span>{t("allergy", { allergy: item.allergy })}</span>
              <span className="font-semibold">{t("acknowledge", { name: item.name })}</span>
            </span>
          </button>
        ) : (
          <p className="flex items-center gap-2 bg-danger px-4 py-2 text-kds-item font-bold text-inverse">
            <WarningOctagonIcon aria-hidden weight="fill" className="size-7 shrink-0" />
            <span className="flex-1">{t("allergy", { allergy: item.allergy })}</span>
            <CheckIcon aria-hidden weight="bold" className="size-6 shrink-0" />
            <span className="sr-only">{t("acknowledged")}</span>
          </p>
        )
      ) : null}
      <button
        type="button"
        onClick={onBump}
        disabled={finished}
        aria-disabled={blocked || undefined}
        aria-label={finished ? t("itemLabel", name) : t("bumpItemLabel", name)}
        aria-describedby={detailsId}
        className={cn(
          "flex min-h-16 w-full items-start gap-3 px-4 py-2 text-left text-kds-item",
          "focus-visible:outline-4 focus-visible:-outline-offset-4 focus-visible:outline-focus",
          finished ? "text-muted" : "hover:bg-surface-sunken",
        )}
      >
        <span className="tabular w-8 shrink-0 font-bold">{item.quantity}×</span>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className={cn("font-semibold", finished && "line-through")}>{item.name}</span>
          <span id={detailsId} className="flex flex-col">
            {item.modifiers.map((modifier, i) => (
              <span
                key={`${modifier}-${i}`}
                className={cn(
                  modifier.startsWith("  ") ? "pl-4" : "pl-2",
                  !finished && changesDish(modifier) ? "font-semibold text-warning uppercase" : "text-muted",
                )}
              >
                {modifier.trim()}
              </span>
            ))}
            {item.notes ? <span className="pl-2 text-warning italic">{t("note", { note: item.notes })}</span> : null}
            {item.status === "voided" ? <span className="font-semibold text-danger">{t("voided")}</span> : null}
            {item.status === "done" ? (
              <span className="flex items-center gap-1 text-success">
                <CheckCircleIcon aria-hidden weight="bold" className="size-6" />
                {t("done")}
              </span>
            ) : isExpo && item.ready ? (
              <span className="flex items-center gap-1 text-success">
                <CheckCircleIcon aria-hidden weight="bold" className="size-6" />
                {t("ready")}
              </span>
            ) : null}
          </span>
        </span>
        {item.seat ? (
          <span aria-hidden className="shrink-0 rounded-sm border border-border-strong px-2 font-semibold">
            {t("seat", { seat: item.seat })}
          </span>
        ) : null}
      </button>
    </div>
  );
}
