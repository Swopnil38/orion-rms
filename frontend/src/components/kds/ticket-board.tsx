"use client";

import { CookingPotIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useCallback } from "react";

import { toast } from "@/components/ui/toast";
import { kitchenActions, type Station } from "@/lib/api/kitchen";
import {
  agingLevel,
  needsAcknowledgement,
  ticketAgeSeconds,
  unacknowledgedAllergies,
  type Ticket,
  type TicketItem,
} from "@/lib/kds/board-model";

import { TicketCard, useTicketLabel } from "./ticket-card";
import { useNow } from "./use-now";

/**
 * The station's open tickets as 320 px columns, oldest fire time left (KDS-02). Ages and
 * colours are recomputed on the device every second from the station thresholds (KDS-03).
 */
export function TicketBoard({
  locationId,
  station,
  tickets,
  clockOffsetMs,
  announce,
}: {
  locationId: string;
  station: Station;
  tickets: Ticket[];
  clockOffsetMs: number;
  announce: (message: string, urgent?: boolean) => void;
}) {
  const t = useTranslations("kds");
  const labelOf = useTicketLabel();
  const now = useNow(1000);

  const blocked = useCallback(
    (item: TicketItem) => {
      const message = t("acknowledgeFirst", { name: item.name });
      toast({ tone: "error", title: message });
      announce(message, true);
    },
    [t, announce],
  );

  const onBumpTicket = useCallback(
    (ticket: Ticket) => {
      const [first] = unacknowledgedAllergies(ticket);
      if (first) return blocked(first);
      kitchenActions.bumpTicket(locationId, ticket.id, t("outbox.bump", { label: labelOf(ticket) }));
      announce(t("bumped", { label: labelOf(ticket) }));
    },
    [locationId, t, labelOf, blocked, announce],
  );

  const onBumpItem = useCallback(
    (ticket: Ticket, item: TicketItem) => {
      if (needsAcknowledgement(item)) return blocked(item);
      kitchenActions.bumpItem(locationId, item.id, t("outbox.bumpItem", { name: item.name, label: labelOf(ticket) }));
    },
    [locationId, t, labelOf, blocked],
  );

  const onAcknowledge = useCallback(
    (ticket: Ticket, item: TicketItem) => {
      kitchenActions.acknowledgeAllergy(
        locationId,
        item.id,
        t("outbox.acknowledge", { name: item.name, label: labelOf(ticket) }),
      );
    },
    [locationId, t, labelOf],
  );

  const onStart = useCallback(
    (ticket: Ticket) => {
      kitchenActions.start(locationId, ticket.id, t("outbox.start", { label: labelOf(ticket) }));
    },
    [locationId, t, labelOf],
  );

  if (tickets.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
        <CookingPotIcon aria-hidden weight="bold" className="size-16 text-muted" />
        <h2 className="text-h1 font-bold">{t("emptyTitle")}</h2>
        <p className="text-kds-item text-muted">{t("emptyBody")}</p>
      </div>
    );
  }

  return (
    <div
      role="region"
      aria-label={t("boardLabel", { station: station.name })}
      // Scrollable regions must be reachable by keyboard (axe scrollable-region-focusable).
      tabIndex={0}
      className="flex flex-1 items-start gap-4 overflow-x-auto p-4 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus 2xl:flex-wrap"
    >
      {tickets.map((ticket) => {
        const age = ticketAgeSeconds(ticket, now, clockOffsetMs);
        return (
          <TicketCard
            key={ticket.id}
            locationId={locationId}
            ticket={ticket}
            ageSeconds={age}
            aging={agingLevel(age, station)}
            isExpo={station.is_expo}
            onBumpTicket={onBumpTicket}
            onBumpItem={onBumpItem}
            onAcknowledge={onAcknowledge}
            onStart={onStart}
          />
        );
      })}
    </div>
  );
}
