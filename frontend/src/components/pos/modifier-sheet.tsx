"use client";

import { CheckIcon, WarningOctagonIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { Sheet } from "@/components/ui/sheet";
import { cn } from "@/lib/cn";
import type { Catalog } from "@/lib/api/orders";

import {
  problems,
  toPicks,
  toggleOption,
  visibleGroups,
  type ModifierGroup,
  type ModifierPick,
  type Selection,
} from "./modifiers";

type CatalogItem = Catalog["items"][number];

export interface ModifierChoice {
  modifiers: ModifierPick[];
  notes: string;
  allergy: string;
}

/** Modifiers open in a right-side sheet over the item grid, never hiding the check (§3.2). */
export function ModifierSheet({
  item,
  groups,
  onClose,
  onAdd,
}: {
  item: CatalogItem | null;
  groups: ModifierGroup[];
  onClose: () => void;
  onAdd: (choice: ModifierChoice) => void;
}) {
  const tc = useTranslations("common");
  return (
    <Sheet
      open={item !== null}
      onOpenChange={(open) => !open && onClose()}
      title={item?.name ?? ""}
      description={item ? <MoneyText value={item.price} /> : undefined}
      closeLabel={tc("close")}
    >
      {item ? <ModifierForm key={item.id} item={item} groups={groups} onAdd={onAdd} /> : null}
    </Sheet>
  );
}

function ModifierForm({
  item,
  groups,
  onAdd,
}: {
  item: CatalogItem;
  groups: ModifierGroup[];
  onAdd: (c: ModifierChoice) => void;
}) {
  const t = useTranslations("pos.modifiers");
  const [selection, setSelection] = useState<Selection>({});
  const [notes, setNotes] = useState("");
  const [allergy, setAllergy] = useState("");
  const [tried, setTried] = useState(false);
  const missing = problems(item.modifier_group_ids, groups, selection);
  const shown = visibleGroups(item.modifier_group_ids, groups, selection);

  const rule = (g: ModifierGroup) =>
    g.min_select > 0
      ? g.max_select === g.min_select
        ? t("chooseExactly", { count: g.min_select })
        : g.max_select
          ? t("chooseBetween", { min: g.min_select, max: g.max_select })
          : t("chooseAtLeast", { count: g.min_select })
      : g.max_select
        ? t("chooseUpTo", { count: g.max_select })
        : t("optional");

  return (
    <form
      className="flex flex-col gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        setTried(true);
        if (missing.length) return;
        onAdd({
          modifiers: toPicks(item.modifier_group_ids, groups, selection),
          notes: notes.trim(),
          allergy: allergy.trim(),
        });
      }}
    >
      {shown.map(({ key, group, depth }) => {
        const chosen = selection[key] ?? [];
        const problem = tried ? missing.find((m) => m.key === key) : undefined;
        const required = group.min_select > 0;
        return (
          <fieldset
            key={key}
            className={cn("flex flex-col gap-2", depth > 0 && "border-l-4 border-border pl-3")}
            aria-describedby={problem ? `${key}-err` : undefined}
          >
            <legend className="mb-2 flex w-full items-center justify-between gap-2">
              <span className="text-h3 font-semibold">{group.name}</span>
              <span className={cn("text-caption", required ? "font-semibold text-text" : "text-muted")}>
                {required ? t("required", { rule: rule(group) }) : rule(group)}
              </span>
            </legend>
            <div
              className="grid grid-cols-2 gap-2"
              role={group.max_select === 1 ? "radiogroup" : "group"}
              aria-label={group.name}
            >
              {group.options.map((o) => {
                const on = chosen.includes(o.id);
                return (
                  <button
                    key={o.id}
                    type="button"
                    role={group.max_select === 1 ? "radio" : "checkbox"}
                    aria-checked={on}
                    onClick={() => setSelection((s) => toggleOption(s, key, group, o.id))}
                    className={cn(
                      "flex min-h-16 items-center justify-between gap-2 rounded-md border-2 px-4 text-left text-body-touch",
                      "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
                      on
                        ? "border-primary bg-primary text-primary-fg shadow-1"
                        : "border-border-strong bg-surface hover:bg-surface-sunken",
                    )}
                  >
                    <span className="flex items-center gap-2 font-medium">
                      {on ? <CheckIcon aria-hidden weight="bold" className="size-4" /> : null}
                      {o.name}
                    </span>
                    {o.price_delta.amount ? <MoneyText value={o.price_delta} className="text-label" /> : null}
                  </button>
                );
              })}
            </div>
            {problem ? (
              <p id={`${key}-err`} role="alert" className="flex items-center gap-1 text-caption text-danger">
                <WarningOctagonIcon aria-hidden className="size-4" />
                {problem.kind === "min"
                  ? t("needMore", { group: group.name, rule: rule(group) })
                  : t("tooMany", { group: group.name })}
              </p>
            ) : null}
          </fieldset>
        );
      })}
      <Input
        label={t("notes")}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        maxLength={200}
        placeholder={t("notesPlaceholder")}
      />
      <Input
        label={t("allergy")}
        value={allergy}
        onChange={(e) => setAllergy(e.target.value)}
        maxLength={200}
        helper={t("allergyHelp")}
      />
      <Button type="submit" variant="primary" size="xl" fullWidth>
        {t("add")}
      </Button>
    </form>
  );
}
