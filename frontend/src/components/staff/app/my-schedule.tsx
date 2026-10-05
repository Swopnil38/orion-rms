"use client";

import { ArrowsLeftRightIcon, CalendarBlankIcon, HandGrabbingIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { ErrorPanel, QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { addDays, toZoned } from "@/components/staff/time";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { toast } from "@/components/ui/toast";
import {
  useCancelSwap,
  useClaimOpenShift,
  useClaimSwap,
  useMe,
  useOfferShift,
  useSchedule,
  useSwaps,
  type Me,
  type Shift,
  type Swap,
} from "@/lib/api/staff";
import { cn } from "@/lib/cn";
import { useSurface } from "@/lib/surface";

/** Staff app home (J-08): my published shifts, open shifts to pick up, and offered shifts. */
export function MySchedule() {
  const { location } = useSurface();
  const me = useMe(location.id);
  return (
    <QueryState query={me} rows={5}>
      {(data) => <ScheduleBody me={data} />}
    </QueryState>
  );
}

function ScheduleBody({ me }: { me: Me }) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const { thisWeek } = useBusinessDay();
  const swaps = useSwaps(location.id);
  const current = useSchedule(location.id, thisWeek);
  const next = useSchedule(location.id, addDays(thisWeek, 7));
  const [now] = useState(() => Date.now());
  const activeSwaps = swaps.data ?? [];
  const myOffer = (shiftId: string) =>
    activeSwaps.find((s) => s.shift.id === shiftId && s.offered_by_id === me.user_id);
  const openShifts = [...(current.data?.shifts ?? []), ...(next.data?.shifts ?? [])]
    .filter(
      (s) =>
        s.user_id == null && s.status === "published" && Date.parse(s.starts_at) > now && me.roles.includes(s.role),
    )
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
  const offered = activeSwaps.filter(
    (s) =>
      s.status === "offered" &&
      s.offered_by_id !== null &&
      s.offered_by_id !== me.user_id &&
      me.roles.includes(s.shift.role),
  );

  return (
    <>
      <h1 className="text-h1 font-bold tracking-tight">{t("scheduleTitle", { name: me.name.split(" ")[0] })}</h1>
      <section aria-labelledby="my-shifts" className="flex flex-col gap-3">
        <h2 id="my-shifts" className="text-h3 font-semibold tracking-tight">
          {t("myShifts")}
        </h2>
        {me.upcoming_shifts.length === 0 ? (
          <EmptyState
            icon={<CalendarBlankIcon className="size-10" />}
            title={t("noShiftsTitle")}
            body={t("noShiftsBody")}
          />
        ) : (
          <ul className="flex flex-col gap-3">
            {me.upcoming_shifts.map((shift, index) => (
              <MyShiftCard
                key={shift.id}
                hero={index === 0}
                shift={shift}
                offer={myOffer(shift.id)}
                started={Date.parse(shift.starts_at) <= now}
              />
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="open-shifts" className="flex flex-col gap-3">
        <h2 id="open-shifts" className="text-h3 font-semibold tracking-tight">
          {t("openShifts")}
        </h2>
        <p className="text-label text-muted">{t("openShiftsHint")}</p>
        {current.isError ? <ErrorPanel error={current.error} onRetry={() => void current.refetch()} /> : null}
        {openShifts.length === 0 ? (
          <p className="text-body text-muted">{t("noOpenShifts")}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {openShifts.map((shift) => (
              <OpenShiftCard
                key={shift.id}
                shift={shift}
                requested={activeSwaps.some((s) => s.shift.id === shift.id && s.claimed_by_id === me.user_id)}
                taken={activeSwaps.some(
                  (s) => s.shift.id === shift.id && s.status === "claimed" && s.claimed_by_id !== me.user_id,
                )}
              />
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="offered-shifts" className="flex flex-col gap-3">
        <h2 id="offered-shifts" className="text-h3 font-semibold tracking-tight">
          {t("offeredShifts")}
        </h2>
        {offered.length === 0 ? (
          <p className="text-body text-muted">{t("noOfferedShifts")}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {offered.map((swap) => (
              <OfferedShiftCard key={swap.id} swap={swap} />
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function ShiftSummary({ shift, who, hero = false }: { shift: Shift; who?: string; hero?: boolean }) {
  const t = useTranslations("staffApp");
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const day = toZoned(shift.starts_at, fmt.timeZone).date;
  const detail = `${roleLabel(shift.role)}${who ? ` · ${who}` : ""}${shift.notes ? ` · ${shift.notes}` : ""}`;
  if (hero) {
    return (
      <div className="flex flex-col gap-1">
        <span className="flex items-center gap-2 text-label font-semibold tracking-wide text-sidebar-muted uppercase">
          <CalendarBlankIcon aria-hidden weight="bold" className="size-4" />
          {t("nextShiftLabel")}
        </span>
        <span className="text-h3 font-semibold">{fmt.dayLong(day)}</span>
        <span className="tabular text-display font-bold tracking-tight">
          {fmt.timeRange(shift.starts_at, shift.ends_at)}
        </span>
        <span className="text-body text-sidebar-muted">{detail}</span>
      </div>
    );
  }
  return (
    <div className="flex items-center gap-4">
      <span
        aria-hidden
        className="tabular flex size-14 shrink-0 flex-col items-center justify-center rounded-md bg-surface-sunken text-h2 leading-none font-bold"
      >
        {Number(day.slice(8, 10))}
      </span>
      <div className="flex min-w-0 flex-col gap-1">
        <span className="text-label font-semibold text-muted">{fmt.dayLong(day)}</span>
        <span className="tabular text-h3 leading-tight font-semibold">
          {fmt.timeRange(shift.starts_at, shift.ends_at)}
        </span>
        <span className="truncate text-label text-muted">{detail}</span>
      </div>
    </div>
  );
}

function MyShiftCard({
  shift,
  offer,
  started,
  hero = false,
}: {
  shift: Shift;
  offer: Swap | undefined;
  started: boolean;
  hero?: boolean;
}) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const offerShift = useOfferShift(location.id);
  const cancel = useCancelSwap(location.id);
  const [confirm, setConfirm] = useState(false);
  const day = toZoned(shift.starts_at, fmt.timeZone).date;
  return (
    <li>
      <Card className={cn("flex flex-col gap-4 p-4", hero && "border-0 bg-sidebar p-6 text-sidebar-fg shadow-2")}>
        <ShiftSummary shift={shift} hero={hero} />
        {offer ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge
              tone={offer.status === "claimed" ? "warning" : "info"}
              icon={<ArrowsLeftRightIcon aria-hidden className="size-3.5" />}
            >
              {offer.status === "claimed" ? t("offerClaimed", { name: offer.claimed_by_name }) : t("offerOpen")}
            </Badge>
            <Button
              size="lg"
              variant={hero ? "secondary" : "ghost"}
              loading={cancel.isPending}
              onClick={() =>
                cancel.mutate(offer.id, { onSuccess: () => toast({ tone: "success", title: t("offerCancelled") }) })
              }
            >
              {t("cancelOffer")}
            </Button>
          </div>
        ) : !started ? (
          <Button
            size="lg"
            variant="secondary"
            fullWidth
            icon={<ArrowsLeftRightIcon aria-hidden className="size-5" />}
            onClick={() => setConfirm(true)}
          >
            {t("offerShift")}
          </Button>
        ) : null}
        {cancel.error ? <ErrorPanel error={cancel.error} /> : null}
      </Card>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={t("offerTitle", { when: `${fmt.dayShort(day)} ${fmt.timeRange(shift.starts_at, shift.ends_at)}` })}
        body={t("offerBody")}
        confirmLabel={t("offerShift")}
        pending={offerShift.isPending}
        error={offerShift.error}
        onConfirm={() =>
          offerShift.mutate(shift.id, {
            onSuccess: () => {
              setConfirm(false);
              toast({ tone: "success", title: t("offerSent") });
            },
          })
        }
      />
    </li>
  );
}

function OpenShiftCard({ shift, requested, taken }: { shift: Shift; requested: boolean; taken: boolean }) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const claim = useClaimOpenShift(location.id);
  return (
    <li>
      <Card className="flex flex-col gap-3 p-4">
        <ShiftSummary shift={shift} />
        {requested ? (
          <Badge tone="warning">{t("pickupPending")}</Badge>
        ) : taken ? (
          <Badge>{t("pickupTaken")}</Badge>
        ) : (
          <Button
            size="lg"
            variant="primary"
            fullWidth
            icon={<HandGrabbingIcon aria-hidden className="size-5" />}
            loading={claim.isPending}
            onClick={() =>
              claim.mutate(shift.id, { onSuccess: () => toast({ tone: "success", title: t("pickupSent") }) })
            }
          >
            {t("pickUp")}
          </Button>
        )}
        {claim.error ? <ErrorPanel error={claim.error} /> : null}
      </Card>
    </li>
  );
}

function OfferedShiftCard({ swap }: { swap: Swap }) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const claim = useClaimSwap(location.id);
  return (
    <li>
      <Card className="flex flex-col gap-3 p-4">
        <ShiftSummary shift={swap.shift} who={t("offeredBy", { name: swap.shift.user_name })} />
        <Button
          size="lg"
          variant="primary"
          fullWidth
          icon={<HandGrabbingIcon aria-hidden className="size-5" />}
          loading={claim.isPending}
          onClick={() => claim.mutate(swap.id, { onSuccess: () => toast({ tone: "success", title: t("pickupSent") }) })}
        >
          {t("claimShift")}
        </Button>
        {claim.error ? <ErrorPanel error={claim.error} /> : null}
      </Card>
    </li>
  );
}
