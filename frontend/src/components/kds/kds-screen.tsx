"use client";

import {
  ArrowCounterClockwiseIcon,
  ArrowsLeftRightIcon,
  BellRingingIcon,
  ChefHatIcon,
  ClipboardTextIcon,
  CookingPotIcon,
  ListNumbersIcon,
  ProhibitIcon,
} from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { kdsPrepGroup, kdsPrepKeys, useKdsPrepSync } from "@/lib/api/kds-prep";
import {
  kitchenActions,
  kitchenGroup,
  kitchenKeys,
  useBoard,
  useKitchenSync,
  useStations,
  type Station,
} from "@/lib/api/kitchen";
import { allDayCounts, type Ticket } from "@/lib/kds/board-model";
import { readStation, storeStation } from "@/lib/kds/station-storage";
import { discard, useFlushOnLoad, useOutbox } from "@/lib/offline/outbox";
import { useCan, useSurface } from "@/lib/surface";

import { AllDayPanel } from "./all-day-panel";
import { CounterCall } from "./counter-call";
import { EightySixSheet } from "./eighty-six-sheet";
import { PrepWaste } from "./prep-waste";
import { StationPicker } from "./station-picker";
import { TicketBoard } from "./ticket-board";
import { useTicketLabel } from "./ticket-card";

/** Kitchen Display (KDS-01..06): pick a station, then work its live ticket board. */
export function KdsScreen() {
  const t = useTranslations("kds");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const stations = useStations(location.id);
  const [stationId, setStationId] = useState<string | null>(() => readStation(location.id));
  const [picking, setPicking] = useState(false);

  useKitchenSync(location.id);
  useKdsPrepSync(location.id);
  useOutboxSync(location.id);

  if (stations.isPending) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner label={tc("loading")} className="size-10" />
      </div>
    );
  }
  if (stations.isError) {
    return (
      <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
        <p className="text-h2 font-semibold">{t("stationsLoadError")}</p>
        <Button variant="primary" onClick={() => void stations.refetch()} loading={stations.isFetching}>
          {tc("retry")}
        </Button>
      </div>
    );
  }
  if (stations.data.length === 0) {
    return (
      <div className="flex flex-1 items-center justify-center p-6">
        <EmptyState
          icon={<ChefHatIcon weight="bold" className="size-12" />}
          title={t("noStationsTitle")}
          body={t("noStationsBody")}
        />
      </div>
    );
  }

  const station = stations.data.find((s) => s.id === stationId);
  if (!station || picking) {
    return (
      <StationPicker
        stations={stations.data}
        currentId={station?.id ?? null}
        onPick={(picked) => {
          storeStation(location.id, picked.id);
          setStationId(picked.id);
          setPicking(false);
        }}
      />
    );
  }
  return <StationView key={station.id} station={station} onChangeStation={() => setPicking(true)} />;
}

/**
 * A rejected kitchen write (e.g. the ticket was voided meanwhile) cannot succeed by retrying, and
 * a stuck entry would hold back every later bump. Tell the cook, drop it, and refetch the truth.
 * Also sends anything still queued from before a reload straight away.
 */
export function useOutboxSync(locationId: string) {
  const t = useTranslations("kds");
  const queryClient = useQueryClient();
  const kitchen = useOutbox(kitchenGroup(locationId)).failed;
  const prep = useOutbox(kdsPrepGroup(locationId)).failed;
  const handled = useRef(new Set<string>());

  useFlushOnLoad();

  useEffect(() => {
    const fresh = [...kitchen, ...prep].filter((entry) => !handled.current.has(entry.id));
    if (fresh.length === 0) return;
    for (const entry of fresh) {
      handled.current.add(entry.id);
      toast({ tone: "error", title: t("syncFailed", { label: entry.label }), description: entry.error?.message });
    }
    // Discard on the next task: the outbox run that just failed is still unwinding, and a discard
    // made inside it would not restart sending the entries queued behind.
    window.setTimeout(() => fresh.forEach((entry) => discard(entry.id)), 0);
    void queryClient.invalidateQueries({ queryKey: kitchenKeys.all(locationId) });
    void queryClient.invalidateQueries({ queryKey: kdsPrepKeys.all(locationId) });
  }, [kitchen, prep, t, queryClient, locationId]);
}

type Tab = "tickets" | "prep" | "counter";

