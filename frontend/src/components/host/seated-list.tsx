"use client";

import { ArmchairIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { minutesSince } from "@/components/floor/zoned-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { tableStateKey, type Floor, type Reservation, type Seating } from "@/lib/api/floor";

export interface SeatedParty {
  seating: Seating;
  tables: string;
  state: string;
}

/** One row per seated party (combined tables count once). */
export function seatedParties(floor: Floor | undefined): SeatedParty[] {
  if (!floor) return [];
  const byId = new Map<string, SeatedParty>();
  for (const row of floor.tables) {
    if (!row.seating) continue;
    const existing = byId.get(row.seating.id);
    if (existing) existing.tables = `${existing.tables} + ${row.table.name}`;
    else byId.set(row.seating.id, { seating: row.seating, tables: row.table.name, state: row.state });
  }
  return [...byId.values()].sort((a, b) => a.seating.seated_at.localeCompare(b.seating.seated_at));
}

/** Seated parties with turn time so far (vs the booking's expected duration) and Clear. */
export function SeatedList({
  floor,
  reservations,
  now,
  canClear,
  syncingIds,
  onClear,
}: {
  floor: Floor | undefined;
  reservations: readonly Reservation[];
  now: Date | null;
  canClear: boolean;
  /** Parties seated on this tablet that the server has not confirmed yet. */
  syncingIds: ReadonlySet<string>;
  onClear: (party: SeatedParty) => void;
}) {
  const t = useTranslations("fohHost");
  const tf = useTranslations("fohFloor");
  const parties = seatedParties(floor);
  if (parties.length === 0) {
    return (
      <EmptyState icon={<ArmchairIcon className="size-10" />} title={t("noSeatedTitle")} body={t("noSeatedBody")} />
    );
  }
  return (
    <ul className="flex flex-col gap-3" aria-label={t("tabSeated")}>
      {parties.map((party) => {
        const minutes = now ? minutesSince(party.seating.seated_at, now) : null;
        const expected = reservations.find((r) => r.id === party.seating.reservation_id)?.duration_minutes;
        const over = minutes !== null && expected !== undefined && minutes > expected;
        return (
          <li key={party.seating.id} className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3">
            <div className="flex items-start justify-between gap-2">
              <div className="flex flex-col">
                <span className="font-semibold">
                  {t("tableNames", { tables: party.tables })}
                  {party.seating.guest_name ? ` · ${party.seating.guest_name}` : ""}
                </span>
                <span className="text-label text-muted">
                  {t("partyOf", { size: party.seating.covers })}
                  {party.seating.server_name ? ` · ${tf("server", { name: party.seating.server_name })}` : ""}
                </span>
              </div>
              <div className="flex flex-wrap justify-end gap-1">
                {syncingIds.has(party.seating.id) ? <Badge tone="warning">{t("syncing")}</Badge> : null}
                <Badge>{tf(`state.${tableStateKey(party.state)}`)}</Badge>
              </div>
            </div>
            {minutes !== null ? (
              <p className="tabular text-label">
                {expected !== undefined ? (
                  over ? (
                    <Badge tone="warning">{t("turnOver", { minutes, expected })}</Badge>
                  ) : (
                    t("turnOf", { minutes, expected })
                  )
                ) : (
                  t("turn", { minutes })
                )}
              </p>
            ) : null}
            {canClear ? (
              <Button
                variant="secondary"
                aria-label={t("clearTables", { tables: party.tables })}
                disabled={syncingIds.has(party.seating.id)}
                onClick={() => onClear(party)}
              >
                {t("clear")}
              </Button>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
