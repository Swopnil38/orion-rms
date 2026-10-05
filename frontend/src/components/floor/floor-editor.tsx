"use client";

import {
  ArrowCounterClockwiseIcon,
  FloppyDiskIcon,
  PencilIcon,
  PlusIcon,
  SquaresFourIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Spinner } from "@/components/ui/spinner";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import {
  useArchiveFloorPlan,
  useFloor,
  useSaveFloorPlan,
  useSaveLayout,
  type Floor,
  type FloorPlan,
  type TableRow,
} from "@/lib/api/floor";
import { useCan, useSurface } from "@/lib/surface";

import { CheckboxField, SelectField } from "./fields";
import { FloorTable } from "./floor-table";
import {
  GRID,
  boxOf,
  freeSpot,
  keyDelta,
  layoutProblems,
  moveBy,
  nextTableName,
  planBounds,
  snap,
  toLayoutWrite,
} from "./layout";
import { SectionsCard } from "./sections-card";

const SHAPES = ["square", "round", "rect", "booth", "bar"] as const;
const ZONES = ["indoor", "patio", "bar"] as const;
const EDITOR_MIN = { width: 1200, height: 720 };

function tablesOf(floor: Floor, planId: string): TableRow[] {
  return floor.tables.filter((row) => row.table.floor_plan_id === planId).map((row) => row.table);
}

let newKey = 0;