function StationView({ station, onChangeStation }: { station: Station; onChangeStation: () => void }) {
  const t = useTranslations("kds");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const canEightySix = useCan("menu.eighty_six");
  const canPrep = useCan("inventory.prep");
  const canBump = useCan("kitchen.bump");
  const labelOf = useTicketLabel();
  const [tab, setTab] = useState<Tab>("tickets");
  const [showAllDay, setShowAllDay] = useState(false);
  const [eightySixOpen, setEightySixOpen] = useState(false);
  const [politeMessage, setPoliteMessage] = useState("");
  const [urgentMessage, setUrgentMessage] = useState("");

  const announce = useCallback((message: string, urgent = false) => {
    (urgent ? setUrgentMessage : setPoliteMessage)(message);
  }, []);

  // Announce tickets that arrive after the first load (Design System §5: assertive for allergy).
  const onNewTickets = useCallback(
    (tickets: Ticket[]) => {
      for (const ticket of tickets) {
        const allergy = ticket.items.find((i) => i.allergy && !i.allergy_acknowledged);
        if (allergy) setUrgentMessage(t("newAllergy", { label: labelOf(ticket), allergy: allergy.allergy }));
        else setPoliteMessage(t("newTicket", { label: labelOf(ticket) }));
      }
    },
    [t, labelOf],
  );
  const board = useBoard(location.id, station, onNewTickets);

  const allDay = useMemo(() => allDayCounts(board.tickets), [board.tickets]);

  const recall = () => {
    kitchenActions.recall(location.id, station.id, t("outbox.recall", { station: station.name }));
  };

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex min-h-20 flex-wrap items-center gap-3 border-b border-border bg-surface px-4 py-2">
        <h1 className="flex items-center gap-2 text-h1 font-bold tracking-tight">
          {station.name}
          {station.is_expo ? <Badge tone="info">{t("expoBadge")}</Badge> : null}
        </h1>
        <span className="text-body-touch text-muted" data-testid="kds-open-count">
          {t("openTickets", { count: board.tickets.length })}
        </span>
        <div className="ml-4 flex items-center gap-1" role="group" aria-label={t("viewLabel")}>
          <Button
            size="lg"
            className="h-16 px-4"
            variant={tab === "tickets" ? "primary" : "ghost"}
            aria-pressed={tab === "tickets"}
            icon={<CookingPotIcon aria-hidden weight="bold" className="size-5" />}
            onClick={() => setTab("tickets")}
          >
            {t("tabTickets")}
          </Button>
          {station.is_expo ? (
            <Button
              size="lg"
              className="h-16 px-4"
              variant={tab === "counter" ? "primary" : "ghost"}
              aria-pressed={tab === "counter"}
              icon={<BellRingingIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => setTab("counter")}
            >
              {t("tabCounter")}
            </Button>
          ) : null}
          {canPrep ? (
            <Button
              size="lg"
              className="h-16 px-4"
              variant={tab === "prep" ? "primary" : "ghost"}
              aria-pressed={tab === "prep"}
              icon={<ClipboardTextIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => setTab("prep")}
            >
              {t("tabPrep")}
            </Button>
          ) : null}
        </div>
        <div className="ml-auto flex items-center gap-2">
          {tab === "tickets" ? (
            <>
              <Button
                size="lg"
                className="h-16 px-4"
                variant={showAllDay ? "primary" : "secondary"}
                aria-pressed={showAllDay}
                icon={<ListNumbersIcon aria-hidden weight="bold" className="size-5" />}
                onClick={() => setShowAllDay((v) => !v)}
              >
                {t("allDay")}
              </Button>
              {canBump ? (
                <Button
                  size="lg"
                  className="h-16 px-4"
                  variant="secondary"
                  loading={board.recalling}
                  icon={<ArrowCounterClockwiseIcon aria-hidden weight="bold" className="size-5" />}
                  onClick={recall}
                >
                  {board.recalling ? t("recalling") : t("recall")}
                </Button>
              ) : null}
            </>
          ) : null}
          {canEightySix ? (
            <Button
              size="lg"
              className="h-16 px-4"
              variant="secondary"
              icon={<ProhibitIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => setEightySixOpen(true)}
            >
              {t("eightySix")}
            </Button>
          ) : null}
          <Button
            size="lg"
            className="h-16 px-4"
            variant="ghost"
            icon={<ArrowsLeftRightIcon aria-hidden weight="bold" className="size-5" />}
            onClick={onChangeStation}
          >
            {t("changeStation")}
          </Button>
        </div>
      </div>

      {tab === "prep" ? (
        <PrepWaste locationId={location.id} />
      ) : tab === "counter" ? (
        <CounterCall locationId={location.id} />
      ) : (
        <div className="flex flex-1">
          {board.isPending ? (
            <div className="flex flex-1 items-center justify-center">
              <Spinner label={tc("loading")} className="size-10" />
            </div>
          ) : board.isError && !board.data ? (
            <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
              <p className="text-h2 font-semibold">{t("boardLoadError")}</p>
              <Button variant="primary" onClick={() => void board.refetch()} loading={board.isFetching}>
                {tc("retry")}
              </Button>
            </div>
          ) : (
            <TicketBoard
              locationId={location.id}
              station={station}
              tickets={board.tickets}
              clockOffsetMs={board.data?.clockOffsetMs ?? 0}
              announce={announce}
            />
          )}
          {showAllDay ? <AllDayPanel rows={allDay} stationName={station.name} /> : null}
        </div>
      )}

      {canEightySix ? (
        <EightySixSheet locationId={location.id} open={eightySixOpen} onOpenChange={setEightySixOpen} />
      ) : null}
      <div className="sr-only" aria-live="polite" role="status">
        {politeMessage}
      </div>
      <div className="sr-only" aria-live="assertive" role="alert">
        {urgentMessage}
      </div>
    </div>
  );
}
