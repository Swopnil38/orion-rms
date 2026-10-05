"use client";

import { CalendarCheckIcon, CalendarXIcon, CheckCircleIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useMemo, useRef, useState, type FormEvent } from "react";

import { Stepper } from "@/components/pos/stepper";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select-field";
import { TextareaField } from "@/components/ui/textarea-field";
import { ApiError } from "@/lib/api/client";
import {
  useBook,
  usePublicAvailability,
  usePublicLocation,
  type Booking,
  type BookingResult,
  type PublicLocation,
} from "@/lib/api/public";
import { uuid7 } from "@/lib/ids";
import {
  OCCASIONS,
  bookingProblems,
  hasAnySlot,
  slotStillOffered,
  toBookRequest,
  type BookingDraft,
} from "@/lib/public/booking";
import { bookingWindow, formatDay, formatTime } from "@/lib/public/time";

import { CaptchaField } from "./captcha-field";
import { DepositStep } from "./deposit-step";
import { PageSkeleton, PublicLoadFailure, PublicPage, useFormatMinor } from "./public-page";

/** Online booking widget (FOH-05): real-time availability, a deposit where configured, a manage link. */
export function BookingWidget({ slug }: { slug: string }) {
  const location = usePublicLocation(slug);
  return (
    <PublicPage>
      {location.isPending ? (
        <PageSkeleton rows={4} />
      ) : location.isError || !location.data ? (
        <PublicLoadFailure error={location.error} onRetry={() => void location.refetch()} />
      ) : (
        <BookingFlow slug={slug} location={location.data} />
      )}
    </PublicPage>
  );
}

type Stage =
  { kind: "form" } | { kind: "deposit"; result: BookingResult } | { kind: "done"; booking: Booking; token: string };

function BookingFlow({ slug, location }: { slug: string; location: PublicLocation }) {
  const t = useTranslations("booking");
  const [stage, setStage] = useState<Stage>({ kind: "form" });
  const rules = location.booking;

  if (!rules.enabled) {
    return (
      <>
        <h1 className="text-h1 font-bold">{location.name}</h1>
        <EmptyState
          icon={<CalendarXIcon className="size-10" />}
          title={t("closedTitle")}
          body={location.phone ? t("closedBodyPhone", { phone: location.phone }) : t("closedBody")}
        />
      </>
    );
  }

  if (stage.kind === "deposit") {
    const { booking, manage_token: token } = stage.result;
    return (
      <>
        <h1 className="text-h1 font-bold">{t("depositTitle")}</h1>
        <BookingSummary booking={booking} />
        <DepositStep
          token={token}
          currency={location.currency}
          initial={booking.deposit}
          onSecured={(secured) => setStage({ kind: "done", booking: secured, token })}
        />
      </>
    );
  }

  if (stage.kind === "done") {
    return <Confirmation booking={stage.booking} token={stage.token} />;
  }

  return (
    <>
      <div className="flex flex-col gap-1">
        <h1 className="text-h1 font-bold">{t("title", { name: location.name })}</h1>
        {location.address ? <p className="text-label text-muted">{location.address}</p> : null}
      </div>
      <BookingForm
        slug={slug}
        location={location}
        onBooked={(result) => {
          const owes = result.booking.deposit?.status === "pending";
          setStage(
            owes ? { kind: "deposit", result } : { kind: "done", booking: result.booking, token: result.manage_token },
          );
        }}
      />
    </>
  );
}

