"use client";

import { WifiSlashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { GuestPicker } from "@/components/guests/guest-picker";
import { TagInput } from "@/components/guests/tag-input";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ApiError } from "@/lib/api/client";
import {
  useAvailability,
  useCreateReservation,
  useFloor,
  useReservationSettings,
  useUpdateReservation,
  type Reservation,
} from "@/lib/api/floor";
import type { Guest } from "@/lib/api/guests";
import { useOnline } from "@/lib/hooks/use-online";
import { useSurface } from "@/lib/surface";

import { CheckboxField, Stepper, TextAreaField } from "./fields";
import { durationFor } from "./reservation-logic";
import { defaultBookingStart, isoToZoned, zonedToIso } from "./zoned-time";

export interface ReservationFormProps {
  /** Edit this booking; leave out to create one. */
  reservation?: Reservation;
  /** Prefill a known guest (host lookup → "Book"). */
  guest?: Pick<Guest, "id" | "display_name"> | null;
  defaultDate?: string;
  onDone: (reservation: Reservation) => void;
  onCancel: () => void;
}

/** FOH-03 create/edit a booking: guest, party, time, duration, notes, occasion, tags, tables. */
export function ReservationForm({
  reservation,
  guest: initialGuest,
  defaultDate,
  onDone,
  onCancel,
}: ReservationFormProps) {
  const t = useTranslations("fohReservations");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const online = useOnline();
  const settings = useReservationSettings(location.id);
  const floor = useFloor(location.id);
  const create = useCreateReservation(location.id);
  const update = useUpdateReservation(location.id);
  const mutation = reservation ? update : create;

  const start = reservation
    ? isoToZoned(reservation.starts_at, location.timezone)
    : defaultBookingStart(location.timezone, location.business_day_cutoff || "00:00", defaultDate);

  const [guest, setGuest] = useState<Pick<Guest, "id" | "display_name"> | null>(initialGuest ?? null);
  const [findExisting, setFindExisting] = useState(false);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [partySize, setPartySize] = useState(reservation?.party_size ?? 2);
  const [date, setDate] = useState(start.date);
  const [time, setTime] = useState(start.time);
  const [duration, setDuration] = useState(reservation ? String(reservation.duration_minutes) : "");
  const [occasion, setOccasion] = useState(reservation?.occasion ?? "");
  const [notes, setNotes] = useState(reservation?.notes ?? "");
  const [tags, setTags] = useState<string[]>(reservation?.tags ?? []);
  const [tableIds, setTableIds] = useState<string[]>(reservation?.table_ids ?? []);

  const startsAt = date && time ? zonedToIso(date, time, location.timezone) : null;
  const durationMinutes = duration ? Number(duration) : undefined;
  const available = useAvailability(location.id, { startsAt, partySize, durationMinutes });
  const defaultDuration = settings.data ? durationFor(settings.data, partySize) : null;

  const fields = mutation.error instanceof ApiError ? mutation.error.fields : {};
  const fieldError = (key: string) => fields[key]?.join(" ");

  const tableNames = new Map(floor.data?.tables.map((row) => [row.table.id ?? "", row.table]) ?? []);
  const options = [
    ...(available.data ?? []),
    ...tableIds.filter((id) => !available.data?.some((a) => a.id === id)).flatMap((id) => tableNames.get(id) ?? []),
  ];

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!startsAt) return;
    const common = {
      party_size: partySize,
      starts_at: startsAt,
      notes,
      occasion,
      tags,
      table_ids: tableIds,
    };
    if (reservation) {
      update.mutate(
        { id: reservation.id, body: { ...common, ...(durationMinutes ? { duration_minutes: durationMinutes } : {}) } },
        { onSuccess: onDone },
      );
    } else {
      create.mutate(
        {
          ...common,
          duration_minutes: durationMinutes ?? null,
          ...(guest
            ? { guest_id: guest.id }
            : { guest_name: name.trim(), guest_phone: phone.trim(), guest_email: email.trim() }),
        },
        { onSuccess: onDone },
      );
    }
  };

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
      {!online ? (
        <p role="status" className="flex items-center gap-2 rounded-sm bg-warning-bg p-3 text-warning">
          <WifiSlashIcon aria-hidden weight="bold" className="size-5 shrink-0" />
          {t("offlineBooking")}
        </p>
      ) : null}
      {Object.keys(fields).length === 0 ? (
        <FormError
          error={mutation.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
      ) : null}

      {!reservation ? (
        guest ? (
          <div className="flex items-center justify-between gap-3 rounded-sm bg-surface-sunken p-3">
            <span>{t("bookingFor", { name: guest.display_name })}</span>
            <Button size="sm" variant="ghost" onClick={() => setGuest(null)}>
              {t("changeGuest")}
            </Button>
          </div>
        ) : findExisting ? (
          <div className="flex flex-col gap-2">
            <GuestPicker
              autoFocus
              onPick={(g) => {
                setGuest(g);
                setFindExisting(false);
              }}
            />
            <Button size="sm" variant="ghost" onClick={() => setFindExisting(false)}>
              {t("newGuestInstead")}
            </Button>
          </div>
        ) : (
          <fieldset className="flex flex-col gap-3">
            <legend className="mb-2 flex w-full items-center justify-between text-label font-semibold">
              {t("guest")}
              <Button size="sm" variant="ghost" onClick={() => setFindExisting(true)}>
                {t("findExisting")}
              </Button>
            </legend>
            <Input
              label={t("guestName")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={160}
              autoComplete="off"
              error={fieldError("guest_name")}
            />
            <div className="flex flex-col gap-3">
              <Input
                label={t("guestPhone")}
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                maxLength={32}
                autoComplete="off"
                error={fieldError("guest_phone")}
              />
              <Input
                label={t("guestEmail")}
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="off"
                error={fieldError("guest_email")}
              />
            </div>
          </fieldset>
        )
      ) : (
        <p className="font-semibold">{t("bookingFor", { name: reservation.guest_name })}</p>
      )}

      <Stepper
        label={t("partySize")}
        value={partySize}
        onChange={setPartySize}
        max={200}
        decrementLabel={t("fewer")}
        incrementLabel={t("more")}
      />
      {fieldError("party_size") ? <p className="text-caption text-danger">{fieldError("party_size")}</p> : null}

      <div className="grid grid-cols-2 gap-3">
        <Input
          label={t("date")}
          type="date"
          value={date}
          onChange={(e) => setDate(e.target.value)}
          required
          error={fieldError("starts_at")}
        />
        <Input
          label={t("time")}
          type="time"
          step={900}
          value={time}
          onChange={(e) => setTime(e.target.value)}
          required
        />
      </div>
      <Input
        label={t("duration")}
        type="number"
        inputMode="numeric"
        min={15}
        max={600}
        step={15}
        value={duration}
        onChange={(e) => setDuration(e.target.value)}
        placeholder={defaultDuration ? String(defaultDuration) : undefined}
        helper={defaultDuration ? t("durationDefault", { minutes: defaultDuration, size: partySize }) : undefined}
        error={fieldError("duration_minutes")}
      />

      <Input
        label={t("occasion")}
        value={occasion}
        onChange={(e) => setOccasion(e.target.value)}
        maxLength={40}
        placeholder={t("occasionPlaceholder")}
      />
      <TextAreaField
        label={t("notes")}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        helper={t("notesHelp")}
      />
      <TagInput
        label={t("tags")}
        value={tags}
        onChange={setTags}
        removeLabel={(tag) => t("removeTag", { tag })}
        helper={t("tagsHelp")}
      />

      <fieldset className="flex flex-col gap-1">
        <legend className="mb-1 text-label font-semibold">{t("holdTables")}</legend>
        <p className="mb-1 text-caption text-muted">{t("holdTablesHelp")}</p>
        {available.isFetching && !available.data ? (
          <Spinner label={tc("loading")} />
        ) : available.isError ? (
          <FormError
            error={available.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
        ) : options.length === 0 ? (
          <p className="text-label text-muted">{t("noTablesFree")}</p>
        ) : (
          <div className="grid grid-cols-2 gap-x-4">
            {options.map((table) => (
              <CheckboxField
                key={table.id}
                label={t("tableOption", { name: table.name, seats: table.seats_max ?? 0 })}
                checked={tableIds.includes(table.id ?? "")}
                onChange={(checked) =>
                  setTableIds((ids) => (checked ? [...ids, table.id ?? ""] : ids.filter((id) => id !== table.id)))
                }
              />
            ))}
          </div>
        )}
        {fieldError("table_ids") ? <p className="text-caption text-danger">{fieldError("table_ids")}</p> : null}
      </fieldset>

      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{tc("cancel")}</Button>
        <Button
          type="submit"
          variant="primary"
          loading={mutation.isPending}
          disabled={!online || !startsAt || (!reservation && !guest && !name.trim() && !phone.trim() && !email.trim())}
        >
          {reservation ? t("saveChanges") : t("book")}
        </Button>
      </div>
    </form>
  );
}
