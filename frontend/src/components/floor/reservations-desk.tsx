"use client";

import {
  CakeIcon,
  CalendarPlusIcon,
  CaretLeftIcon,
  CaretRightIcon,
  GearIcon,
  WarningOctagonIcon,
} from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Sheet } from "@/components/ui/sheet";
import { StatStrip, StatTile } from "@/components/ui/stat-strip";
import { Spinner } from "@/components/ui/spinner";
import { NoShowRiskBadge } from "@/components/intelligence/host-hooks";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  useFloor,
  useFloorLive,
  useReservationAction,
  useReservations,
  type Reservation,
  type ReservationAction,
  type ReservationStatus,
} from "@/lib/api/floor";
import { useNoShowRisk } from "@/lib/api/intelligence";
import { useClock } from "@/lib/hooks/use-clock";
import { useCan, useSurface } from "@/lib/surface";

import { ReservationForm } from "./reservation-form";
import { canArrive, canCancel, canEdit, canNoShow } from "./reservation-logic";
import { ReservationSettingsForm } from "./reservation-settings";
import { businessDayIn } from "@/components/staff/time";

const STATUS_TONE: Record<ReservationStatus, "neutral" | "success" | "warning" | "info" | "danger"> = {
  booked: "neutral",
  confirmed: "info",
  arrived: "success",
  seated: "success",
  completed: "neutral",
  canceled: "warning",
  no_show: "danger",
};

/** The current business day: before the cutoff it is still last night's service. */
function currentDay(location: { timezone: string; business_day_cutoff?: string }): string {
  return businessDayIn(location.timezone || "UTC", location.business_day_cutoff || "00:00");
}

function shiftDay(day: string, by: number): string {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + by);
  return d.toISOString().slice(0, 10);
}

