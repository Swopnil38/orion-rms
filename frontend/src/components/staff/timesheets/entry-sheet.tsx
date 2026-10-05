"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { fieldError, FormLevelError } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { SelectField } from "@/components/staff/select-field";
import { fromZoned, toZoned } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { useAddEntry, useEditEntry, type Employee, type TimeEntry } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

export type EntryTarget = { mode: "edit"; entry: TimeEntry } | { mode: "add"; day: string };

/**
 * Edit or add a time entry (STF-05). Every change needs a reason and lands in the audit log
 * with before and after values.
 */
export function EntrySheet({
  target,
  onClose,
  employees,
}: {
  target: EntryTarget | null;
  onClose: () => void;
  employees: readonly Employee[];
}) {
  const t = useTranslations("staffTimesheets");
  const tc = useTranslations("common");
  return (
    <Sheet
      open={target !== null}
      onOpenChange={(open) => !open && onClose()}
      title={target?.mode === "edit" ? t("editEntryTitle", { name: target.entry.user_name }) : t("addEntryTitle")}
      description={t("entrySheetHint")}
      closeLabel={tc("close")}
    >
      {target ? (
        <EntryForm
          key={target.mode === "edit" ? target.entry.id : target.day}
          target={target}
          onClose={onClose}
          employees={employees}
        />
      ) : null}
    </Sheet>
  );
}

function EntryForm({
  target,
  onClose,
  employees,
}: {
  target: EntryTarget;
  onClose: () => void;
  employees: readonly Employee[];
}) {
  const t = useTranslations("staffTimesheets");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const edit = useEditEntry(location.id);
  const add = useAddEntry(location.id);
  const mutation = target.mode === "edit" ? edit : add;
  const initial = (() => {
    if (target.mode === "edit") {
      const e = target.entry;
      const cin = toZoned(e.clock_in, fmt.timeZone);
      const cout = e.clock_out ? toZoned(e.clock_out, fmt.timeZone) : null;
      return {
        userId: String(e.user_id),
        role: e.role,
        inDate: cin.date,
        inTime: cin.time,
        outDate: cout?.date ?? cin.date,
        outTime: cout?.time ?? "",
      };
    }
    const first = employees[0];
    return {
      userId: first ? String(first.user_id) : "",
      role: first?.roles[0] ?? "",
      inDate: target.day,
      inTime: "16:00",
      outDate: target.day,
      outTime: "23:00",
    };
  })();
  const [v, setV] = useState({ ...initial, reason: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const person = employees.find((e) => String(e.user_id) === v.userId);
  const roles = person?.roles.filter((r) => r !== "owner") ?? [v.role];
  const set = (key: keyof typeof v) => (value: string) => setV((s) => ({ ...s, [key]: value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const e: Record<string, string> = {};
    if (!v.reason.trim()) e.reason = t("reasonRequired");
    if (!v.inTime) e.clock_in = t("timeRequired");
    if (target.mode === "add" && !v.outTime) e.clock_out = t("timeRequired");
    const clockIn = v.inTime ? fromZoned(v.inDate, v.inTime, fmt.timeZone) : "";
    const clockOut = v.outTime ? fromZoned(v.outDate, v.outTime, fmt.timeZone) : null;
    if (clockIn && clockOut && Date.parse(clockOut) <= Date.parse(clockIn)) e.clock_out = t("outBeforeIn");
    setErrors(e);
    if (Object.keys(e).length) return;
    const onSuccess = () => {
      toast({ tone: "success", title: target.mode === "edit" ? t("entryUpdated") : t("entryAdded") });
      onClose();
    };
    if (target.mode === "edit") {
      edit.mutate(
        {
          id: target.entry.id,
          body: { clock_in: clockIn, clock_out: clockOut, role: v.role, reason: v.reason.trim() },
        },
        { onSuccess },
      );
    } else {
      add.mutate(
        { user_id: Number(v.userId), role: v.role, clock_in: clockIn, clock_out: clockOut!, reason: v.reason.trim() },
        { onSuccess },
      );
    }
  };
  const err = (field: string) => errors[field] ?? fieldError(mutation.error, field);

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      {target.mode === "add" ? (
        <SelectField
          label={t("person")}
          value={v.userId}
          onChange={(e) => {
            const next = employees.find((p) => String(p.user_id) === e.target.value);
            setV((s) => ({ ...s, userId: e.target.value, role: next?.roles[0] ?? s.role }));
          }}
          options={employees.map((e) => ({ value: String(e.user_id), label: e.name }))}
          error={err("user_id")}
        />
      ) : null}
      <SelectField
        label={t("role")}
        value={v.role}
        onChange={(e) => set("role")(e.target.value)}
        options={roles.map((r) => ({ value: r, label: roleLabel(r) }))}
        error={err("role")}
      />
      <fieldset className="grid grid-cols-2 gap-3">
        <legend className="mb-1 text-label font-semibold">{t("clockIn")}</legend>
        <Input label={t("date")} type="date" value={v.inDate} onChange={(e) => set("inDate")(e.target.value)} />
        <Input
          label={t("time")}
          type="time"
          value={v.inTime}
          onChange={(e) => set("inTime")(e.target.value)}
          error={err("clock_in")}
        />
      </fieldset>
      <fieldset className="grid grid-cols-2 gap-3">
        <legend className="mb-1 text-label font-semibold">{t("clockOut")}</legend>
        <Input label={t("date")} type="date" value={v.outDate} onChange={(e) => set("outDate")(e.target.value)} />
        <Input
          label={t("time")}
          type="time"
          value={v.outTime}
          onChange={(e) => set("outTime")(e.target.value)}
          error={err("clock_out")}
          helper={target.mode === "edit" ? t("clockOutHelp") : undefined}
        />
      </fieldset>
      <Input
        label={t("reason")}
        value={v.reason}
        onChange={(e) => set("reason")(e.target.value)}
        maxLength={200}
        helper={t("reasonHelp")}
        error={err("reason")}
        required
      />
      <FormLevelError error={mutation.error} shownFields={["user_id", "role", "clock_in", "clock_out", "reason"]} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={mutation.isPending}>
          {target.mode === "edit" ? t("saveEntry") : t("addEntry")}
        </Button>
      </div>
    </form>
  );
}
