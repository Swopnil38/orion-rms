"use client";

import { ArrowsClockwiseIcon, BellIcon, BellRingingIcon, HourglassIcon, UserPlusIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";

import { waitProgress } from "@/components/floor/reservation-logic";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { WaitEtaLine } from "@/components/intelligence/host-hooks";
import type { WaitlistAction, WaitlistEntry } from "@/lib/api/floor";
import type { WaitEta } from "@/lib/api/intelligence";
import { useSurface } from "@/lib/surface";

/** FOH-04 / J-06: walk-ins waiting, quoted vs actual wait, "table ready" SMS, seat or remove. */
export function WaitlistPanel({
  rows,
  now,
  syncingIds,
  canManage,
  canSeatParties,
  onAdd,
  onSeat,
  onAction,
  etas,
}: {
  rows: readonly WaitlistEntry[];
  now: Date | null;
  /** Entries added on this tablet that the server has not confirmed yet. */
  syncingIds: ReadonlySet<string>;
  canManage: boolean;
  canSeatParties: boolean;
  onAdd: () => void;
  onSeat: (entry: WaitlistEntry) => void;
  onAction: (entry: WaitlistEntry, action: WaitlistAction) => void;
  /** AI-HOST ETAs by waitlist entry id; entries without one show no estimate. */
  etas?: ReadonlyMap<string, WaitEta>;
}) {
  const t = useTranslations("fohWaitlist");
  const format = useFormatter();
  const { location } = useSurface();

  return (
    <div className="flex flex-col gap-3">
      {canManage ? (
        <Button
          variant="primary"
          fullWidth
          icon={<UserPlusIcon aria-hidden weight="bold" className="size-5" />}
          onClick={onAdd}
        >
          {t("add")}
        </Button>
      ) : null}
      {rows.length === 0 ? (
        <EmptyState icon={<HourglassIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <ol className="flex flex-col gap-3" aria-label={t("listLabel")}>
          {rows.map((entry, index) => {
            const progress = now ? waitProgress(entry, now) : null;
            const syncing = syncingIds.has(entry.id);
            return (
              <li key={entry.id} className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-col">
                    <span className="font-semibold">
                      <span className="tabular text-muted">{t("position", { position: index + 1 })}</span> {entry.name}
                    </span>
                    <span className="text-label text-muted">
                      {t("partyOf", { size: entry.party_size })}
                      {entry.notes ? ` · ${entry.notes}` : ""}
                    </span>
                  </div>
                  <div className="flex flex-wrap justify-end gap-1">
                    {syncing ? (
                      <Badge tone="warning" icon={<ArrowsClockwiseIcon aria-hidden className="size-3" />}>
                        {t("syncing")}
                      </Badge>
                    ) : null}
                    {entry.status === "notified" && entry.notified_at ? (
                      <Badge tone="success" icon={<BellRingingIcon aria-hidden className="size-3" />}>
                        {t("notifiedAt", {
                          time: format.dateTime(new Date(entry.notified_at), {
                            hour: "numeric",
                            minute: "2-digit",
                            timeZone: location.timezone,
                          }),
                        })}
                      </Badge>
                    ) : null}
                  </div>
                </div>
                <p className="tabular flex flex-wrap items-center gap-2 text-label">
                  <span>{t("quoted", { minutes: entry.quoted_minutes })}</span>
                  {progress ? (
                    progress.overQuote ? (
                      <Badge tone="warning">{t("waitedOver", { minutes: progress.waited })}</Badge>
                    ) : (
                      <span className="text-muted">{t("waited", { minutes: progress.waited })}</span>
                    )
                  ) : null}
                </p>
                <WaitEtaLine eta={etas?.get(entry.id)} />
                <div className="flex flex-wrap gap-2">
                  {canManage ? (
                    <Button
                      icon={<BellIcon aria-hidden weight="bold" className="size-5" />}
                      disabled={syncing || !entry.phone}
                      aria-label={t("notifyName", { name: entry.name })}
                      title={entry.phone ? undefined : t("noPhone")}
                      onClick={() => onAction(entry, "notify")}
                    >
                      {entry.status === "notified" ? t("notifyAgain") : t("notify")}
                    </Button>
                  ) : null}
                  {canSeatParties ? (
                    <Button
                      variant="primary"
                      disabled={syncing}
                      aria-label={t("seatName", { name: entry.name })}
                      onClick={() => onSeat(entry)}
                    >
                      {t("seat")}
                    </Button>
                  ) : null}
                  {canManage ? (
                    <Button
                      variant="ghost"
                      disabled={syncing}
                      aria-label={t("removeName", { name: entry.name })}
                      onClick={() => onAction(entry, "cancel")}
                    >
                      {t("remove")}
                    </Button>
                  ) : null}
                </div>
                {!entry.phone ? <p className="text-caption text-muted">{t("noPhone")}</p> : null}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