function BookingForm({
  slug,
  location,
  onBooked,
}: {
  slug: string;
  location: PublicLocation;
  onBooked: (result: BookingResult) => void;
}) {
  const t = useTranslations("booking");
  const tc = useTranslations("common");
  const rules = location.booking;
  const money = useFormatMinor(location.currency);
  const window_ = useMemo(
    () => bookingWindow(location.timezone, rules.max_days_ahead),
    [location.timezone, rules.max_days_ahead],
  );

  const [date, setDate] = useState(window_.min);
  const [draft, setDraft] = useState<BookingDraft>({
    name: "",
    phone: "",
    email: "",
    notes: "",
    occasion: "",
    slot: null,
    partySize: Math.min(2, rules.party_size_max),
    captchaToken: "",
  });
  const [submitted, setSubmitted] = useState(false);
  const set = <K extends keyof BookingDraft>(key: K, value: BookingDraft[K]) =>
    setDraft((d) => ({ ...d, [key]: value }));

  const availability = usePublicAvailability(slug, date, draft.partySize);
  const book = useBook(slug);
  const attempt = useRef<{ sig: string; key: string } | null>(null);

  // A slot picked for another date or party size, or one taken since, must not be submitted.
  const { data } = availability;
  const slot = slotStillOffered(data, draft.slot) ? draft.slot : null;
  const current: BookingDraft = { ...draft, slot };

  const onToken = useCallback((token: string) => setDraft((d) => ({ ...d, captchaToken: token })), []);

  const problems = bookingProblems(current);
  const needsCaptcha = rules.captcha_required && Boolean(rules.captcha_site_key);
  const dateOk = date >= window_.min && date <= window_.max;
  const deposit = data?.deposit.amount ?? 0;

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    setSubmitted(true);
    if (Object.keys(problems).length > 0 || !dateOk || (needsCaptcha && !draft.captchaToken)) return;
    const body = toBookRequest(current);
    const sig = JSON.stringify(body);
    // The same filled-in form reuses its key (a retry books once); an edited form gets a new one.
    if (attempt.current?.sig !== sig) attempt.current = { sig, key: uuid7() };
    book.mutate({ body, attemptKey: attempt.current.key }, { onSuccess: onBooked });
  };

  const serverFields = book.error instanceof ApiError ? book.error.fields : {};
  const fieldError = (name: string, local: boolean) =>
    serverFields[name]?.[0] ?? (submitted && local ? t(`errors.${name === "phone" ? "contact" : name}`) : undefined);

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
      <Card className="flex flex-col gap-4">
        <h2 className="text-h3 font-semibold">{t("whenTitle")}</h2>
        <Stepper
          label={t("partySize")}
          value={draft.partySize}
          min={1}
          max={rules.party_size_max}
          onChange={(n) => set("partySize", n)}
          decreaseLabel={t("fewerGuests")}
          increaseLabel={t("moreGuests")}
        />
        <Input
          label={t("date")}
          type="date"
          required
          min={window_.min}
          max={window_.max}
          value={date}
          onChange={(e) => setDate(e.target.value)}
          error={!dateOk ? t("errors.date", { days: rules.max_days_ahead }) : undefined}
        />
        <SlotPicker
          availability={data}
          loading={availability.isPending && dateOk}
          error={availability.isError ? availability.error : null}
          onRetry={() => void availability.refetch()}
          timeZone={location.timezone}
          value={slot}
          onChange={(slot) => set("slot", slot)}
          showError={submitted && Boolean(problems.slot)}
        />
        {deposit > 0 ? (
          <p className="rounded-md bg-info-bg p-3 text-label text-info">
            {t("depositNotice", { amount: money(deposit) })}
          </p>
        ) : null}
      </Card>

      <Card className="flex flex-col gap-4">
        <h2 className="text-h3 font-semibold">{t("detailsTitle")}</h2>
        <Input
          label={t("name")}
          autoComplete="name"
          required
          value={draft.name}
          maxLength={120}
          onChange={(e) => set("name", e.target.value)}
          error={fieldError("name", Boolean(problems.name))}
        />
        <Input
          label={t("phone")}
          type="tel"
          autoComplete="tel"
          value={draft.phone}
          maxLength={20}
          onChange={(e) => set("phone", e.target.value)}
          error={fieldError("phone", Boolean(problems.contact))}
        />
        <Input
          label={t("email")}
          type="email"
          autoComplete="email"
          value={draft.email}
          maxLength={254}
          helper={t("contactHelper")}
          onChange={(e) => set("email", e.target.value)}
          error={fieldError("email", Boolean(problems.email))}
        />
        <SelectField
          label={t("occasion")}
          placeholder={t("noOccasion")}
          value={draft.occasion}
          onChange={(e) => set("occasion", e.target.value)}
          options={OCCASIONS.map((o) => ({ value: o, label: t(`occasions.${o}`) }))}
        />
        <TextareaField
          label={t("notes")}
          helper={t("notesHelper")}
          maxLength={300}
          value={draft.notes}
          onChange={(e) => set("notes", e.target.value)}
        />
        {needsCaptcha ? <CaptchaField siteKey={rules.captcha_site_key} onToken={onToken} /> : null}
      </Card>

      {rules.cancellation_policy ? (
        <section aria-labelledby="policy-title" className="flex flex-col gap-1">
          <h2 id="policy-title" className="text-label font-semibold">
            {t("policyTitle")}
          </h2>
          <p className="text-label whitespace-pre-line text-muted">{rules.cancellation_policy}</p>
        </section>
      ) : null}

      {book.isError ? (
        <p role="alert" className="rounded-md bg-danger-bg p-3 text-body text-danger">
          {book.error instanceof ApiError ? book.error.message : tc("errorGeneric")}
          {book.error instanceof ApiError && book.error.requestId ? (
            <span className="mt-1 block font-mono text-caption select-all">
              {tc("reference", { id: book.error.requestId })}
            </span>
          ) : null}
        </p>
      ) : null}

      <Button type="submit" variant="primary" size="lg" fullWidth loading={book.isPending}>
        {deposit > 0 ? t("continueToDeposit") : t("book")}
      </Button>
    </form>
  );
}

