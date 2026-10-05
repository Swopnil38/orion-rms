import {
  BroomIcon,
  CheckCircleIcon,
  ClockIcon,
  ForkKnifeIcon,
  MoneyIcon,
  ReceiptIcon,
  UsersIcon,
  type Icon,
} from "@phosphor-icons/react";
import type { CSSProperties } from "react";

import type { TableStateKey } from "@/lib/api/floor";

/** Design System §2.3 table-state tokens: fill, border and icon (never colour alone). */
const STYLES: Record<TableStateKey, { token: string; icon: Icon | null }> = {
  available: { token: "available", icon: null },
  reserved: { token: "reserved", icon: ClockIcon },
  seated: { token: "seated", icon: UsersIcon },
  ordered: { token: "ordered", icon: ReceiptIcon },
  mains_out: { token: "served", icon: ForkKnifeIcon },
  check_dropped: { token: "check", icon: MoneyIcon },
  paid: { token: "served", icon: CheckCircleIcon },
  needs_cleaning: { token: "dirty", icon: BroomIcon },
};

export function tableStateStyle(state: TableStateKey): CSSProperties {
  const { token } = STYLES[state];
  return {
    backgroundColor: `var(--table-${token})`,
    borderColor: `var(--table-${token}-border)`,
    color: "var(--table-fg)",
  };
}

export function tableStateIcon(state: TableStateKey): Icon | null {
  return STYLES[state].icon;
}

/** States where a party is at the table. */
export function isOccupied(state: TableStateKey): boolean {
  return state !== "available" && state !== "reserved" && state !== "needs_cleaning";
}
