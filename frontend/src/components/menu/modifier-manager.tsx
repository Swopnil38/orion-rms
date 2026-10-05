"use client";

import { ArchiveIcon, PackageIcon, PlusIcon, SlidersHorizontalIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CellInput } from "@/components/ui/cell-input";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { Sheet } from "@/components/ui/sheet";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useArchiveModifierGroup, useModifierGroups, useSaveModifierGroup, type ModifierGroup } from "@/lib/api/menu";
import { rowKey, useLocationMoney } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

import { ModifierStockDialog } from "./modifier-stock-dialog";
import { childGroupCandidates, groupToDraft, validateGroup, type GroupDraft, type GroupErrors } from "./modifier-rules";

/** MNU-03: modifier groups with options, price deltas, min/max rules and one level of nesting. */
export function ModifierManager({ locationId }: { locationId: string }) {
  const t = useTranslations("menuAdmin");
  const canEdit = useCan("menu.edit");
  const groups = useModifierGroups(locationId);
  const [editing, setEditing] = useState<ModifierGroup | "new" | null>(null);

  const action = canEdit ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newModifierGroup")}
    </Button>
  ) : null;

  const rule = (g: ModifierGroup) =>
    g.min_select > 0
      ? t("ruleRequired", { min: g.min_select, max: g.max_select })
      : t("ruleOptional", { max: g.max_select });

  return (
    <section>
      <SectionToolbar title={t("modifiersTitle")} description={t("modifiersPageHelp")} actions={action} />
      {groups.isPending ? (
        <TableSkeleton />
      ) : groups.isError ? (
        <LoadError error={groups.error} onRetry={() => void groups.refetch()} />
      ) : groups.data.length === 0 ? (
        <EmptyState
          icon={<SlidersHorizontalIcon className="size-10" />}
          title={t("modifiersEmptyTitle")}
          body={t("modifiersEmptyBody")}
          action={action}
        />
      ) : (
        <Table>
          <THead>
            <Tr>
              <Th>{t("name")}</Th>
              <Th>{t("rule")}</Th>
              <Th>{t("options")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {groups.data.map((g) => (
              <Tr key={g.id}>
                <Td className="font-medium">{g.name}</Td>
                <Td>
                  <Badge tone={g.min_select > 0 ? "warning" : "neutral"}>{rule(g)}</Badge>
                </Td>
                <Td className="text-muted">{g.options.map((o) => o.name).join(", ")}</Td>
                <Td className="text-right">
                  <Button size="sm" variant="ghost" onClick={() => setEditing(g)}>
                    {canEdit ? t("edit") : t("view")}
                  </Button>
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
      <Sheet
        open={editing !== null}
        onOpenChange={(open) => !open && setEditing(null)}
        title={editing === "new" ? t("newModifierGroup") : (editing?.name ?? "")}
        closeLabel={t("close")}
      >
        {editing !== null ? (
          <GroupForm
            key={editing === "new" ? "new" : editing.id}
            locationId={locationId}
            group={editing === "new" ? null : editing}
            groups={groups.data ?? []}
            canEdit={canEdit}
            onDone={() => setEditing(null)}
          />
        ) : null}
      </Sheet>
    </section>
  );
}

function GroupForm({
  locationId,
  group,
  groups,
  canEdit,
  onDone,
}: {
  locationId: string;
  group: ModifierGroup | null;
  groups: ModifierGroup[];
  canEdit: boolean;
  onDone: () => void;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const canStock = useCan("inventory.edit");
  const { currency, symbol } = useLocationMoney();
  const save = useSaveModifierGroup(locationId);
  const archive = useArchiveModifierGroup(locationId);
  const [draft, setDraft] = useState<GroupDraft>(() => groupToDraft(group, currency, rowKey));
  const [errors, setErrors] = useState<GroupErrors>({ optionErrors: {} });
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [stockFor, setStockFor] = useState<{ id: string; name: string } | null>(null);
  const candidates = childGroupCandidates(groups, group?.id);

  const setOption = (key: string, patch: Partial<GroupDraft["options"][number]>) =>
    setDraft((d) => ({ ...d, options: d.options.map((o) => (o.key === key ? { ...o, ...patch } : o)) }));

  const submit = () => {
    const result = validateGroup(draft, currency);
    setErrors(result.errors);
    if (!result.body) return;
    save.mutate(
      { id: group?.id, body: result.body },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("modifierSaved", { name: saved.name }) });
          onDone();
        },
      },
    );
  };

  const msg = (key: string | undefined) => (key ? t(`errors.${key}`) : undefined);

  return (
    <div className="flex flex-col gap-4">
      <fieldset disabled={!canEdit} className="flex flex-col gap-4">
        <Input
          label={t("name")}
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          error={msg(errors.name)}
        />
        <div className="grid grid-cols-2 gap-3">
          <Input
            label={t("minSelect")}
            inputMode="numeric"
            value={draft.min}
            onChange={(e) => setDraft({ ...draft, min: e.target.value })}
            helper={t("minSelectHelp")}
            error={msg(errors.min)}
          />
          <Input
            label={t("maxSelect")}
            inputMode="numeric"
            value={draft.max}
            onChange={(e) => setDraft({ ...draft, max: e.target.value })}
            error={msg(errors.max)}
          />
        </div>
        <div className="flex flex-col gap-3">
          <h3 className="text-h3 font-semibold">{t("options")}</h3>
          {errors.options ? (
            <p className="text-caption text-danger" role="alert">
              {msg(errors.options)}
            </p>
          ) : null}
          {draft.options.map((o, index) => {
            const oe = errors.optionErrors[o.key] ?? {};
            const saved = group?.options.find((x) => x.id === o.id);
            return (
              <div key={o.key} className="flex flex-col gap-2 rounded-md border border-border p-3">
                <div className="flex items-start gap-2">
                  <div className="flex-1">
                    <CellInput
                      label={t("optionNameN", { n: index + 1 })}
                      placeholder={t("optionName")}
                      value={o.name}
                      onChange={(e) => setOption(o.key, { name: e.target.value })}
                      error={msg(oe.name)}
                    />
                  </div>
                  <div className="w-28">
                    <CellInput
                      label={t("priceDeltaN", { n: index + 1 })}
                      leading={symbol}
                      inputMode="decimal"
                      value={o.priceDelta}
                      onChange={(e) => setOption(o.key, { priceDelta: e.target.value })}
                      error={msg(oe.price)}
                    />
                  </div>
                  {canEdit ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="mt-1"
                      aria-label={t("removeOption", { n: index + 1 })}
                      icon={<TrashIcon aria-hidden className="size-4" />}
                      onClick={() => setDraft((d) => ({ ...d, options: d.options.filter((x) => x.key !== o.key) }))}
                    />
                  ) : null}
                </div>
                <SelectField
                  label={t("opensGroup")}
                  placeholder={t("opensNothing")}
                  value={o.childGroupId}
                  onChange={(e) => setOption(o.key, { childGroupId: e.target.value })}
                  options={candidates.map((g) => ({ value: g.id, label: g.name }))}
                />
                {saved && canStock ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="self-start"
                    icon={<PackageIcon aria-hidden className="size-4" />}
                    onClick={() => setStockFor({ id: saved.id, name: saved.name })}
                  >
                    {t("stockUse")}
                  </Button>
                ) : null}
              </div>
            );
          })}
          {canEdit ? (
            <Button
              size="sm"
              className="self-start"
              icon={<PlusIcon aria-hidden className="size-4" />}
              onClick={() =>
                setDraft((d) => ({
                  ...d,
                  options: [...d.options, { key: rowKey(), name: "", priceDelta: "0.00", childGroupId: "" }],
                }))
              }
            >
              {t("addOption")}
            </Button>
          ) : null}
          <p className="text-caption text-muted">{t("priceDeltaHelp")}</p>
        </div>
      </fieldset>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      {canEdit ? (
        <div className="flex flex-wrap justify-between gap-2">
          {group ? (
            <Button
              variant="ghost"
              icon={<ArchiveIcon aria-hidden className="size-4" />}
              onClick={() => setConfirmArchive(true)}
            >
              {t("archive")}
            </Button>
          ) : (
            <span />
          )}
          <Button variant="primary" loading={save.isPending} onClick={submit}>
            {group ? t("saveGroup") : t("createGroup")}
          </Button>
        </div>
      ) : null}
      {group ? (
        <ConfirmDialog
          open={confirmArchive}
          onOpenChange={setConfirmArchive}
          title={t("archiveGroupTitle", { name: group.name })}
          body={t("archiveGroupBody")}
          confirmLabel={t("archive")}
          cancelLabel={tc("cancel")}
          closeLabel={tc("close")}
          pending={archive.isPending}
          onConfirm={() =>
            archive.mutate(group.id, {
              onSuccess: () => {
                setConfirmArchive(false);
                toast({ tone: "success", title: t("groupArchived", { name: group.name }) });
                onDone();
              },
              onError: (error) => toast({ tone: "error", title: error.message }),
            })
          }
        />
      ) : null}
      {stockFor ? (
        <ModifierStockDialog
          locationId={locationId}
          optionId={stockFor.id}
          optionName={stockFor.name}
          onClose={() => setStockFor(null)}
        />
      ) : null}
    </div>
  );
}