/** FOH-03 on the desk: a day's bookings, create/edit/cancel, status changes and booking rules. */
export function ReservationsDesk() {
  const t = useTranslations("fohReservations");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const canManage = useCan("floor.manage_reservations");
  const canRules = useCan("floor.edit_plan");
  const [day, setDay] = useState(() => currentDay(location));
  useFloorLive(location.id);
  const reservations = useReservations(location.id, day);
  const riskQuery = useNoShowRisk(location.id, day, canManage);
  const risks = useMemo(() => new Map((riskQuery.data ?? []).map((r) => [r.reservation_id, r])), [riskQuery.data]);
  const floor = useFloor(location.id);
  const action = useReservationAction(location.id);
  const now = useClock();
  const [editing, setEditing] = useState<Reservation | "new" | null>(null);
  const [toCancel, setToCancel] = useState<Reservation | null>(null);
  const [reason, setReason] = useState("");
  const [rulesOpen, setRulesOpen] = useState(false);

  const time = (iso: string) =>
    format.dateTime(new Date(iso), { hour: "numeric", minute: "2-digit", timeZone: location.timezone });
  const tableName = (id: string) => floor.data?.tables.find((row) => row.table.id === id)?.table.name ?? "";
  const rows = reservations.data ?? [];
  const active = rows.filter((r) => r.status !== "canceled" && r.status !== "no_show");
  const covers = active.reduce((sum, r) => sum + r.party_size, 0);

  const run = (r: Reservation, act: ReservationAction, why?: string) =>
    action.mutate(
      { id: r.id, action: act, reason: why },
      {
        onSuccess: () => toast({ tone: "success", title: t(`actionToast.${act}`, { name: r.guest_name }) }),
        onError: (error) => toast({ tone: "error", title: error.message }),
      },
    );

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        action={
          canManage ? (
            <Button
              variant="primary"
              icon={<CalendarPlusIcon aria-hidden className="size-5" />}
              onClick={() => setEditing("new")}
            >
              {t("newReservation")}
            </Button>
          ) : undefined
        }
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Button
          aria-label={t("previousDay")}
          icon={<CaretLeftIcon aria-hidden className="size-4" />}
          onClick={() => setDay((d) => shiftDay(d, -1))}
        />
        <div className="w-48">
          <Input label={t("day")} type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
        </div>
        <Button
          aria-label={t("nextDay")}
          icon={<CaretRightIcon aria-hidden className="size-4" />}
          onClick={() => setDay((d) => shiftDay(d, 1))}
        />
        <Button variant="ghost" onClick={() => setDay(currentDay(location))}>
          {t("today")}
        </Button>
        <p className="tabular ml-auto text-muted" aria-live="polite">
          {t("summary", { bookings: active.length, covers })}
        </p>
        <Button icon={<GearIcon aria-hidden className="size-4" />} onClick={() => setRulesOpen(true)}>
          {t("rules")}
        </Button>
      </div>

      {rows.length > 0 ? (
        <StatStrip label={t("statsLabel")} className="lg:grid-cols-3">
          <StatTile label={t("statBookings")} value={active.length} />
          <StatTile label={t("statCovers")} value={covers} hint={t("statCoversHint")} />
          <StatTile
            label={t("statLost")}
            value={rows.length - active.length}
            tone={rows.length > active.length ? "warning" : undefined}
            hint={t("statLostHint")}
          />
        </StatStrip>
      ) : null}

      {reservations.isPending ? (
        <div className="flex justify-center p-10">
          <Spinner label={tc("loading")} />
        </div>
      ) : reservations.isError ? (
        <FormError
          error={reservations.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={<CalendarPlusIcon className="size-10" />}
          title={t("emptyTitle")}
          body={t("emptyBody")}
          action={
            canManage ? (
              <Button variant="primary" onClick={() => setEditing("new")}>
                {t("newReservation")}
              </Button>
            ) : undefined
          }
        />
      ) : (
        <Table>
          <caption className="sr-only">{t("tableCaption", { day })}</caption>
          <THead>
            <Tr>
              <Th>{t("time")}</Th>
              <Th>{t("guest")}</Th>
              <Th numeric>{t("partySize")}</Th>
              <Th>{t("statusColumn")}</Th>
              <Th>{t("tables")}</Th>
              <Th>{t("details")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {rows.map((r) => (
              <Tr key={r.id}>
                <Td className="tabular font-semibold whitespace-nowrap">{time(r.starts_at)}</Td>
                <Td>
                  <div className="flex flex-col py-2">
                    <span className="font-medium">{r.guest_name}</span>
                    <span className="text-label text-muted">{r.guest_phone}</span>
                  </div>
                </Td>
                <Td numeric>{r.party_size}</Td>
                <Td>
                  <div className="flex flex-wrap gap-1">
                    <Badge tone={STATUS_TONE[r.status]}>{t(`status.${r.status}`)}</Badge>
                    {r.is_late ? <Badge tone="warning">{t("late")}</Badge> : null}
                    <NoShowRiskBadge risk={risks.get(r.id)} detailed />
                  </div>
                </Td>
                <Td>{r.table_ids.map(tableName).filter(Boolean).join(" + ") || "—"}</Td>
                <Td>
                  <div className="flex max-w-xs flex-col gap-1 py-2 text-label">
                    {r.guest_allergies.length ? (
                      <span className="flex items-center gap-1 font-semibold text-danger">
                        <WarningOctagonIcon aria-hidden weight="bold" className="size-4" />
                        {r.guest_allergies.join(", ")}
                      </span>
                    ) : null}
                    {r.occasion ? (
                      <span className="flex items-center gap-1">
                        <CakeIcon aria-hidden className="size-4" />
                        {r.occasion}
                      </span>
                    ) : null}
                    {r.notes ? <span className="text-muted">{r.notes}</span> : null}
                    {r.tags.length ? (
                      <span className="flex flex-wrap gap-1">
                        {r.tags.map((tag) => (
                          <Badge key={tag}>{tag}</Badge>
                        ))}
                      </span>
                    ) : null}
                  </div>
                </Td>
                <Td>
                  {canManage ? (
                    <div className="flex flex-wrap justify-end gap-1 py-2">
                      {canEdit(r) ? (
                        <Button
                          size="sm"
                          aria-label={t("editName", { name: r.guest_name })}
                          onClick={() => setEditing(r)}
                        >
                          {t("edit")}
                        </Button>
                      ) : null}
                      {r.status === "booked" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => run(r, "confirm")}
                          aria-label={t("confirmName", { name: r.guest_name })}
                        >
                          {t("confirm")}
                        </Button>
                      ) : null}
                      {canArrive(r) ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => run(r, "arrive")}
                          aria-label={t("arriveName", { name: r.guest_name })}
                        >
                          {t("arrive")}
                        </Button>
                      ) : null}
                      {now && canNoShow(r, now) ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => run(r, "no_show")}
                          aria-label={t("noShowName", { name: r.guest_name })}
                        >
                          {t("noShow")}
                        </Button>
                      ) : null}
                      {canCancel(r) ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("cancelName", { name: r.guest_name })}
                          onClick={() => {
                            setReason("");
                            setToCancel(r);
                          }}
                        >
                          {t("cancel")}
                        </Button>
                      ) : null}
                    </div>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}

      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newReservation") : t("editTitle", { name: editing?.guest_name ?? "" })}
        closeLabel={tc("close")}
      >
        {editing ? (
          <ReservationForm
            reservation={editing === "new" ? undefined : editing}
            defaultDate={day}
            onCancel={() => setEditing(null)}
            onDone={(saved) => {
              setEditing(null);
              toast({
                tone: "success",
                title: t("savedToast", { name: saved.guest_name, time: time(saved.starts_at) }),
              });
            }}
          />
        ) : null}
      </Sheet>

      <Sheet
        open={rulesOpen}
        onOpenChange={setRulesOpen}
        title={t("rules")}
        description={t("rulesHelp")}
        closeLabel={tc("close")}
      >
        {rulesOpen ? <ReservationSettingsForm canSave={canRules} onDone={() => setRulesOpen(false)} /> : null}
      </Sheet>

      <Dialog
        open={toCancel !== null}
        onOpenChange={(open) => !open && setToCancel(null)}
        title={t("cancelTitle", { name: toCancel?.guest_name ?? "" })}
        description={t("cancelBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setToCancel(null)}>{t("keep")}</Button>
            <Button
              variant="danger"
              loading={action.isPending}
              onClick={() => {
                if (!toCancel) return;
                run(toCancel, "cancel", reason.trim() || undefined);
                setToCancel(null);
              }}
            >
              {t("cancelConfirm")}
            </Button>
          </>
        }
      >
        <Input label={t("cancelReason")} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={200} />
      </Dialog>
    </>
  );
}
