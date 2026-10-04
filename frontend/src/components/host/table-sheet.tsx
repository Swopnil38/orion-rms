"use client";

import { ArmchairIcon, BroomIcon, SignOutIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";

import { StateIcon } from "@/components/floor/state-icon";
import { minutesSince } from "@/components/floor/zoned-time";
import { GuestSummary } from "@/components/guests/guest-summary";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { tableStateKey, type TableState } from "@/lib/api/floor";
import { useSurface } from "@/lib/surface";

/** Tap a table with nobody being seated: who is there, for how long, and what to do next. */
export function TableSheet({
  row,
  now,
  canSeatParties,
  syncing,
  onClose,
  onSeatHere,
  onClear,
  onClean,
}: {
  row: TableState | null;
  now: Date | null;
  canSeatParties: boolean;
  /** The party was seated on this tablet and is not on the server yet. */
  syncing: boolean;
  onClose: () => void;
  onSeatHere: (row: TableState) => void;
  onClear: (row: TableState) => void;
  onClean: (row: TableState) => void;
}) {
  const t = useTranslations("fohHost");
  const tf = useTranslations("fohFloor");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const state = row ? tableStateKey(row.state) : "available";
  const seating = row?.seating ?? null;
  const time = (iso: string) =>
    format.dateTime(new Date(iso), { hour: "numeric", minute: "2-digit", timeZone: location.timezone });

  return (
    <Sheet
      open={row !== null}
      onOpenChange={(open) => !open && onClose()}
      title={row ? t("tableTitle", { name: row.table.name }) : ""}
      description={
        row
          ? [row.section_name, tf("seats", { seats: row.table.seats_max ?? 0 })].filter(Boolean).join(" · ")
          : undefined
      }
      closeLabel={tc("close")}
    >
      {row ? (
        <div className="flex flex-col gap-4">
          <p className="flex items-center gap-2 text-h3 font-semibold">
            <StateIcon state={state} className="size-6" />
            {tf(`state.${state}`)}
          </p>
          {seating ? (
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
              <dt className="text-muted">{t("party")}</dt>
              <dd>{t("partyOf", { size: seating.covers })}</dd>
              {seating.guest_name ? (
                <>
                  <dt className="text-muted">{t("guest")}</dt>
                  <dd>{seating.guest_name}</dd>
                </>
              ) : null}
              <dt className="text-muted">{t("seatedAt")}</dt>
              <dd className="tabular">
                {time(seating.seated_at)}
                {now ? ` · ${t("turn", { minutes: minutesSince(seating.seated_at, now) })}` : ""}
              </dd>
              <dt className="text-muted">{t("serverLabel")}</dt>
              <dd>{seating.server_name || t("noServer")}</dd>
              {seating.notes ? (
                <>
                  <dt className="text-muted">{t("notes")}</dt>
                  <dd className="whitespace-pre-line">{seating.notes}</dd>
                </>
              ) : null}
            </dl>
          ) : null}
          {seating?.guest_id ? <GuestSummary guestId={seating.guest_id} /> : null}
          {row.upcoming ? (
            <p className="rounded-sm bg-info-bg p-3 text-info">
              {tf("nextBooking", {
                name: row.upcoming.guest_name,
                time: time(row.upcoming.starts_at),
                size: row.upcoming.party_size,
              })}
            </p>
          ) : null}
          <div className="flex flex-col gap-2">
            {canSeatParties && !seating ? (
              <Button
                variant="primary"
                icon={<ArmchairIcon aria-hidden weight="bold" className="size-5" />}
                onClick={() => onSeatHere(row)}
              >
                {t("seatWalkInHere")}
              </Button>
            ) : null}
            {canSeatParties && state === "needs_cleaning" ? (
              <Button icon={<BroomIcon aria-hidden weight="bold" className="size-5" />} onClick={() => onClean(row)}>
                {t("markClean")}
              </Button>
            ) : null}
            {canSeatParties && seating ? (
              <Button
                icon={<SignOutIcon aria-hidden weight="bold" className="size-5" />}
                disabled={syncing}
                onClick={() => onClear(row)}
              >
                {t("clear")}
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
    </Sheet>
  );
}