function SlotPicker({
  availability,
  loading,
  error,
  onRetry,
  timeZone,
  value,
  onChange,
  showError,
}: {
  availability: ReturnType<typeof usePublicAvailability>["data"];
  loading: boolean;
  error: unknown;
  onRetry: () => void;
  timeZone: string;
  value: string | null;
  onChange: (slot: string) => void;
  showError: boolean;
}) {
  const t = useTranslations("booking");
  const tc = useTranslations("common");
  return (
    <div className="flex flex-col gap-2">
      <span id="slot-label" className="text-label font-medium">
        {t("time")}
      </span>
      {loading ? (
        <div role="status" aria-label={tc("loading")} className="grid grid-cols-3 gap-2">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="h-14 animate-pulse rounded-md bg-surface-sunken motion-reduce:animate-none" />
          ))}
        </div>
      ) : error ? (
        <div
          role="alert"
          className="flex flex-col items-start gap-2 rounded-md bg-danger-bg p-3 text-label text-danger"
        >
          <span>{error instanceof ApiError ? error.message : t("availabilityError")}</span>
          <Button size="sm" onClick={onRetry}>
            {tc("retry")}
          </Button>
        </div>
      ) : !availability || !hasAnySlot(availability) ? (
        <p className="flex items-center gap-2 rounded-md bg-surface-sunken p-3 text-body text-muted">
          <CalendarXIcon aria-hidden className="size-5 shrink-0" />
          {t("noSlots")}
        </p>
      ) : (
        <div role="radiogroup" aria-labelledby="slot-label" className="grid grid-cols-3 gap-2">
          {availability.slots.map((slot) => (
            <Button
              key={slot.starts_at}
              role="radio"
              aria-checked={slot.starts_at === value}
              variant={slot.starts_at === value ? "primary" : "secondary"}
              disabled={!slot.available}
              aria-label={slot.available ? undefined : t("slotFull", { time: formatTime(slot.starts_at, timeZone) })}
              onClick={() => onChange(slot.starts_at)}
            >
              {formatTime(slot.starts_at, timeZone)}
            </Button>
          ))}
        </div>
      )}
      {showError ? (
        <p role="alert" className="text-caption text-danger">
          {t("errors.slot")}
        </p>
      ) : null}
    </div>
  );
}

export function BookingSummary({ booking }: { booking: Booking }) {
  const t = useTranslations("booking");
  const tz = booking.location.timezone;
  return (
    <Card className="flex flex-col gap-1">
      <p className="text-h3 font-semibold">{booking.location.name}</p>
      <p className="text-body">
        {formatDay(booking.starts_at, tz)}, {formatTime(booking.starts_at, tz)}
      </p>
      <p className="text-body text-muted">{t("partyOf", { count: booking.party_size })}</p>
      {booking.location.address ? <p className="text-label text-muted">{booking.location.address}</p> : null}
    </Card>
  );
}

function Confirmation({ booking, token }: { booking: Booking; token: string }) {
  const t = useTranslations("booking");
  return (
    <>
      <div className="flex items-center gap-3">
        <CheckCircleIcon aria-hidden weight="fill" className="size-10 shrink-0 text-success" />
        <h1 className="text-h1 font-bold">{t("confirmedTitle")}</h1>
      </div>
      <BookingSummary booking={booking} />
      <p role="status" className="text-body text-muted">
        {t("confirmedBody")}
      </p>
      <Button asChild variant="primary" size="lg" fullWidth>
        <Link href={`/book/manage/${token}`}>
          <CalendarCheckIcon aria-hidden weight="bold" className="size-5" />
          {t("manageLink")}
        </Link>
      </Button>
    </>
  );
}
