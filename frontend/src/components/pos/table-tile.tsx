"use client";

import {
  BroomIcon,
  ClockIcon,
  CurrencyDollarIcon,
  ForkKnifeIcon,
  ReceiptIcon,
  SealCheckIcon,
  UsersIcon,
  type Icon,
} from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { CSSProperties } from "react";

import { cn } from "@/lib/cn";
import type { FloorTable } from "@/lib/api/orders";

import type { TableStateName } from "./tables";

/** Table state → token and icon (Design System §2.3). Colour is never the only signal: label + icon. */
const STATE_STYLE: Record<TableStateName, { border: string; icon: Icon | null }> = {
  available: { border: "border-(color:--table-available-border)", icon: null },
  reserved: { border: "border-(color:--table-reserved-border)", icon: ClockIcon },
  seated: { border: "border-(color:--table-seated-border)", icon: UsersIcon },
  ordered: { border: "border-(color:--table-ordered-border)", icon: ReceiptIcon },
  mains_out: { border: "border-(color:--table-served-border)", icon: ForkKnifeIcon },
  check_dropped: { border: "border-(color:--table-check-border)", icon: CurrencyDollarIcon },
  paid: { border: "border-(color:--table-served-border)", icon: SealCheckIcon },
  needs_cleaning: { border: "border-(color:--table-dirty-border)", icon: BroomIcon },
};

/** FloorTable (Design System §4.8): name, state label + icon, party size and time seated. */
export function TableTile({
  table,
  state,
  minutes,
  checks,
  onClick,
  style,
  compact = false,
}: {
  table: FloorTable;
  state: TableStateName;
  minutes: number | null;
  checks: number;
  onClick: () => void;
  style?: CSSProperties;
  compact?: boolean;
}) {
  const t = useTranslations("pos.tables");
  const { border, icon: StateIcon } = STATE_STYLE[state];
  const shape = table.table.shape === "round" || table.table.shape === "bar" ? "rounded-full" : "rounded-md";
  const covers = table.seating?.covers;
  return (
    <button
      type="button"
      onClick={onClick}
      style={style}
      aria-label={t("tileLabel", {
        name: table.table.name,
        state: t(`state.${state}`),
        covers: covers ?? 0,
        checks,
      })}
      className={cn(
        "flex min-h-14 flex-col items-center justify-center gap-1 border-4 bg-surface p-1 text-text shadow-1",
        "focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-focus",
        "hover:bg-surface-sunken active:bg-surface-sunken",
        shape,
        border,
        compact ? "absolute" : "min-w-24 p-2",
      )}
    >
      <span className="tabular text-h3 leading-none font-bold">{table.table.name}</span>
      {!compact ? (
        <span className="flex items-center gap-1 text-caption text-muted">
          {StateIcon ? <StateIcon aria-hidden weight="bold" className="size-4" /> : null}
          {t(`state.${state}`)}
        </span>
      ) : StateIcon ? (
        <StateIcon aria-hidden weight="bold" className="size-4" />
      ) : null}
      {!compact && covers ? (
        <span className="tabular text-caption text-muted">
          {minutes !== null ? t("partyFor", { covers, minutes }) : t("party", { covers })}
        </span>
      ) : null}
    </button>
  );
}
