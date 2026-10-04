"use client";

import { createElement } from "react";

import type { TableStateKey } from "@/lib/api/floor";

import { tableStateIcon } from "./table-state";

/** The icon for a table state (none for Available). Decorative: the state name is always shown. */
export function StateIcon({ state, className }: { state: TableStateKey; className?: string }) {
  const icon = tableStateIcon(state);
  return icon ? createElement(icon, { "aria-hidden": true, weight: "bold", className }) : null;
}
