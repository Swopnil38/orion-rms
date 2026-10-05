"use client";

import { ArrowsLeftRightIcon, CalendarXIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { ErrorPanel, fieldError, FormLevelError, QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { toZoned } from "@/components/staff/time";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { toast } from "@/components/ui/toast";
import {
  useCancelSwap,
  useCancelTimeOff,
  useMe,
  useRequestTimeOff,
  useSwaps,
  useTimeOff,
  type Swap,
  type TimeOff,
} from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

const STATUS_TONE = { pending: "warning", approved: "success", denied: "danger", canceled: "neutral" } as const;

/** Staff requests (STF-02, STF-04): time off, and the shifts I offered or asked to pick up. */
export function MyRequests() {
  const t = useTranslations("staffApp");
  return (
    <>
      <h1 className="text-h1 font-bold tracking-tight">{t("requestsTitle")}</h1>
      <TimeOffForm />
      <TimeOffList />
      <MySwaps />
    </>
  );
}

function TimeOffForm() {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const request = useRequestTimeOff(location.id);
  const [start, setStart] = useState(today);
  const [end, setEnd] = useState(today);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | undefined>();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (end < start) {
      setError(t("endBeforeStart"));
      return;
    }
    setError(undefined);
    request.mutate(
      { starts_on: start, ends_on: end, reason: reason.trim() },
      {
        onSuccess: () => {
          setReason("");
          toast({ tone: "success", title: t("timeOffSent") });
        },
      },
    );
  };
  return (
    <Card className="p-4">
      <CardHeader title={t("timeOffTitle")} description={t("timeOffHint")} />
      <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
        <div className="grid grid-cols-2 gap-3">
          <Input
            label={t("firstDay")}
            type="date"
            min={today}
            value={start}
            onChange={(e) => setStart(e.target.value)}
            error={fieldError(request.error, "starts_on")}
          />
          <Input
            label={t("lastDay")}
            type="date"
            min={start}
            value={end}
            onChange={(e) => setEnd(e.target.value)}
            error={error ?? fieldError(request.error, "ends_on")}
          />
        </div>
        <Input label={t("reasonOptional")} value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />
        <FormLevelError error={request.error} shownFields={["starts_on", "ends_on"]} />
        <Button type="submit" variant="primary" fullWidth loading={request.isPending}>
          {t("requestTimeOff")}
        </Button>
      </form>
    </Card>
  );
}

function TimeOffList() {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const query = useTimeOff(location.id, false);
  return (
    <section aria-labelledby="my-time-off" className="flex flex-col gap-3">
      <h2 id="my-time-off" className="text-h3 font-semibold">
        {t("myTimeOff")}
      </h2>
      <QueryState query={query} rows={2}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState
              icon={<CalendarXIcon className="size-10" />}
              title={t("noTimeOffTitle")}
              body={t("noTimeOffBody")}
            />
          ) : (
            <ul className="flex flex-col gap-3">
              {[...rows]
                .sort((a, b) => b.starts_on.localeCompare(a.starts_on))
                .map((r) => (
                  <TimeOffItem key={r.id} request={r} />
                ))}
            </ul>
          )
        }
      </QueryState>
    </section>
  );
}

function TimeOffItem({ request }: { request: TimeOff }) {
  const t = useTranslations("staffApp");
  const ts = useTranslations("staffCommon");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const cancel = useCancelTimeOff(location.id);
  const status = request.status as keyof typeof STATUS_TONE;
  return (
    <li>
      <Card className="flex flex-col gap-2 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold">
            {request.starts_on === request.ends_on
              ? fmt.date(request.starts_on)
              : t("dateRange", { start: fmt.date(request.starts_on), end: fmt.date(request.ends_on) })}
          </span>
          <Badge tone={STATUS_TONE[status] ?? "neutral"}>{ts(`status_${status}`)}</Badge>
        </div>
        {request.reason ? <span className="text-label text-muted">{request.reason}</span> : null}
        {request.status === "pending" ? (
          <Button
            size="lg"
            variant="ghost"
            className="self-start"
            loading={cancel.isPending}
            onClick={() =>
              cancel.mutate(request.id, { onSuccess: () => toast({ tone: "success", title: t("timeOffCancelled") }) })
            }
          >
            {t("cancelRequest")}
          </Button>
        ) : null}
        {cancel.error ? <ErrorPanel error={cancel.error} /> : null}
      </Card>
    </li>
  );
}

function MySwaps() {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const me = useMe(location.id);
  const swaps = useSwaps(location.id);
  const mine = (swaps.data ?? []).filter(
    (s) => me.data && (s.offered_by_id === me.data.user_id || s.claimed_by_id === me.data.user_id),
  );
  return (
    <section aria-labelledby="my-swaps" className="flex flex-col gap-3">
      <h2 id="my-swaps" className="text-h3 font-semibold">
        {t("mySwaps")}
      </h2>
      <QueryState query={swaps} rows={2}>
        {() =>
          mine.length === 0 ? (
            <EmptyState
              icon={<ArrowsLeftRightIcon className="size-10" />}
              title={t("noSwapsTitle")}
              body={t("noSwapsBody")}
            />
          ) : (
            <ul className="flex flex-col gap-3">
              {mine.map((s) => (
                <SwapItem key={s.id} swap={s} mine={s.offered_by_id === me.data?.user_id} />
              ))}
            </ul>
          )
        }
      </QueryState>
    </section>
  );
}

function SwapItem({ swap, mine }: { swap: Swap; mine: boolean }) {
  const t = useTranslations("staffApp");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const cancel = useCancelSwap(location.id);
  const day = toZoned(swap.shift.starts_at, fmt.timeZone).date;
  const label = mine
    ? swap.status === "claimed"
      ? t("swapMineClaimed", { name: swap.claimed_by_name })
      : t("swapMineOffered")
    : t("swapPickupPending");
  return (
    <li>
      <Card className="flex flex-col gap-2 p-4">
        <span className="text-label font-semibold text-muted">{fmt.dayLong(day)}</span>
        <span className="tabular font-semibold">
          {fmt.timeRange(swap.shift.starts_at, swap.shift.ends_at)} · {roleLabel(swap.shift.role)}
        </span>
        <Badge tone={swap.status === "claimed" ? "warning" : "info"} className="self-start">
          {label}
        </Badge>
        <Button
          size="lg"
          variant="ghost"
          className="self-start"
          loading={cancel.isPending}
          onClick={() =>
            cancel.mutate(swap.id, { onSuccess: () => toast({ tone: "success", title: t("swapCancelled") }) })
          }
        >
          {mine ? t("cancelOffer") : t("cancelPickup")}
        </Button>
        {cancel.error ? <ErrorPanel error={cancel.error} /> : null}
      </Card>
    </li>
  );
}
