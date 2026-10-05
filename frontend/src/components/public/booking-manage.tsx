"use client";

import { CalendarXIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Stepper } from "@/components/pos/stepper";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import { useCancelBooking, useChangeBooking, usePublicBooking, type Booking } from "@/lib/api/public";
import { isoToLocal, formatDayTime, zonedToIso } from "@/lib/public/time";

import { BookingSummary } from "./booking-widget";
import { DepositStep } from "./deposit-step";
import { PublicPage, PublicQuery, useFormatMinor } from "./public-page";

const TONE: Record<string, "success" | "warning" | "danger" | "neutral" | "info"> = {
  booked: "success",
  confirmed: "success",
  pending_deposit: "warning",
  canceled: "danger",
  no_show: "danger",
  arrived: "info",
  seated: "info",
  completed: "neutral",
};

/** Manage a booking from the signed link in the confirmation email (FOH-05): view, change, cancel. */
export function BookingManage({ token }: { token: string }) {
  const query = usePublicBooking(token);
  return (
    <PublicPage>
      <PublicQuery query={query}>{(booking) => <ManageBody token={token} booking={booking} />}</PublicQuery>
    </PublicPage>
  );
}

function ManageBody({ token, booking }: { token: string; booking: Booking }) {
  const t = useTranslations("bookingManage");
  const tb = useTranslations("booking");
  const tz = booking.location.timezone;
  const [changing, setChanging] = useState(false);
  const [canceling, setCanceling] = useState(false);
  const cancel = useCancelBooking(token);
  const money = useFormatMinor(booking.deposit?.amount.currency ?? "USD");
  const status = booking.status in TONE ? booking.status : "booked";
  const closed = ["canceled", "no_show", "completed"].includes(booking.status);
  const lateCancel = new Date() > new Date(booking.free_change_until);
  const holdsDeposit = booking.deposit?.status === "held";

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-h1 font-bold">{t("title")}</h1>
        <Badge tone={TONE[status]}>{t(`status.${status}`)}</Badge>
      </div>
      <BookingSummary booking={booking} />

      {booking.status === "canceled" ? (
        <p role="status" className="flex items-center gap-2 rounded-md bg-surface-sunken p-3 text-body text-muted">
          <CalendarXIcon aria-hidden className="size-5 shrink-0" />
          {t("canceledBody")}
        </p>
      ) : null}

      {booking.status === "pending_deposit" && booking.deposit ? (
        <Card className="flex flex-col gap-3">
          <p className="text-body">{t("depositDue", { amount: money(booking.deposit.amount.amount) })}</p>
          <DepositStep token={token} currency={booking.deposit.amount.currency} onSecured={() => undefined} />
        </Card>
      ) : null}

      {holdsDeposit && booking.deposit ? (
        <p className="text-label text-muted">{t("depositHeld", { amount: money(booking.deposit.amount.amount) })}</p>
      ) : null}

      {!closed && booking.cancellation_policy ? (
        <section aria-labelledby="manage-policy" className="flex flex-col gap-1">
          <h2 id="manage-policy" className="text-label font-semibold">
            {tb("policyTitle")}
          </h2>
          <p className="text-label whitespace-pre-line text-muted">{booking.cancellation_policy}</p>
          {booking.can_change ? (
            <p className="text-label text-muted">
              {t("freeUntil", { when: formatDayTime(booking.free_change_until, tz) })}
            </p>
          ) : null}
        </section>
      ) : null}

      {!closed ? (
        <div className="flex flex-col gap-2">
          {booking.can_change ? (
            <Button size="lg" fullWidth onClick={() => setChanging(true)}>
              {t("change")}
            </Button>
          ) : (
            <p className="text-label text-muted">
              {t("changeClosed", { phone: booking.location.phone || t("theRestaurant") })}
            </p>
          )}
          {booking.can_cancel ? (
            <Button size="lg" variant="danger" fullWidth onClick={() => setCanceling(true)}>
              {t("cancel")}
            </Button>
          ) : null}
        </div>
      ) : null}

      <ChangeDialog
        key={`${booking.starts_at}-${booking.party_size}`}
        token={token}
        booking={booking}
        open={changing}
        onClose={() => setChanging(false)}
      />

      <ConfirmDialog
        open={canceling}
        onOpenChange={setCanceling}
        title={t("cancelTitle")}
        body={lateCancel && booking.deposit ? t("cancelLateBody") : t("cancelBody")}
        confirmLabel={t("cancelConfirm")}
        cancelLabel={t("keep")}
        closeLabel={t("close")}
        pending={cancel.isPending}
        onConfirm={() => cancel.mutate(undefined, { onSuccess: () => setCanceling(false) })}
      >
        {cancel.isError ? (
          <p role="alert" className="text-label text-danger">
            {cancel.error instanceof ApiError ? cancel.error.message : t("failed")}
          </p>
        ) : null}
      </ConfirmDialog>
    </>
  );
}

function ChangeDialog({
  token,
  booking,
  open,
  onClose,
}: {
  token: string;
  booking: Booking;
  open: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("bookingManage");
  const tb = useTranslations("booking");
  const tz = booking.location.timezone;
  const current = isoToLocal(booking.starts_at, tz);
  const [date, setDate] = useState(current.date);
  const [time, setTime] = useState(current.time);
  const [party, setParty] = useState(booking.party_size);
  const change = useChangeBooking(token);
  const unchanged = date === current.date && time === current.time && party === booking.party_size;
  const invalid = !date || !time;

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (invalid || unchanged) return;
    change.mutate({ starts_at: zonedToIso(date, time, tz), party_size: party }, { onSuccess: onClose });
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("changeTitle")}
      description={t("changeHelp")}
      closeLabel={t("close")}
    >
      <form onSubmit={onSubmit} className="flex flex-col gap-4">
        <Input label={tb("date")} type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
        <Input
          label={t("time")}
          type="time"
          step={900}
          required
          value={time}
          onChange={(e) => setTime(e.target.value)}
        />
        <Stepper
          label={tb("partySize")}
          value={party}
          min={1}
          max={50}
          onChange={setParty}
          decreaseLabel={tb("fewerGuests")}
          increaseLabel={tb("moreGuests")}
        />
        {change.isError ? (
          <p role="alert" className="rounded-md bg-danger-bg p-3 text-label text-danger">
            {change.error instanceof ApiError ? change.error.message : t("failed")}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose} disabled={change.isPending}>
            {t("keep")}
          </Button>
          <Button type="submit" variant="primary" loading={change.isPending} disabled={invalid || unchanged}>
            {t("saveChange")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
