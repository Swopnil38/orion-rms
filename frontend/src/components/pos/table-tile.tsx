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
const STATE_STYLE: Record<TableStateName, { border: string; fill: string; icon: Icon | null }> = {
  available: { fill: "bg-(--table-available)", border: "border-(color:--table-available-border)", icon: null },
  reserved: { fill: "bg-(--table-reserved)", border: "border-(color:--table-reserved-border)", icon: ClockIcon },
  seated: { fill: "bg-(--table-seated)", border: "border-(color:--table-seated-border)", icon: UsersIcon },
  ordered: { fill: "bg-(--table-ordered)", border: "border-(color:--table-ordered-border)", icon: ReceiptIcon },
  mains_out: { fill: "bg-(--table-served)", border: "border-(color:--table-served-border)", icon: ForkKnifeIcon },
  check_dropped: {
    fill: "bg-(--table-check)",
    border: "border-(color:--table-check-border)",
    icon: CurrencyDollarIcon,
  },
  paid: { fill: "bg-(--table-served)", border: "border-(color:--table-served-border)", icon: SealCheckIcon },
  needs_cleaning: { fill: "bg-(--table-dirty)", border: "border-(color:--table-dirty-border)", icon: BroomIcon },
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
  const { border, fill, icon: StateIcon } = STATE_STYLE[state];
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
        "flex min-h-14 flex-col items-center justify-center gap-1 border-2 p-1 text-(--table-fg) shadow-1",
        "focus-visible:outline-4 focus-visible:outline-offset-2 focus-visible:outline-focus",
        "transition-transform active:scale-95",
        fill,
        shape,
        border,
        compact ? "absolute" : "min-h-20 min-w-28 p-2",
      )}
    >
      <span className="tabular text-h2 leading-none font-bold">{table.table.name}</span>
      {!compact ? (
        <span className="flex items-center gap-1 text-caption font-medium opacity-80">
          {StateIcon ? <StateIcon aria-hidden weight="bold" className="size-4" /> : null}
          {t(`state.${state}`)}
        </span>
      ) : StateIcon ? (
        <StateIcon aria-hidden weight="bold" className="size-4" />
      ) : null}
      {!compact && covers ? (
        <span className="tabular text-caption opacity-80">
          {minutes !== null ? t("partyFor", { covers, minutes }) : t("party", { covers })}
        </span>
      ) : null}
    </button>
  );
}
