"use client";

import { TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { fieldError, FormLevelError } from "@/components/staff/query-state";
import { SCHEDULABLE_ROLES, useRoleLabel } from "@/components/staff/roles";
import { SelectField } from "@/components/staff/select-field";
import { addDays, fromZoned, toZoned, weekDays } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { useDeleteShift, useSaveShift, type Employee, type LaborSettings, type Shift } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

import { ConflictList } from "./conflicts";

export interface ShiftDraft {
  shift?: Shift;
  userId: number | null;
  date: string;
}

interface FormValues {
  userId: string;
  role: string;
  date: string;
  start: string;
  end: string;
  breakMinutes: string;
  notes: string;
}

function initialValues(draft: ShiftDraft, employees: readonly Employee[], timeZone: string): FormValues {
  if (draft.shift) {
    const s = draft.shift;
    const start = toZoned(s.starts_at, timeZone);
    return {
      userId: s.user_id == null ? "" : String(s.user_id),
      role: s.role,
      date: start.date,
      start: start.time,
      end: toZoned(s.ends_at, timeZone).time,
      breakMinutes: String(s.break_minutes),
      notes: s.notes,
    };
  }
  const person = employees.find((e) => e.user_id === draft.userId);
  return {
    userId: draft.userId == null ? "" : String(draft.userId),
    role:
      person?.roles.find((r) => (SCHEDULABLE_ROLES as readonly string[]).includes(r)) ?? person?.roles[0] ?? "server",
    date: draft.date,
    start: "16:00",
    end: "23:00",
    breakMinutes: "30",
    notes: "",
  };
}

/** Add or edit one shift (STF-03). An end time at or before the start means it ends after midnight. */
export function ShiftSheet({
  draft,
  onClose,
  weekStart,
  employees,
  settings,
}: {
  draft: ShiftDraft | null;
  onClose: () => void;
  weekStart: string;
  employees: readonly Employee[];
  settings: LaborSettings | undefined;
}) {
  const t = useTranslations("staffSchedule");
  const tc = useTranslations("common");
  return (
    <Sheet
      open={draft !== null}
      onOpenChange={(open) => !open && onClose()}
      title={draft?.shift ? t("editShift") : t("addShift")}
      description={t("shiftSheetHint")}
      closeLabel={tc("close")}
    >
      {draft ? (
        <ShiftForm
          key={draft.shift?.id ?? `${draft.userId}-${draft.date}`}
          draft={draft}
          onClose={onClose}
          weekStart={weekStart}
          employees={employees}
          settings={settings}
        />
      ) : null}
    </Sheet>
  );
}

function ShiftForm({
  draft,
  onClose,
  weekStart,
  employees,
  settings,
}: {
  draft: ShiftDraft;
  onClose: () => void;
  weekStart: string;
  employees: readonly Employee[];
  settings: LaborSettings | undefined;
}) {
  const t = useTranslations("staffSchedule");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const save = useSaveShift(location.id);
  const remove = useDeleteShift(location.id);
  const [values, setValues] = useState<FormValues>(() => initialValues(draft, employees, fmt.timeZone));
  const [localError, setLocalError] = useState<Partial<Record<keyof FormValues, string>>>({});
  const [confirmDelete, setConfirmDelete] = useState(false);

  const person = employees.find((e) => String(e.user_id) === values.userId);
  const roleOptions = (person ? person.roles : [...SCHEDULABLE_ROLES])
    .filter((r) => r !== "owner" && r !== "gm")
    .map((r) => ({ value: r, label: roleLabel(r) }));
  if (!roleOptions.some((o) => o.value === values.role))
    roleOptions.unshift({ value: values.role, label: roleLabel(values.role) });

  const set = (key: keyof FormValues) => (value: string) => setValues((v) => ({ ...v, [key]: value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const errors: Partial<Record<keyof FormValues, string>> = {};
    if (!values.start) errors.start = t("timeRequired");
    if (!values.end) errors.end = t("timeRequired");
    if (values.start && values.start === values.end) errors.end = t("endEqualsStart");
    const breakMinutes = Number(values.breakMinutes || "0");
    if (!Number.isInteger(breakMinutes) || breakMinutes < 0 || breakMinutes > 240)
      errors.breakMinutes = t("breakInvalid");
    setLocalError(errors);
    if (Object.keys(errors).length) return;
    const overnight = values.end <= values.start;
    const body = {
      user_id: values.userId ? Number(values.userId) : null,
      role: values.role,
      starts_at: fromZoned(values.date, values.start, fmt.timeZone),
      ends_at: fromZoned(overnight ? addDays(values.date, 1) : values.date, values.end, fmt.timeZone),
      break_minutes: breakMinutes,
      notes: values.notes,
    };
    save.mutate(
      { id: draft.shift?.id, body },
      {
        onSuccess: () => {
          toast({ tone: "success", title: draft.shift ? t("shiftUpdated") : t("shiftAdded") });
          onClose();
        },
      },
    );
  };

  const serverError = (field: string) => fieldError(save.error, field);
  const overnight = values.start && values.end && values.end <= values.start;

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      {draft.shift?.conflicts.length ? <ConflictList codes={draft.shift.conflicts} settings={settings} /> : null}
      <SelectField
        label={t("person")}
        value={values.userId}
        onChange={(e) => {
          const next = employees.find((p) => String(p.user_id) === e.target.value);
          setValues((v) => ({
            ...v,
            userId: e.target.value,
            role: next && !next.roles.includes(v.role) ? (next.roles[0] ?? v.role) : v.role,
          }));
        }}
        error={serverError("user_id")}
        options={[
          { value: "", label: t("openShift") },
          ...employees.map((e) => ({ value: String(e.user_id), label: e.name })),
        ]}
      />
      <SelectField
        label={t("role")}
        value={values.role}
        onChange={(e) => set("role")(e.target.value)}
        error={serverError("role")}
        options={roleOptions}
      />
      <SelectField
        label={t("day")}
        value={values.date}
        onChange={(e) => set("date")(e.target.value)}
        options={weekDays(weekStart).map((d) => ({ value: d, label: fmt.dayLong(d) }))}
      />
      <div className="grid grid-cols-2 gap-3">
        <Input
          label={t("start")}
          type="time"
          value={values.start}
          onChange={(e) => set("start")(e.target.value)}
          error={localError.start ?? serverError("starts_at")}
          required
        />
        <Input
          label={t("end")}
          type="time"
          value={values.end}
          onChange={(e) => set("end")(e.target.value)}
          error={localError.end ?? serverError("ends_at")}
          helper={overnight ? t("endsNextDay") : undefined}
          required
        />
      </div>
      <Input
        label={t("breakMinutes")}
        type="number"
        inputMode="numeric"
        min={0}
        max={240}
        step={5}
        value={values.breakMinutes}
        onChange={(e) => set("breakMinutes")(e.target.value)}
        error={localError.breakMinutes ?? serverError("break_minutes")}
        helper={t("breakHelp")}
      />
      <Input
        label={t("notes")}
        value={values.notes}
        maxLength={200}
        onChange={(e) => set("notes")(e.target.value)}
        error={serverError("notes")}
      />
      <FormLevelError
        error={save.error}
        shownFields={["user_id", "role", "starts_at", "ends_at", "break_minutes", "notes"]}
      />
      <div className="flex flex-wrap justify-between gap-2 pt-2">
        {draft.shift ? (
          <Button
            variant="ghost"
            className="text-danger"
            icon={<TrashIcon aria-hidden className="size-4" />}
            onClick={() => setConfirmDelete(true)}
          >
            {t("deleteShift")}
          </Button>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <Button variant="ghost" onClick={onClose}>
            {tc("cancel")}
          </Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            {draft.shift ? t("saveShift") : t("addShift")}
          </Button>
        </div>
      </div>
      {draft.shift ? (
        <ConfirmDialog
          open={confirmDelete}
          onOpenChange={setConfirmDelete}
          title={t("deleteTitle", {
            name: draft.shift.user_name || t("openShift"),
            when: `${fmt.dayShort(values.date)} ${fmt.timeRange(draft.shift.starts_at, draft.shift.ends_at)}`,
          })}
          body={draft.shift.status === "published" ? t("deleteBodyPublished") : t("deleteBody")}
          confirmLabel={t("deleteShift")}
          destructive
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() =>
            remove.mutate(draft.shift!.id, {
              onSuccess: () => {
                setConfirmDelete(false);
                toast({ tone: "success", title: t("shiftDeleted") });
                onClose();
              },
            })
          }
        />
      ) : null}
    </form>
  );
}
