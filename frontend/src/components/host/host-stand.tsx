"use client";

import { CalendarPlusIcon, MagnifyingGlassIcon, SquaresFourIcon, UserPlusIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { FloorLegend, FloorMap } from "@/components/floor/floor-map";
import { ReservationForm } from "@/components/floor/reservation-form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Sheet } from "@/components/ui/sheet";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import {
  HOST_GROUP,
  useFloor,
  useFloorLive,
  useHostActions,
  useReservations,
  useReservationSettings,
  useWaitlist,
  type TableState,
} from "@/lib/api/floor";
import type { Guest } from "@/lib/api/guests";
import { cn } from "@/lib/cn";
import { useNoShowRisk, useWaitlistEta } from "@/lib/api/intelligence";
import { useClock } from "@/lib/hooks/use-clock";
import { useOnline } from "@/lib/hooks/use-online";
import { useFlushOnLoad, useOutbox } from "@/lib/offline/outbox";
import { useCan, useSurface } from "@/lib/surface";

import { GuestLookup } from "./guest-lookup";
import {
  canSeatAt,
  draftCovers,
  draftGuestId,
  draftName,
  draftTableIds,
  seatFit,
  toggleTable,
  type SeatDraft,
} from "./seat-draft";
import { SeatPanel } from "./seat-panel";
import { SeatedList, type SeatedParty } from "./seated-list";
import { TableSheet } from "./table-sheet";
import { UpcomingList } from "./upcoming-list";
import { WaitlistForm } from "./waitlist-form";
import { WaitlistPanel } from "./waitlist-panel";

type Tab = "upcoming" | "waitlist" | "seated";
type Panel =
  | { kind: "book"; guest: Guest | null }
  | { kind: "waitlist"; initial?: { name?: string; phone?: string } }
  | { kind: "lookup" }
  | null;

/**
 * Host stand (Design System §3.2): live floor map on the left, a tabbed list on the right with
 * upcoming reservations, the waitlist and seated parties. FOH-02..04, J-05, J-06.
 */
