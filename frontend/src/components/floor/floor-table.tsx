"use client";

import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import type { TableRow, TableStateKey } from "@/lib/api/floor";
import { cn } from "@/lib/cn";

import { boxOf, percentBox } from "./layout";
import { StateIcon } from "./state-icon";
import { tableStateStyle } from "./table-state";

const SHAPE_CLASS: Record<string, string> = {
  round: "rounded-full",
  bar: "rounded-full",
  booth: "rounded-lg",
  rect: "rounded-md",
  square: "rounded-md",
};

export interface FloorTableProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  table: TableRow;
  plan: { width: number; height: number };
  /** Live state; the editor leaves it out and draws tables neutral. */
  state?: TableStateKey;
  selected?: boolean;
  /** Small text under the table name (party size, timer). */
  detail?: ReactNode;
}

/**
 * Design System §4.8 FloorTable: shape drawn to scale on the plan, name centred and bold, state
 * fill plus icon, details beneath; selected = 3 px focus ring. Positioned in plan percentages.
 */
export const FloorTable = forwardRef<HTMLButtonElement, FloorTableProps>(function FloorTable(
  { table, plan, state, selected = false, detail, className, style, ...props },
  ref,
) {
  const rotation = table.rotation ?? 0;
  return (
    <button
      ref={ref}
      type="button"
      className={cn(
        "absolute flex flex-col items-center justify-center overflow-hidden border-2 p-1 text-center leading-none",
        "touch-none select-none focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-focus",
        "aria-disabled:cursor-not-allowed",
        SHAPE_CLASS[table.shape ?? "square"],
        !state && "border-border-strong bg-surface-sunken text-text",
        selected && "outline-3 outline-offset-2 outline-focus",
        className,
      )}
      style={{
        ...percentBox(boxOf(table), plan),
        ...(state ? tableStateStyle(state) : {}),
        ...(rotation ? { transform: `rotate(${rotation}deg)` } : {}),
        ...style,
      }}
      {...props}
    >
      <span className="flex items-center gap-1 text-h3 font-bold">
        {state ? <StateIcon state={state} className="size-4 shrink-0" /> : null}
        {table.name}
      </span>
      {detail ? <span className="tabular mt-1 truncate text-caption font-semibold">{detail}</span> : null}
    </button>
  );
});
