"use client";

import { PencilSimpleIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { fieldError, FormLevelError, QueryState } from "@/components/staff/query-state";
import { SCHEDULABLE_ROLES, useRoleLabel } from "@/components/staff/roles";
import { SelectField } from "@/components/staff/select-field";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { useDeleteTemplate, useSaveTemplate, useTemplates, type ShiftTemplate } from "@/lib/api/staff";
import { useSurface } from "@/lib/surface";

const EMPTY = { name: "", role: "server", weekday: "0", start: "16:00", end: "23:00", breakMinutes: "30" };

/** Shift templates (STF-03): recurring open shifts that "Apply templates" drops into a week. */
export function TemplatesSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useTranslations("staffSchedule");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const roleLabel = useRoleLabel();
  const templates = useTemplates(location.id, open);
  const save = useSaveTemplate(location.id);
  const remove = useDeleteTemplate(location.id);
  const [editing, setEditing] = useState<string | null>(null);
  const [values, setValues] = useState(EMPTY);

  const edit = (tpl: ShiftTemplate) => {
    setEditing(tpl.id);
    setValues({
      name: tpl.name,
      role: tpl.role,
      weekday: String(tpl.weekday),
      start: tpl.start_time.slice(0, 5),
      end: tpl.end_time.slice(0, 5),
      breakMinutes: String(tpl.break_minutes),
    });
  };
  const reset = () => {
    setEditing(null);
    setValues(EMPTY);
    save.reset();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      {
        id: editing ?? undefined,
        body: {
          name: values.name.trim(),
          role: values.role,
          weekday: Number(values.weekday),
          start_time: values.start,
          end_time: values.end,
          break_minutes: Number(values.breakMinutes || "0"),
        },
      },
      {
        onSuccess: () => {
          toast({ tone: "success", title: editing ? t("templateUpdated") : t("templateAdded") });
          reset();
        },
      },
    );
  };
  const set = (key: keyof typeof EMPTY) => (value: string) => setValues((v) => ({ ...v, [key]: value }));

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={t("templates")}
      description={t("templatesHint")}
      closeLabel={tc("close")}
    >
      <div className="flex flex-col gap-6">
        <QueryState query={templates} rows={3}>
          {(rows) =>
            rows.length === 0 ? (
              <p className="text-body text-muted">{t("noTemplates")}</p>
            ) : (
              <ul className="flex flex-col gap-2" aria-label={t("templates")}>
                {rows.map((tpl) => (
                  <li key={tpl.id} className="flex items-center gap-2 rounded-sm border border-border p-3">
                    <div className="flex flex-1 flex-col">
                      <span className="font-semibold">{tpl.name}</span>
                      <span className="text-caption text-muted">
                        {t("templateLine", {
                          day: fmt.weekday(tpl.weekday),
                          start: tpl.start_time.slice(0, 5),
                          end: tpl.end_time.slice(0, 5),
                          role: roleLabel(tpl.role),
                        })}
                      </span>
                    </div>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("editTemplate", { name: tpl.name })}
                      icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                      onClick={() => edit(tpl)}
                    />
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("deleteTemplate", { name: tpl.name })}
                      icon={<TrashIcon aria-hidden className="size-4 text-danger" />}
                      loading={remove.isPending && remove.variables === tpl.id}
                      onClick={() => remove.mutate(tpl.id)}
                    />
                  </li>
                ))}
              </ul>
            )
          }
        </QueryState>
        <form onSubmit={submit} className="flex flex-col gap-3 border-t border-border pt-4" noValidate>
          <h3 className="text-body font-semibold">{editing ? t("editTemplateTitle") : t("newTemplate")}</h3>
          <Input
            label={t("templateName")}
            value={values.name}
            onChange={(e) => set("name")(e.target.value)}
            error={fieldError(save.error, "name")}
            maxLength={60}
            required
          />
          <div className="grid grid-cols-2 gap-3">
            <SelectField
              label={t("role")}
              value={values.role}
              onChange={(e) => set("role")(e.target.value)}
              options={SCHEDULABLE_ROLES.map((r) => ({ value: r, label: roleLabel(r) }))}
            />
            <SelectField
              label={t("weekday")}
              value={values.weekday}
              onChange={(e) => set("weekday")(e.target.value)}
              options={Array.from({ length: 7 }, (_, i) => ({ value: String(i), label: fmt.weekday(i) }))}
            />
            <Input label={t("start")} type="time" value={values.start} onChange={(e) => set("start")(e.target.value)} />
            <Input label={t("end")} type="time" value={values.end} onChange={(e) => set("end")(e.target.value)} />
          </div>
          <Input
            label={t("breakMinutes")}
            type="number"
            min={0}
            value={values.breakMinutes}
            onChange={(e) => set("breakMinutes")(e.target.value)}
            error={fieldError(save.error, "break_minutes")}
          />
          <FormLevelError error={save.error ?? remove.error} shownFields={["name", "break_minutes"]} />
          <div className="flex justify-end gap-2">
            {editing ? (
              <Button variant="ghost" onClick={reset}>
                {tc("cancel")}
              </Button>
            ) : null}
            <Button type="submit" variant="primary" loading={save.isPending} disabled={!values.name.trim()}>
              {editing ? t("saveTemplate") : t("addTemplate")}
            </Button>
          </div>
        </form>
      </div>
    </Sheet>
  );
}