export function HostStand() {
  const t = useTranslations("fohHost");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const canManage = useCan("floor.manage_reservations");
  const canSeatParties = useCan("floor.seat");
  const canGuests = useCan("guests.view");
  const connected = useFloorLive(location.id);
  const floor = useFloor(location.id);
  const reservations = useReservations(location.id);
  const waitlist = useWaitlist(location.id);
  const settings = useReservationSettings(location.id);
  const actions = useHostActions(location.id);
  const outbox = useOutbox(HOST_GROUP);
  useFlushOnLoad();
  const now = useClock();
  const online = useOnline();
  // AI-HOST read models: advisory, so a failed or offline fetch just shows nothing extra.
  const etaQuery = useWaitlistEta(location.id, online);
  const riskQuery = useNoShowRisk(location.id, undefined, online && canManage);
  const refetchEta = etaQuery.refetch;
  // A party added, seated or removed changes everyone's estimate, so refresh rather than wait for the timer.
  useEffect(() => {
    if (waitlist.dataUpdatedAt) void refetchEta();
  }, [waitlist.dataUpdatedAt, refetchEta]);
  const etas = useMemo(() => new Map((etaQuery.data ?? []).map((e) => [e.entry_id, e])), [etaQuery.data]);
  const risks = useMemo(() => new Map((riskQuery.data ?? []).map((r) => [r.reservation_id, r])), [riskQuery.data]);
  const tabsId = useId();

  const [planChoice, setPlanChoice] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("upcoming");
  const [draft, setDraft] = useState<SeatDraft | null>(null);
  const [covers, setCovers] = useState(2);
  const [selected, setSelected] = useState<string[]>([]);
  const [sheetTableId, setSheetTableId] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [toClear, setToClear] = useState<SeatedParty | null>(null);

  const plans = floor.data?.plans ?? [];
  const planId = planChoice && plans.some((p) => p.id === planChoice) ? planChoice : (plans[0]?.id ?? null);
  const rows = useMemo(() => floor.data?.tables ?? [], [floor.data]);
  const sheetRow = rows.find((row) => row.table.id === sheetTableId) ?? null;
  const syncingIds = useMemo(() => new Set(outbox.entries.map((e) => e.id)), [outbox.entries]);

  const queuedNote = () => (online ? undefined : t("savedOffline"));

  const startSeating = (next: SeatDraft, preselect?: string[]) => {
    setDraft(next);
    setCovers(draftCovers(next));
    setSelected(preselect ?? draftTableIds(next, rows));
    setSheetTableId(null);
    setPanel(null);
  };

  const cancelSeating = () => {
    setDraft(null);
    setSelected([]);
  };

  const confirmSeating = () => {
    if (!draft || selected.length === 0) return;
    const fit = seatFit(rows, selected, covers);
    actions.seat({
      tableIds: selected,
      tableNames: fit.names,
      covers,
      reservationId: draft.kind === "reservation" ? draft.reservation.id : null,
      waitlistEntryId: draft.kind === "waitlist" ? draft.entry.id : null,
      guestId: draftGuestId(draft),
      guestName: draftName(draft) ?? "",
    });
    toast({
      tone: "success",
      title: t("seatedToast", { name: draftName(draft) ?? t("walkIn"), tables: fit.names }),
      description: queuedNote(),
    });
    cancelSeating();
  };

  const onTable = (row: TableState) => {
    const id = row.table.id ?? "";
    if (draft) {
      if (canSeatAt(row)) setSelected((ids) => toggleTable(ids, id));
      return;
    }
    setSheetTableId(id);
  };

  const tabs: { key: Tab; label: string; count: number }[] = [
    {
      key: "upcoming",
      label: t("tabUpcoming"),
      count: (reservations.data ?? []).filter((r) => ["booked", "confirmed", "arrived"].includes(r.status)).length,
    },
    { key: "waitlist", label: t("tabWaitlist"), count: waitlist.data?.length ?? 0 },
    {
      key: "seated",
      label: t("tabSeated"),
      count: new Set(rows.flatMap((r) => (r.seating ? [r.seating.id] : []))).size,
    },
  ];

  const errorBox = (error: unknown) => (
    <FormError error={error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
  );
  const loading = (
    <div className="flex justify-center p-10">
      <Spinner label={tc("loading")} className="size-8" />
    </div>
  );

  return (
    <div className="flex flex-1">
      <section aria-labelledby={`${tabsId}-floor`} className="flex min-w-0 flex-1 flex-col gap-4 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 id={`${tabsId}-floor`} className="text-h2 font-semibold">
            {t("title")}
          </h1>
          <Badge tone={connected ? "success" : "warning"}>{connected ? t("live") : t("reconnecting")}</Badge>
          <div className="ml-auto flex flex-wrap gap-2">
            {canGuests ? (
              <Button
                icon={<MagnifyingGlassIcon aria-hidden weight="bold" className="size-5" />}
                onClick={() => setPanel({ kind: "lookup" })}
              >
                {t("findGuest")}
              </Button>
            ) : null}
            {canManage ? (
              <>
                <Button
                  icon={<UserPlusIcon aria-hidden weight="bold" className="size-5" />}
                  onClick={() => setPanel({ kind: "waitlist" })}
                >
                  {t("addToWaitlist")}
                </Button>
                <Button
                  icon={<CalendarPlusIcon aria-hidden weight="bold" className="size-5" />}
                  onClick={() => setPanel({ kind: "book", guest: null })}
                >
                  {t("book")}
                </Button>
              </>
            ) : null}
          </div>
        </div>

        {plans.length > 1 ? (
          <div className="flex flex-wrap gap-2" role="group" aria-label={t("plans")}>
            {plans.map((plan) => (
              <Button
                key={plan.id}
                size="md"
                variant={plan.id === planId ? "primary" : "secondary"}
                aria-pressed={plan.id === planId}
                onClick={() => setPlanChoice(plan.id)}
              >
                {plan.name}
              </Button>
            ))}
          </div>
        ) : null}

        {draft ? (
          <SeatPanel
            draft={draft}
            covers={covers}
            onCovers={setCovers}
            selectedIds={selected}
            rows={rows}
            onConfirm={confirmSeating}
            onCancel={cancelSeating}
            onPickSuggestion={(id) => setSelected([id])}
          />
        ) : null}

        {floor.isPending ? (
          loading
        ) : floor.isError ? (
          errorBox(floor.error)
        ) : !planId ? (
          <EmptyState icon={<SquaresFourIcon className="size-10" />} title={t("noPlanTitle")} body={t("noPlanBody")} />
        ) : (
          <FloorMap
            floor={floor.data}
            planId={planId}
            now={now}
            selectedIds={selected}
            onTable={onTable}
            isDisabled={draft ? (row) => !canSeatAt(row) : undefined}
          />
        )}
        <FloorLegend />
      </section>

      <aside className="flex w-100 shrink-0 flex-col border-l border-border bg-surface-sunken">
        <div role="tablist" aria-label={t("lists")} className="flex border-b border-border bg-surface">
          {tabs.map((item) => (
            <button
              key={item.key}
              type="button"
              role="tab"
              id={`${tabsId}-tab-${item.key}`}
              aria-controls={`${tabsId}-panel-${item.key}`}
              aria-selected={tab === item.key}
              onClick={() => setTab(item.key)}
              className={cn(
                "flex h-14 flex-1 items-center justify-center gap-2 border-b-2 font-semibold",
                "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus",
                tab === item.key ? "border-primary text-text" : "border-transparent text-muted",
              )}
            >
              {item.label}
              <span className="tabular rounded-full bg-surface-sunken px-2 text-label">{item.count}</span>
            </button>
          ))}
        </div>
        <div
          role="tabpanel"
          id={`${tabsId}-panel-${tab}`}
          aria-labelledby={`${tabsId}-tab-${tab}`}
          className="flex-1 overflow-y-auto p-4"
        >
          {tab === "upcoming" ? (
            reservations.isPending ? (
              loading
            ) : reservations.isError ? (
              errorBox(reservations.error)
            ) : (
              <UpcomingList
                risks={risks}
                rows={reservations.data}
                floor={floor.data}
                now={now}
                lateAfterMinutes={settings.data?.late_after_minutes ?? 15}
                canManage={canManage}
                canSeatParties={canSeatParties}
                onSeat={(reservation) => startSeating({ kind: "reservation", reservation })}
                onAction={(reservation, action, reason) => {
                  actions.reservation(reservation, action, reason);
                  toast({
                    tone: "success",
                    title: t(`reservationToast.${action}`, { name: reservation.guest_name }),
                    description: queuedNote(),
                  });
                }}
                onBook={canManage ? () => setPanel({ kind: "book", guest: null }) : undefined}
              />
            )
          ) : tab === "waitlist" ? (
            waitlist.isPending ? (
              loading
            ) : waitlist.isError ? (
              errorBox(waitlist.error)
            ) : (
              <WaitlistPanel
                etas={etas}
                rows={waitlist.data}
                now={now}
                syncingIds={syncingIds}
                canManage={canManage}
                canSeatParties={canSeatParties}
                onAdd={() => setPanel({ kind: "waitlist" })}
                onSeat={(entry) => startSeating({ kind: "waitlist", entry })}
                onAction={(entry, action) => {
                  actions.waitlist(entry, action);
                  toast({
                    tone: "success",
                    title: t(`waitlistToast.${action}`, { name: entry.name }),
                    description: queuedNote(),
                  });
                }}
              />
            )
          ) : (
            <SeatedList
              floor={floor.data}
              reservations={reservations.data ?? []}
              now={now}
              canClear={canSeatParties}
              syncingIds={syncingIds}
              onClear={setToClear}
            />
          )}
        </div>
      </aside>

      <TableSheet
        row={sheetRow}
        now={now}
        canSeatParties={canSeatParties}
        syncing={Boolean(sheetRow?.seating && syncingIds.has(sheetRow.seating.id))}
        onClose={() => setSheetTableId(null)}
        onSeatHere={(row) => startSeating({ kind: "walkin", guest: null }, [row.table.id ?? ""])}
        onClear={(row) => {
          if (row.seating) setToClear({ seating: row.seating, tables: row.table.name, state: row.state });
          setSheetTableId(null);
        }}
        onClean={(row) => {
          actions.clean(row.table);
          setSheetTableId(null);
          toast({ tone: "success", title: t("cleanToast", { name: row.table.name }), description: queuedNote() });
        }}
      />

      <Dialog
        open={toClear !== null}
        onOpenChange={(open) => !open && setToClear(null)}
        title={t("clearTitle", { tables: toClear?.tables ?? "" })}
        description={t("clearBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setToClear(null)}>{tc("cancel")}</Button>
            <Button
              variant="primary"
              onClick={() => {
                if (toClear) {
                  const names = rows
                    .filter((row) => row.seating?.id === toClear.seating.id)
                    .map((row) => row.table.name)
                    .join(" + ");
                  actions.clear(toClear.seating, names || toClear.tables);
                  toast({
                    tone: "success",
                    title: t("clearedToast", { tables: names || toClear.tables }),
                    description: queuedNote(),
                  });
                }
                setToClear(null);
              }}
            >
              {t("clear")}
            </Button>
          </>
        }
      />

      <Sheet
        open={panel?.kind === "waitlist"}
        onOpenChange={(open) => !open && setPanel(null)}
        title={t("addToWaitlist")}
        closeLabel={tc("close")}
      >
        {panel?.kind === "waitlist" ? (
          <WaitlistForm
            initial={panel.initial}
            onCancel={() => setPanel(null)}
            onSubmit={(input) => {
              actions.addToWaitlist(input);
              setPanel(null);
              setTab("waitlist");
              toast({
                tone: "success",
                title: t("waitlistAddedToast", { name: input.name }),
                description: queuedNote(),
              });
            }}
          />
        ) : null}
      </Sheet>

      <Sheet
        open={panel?.kind === "book"}
        onOpenChange={(open) => !open && setPanel(null)}
        title={t("bookTitle")}
        closeLabel={tc("close")}
      >
        {panel?.kind === "book" ? (
          <ReservationForm
            guest={panel.guest}
            onCancel={() => setPanel(null)}
            onDone={(reservation) => {
              setPanel(null);
              setTab("upcoming");
              toast({
                tone: "success",
                title: t("bookedToast", {
                  name: reservation.guest_name,
                  size: reservation.party_size,
                  time: format.dateTime(new Date(reservation.starts_at), {
                    dateStyle: "medium",
                    timeStyle: "short",
                    timeZone: location.timezone,
                  }),
                }),
              });
            }}
          />
        ) : null}
      </Sheet>

      <Sheet
        open={panel?.kind === "lookup"}
        onOpenChange={(open) => !open && setPanel(null)}
        title={t("findGuest")}
        closeLabel={tc("close")}
      >
        {panel?.kind === "lookup" ? (
          <GuestLookup
            canManage={canManage}
            canSeatParties={canSeatParties}
            onSeatNow={(guest) => startSeating({ kind: "walkin", guest })}
            onWaitlist={(guest) =>
              setPanel({ kind: "waitlist", initial: { name: guest.display_name, phone: guest.phone } })
            }
            onBook={(guest) => setPanel({ kind: "book", guest })}
          />
        ) : null}
      </Sheet>
    </div>
  );
}
