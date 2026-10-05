"use client";

import { PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState, type FormEvent } from "react";

import { FormLevelError, fieldError } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import { formatQuantity } from "@/lib/backoffice/decimal";
import { useIngredients } from "@/lib/api/inventory";
import { useSaveTransfer, useTransferDestinations, type Transfer } from "@/lib/api/transfers";
import { useSurface } from "@/lib/surface";

import { hasDuplicateIngredient, validDraftLines, type DraftLine } from "./transfer-math";

/** Create a draft transfer, or edit a draft's notes and lines (INV-07). Nothing moves until it is sent. */
export function TransferForm({
  open,
  onClose,
  draft = null,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  draft?: Transfer | null;
  onCreated?: (id: string) => void;
}) {
  const t = useTranslations("inventoryTransfers");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={draft ? t("editTitle", { number: draft.number }) : t("newTitle")}
      description={t("formHelp")}
      closeLabel={tc("close")}
    >
      {open ? <Form key={draft?.id ?? "new"} draft={draft} onClose={onClose} onCreated={onCreated} /> : null}
    </Dialog>
  );
}

function Form({
  draft,
  onClose,
  onCreated,
}: {
  draft: Transfer | null;
  onClose: () => void;
  onCreated?: (id: string) => void;
}) {
  const t = useTranslations("inventoryTransfers");
  const ti = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const destinations = useTransferDestinations(location.id);
  const ingredients = useIngredients(location.id);
  const save = useSaveTransfer(location.id);
  const [to, setTo] = useState(draft?.to_location.id ?? "");
  const [notes, setNotes] = useState(draft?.notes ?? "");
  const [lines, setLines] = useState<DraftLine[]>(
    draft
      ? draft.lines.map((l) => ({ ingredientId: l.ingredient_id, quantity: l.quantity }))
      : [{ ingredientId: "", quantity: "" }],
  );
  const [error, setError] = useState<string | null>(null);

  const byId = useMemo(() => new Map((ingredients.data ?? []).map((i) => [i.id, i])), [ingredients.data]);
  const ingredientOptions = (ingredients.data ?? []).map((i) => ({
    value: i.id,
    label: `${i.name} (${formatQuantity(i.stock?.on_hand ?? "0", fmt.locale)} ${ti(`units.${i.base_unit as "g"}`)})`,
  }));
  const setLine = (index: number, patch: Partial<DraftLine>) =>
    setLines((all) => all.map((l, i) => (i === index ? { ...l, ...patch } : l)));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const valid = validDraftLines(lines);
    if (!draft && !to) return setError(t("pickDestination"));
    if (valid.length === 0) return setError(t("needLine"));
    if (valid.length !== lines.length) return setError(t("incompleteLine"));
    if (hasDuplicateIngredient(valid)) return setError(t("duplicateLine"));
    setError(null);
    save.mutate(
      {
        id: draft?.id,
        body: {
          to_location_id: to,
          notes: notes.trim(),
          lines: valid.map((l) => ({ ingredient_id: l.ingredientId, quantity: l.quantity.trim() })),
        },
      },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: draft ? t("draftSaved") : t("draftCreated", { number: saved.number }) });
          if (!draft) onCreated?.(saved.id);
          onClose();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      {draft ? (
        <p className="text-body">{t("sendingTo", { name: draft.to_location.name })}</p>
      ) : (
        <SelectField
          label={t("to")}
          placeholder={t("chooseDestination")}
          value={to}
          onChange={(e) => setTo(e.target.value)}
          options={(destinations.data ?? []).map((d) => ({
            value: d.id,
            label: d.is_commissary ? `${d.name} (${t("commissary")})` : d.name,
          }))}
          error={fieldError(save.error, "to_location_id")}
        />
      )}
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-label font-medium">{t("linesLegend")}</legend>
        {lines.map((line, index) => (
          <div key={index} className="grid grid-cols-[1fr_7rem_auto] items-end gap-2">
            <SelectField
              label={t("ingredient")}
              hideLabel={index > 0}
              placeholder={t("chooseIngredient")}
              value={line.ingredientId}
              onChange={(e) => setLine(index, { ingredientId: e.target.value })}
              options={ingredientOptions}
            />
            <Input
              label={t("quantityWithUnit", {
                unit: ti(`units.${(byId.get(line.ingredientId)?.base_unit ?? "g") as "g"}`),
              })}
              inputMode="decimal"
              value={line.quantity}
              onChange={(e) => setLine(index, { quantity: e.target.value })}
            />
            <Button
              type="button"
              size="md"
              variant="ghost"
              aria-label={t("removeLine", { n: index + 1 })}
              disabled={lines.length === 1}
              icon={<TrashIcon aria-hidden className="size-4" />}
              onClick={() => setLines((all) => all.filter((_, i) => i !== index))}
            />
          </div>
        ))}
        <Button
          type="button"
          size="sm"
          variant="secondary"
          className="self-start"
          icon={<PlusIcon aria-hidden className="size-4" />}
          onClick={() => setLines((all) => [...all, { ingredientId: "", quantity: "" }])}
        >
          {t("addLine")}
        </Button>
      </fieldset>
      <Input label={t("notes")} value={notes} maxLength={2000} onChange={(e) => setNotes(e.target.value)} />
      {error ? (
        <p role="alert" className="text-label text-danger">
          {error}
        </p>
      ) : null}
      <FormLevelError error={save.error} shownFields={["to_location_id"]} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose} disabled={save.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {draft ? t("saveDraft") : t("createDraft")}
        </Button>
      </div>
    </form>
  );
}
