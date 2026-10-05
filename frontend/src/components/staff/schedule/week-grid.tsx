"use client";

import { PlusIcon, UserCircleDashedIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type DragEvent } from "react";

import { useRoleLabel } from "@/components/staff/roles";
import { weekDays } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import type { LaborSettings, Shift } from "@/lib/api/staff";
import { cn } from "@/lib/cn";

import type { WeekGrid as Grid } from "../week-grid-layout";
import { ConflictBadge, useConflictText } from "./conflicts";

const DRAG_TYPE = "application/x-orion-shift";

/**
 * Person × day schedule grid (STF-03, J-08). Every shift is a button that opens the editor;
 * every cell has an add button; shifts can be dragged to another person or day on Desk, with
 * the editor as the keyboard equivalent.
 */
export function WeekGrid({
  grid,
  weekStart,
  settings,
  editable,
  onAdd,
  onEdit,
  onMove,
}: {
  grid: Grid<Shift>;
  weekStart: string;
  settings: LaborSettings | undefined;
  editable: boolean;
  onAdd: (userId: number | null, date: string) => void;
  onEdit: (shift: Shift) => void;
  onMove: (shiftId: string, userId: number | null, date: string) => void;
}) {
  const t = useTranslations("staffSchedule");
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const days = weekDays(weekStart);
  const [dropTarget, setDropTarget] = useState<string | null>(null);

  const allowDrop = (key: string) => (event: DragEvent) => {
    if (!editable || !event.dataTransfer.types.includes(DRAG_TYPE)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    setDropTarget(key);
  };
  const drop = (userId: number | null, date: string) => (event: DragEvent) => {
    const id = event.dataTransfer.getData(DRAG_TYPE);
    setDropTarget(null);
    if (!id) return;
    event.preventDefault();
    onMove(id, userId, date);
  };

  return (
    <div className="w-full overflow-x-auto rounded-lg border border-border bg-surface shadow-1">
      <table className="w-full min-w-240 table-fixed border-collapse text-body">
        <caption className="sr-only">{t("gridCaption", { week: fmt.date(weekStart) })}</caption>
        <thead className="bg-surface-sunken/70">
          <tr>
            <th
              scope="col"
              className="sticky left-0 z-10 w-48 bg-surface-sunken px-4 py-3 text-left text-caption font-semibold tracking-wider text-muted uppercase"
            >
              {t("person")}
            </th>
            {days.map((d, i) => (
              <th key={d} scope="col" className="px-2 py-3 text-left text-label font-medium text-muted">
                <span className="block text-text">{fmt.dayShort(d)}</span>
                <span className="tabular block text-caption">
                  {t("hoursShort", { hours: fmt.hours(grid.dayMinutes[i]) })}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {grid.rows.map((row) => {
            const open = row.userId === null;
            return (
              <tr key={row.key} className={cn("border-t border-border align-top", open && "bg-info-bg/40")}>
                <th scope="row" className="sticky left-0 z-10 bg-surface px-4 py-3 text-left font-normal">
                  <span className="flex items-center gap-2 font-semibold">
                    {open ? <UserCircleDashedIcon aria-hidden className="size-5 shrink-0 text-muted" /> : null}
                    <span className="truncate">{open ? t("openShifts") : row.name}</span>
                  </span>
                  <span className="block truncate text-caption text-muted">
                    {open ? t("openShiftsHint") : row.roles.map(roleLabel).join(", ")}
                  </span>
                  <span className="tabular block text-caption text-muted">
                    {t("hoursShort", { hours: fmt.hours(row.minutes) })}
                  </span>
                </th>
                {row.cells.map((cell, i) => {
                  const key = `${row.key}-${i}`;
                  const date = days[i];
                  return (
                    <td
                      key={key}
                      className={cn(
                        "group px-1 py-1",
                        dropTarget === key && "bg-surface-sunken outline-2 -outline-offset-2 outline-focus",
                      )}
                      onDragOver={allowDrop(key)}
                      onDragLeave={() => setDropTarget((k) => (k === key ? null : k))}
                      onDrop={drop(row.userId, date)}
                    >
                      <div className="flex min-h-16 flex-col gap-1">
                        {cell.map((shift) => (
                          <ShiftBlock
                            key={shift.id}
                            shift={shift}
                            settings={settings}
                            editable={editable}
                            onEdit={() => onEdit(shift)}
                            label={t("shiftLabel", {
                              name: open ? t("openShift") : row.name,
                              day: fmt.dayLong(date),
                              time: fmt.timeRange(shift.starts_at, shift.ends_at),
                              role: roleLabel(shift.role),
                            })}
                            roleText={roleLabel(shift.role)}
                          />
                        ))}
                        {editable ? (
                          <button
                            type="button"
                            onClick={() => onAdd(row.userId, date)}
                            aria-label={t("addShiftFor", {
                              name: open ? t("openShift") : row.name,
                              day: fmt.dayLong(date),
                            })}
                            className={cn(
                              "flex h-7 items-center justify-center rounded-md border border-dashed border-border-strong text-muted",
                              cell.length > 0 ? "opacity-0" : "opacity-50",
                              "group-hover:opacity-100 hover:bg-surface-sunken focus-visible:opacity-100",
                              "focus-visible:outline-2 focus-visible:outline-focus",
                            )}
                          >
                            <PlusIcon aria-hidden className="size-4" />
                          </button>
                        ) : null}
                      </div>
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ShiftBlock({
  shift,
  settings,
  editable,
  onEdit,
  label,
  roleText,
}: {
  shift: Shift;
  settings: LaborSettings | undefined;
  editable: boolean;
  onEdit: () => void;
  label: string;
  roleText: string;
}) {
  const t = useTranslations("staffSchedule");
  const fmt = useLocationFormat();
  const text = useConflictText(settings);
  const draft = shift.status === "draft";
  const conflicts = shift.conflicts;
  const describe = [draft ? t("draft") : null, ...conflicts.map((c) => `${text(c).label}: ${text(c).explanation}`)]
    .filter(Boolean)
    .join(". ");
  return (
    <button
      type="button"
      draggable={editable}
      onDragStart={(e) => {
        e.dataTransfer.setData(DRAG_TYPE, shift.id);
        e.dataTransfer.effectAllowed = "move";
      }}
      onClick={onEdit}
      disabled={!editable}
      aria-label={describe ? `${label}. ${describe}` : label}
      data-shift-id={shift.id}
      className={cn(
        "flex w-full flex-col items-start gap-0.5 rounded-md border border-l-4 bg-info-bg px-2 py-1.5 text-left text-caption text-text",
        "hover:shadow-1 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus disabled:cursor-default",
        draft ? "border-dashed border-border-strong bg-surface" : "border-info/30 border-l-info",
        conflicts.length > 0 && "border-l-warning",
        editable && "cursor-grab active:cursor-grabbing",
      )}
    >
      <span className="tabular font-semibold">{fmt.timeRange(shift.starts_at, shift.ends_at)}</span>
      <span className="w-full truncate text-muted">
        {roleText}
        {shift.notes ? ` · ${shift.notes}` : ""}
      </span>
      {draft ? <span className="font-medium text-muted">{t("draft")}</span> : null}
      <ConflictBadge codes={conflicts} settings={settings} />
    </button>
  );
}
