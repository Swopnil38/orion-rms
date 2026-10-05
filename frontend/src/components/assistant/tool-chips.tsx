"use client";

import { DatabaseIcon, WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import type { ToolCall } from "@/lib/api/assistant";

const KNOWN = new Set([
  "sales_summary",
  "top_items",
  "waste_report",
  "labor_summary",
  "stock_levels",
  "reservations_for",
  "recommendations_open",
  "shifts_for",
  "draft_purchase_order",
  "draft_shift_change",
]);

/** The date range a lookup covered, when the model asked for one. */
export function rangeOf(input: unknown): string {
  if (typeof input !== "object" || input === null) return "";
  const { start, end } = input as { start?: unknown; end?: unknown };
  if (typeof start !== "string" || !start) return "";
  return typeof end === "string" && end && end !== start ? `${start} – ${end}` : start;
}

/** Chips showing which data the assistant read to answer (AI-ASSIST-01: visible tool calls). */
export function ToolChips({ calls }: { calls: readonly ToolCall[] }) {
  const t = useTranslations("assistant");
  if (calls.length === 0) return null;
  return (
    <ul aria-label={t("dataRead")} className="flex flex-wrap gap-2">
      {calls.map((call) => {
        const label = KNOWN.has(call.name) ? t(`tools.${call.name}`) : call.name.replaceAll("_", " ");
        const range = rangeOf(call.input);
        return (
          <li key={call.id}>
            <Badge
              tone={call.error ? "danger" : "ai"}
              icon={
                call.error ? (
                  <WarningIcon aria-hidden className="size-3.5" />
                ) : (
                  <DatabaseIcon aria-hidden className="size-3.5" />
                )
              }
            >
              {call.error ? t("toolFailed", { name: label }) : t("toolRead", { name: label })}
              {range ? ` · ${range}` : ""}
            </Badge>
          </li>
        );
      })}
    </ul>
  );
}
