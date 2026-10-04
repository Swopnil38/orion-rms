"use client";

import { WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useCallback } from "react";

import { Badge } from "@/components/ui/badge";
import type { LaborSettings } from "@/lib/api/staff";

export const CONFLICT_CODES = ["unavailable", "time_off", "overlap", "rest", "overtime", "certification"] as const;

/** Short label and a one-line explanation for each conflict code the schedule API returns. */
export function useConflictText(settings: LaborSettings | undefined) {
  const t = useTranslations("staffSchedule");
  const rest = settings ? Number(settings.min_rest_hours) : 10;
  const overtime = settings ? Number(settings.weekly_overtime_hours) : 40;
  return useCallback(
    (code: string): { label: string; explanation: string } => {
      switch (code) {
        case "unavailable":
        case "time_off":
        case "overlap":
        case "certification":
          return { label: t(`conflict_${code}`), explanation: t(`conflict_${code}_why`) };
        case "rest":
          return { label: t("conflict_rest"), explanation: t("conflict_rest_why", { hours: rest }) };
        case "overtime":
          return { label: t("conflict_overtime"), explanation: t("conflict_overtime_why", { hours: overtime }) };
        default:
          return { label: code, explanation: code };
      }
    },
    [t, rest, overtime],
  );
}

/** Warning chip that always says what is wrong, never colour alone (Design System §4.7). */
export function ConflictBadge({ codes, settings }: { codes: readonly string[]; settings: LaborSettings | undefined }) {
  const text = useConflictText(settings);
  const t = useTranslations("staffSchedule");
  if (codes.length === 0) return null;
  const labels = codes.map((c) => text(c).label);
  return (
    <Badge
      tone="warning"
      icon={<WarningIcon aria-hidden weight="bold" className="size-3.5" />}
      title={codes.map((c) => text(c).explanation).join(" ")}
      className="max-w-full"
    >
      <span className="truncate">{codes.length === 1 ? labels[0] : t("conflictCount", { count: codes.length })}</span>
    </Badge>
  );
}

/** Full list of a shift's conflicts with explanations (sheet and summary panel). */
export function ConflictList({ codes, settings }: { codes: readonly string[]; settings: LaborSettings | undefined }) {
  const text = useConflictText(settings);
  if (codes.length === 0) return null;
  return (
    <ul className="flex flex-col gap-2">
      {codes.map((code) => {
        const { label, explanation } = text(code);
        return (
          <li key={code} className="flex gap-2 rounded-sm bg-warning-bg p-3 text-label text-warning">
            <WarningIcon aria-hidden weight="bold" className="mt-0.5 size-4 shrink-0" />
            <span>
              <strong className="font-semibold">{label}.</strong> {explanation}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
