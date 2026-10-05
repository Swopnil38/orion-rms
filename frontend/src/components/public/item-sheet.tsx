"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { Stepper } from "@/components/pos/stepper";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { TextareaField } from "@/components/ui/textarea-field";
import type { MenuGroup, MenuItem } from "@/lib/api/public";
import { toggleOption, type Selection } from "@/components/pos/modifiers";
import { MAX_LINE_QUANTITY, problems, selectionIsValid, unitPrice, visibleGroups } from "@/lib/public/cart";

import { useFormatMinor } from "./public-page";

export interface ItemChoice {
  quantity: number;
  selection: Selection;
  notes: string;
  allergy: string;
}

/** Item detail: modifier groups, quantity, a note and an allergy note (FOH-06). */
export function ItemSheet({
  item,
  groups,
  currency,
  onClose,
  onAdd,
}: {
  item: MenuItem | null;
  groups: MenuGroup[];
  currency: string;
  onClose: () => void;
  onAdd: (item: MenuItem, choice: ItemChoice) => void;
}) {
  const tc = useTranslations("common");
  return (
    <Sheet
      open={item !== null}
      onOpenChange={(open) => !open && onClose()}
      side="bottom"
      title={item?.name ?? ""}
      description={item?.description}
      closeLabel={tc("close")}
    >
      {item ? <ItemForm key={item.id} item={item} groups={groups} currency={currency} onAdd={onAdd} /> : null}
    </Sheet>
  );
}

function ItemForm({
  item,
  groups,
  currency,
  onAdd,
}: {
  item: MenuItem;
  groups: MenuGroup[];
  currency: string;
  onAdd: (item: MenuItem, choice: ItemChoice) => void;
}) {
  const t = useTranslations("guestTable.item");
  const money = useFormatMinor(currency);
  const [selection, setSelection] = useState<Selection>({});
  const [quantity, setQuantity] = useState(1);
  const [notes, setNotes] = useState("");
  const [allergy, setAllergy] = useState("");
  const [tried, setTried] = useState(false);

  const shown = visibleGroups(item.modifier_group_ids, groups, selection);
  const missing = new Set(problems(item.modifier_group_ids, groups, selection).map((p) => p.key));
  const valid = selectionIsValid(item, groups, selection);
  const total = unitPrice(item, groups, selection) * quantity;

  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        if (valid) onAdd(item, { quantity, selection, notes, allergy });
      }}
    >
      {shown.map(({ key, group, depth }) => {
        const single = group.max_select === 1;
        const chosen = selection[key] ?? [];
        const rule =
          group.min_select > 0
            ? single
              ? t("required")
              : t("pickAtLeast", { min: group.min_select })
            : group.max_select > 1
              ? t("pickUpTo", { max: group.max_select })
              : t("optional");
        return (
          <fieldset key={key} className={depth > 0 ? "ml-4 flex flex-col gap-1" : "flex flex-col gap-1"}>
            <legend className="mb-1 flex flex-wrap items-baseline gap-2 text-label font-semibold">
              {group.name}
              <span className="text-caption font-normal text-muted">{rule}</span>
            </legend>
            {group.options.map((option) => (
              <label
                key={option.id}
                className="flex min-h-14 cursor-pointer items-center gap-3 rounded-md border border-border px-3 hover:bg-surface-sunken has-checked:border-primary has-checked:bg-surface-sunken"
              >
                <input
                  type={single ? "radio" : "checkbox"}
                  name={key}
                  className="size-5 shrink-0 accent-primary"
                  checked={chosen.includes(option.id)}
                  onChange={() => setSelection((s) => toggleOption(s, key, group, option.id))}
                />
                <span className="flex-1 text-body-touch">{option.name}</span>
                {option.price_delta.amount !== 0 ? (
                  <span className="tabular text-label text-muted">
                    {option.price_delta.amount > 0 ? "+" : ""}
                    {money(option.price_delta.amount)}
                  </span>
                ) : null}
              </label>
            ))}
            {tried && missing.has(key) ? (
              <p role="alert" className="text-caption text-danger">
                {t("chooseMore", { group: group.name })}
              </p>
            ) : null}
          </fieldset>
        );
      })}

      <TextareaField
        label={t("allergy")}
        helper={t("allergyHelper")}
        rows={2}
        maxLength={200}
        value={allergy}
        onChange={(e) => setAllergy(e.target.value)}
      />
      <TextareaField
        label={t("notes")}
        rows={2}
        maxLength={200}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
      />
      <Stepper
        label={t("quantity")}
        value={quantity}
        min={1}
        max={MAX_LINE_QUANTITY}
        onChange={setQuantity}
        decreaseLabel={t("less")}
        increaseLabel={t("more")}
      />
      <Button type="submit" variant="primary" size="lg" fullWidth>
        {t("add", { total: money(total) })}
      </Button>
    </form>
  );
}