/** FOH-01 floor plan editor: plans, sections, and tables dragged on a grid (or moved by keyboard). */
export function FloorEditor() {
  const t = useTranslations("fohEditor");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const canEdit = useCan("floor.edit_plan");
  const floor = useFloor(location.id);
  const savePlan = useSaveFloorPlan(location.id);
  const archivePlan = useArchiveFloorPlan(location.id);
  const saveLayout = useSaveLayout(location.id);

  const [planChoice, setPlanChoice] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ planId: string; tables: TableRow[] } | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [planDialog, setPlanDialog] = useState<{ plan: FloorPlan | null; name: string } | null>(null);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const canvas = useRef<HTMLDivElement>(null);
  const drag = useRef<{ key: string; startX: number; startY: number; x: number; y: number; scale: number } | null>(
    null,
  );

  const plans = floor.data?.plans ?? [];
  const planId = planChoice && plans.some((p) => p.id === planChoice) ? planChoice : (plans[0]?.id ?? null);
  const plan = plans.find((p) => p.id === planId) ?? null;
  const serverTables = floor.data && planId ? tablesOf(floor.data, planId) : [];
  const tables = draft && draft.planId === planId ? draft.tables : serverTables;
  const dirty = draft !== null && draft.planId === planId;
  const bounds = (() => {
    const b = planBounds(tables);
    return { width: Math.max(b.width, EDITOR_MIN.width), height: Math.max(b.height, EDITOR_MIN.height) };
  })();
  const selected = tables.find((tbl) => tbl.id === selectedKey) ?? null;
  const problems = layoutProblems(tables);

  const update = (next: TableRow[]) => planId && setDraft({ planId, tables: next });
  const updateTable = (key: string, change: (table: TableRow) => TableRow) =>
    update(tables.map((tbl) => (tbl.id === key ? change(tbl) : tbl)));

  const addTable = () => {
    if (!planId) return;
    const key = `new-${++newKey}`;
    const spot = freeSpot(tables);
    const table: TableRow = {
      id: key,
      floor_plan_id: planId,
      section_id: null,
      name: nextTableName(tables),
      shape: "square",
      zone: "indoor",
      seats_min: 1,
      seats_max: 4,
      x: spot.x,
      y: spot.y,
      width: 80,
      height: 80,
      rotation: 0,
      combinable: true,
      reservable: true,
    };
    update([...tables, table]);
    setSelectedKey(key);
  };

  const onPointerDown = (event: PointerEvent<HTMLButtonElement>, table: TableRow) => {
    if (!canEdit || !canvas.current) return;
    const rect = canvas.current.getBoundingClientRect();
    const box = boxOf(table);
    drag.current = {
      key: table.id ?? "",
      startX: event.clientX,
      startY: event.clientY,
      x: box.x,
      y: box.y,
      scale: bounds.width / rect.width,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
    setSelectedKey(table.id ?? null);
  };

  const onPointerMove = (event: PointerEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (!d) return;
    const dx = (event.clientX - d.startX) * d.scale;
    const dy = (event.clientY - d.startY) * d.scale;
    if (Math.abs(dx) < GRID / 2 && Math.abs(dy) < GRID / 2) return;
    updateTable(d.key, (tbl) => moveBy({ ...tbl, x: d.x, y: d.y }, snap(dx), snap(dy)));
  };

  const onPointerUp = () => {
    drag.current = null;
  };

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, table: TableRow) => {
    if (!canEdit) return;
    const delta = keyDelta(event.key, event.shiftKey);
    if (!delta) return;
    event.preventDefault();
    updateTable(table.id ?? "", (tbl) => moveBy(tbl, delta[0], delta[1]));
  };

  const save = () => {
    if (!planId) return;
    saveLayout.mutate(
      { planId, tables: toLayoutWrite(tables, new Set(floor.data?.sections.map((x) => x.id))) },
      {
        onSuccess: () => {
          setDraft(null);
          setSelectedKey(null);
          toast({ tone: "success", title: t("savedToast", { plan: plan?.name ?? "" }) });
        },
      },
    );
  };

  const layoutFields = saveLayout.error instanceof ApiError ? Object.values(saveLayout.error.fields).flat() : [];

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        action={
          canEdit ? (
            <Button
              variant="primary"
              icon={<FloppyDiskIcon aria-hidden className="size-5" />}
              disabled={!dirty || problems.length > 0}
              loading={saveLayout.isPending}
              onClick={save}
            >
              {t("save")}
            </Button>
          ) : undefined
        }
      />

      {floor.isPending ? (
        <div className="flex justify-center p-10">
          <Spinner label={tc("loading")} />
        </div>
      ) : floor.isError ? (
        <FormError error={floor.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      ) : (
        <div className="flex flex-col gap-6">
          <Card className="flex flex-wrap items-end gap-3 p-4">
            {plans.length ? (
              <SelectField
                label={t("plan")}
                value={planId ?? ""}
                disabled={dirty}
                helper={dirty ? t("saveBeforeSwitching") : undefined}
                onChange={(e) => {
                  setPlanChoice(e.target.value);
                  setSelectedKey(null);
                }}
                className="w-64"
              >
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </SelectField>
            ) : null}
            {canEdit ? (
              <div className="flex flex-wrap gap-2">
                <Button
                  icon={<PlusIcon aria-hidden className="size-4" />}
                  onClick={() => setPlanDialog({ plan: null, name: "" })}
                >
                  {t("newPlan")}
                </Button>
                {plan ? (
                  <>
                    <Button
                      icon={<PencilIcon aria-hidden className="size-4" />}
                      onClick={() => setPlanDialog({ plan, name: plan.name })}
                    >
                      {t("renamePlan")}
                    </Button>
                    <Button
                      variant="ghost"
                      icon={<TrashIcon aria-hidden className="size-4" />}
                      onClick={() => setArchiveOpen(true)}
                    >
                      {t("archivePlan")}
                    </Button>
                  </>
                ) : null}
              </div>
            ) : null}
          </Card>

          {!plan ? (
            <EmptyState
              icon={<SquaresFourIcon className="size-10" />}
              title={t("noPlansTitle")}
              body={t("noPlansBody")}
              action={
                canEdit ? (
                  <Button variant="primary" onClick={() => setPlanDialog({ plan: null, name: "" })}>
                    {t("newPlan")}
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="grid gap-6 xl:grid-cols-12">
              <Card className="flex flex-col gap-4 p-4 xl:col-span-8">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p id="floor-editor-help" className="text-label text-muted">
                    {t("canvasHelp")}
                  </p>
                  {canEdit ? (
                    <div className="flex gap-2">
                      {dirty ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<ArrowCounterClockwiseIcon aria-hidden className="size-4" />}
                          onClick={() => {
                            setDraft(null);
                            setSelectedKey(null);
                            saveLayout.reset();
                          }}
                        >
                          {t("discard")}
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant="primary"
                        icon={<PlusIcon aria-hidden className="size-4" />}
                        onClick={addTable}
                      >
                        {t("addTable")}
                      </Button>
                    </div>
                  ) : null}
                </div>
                {saveLayout.error ? (
                  <FormError
                    error={saveLayout.error}
                    fallback={tc("errorGeneric")}
                    referenceLabel={(id) => tc("reference", { id })}
                  />
                ) : null}
                {layoutFields.length || problems.length ? (
                  <ul className="flex flex-col gap-1 text-label text-danger" role="alert">
                    {layoutFields.map((message) => (
                      <li key={message}>{message}</li>
                    ))}
                    {problems.map((p) => {
                      const name = tables.find((tbl) => tbl.id === p.tableKey)?.name ?? "";
                      return <li key={`${p.tableKey}-${p.problem}`}>{t(`problem.${p.problem}`, { name })}</li>;
                    })}
                  </ul>
                ) : null}
                <div
                  ref={canvas}
                  role="group"
                  aria-label={t("canvasLabel", { plan: plan.name })}
                  aria-describedby="floor-editor-help"
                  className="relative w-full overflow-hidden rounded-lg border border-border bg-surface-sunken"
                  style={{
                    aspectRatio: `${bounds.width} / ${bounds.height}`,
                    backgroundImage:
                      "linear-gradient(to right, var(--border) 1px, transparent 1px), linear-gradient(to bottom, var(--border) 1px, transparent 1px)",
                    backgroundSize: `${((GRID * 4) / bounds.width) * 100}% ${((GRID * 4) / bounds.height) * 100}%`,
                  }}
                >
                  {tables.map((table) => (
                    <FloorTable
                      key={table.id}
                      table={table}
                      plan={bounds}
                      selected={table.id === selectedKey}
                      detail={t("seatsRange", { min: table.seats_min ?? 1, max: table.seats_max ?? 4 })}
                      aria-label={t("tableLabel", {
                        name: table.name,
                        seats: table.seats_max ?? 4,
                        x: table.x ?? 0,
                        y: table.y ?? 0,
                      })}
                      aria-pressed={table.id === selectedKey}
                      className={canEdit ? "cursor-grab active:cursor-grabbing" : undefined}
                      onClick={() => setSelectedKey(table.id ?? null)}
                      onKeyDown={(e) => onKeyDown(e, table)}
                      onPointerDown={(e) => onPointerDown(e, table)}
                      onPointerMove={onPointerMove}
                      onPointerUp={onPointerUp}
                      onPointerCancel={onPointerUp}
                    />
                  ))}
                </div>
                {tables.length === 0 ? <p className="text-muted">{t("noTables")}</p> : null}
              </Card>

              <div className="flex flex-col gap-6 xl:col-span-4">
                <Card className="p-4">
                  <CardHeader title={selected ? t("tableTitle", { name: selected.name }) : t("inspector")} />
                  {selected ? (
                    <TableInspector
                      key={selected.id}
                      table={selected}
                      sections={floor.data.sections}
                      disabled={!canEdit}
                      onChange={(change) => updateTable(selected.id ?? "", (tbl) => ({ ...tbl, ...change }))}
                      onRemove={() => {
                        update(tables.filter((tbl) => tbl.id !== selected.id));
                        setSelectedKey(null);
                      }}
                    />
                  ) : (
                    <p className="text-muted">{t("selectTable")}</p>
                  )}
                </Card>
                <SectionsCard sections={floor.data.sections} canEdit={canEdit} />
              </div>
            </div>
          )}
        </div>
      )}

      <Dialog
        open={planDialog !== null}
        onOpenChange={(open) => !open && setPlanDialog(null)}
        title={planDialog?.plan ? t("renamePlan") : t("newPlan")}
        closeLabel={tc("close")}
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!planDialog?.name.trim()) return;
            savePlan.mutate(
              {
                id: planDialog.plan?.id,
                name: planDialog.name.trim(),
                sortOrder: planDialog.plan?.sort_order ?? plans.length,
              },
              {
                onSuccess: (saved) => {
                  setPlanDialog(null);
                  setPlanChoice(saved.id);
                },
              },
            );
          }}
        >
          <FormError
            error={savePlan.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
          <Input
            label={t("planName")}
            value={planDialog?.name ?? ""}
            onChange={(e) => setPlanDialog((d) => (d ? { ...d, name: e.target.value } : d))}
            maxLength={80}
            required
            placeholder={t("planNamePlaceholder")}
          />
          <div className="flex justify-end gap-2">
            <Button onClick={() => setPlanDialog(null)}>{tc("cancel")}</Button>
            <Button type="submit" variant="primary" loading={savePlan.isPending} disabled={!planDialog?.name.trim()}>
              {t("savePlan")}
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={archiveOpen}
        onOpenChange={setArchiveOpen}
        title={t("archiveTitle", { plan: plan?.name ?? "" })}
        description={t("archiveBody")}
        closeLabel={tc("close")}
        footer={
          <>
            <Button onClick={() => setArchiveOpen(false)}>{tc("cancel")}</Button>
            <Button
              variant="danger"
              loading={archivePlan.isPending}
              onClick={() =>
                plan &&
                archivePlan.mutate(plan.id, {
                  onSuccess: () => {
                    setArchiveOpen(false);
                    setPlanChoice(null);
                    setDraft(null);
                  },
                  onError: (error) => toast({ tone: "error", title: error.message }),
                })
              }
            >
              {t("archivePlan")}
            </Button>
          </>
        }
      />
    </>
  );
}

