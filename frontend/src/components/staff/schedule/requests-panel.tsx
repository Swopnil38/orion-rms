"use client";

import { ArrowsLeftRightIcon, CalendarXIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { ErrorPanel, QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { toZoned } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { toast } from "@/components/ui/toast";
import { useDecideSwap, useDecideTimeOff, useSwaps, useTimeOff, type Swap, type TimeOff } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

const STATUS_TONE = { pending: "warning", approved: "success", denied: "danger", canceled: "neutral" } as const;

/** Time-off approvals (STF-02) and shift pickup approvals (STF-04) for schedulers. */
export function RequestsPanel() {
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
      <TimeOffApprovals />
      <SwapApprovals />
    </div>
  );
}

export function useOpenRequestCount(): number {
  const { location } = useSurface();
  const timeOff = useTimeOff(location.id, true);
  const swaps = useSwaps(location.id);
  return (
    (timeOff.data?.filter((r) => r.status === "pending").length ?? 0) +
    (swaps.data?.filter((s) => s.status === "claimed").length ?? 0)
  );
}

function TimeOffApprovals() {
  const t = useTranslations("staffSchedule");
  const { location } = useSurface();
  const query = useTimeOff(location.id, true);
  return (
    <Card className="p-4 md:p-6">
      <CardHeader title={t("timeOffTitle")} description={t("timeOffHint")} />
      <QueryState query={query} rows={3}>
        {(rows) => {
          const sorted = [...rows].sort(
            (a, b) =>
              Number(b.status === "pending") - Number(a.status === "pending") || b.starts_on.localeCompare(a.starts_on),
          );
          return sorted.length === 0 ? (
            <EmptyState
              icon={<CalendarXIcon className="size-10" />}
              title={t("noTimeOffTitle")}
              body={t("noTimeOffBody")}
            />
          ) : (
            <ul className="flex flex-col gap-3">
              {sorted.slice(0, 30).map((r) => (
                <TimeOffRow key={r.id} request={r} />
              ))}
            </ul>
          );
        }}
      </QueryState>
    </Card>
  );
}

function TimeOffRow({ request }: { request: TimeOff }) {
  const t = useTranslations("staffSchedule");
  const ts = useTranslations("staffCommon");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const decide = useDecideTimeOff(location.id);
  const status = request.status as keyof typeof STATUS_TONE;
  const act = (approve: boolean) =>
    decide.mutate(
      { id: request.id, approve },
      {
        onSuccess: () =>
          toast({
            tone: "success",
            title: approve
              ? t("timeOffApproved", { name: request.user_name })
              : t("timeOffDenied", { name: request.user_name }),
          }),
      },
    );
  return (
    <li className="flex flex-col gap-2 rounded-sm border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold">{request.user_name}</span>
        <Badge tone={STATUS_TONE[status] ?? "neutral"}>{ts(`status_${status}`)}</Badge>
      </div>
      <span className="text-label">
        {request.starts_on === request.ends_on
          ? fmt.date(request.starts_on)
          : t("dateRange", { start: fmt.date(request.starts_on), end: fmt.date(request.ends_on) })}
      </span>
      {request.reason ? <span className="text-label text-muted">{request.reason}</span> : null}
      {request.status === "pending" ? (
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="primary"
            loading={decide.isPending && decide.variables?.approve === true}
            disabled={decide.isPending}
            onClick={() => act(true)}
          >
            {t("approve")}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            loading={decide.isPending && decide.variables?.approve === false}
            disabled={decide.isPending}
            onClick={() => act(false)}
          >
            {t("deny")}
          </Button>
        </div>
      ) : null}
      {decide.error ? <ErrorPanel error={decide.error} /> : null}
    </li>
  );
}

function SwapApprovals() {
  const t = useTranslations("staffSchedule");
  const { location } = useSurface();
  const query = useSwaps(location.id);
  return (
    <Card className="p-4 md:p-6">
      <CardHeader title={t("swapsTitle")} description={t("swapsHint")} />
      <QueryState query={query} rows={3}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState
              icon={<ArrowsLeftRightIcon className="size-10" />}
              title={t("noSwapsTitle")}
              body={t("noSwapsBody")}
            />
          ) : (
            <ul className="flex flex-col gap-3">
              {[...rows]
                .sort((a, b) => Number(b.status === "claimed") - Number(a.status === "claimed"))
                .map((s) => (
                  <SwapRow key={s.id} swap={s} />
                ))}
            </ul>
          )
        }
      </QueryState>
    </Card>
  );
}

function SwapRow({ swap }: { swap: Swap }) {
  const t = useTranslations("staffSchedule");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const decide = useDecideSwap(location.id);
  const shift = swap.shift;
  const when = `${fmt.dayShort(toZoned(shift.starts_at, fmt.timeZone).date)} ${fmt.timeRange(shift.starts_at, shift.ends_at)}`;
  const from = swap.offered_by_id ? shift.user_name : t("openShift");
  const act = (approve: boolean) =>
    decide.mutate(
      { id: swap.id, approve },
      { onSuccess: () => toast({ tone: "success", title: approve ? t("swapApproved") : t("swapDenied") }) },
    );
  return (
    <li className="flex flex-col gap-2 rounded-sm border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold">{when}</span>
        <Badge tone={swap.status === "claimed" ? "warning" : "info"}>
          {swap.status === "claimed" ? t("swapNeedsApproval") : t("swapOffered")}
        </Badge>
      </div>
      <span className="text-label">
        {swap.status === "claimed"
          ? t("swapClaimedLine", { from, to: swap.claimed_by_name, role: roleLabel(shift.role) })
          : t("swapOfferedLine", { from, role: roleLabel(shift.role) })}
      </span>
      {swap.status === "claimed" ? (
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="primary"
            loading={decide.isPending && decide.variables?.approve === true}
            disabled={decide.isPending}
            onClick={() => act(true)}
          >
            {t("approve")}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            loading={decide.isPending && decide.variables?.approve === false}
            disabled={decide.isPending}
            onClick={() => act(false)}
          >
            {t("deny")}
          </Button>
        </div>
      ) : null}
      {decide.error ? <ErrorPanel error={decide.error} /> : null}
    </li>
  );
}
