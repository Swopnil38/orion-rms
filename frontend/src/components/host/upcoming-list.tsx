"use client";

import { CakeIcon, CalendarPlusIcon, CheckIcon, WarningOctagonIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import {
  canArrive,
  canCancel,
  canNoShow,
  canSeat,
  finished,
  isRunningLate,
  upcoming,
} from "@/components/floor/reservation-logic";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { NoShowRiskBadge } from "@/components/intelligence/host-hooks";
import type { Floor, Reservation, ReservationAction } from "@/lib/api/floor";
import type { NoShowRisk } from "@/lib/api/intelligence";
import { useSurface } from "@/lib/surface";

/** Today's bookings at the host stand: check in, seat, no-show, cancel (FOH-03, J-05). */
export function UpcomingList({
  rows,
  floor,
  now,
  lateAfterMinutes,
  canManage,
  canSeatParties,
  onSeat,
  onAction,
  onBook,
  risks,
}: {
  rows: readonly Reservation[];
  floor: Floor | undefined;
  now: Date | null;
  lateAfterMinutes: number;
  canManage: boolean;
  canSeatParties: boolean;
  onSeat: (reservation: Reservation) => void;
  onAction: (reservation: Reservation, action: ReservationAction, reason?: string) => void;
  onBook?: () => void;
  /** AI-HOST no-show risk by reservation id. */
  risks?: ReadonlyMap<string, NoShowRisk>;
}) {
  const t = useTranslations("fohHost");
  const tr = useTranslations("fohReservations");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const [toCancel, setToCancel] = useState<Reservation | null>(null);
  const [reason, setReason] = useState("");

  const time = (iso: string) =>
    format.dateTime(new Date(iso), { hour: "numeric", minute: "2-digit", timeZone: location.timezone });
  const tableName = (id: string) => floor?.tables.find((row) => row.table.id === id)?.table.name ?? "";
  const next = upcoming(rows);
  const done = finished(rows);

  return (
    <div className="flex flex-col gap-3">
      {next.length === 0 ? (
        <EmptyState
          icon={<CalendarPlusIcon className="size-10" />}
          title={t("noUpcomingTitle")}
          body={t("noUpcomingBody")}
          action={
            onBook ? (
              <Button variant="primary" onClick={onBook}>
                {t("book")}
              </Button>
            ) : undefined
          }
        />
      ) : (
        <ul className="flex flex-col gap-3" aria-label={t("tabUpcoming")}>
          {next.map((r) => {
            const late = now ? isRunningLate(r, now, lateAfterMinutes) : false;
            const held = r.table_ids.map(tableName).filter(Boolean).join(" + ");
            return (
              <li key={r.id} className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-col">
                    <span className="flex items-baseline gap-2">
                      <span className="tabular text-h3 font-bold">{time(r.starts_at)}</span>
                      <span className="font-semibold">{r.guest_name}</span>
                    </span>
                    <span className="text-label text-muted">
                      {t("partyOf", { size: r.party_size })}
                      {held ? ` · ${t("heldTables", { tables: held })}` : ""}
                    </span>
                  </div>
                  <div className="flex flex-wrap justify-end gap-1">
                    {r.status === "arrived" ? (
                      <Badge tone="success" icon={<CheckIcon aria-hidden weight="bold" className="size-3" />}>
                        {r.is_late ? t("arrivedLate") : tr("status.arrived")}
                      </Badge>
                    ) : late ? (
                      <Badge tone="warning">{t("runningLate")}</Badge>
                    ) : r.status === "confirmed" ? (
                      <Badge tone="info">{tr("status.confirmed")}</Badge>
                    ) : null}
                    {r.status !== "arrived" ? <NoShowRiskBadge risk={risks?.get(r.id)} /> : null}
                  </div>
                </div>
                {r.guest_allergies.length ? (
                  <p className="flex items-center gap-2 text-label font-semibold text-danger">
                    <WarningOctagonIcon aria-hidden weight="bold" className="size-4 shrink-0" />
                    {t("allergies", { allergies: r.guest_allergies.join(", ") })}
                  </p>
                ) : null}
                {r.occasion || r.notes || r.guest_no_show_count ? (
                  <p className="flex flex-wrap items-center gap-2 text-label">
                    {r.occasion ? (
                      <Badge tone="info" icon={<CakeIcon aria-hidden className="size-3" />}>
                        {r.occasion}
                      </Badge>
                    ) : null}
                    {r.guest_no_show_count ? (
                      <Badge tone="warning">{t("noShowHistory", { count: r.guest_no_show_count })}</Badge>
                    ) : null}
                    {r.notes ? <span className="text-muted">{r.notes}</span> : null}
                  </p>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  {canManage && canArrive(r) ? (
                    <Button aria-label={t("checkInName", { name: r.guest_name })} onClick={() => onAction(r, "arrive")}>
                      {t("checkIn")}
                    </Button>
                  ) : null}
                  {canSeatParties && canSeat(r) ? (
                    <Button
                      variant="primary"
                      aria-label={t("seatName", { name: r.guest_name })}
                      onClick={() => onSeat(r)}
                    >
                      {t("seat")}
                    </Button>
                  ) : null}
                  {canManage && now && canNoShow(r, now) ? (
                    <Button
                      variant="ghost"
                      aria-label={t("noShowName", { name: r.guest_name })}
                      onClick={() => onAction(r, "no_show")}
                    >
                      {t("noShow")}
                    </Button>
                  ) : null}
                  {canManage && canCancel(r) ? (
                    <Button
                      variant="ghost"
                      aria-label={t("cancelBookingName", { name: r.guest_name })}
                      onClick={() => {
                        setReason("");
                        setToCancel(r);
                      }}
                    >
                      {t("cancelBooking")}
                    </Button>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {done.length ? (
        <details className="rounded-md border border-border bg-surface p-3">
          <summary className="cursor-pointer font-semibold">{t("doneToday", { count: done.length })}</summary>
          <ul className="mt-2 flex flex-col gap-2">
            {done.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-2 text-label">
                <span>
                  <span className="tabular font-semibold">{time(r.starts_at)}</span> {r.guest_name} ·{" "}
                  {t("partyOf", { size: r.party_size })}
                </span>
                <Badge tone={r.status === "no_show" || r.status === "canceled" ? "warning" : "neutral"}>
                  {tr(`status.${r.status}`)}
                </Badge>
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      <Dialog
        open={toCancel !== null}
        onOpenChange={(open) => !open && setToCancel(null)}
        title={t("cancelTitle", { name: toCancel?.guest_name ?? "" })}
        description={t("cancelBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setToCancel(null)}>{t("keepBooking")}</Button>
            <Button
              variant="danger"
              onClick={() => {
                if (toCancel) onAction(toCancel, "cancel", reason.trim() || undefined);
                setToCancel(null);
              }}
            >
              {t("cancelBooking")}
            </Button>
          </>
        }
      >
        <Input label={t("cancelReason")} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={200} />
      </Dialog>
    </div>
  );
}
