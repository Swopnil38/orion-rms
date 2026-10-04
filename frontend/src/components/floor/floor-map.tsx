"use client";

import { useFormatter, useTranslations } from "next-intl";

import { TABLE_STATES, tableStateKey, type Floor, type TableState } from "@/lib/api/floor";
import { useSurface } from "@/lib/surface";

import { FloorTable } from "./floor-table";
import { planBounds } from "./layout";
import { StateIcon } from "./state-icon";
import { tableStateStyle } from "./table-state";
import { minutesSince } from "./zoned-time";

/** FOH-02 live floor map: every table of one plan with its state, party, timer and server. */
export function FloorMap({
  floor,
  planId,
  now,
  selectedIds = [],
  onTable,
  isDisabled,
}: {
  floor: Floor;
  planId: string;
  now: Date | null;
  selectedIds?: readonly string[];
  onTable: (row: TableState) => void;
  isDisabled?: (row: TableState) => boolean;
}) {
  const t = useTranslations("fohFloor");
  const format = useFormatter();
  const { location } = useSurface();
  const rows = floor.tables.filter((row) => row.table.floor_plan_id === planId);
  const plan = planBounds(rows.map((r) => r.table));

  return (
    <div
      className="relative w-full rounded-md border border-border bg-surface"
      style={{ aspectRatio: `${plan.width} / ${plan.height}` }}
    >
      {rows.map((row) => {
        const state = tableStateKey(row.state);
        const seating = row.seating;
        const minutes = seating && now ? minutesSince(seating.seated_at, now) : null;
        const upcomingTime = row.upcoming
          ? format.dateTime(new Date(row.upcoming.starts_at), {
              hour: "numeric",
              minute: "2-digit",
              timeZone: location.timezone,
            })
          : null;
        const detail = seating
          ? minutes === null
            ? t("coversShort", { covers: seating.covers })
            : t("coversTimer", { covers: seating.covers, minutes })
          : state === "reserved" && upcomingTime
            ? upcomingTime
            : t("seatsShort", { seats: row.table.seats_max ?? 0 });
        const description = [
          t(`state.${state}`),
          seating ? t("partyOf", { covers: seating.covers }) : t("seats", { seats: row.table.seats_max ?? 0 }),
          minutes !== null ? t("seatedFor", { minutes }) : null,
          seating?.guest_name || null,
          seating?.server_name ? t("server", { name: seating.server_name }) : null,
          row.upcoming && upcomingTime
            ? t("nextBooking", { name: row.upcoming.guest_name, time: upcomingTime, size: row.upcoming.party_size })
            : null,
        ]
          .filter(Boolean)
          .join(", ");
        const id = row.table.id ?? "";
        const selected = selectedIds.includes(id);
        const disabled = isDisabled?.(row) ?? false;
        return (
          <FloorTable
            key={id}
            table={row.table}
            plan={plan}
            state={state}
            selected={selected}
            detail={detail}
            aria-label={t("tableLabel", { name: row.table.name, description })}
            aria-pressed={selectedIds.length ? selected : undefined}
            aria-disabled={disabled || undefined}
            className={disabled ? "opacity-50" : undefined}
            onClick={() => !disabled && onTable(row)}
          />
        );
      })}
    </div>
  );
}

/** Colour is never the only carrier: each state has a swatch, its icon and its name. */
export function FloorLegend() {
  const t = useTranslations("fohFloor");
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-2 text-label" aria-label={t("legend")}>
      {TABLE_STATES.map((state) => {
        return (
          <li key={state} className="flex items-center gap-2">
            <span
              aria-hidden
              className="flex size-5 items-center justify-center rounded-sm border-2"
              style={tableStateStyle(state)}
            >
              <StateIcon state={state} className="size-3" />
            </span>
            {t(`state.${state}`)}
          </li>
        );
      })}
    </ul>
  );
}