function TableInspector({
  table,
  sections,
  disabled,
  onChange,
  onRemove,
}: {
  table: TableRow;
  sections: Floor["sections"];
  disabled: boolean;
  onChange: (change: Partial<TableRow>) => void;
  onRemove: () => void;
}) {
  const t = useTranslations("fohEditor");
  const num = (value: string, fallback: number) =>
    value === "" || Number.isNaN(Number(value)) ? fallback : Number(value);
  return (
    <fieldset disabled={disabled} className="flex flex-col gap-3">
      <legend className="sr-only">{t("tableTitle", { name: table.name })}</legend>
      <Input label={t("name")} value={table.name} maxLength={16} onChange={(e) => onChange({ name: e.target.value })} />
      <div className="grid grid-cols-2 gap-3">
        <SelectField
          label={t("shape")}
          value={table.shape ?? "square"}
          onChange={(e) => onChange({ shape: e.target.value as TableRow["shape"] })}
        >
          {SHAPES.map((shape) => (
            <option key={shape} value={shape}>
              {t(`shapes.${shape}`)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={t("zone")}
          value={table.zone ?? "indoor"}
          onChange={(e) => onChange({ zone: e.target.value as TableRow["zone"] })}
        >
          {ZONES.map((zone) => (
            <option key={zone} value={zone}>
              {t(`zones.${zone}`)}
            </option>
          ))}
        </SelectField>
      </div>
      <SelectField
        label={t("section")}
        value={table.section_id ?? ""}
        onChange={(e) => onChange({ section_id: e.target.value || null })}
      >
        <option value="">{t("noSection")}</option>
        {sections.map((section) => (
          <option key={section.id} value={section.id}>
            {section.name}
          </option>
        ))}
      </SelectField>
      <div className="grid grid-cols-2 gap-3">
        <Input
          label={t("seatsMin")}
          type="number"
          min={1}
          max={40}
          value={table.seats_min ?? 1}
          onChange={(e) => onChange({ seats_min: num(e.target.value, 1) })}
        />
        <Input
          label={t("seatsMax")}
          type="number"
          min={1}
          max={40}
          value={table.seats_max ?? 4}
          onChange={(e) => onChange({ seats_max: num(e.target.value, 4) })}
        />
        <Input
          label={t("x")}
          type="number"
          min={0}
          max={4000}
          step={GRID}
          value={table.x ?? 0}
          onChange={(e) => onChange({ x: num(e.target.value, 0) })}
        />
        <Input
          label={t("y")}
          type="number"
          min={0}
          max={4000}
          step={GRID}
          value={table.y ?? 0}
          onChange={(e) => onChange({ y: num(e.target.value, 0) })}
        />
        <Input
          label={t("width")}
          type="number"
          min={20}
          max={800}
          step={GRID}
          value={table.width ?? 80}
          onChange={(e) => onChange({ width: num(e.target.value, 80) })}
        />
        <Input
          label={t("height")}
          type="number"
          min={20}
          max={800}
          step={GRID}
          value={table.height ?? 80}
          onChange={(e) => onChange({ height: num(e.target.value, 80) })}
        />
      </div>
      <Input
        label={t("rotation")}
        type="number"
        min={-359}
        max={359}
        step={15}
        value={table.rotation ?? 0}
        onChange={(e) => onChange({ rotation: num(e.target.value, 0) })}
      />
      <CheckboxField
        label={t("combinable")}
        checked={table.combinable ?? true}
        onChange={(v) => onChange({ combinable: v })}
      />
      <CheckboxField
        label={t("reservable")}
        checked={table.reservable ?? true}
        onChange={(v) => onChange({ reservable: v })}
      />
      <Button variant="ghost" icon={<TrashIcon aria-hidden className="size-4" />} onClick={onRemove}>
        {t("removeTable")}
      </Button>
    </fieldset>
  );
}
