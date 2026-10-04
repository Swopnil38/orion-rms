"use client";

import { ArchiveIcon, ListBulletsIcon, PencilSimpleIcon, PlusIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { toast } from "@/components/ui/toast";
import {
  useArchiveCategory,
  useArchiveMenu,
  useCategories,
  useMenus,
  useSaveCategory,
  useSaveMenu,
  useSetMenuAvailability,
  type Menu,
  type MenuCategory,
} from "@/lib/api/menu";
import { rowKey } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const;

interface WindowDraft {
  key: string;
  weekday: number;
  start_time: string;
  end_time: string;
}

/** MNU-01: menus → categories, with per-location availability windows. */
export function MenuManager({ locationId }: { locationId: string }) {
  const t = useTranslations("menuAdmin");
  const canEdit = useCan("menu.edit");
  const menus = useMenus(locationId);
  const categories = useCategories(locationId);
  const [editing, setEditing] = useState<Menu | "new" | null>(null);

  const action = canEdit ? (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-5" />} onClick={() => setEditing("new")}>
      {t("newMenu")}
    </Button>
  ) : null;

  return (
    <section>
      <SectionToolbar title={t("menusTitle")} description={t("menusHelp")} actions={action} />
      {menus.isPending || categories.isPending ? (
        <TableSkeleton />
      ) : menus.isError || categories.isError ? (
        <LoadError
          error={menus.error ?? categories.error}
          onRetry={() => {
            void menus.refetch();
            void categories.refetch();
          }}
        />
      ) : menus.data.length === 0 ? (
        <EmptyState
          icon={<ListBulletsIcon className="size-10" />}
          title={t("menusEmptyTitle")}
          body={t("menusEmptyBody")}
          action={action}
        />
      ) : (
        <div className="flex flex-col gap-6">
          {menus.data.map((menu) => (
            <MenuCard
              key={menu.id}
              locationId={locationId}
              menu={menu}
              categories={categories.data.filter((c) => c.menu_id === menu.id)}
              canEdit={canEdit}
              onRename={() => setEditing(menu)}
            />
          ))}
        </div>
      )}
      {editing ? (
        <MenuNameDialog
          locationId={locationId}
          menu={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      ) : null}
    </section>
  );
}

function MenuNameDialog({ locationId, menu, onClose }: { locationId: string; menu: Menu | null; onClose: () => void }) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const save = useSaveMenu(locationId);
  const [name, setName] = useState(menu?.name ?? "");
  const [error, setError] = useState<string | undefined>();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setError(t("nameRequired"));
      return;
    }
    save.mutate(
      { id: menu?.id, name: name.trim() },
      {
        onSuccess: (saved) => {
          toast({ tone: "success", title: t("menuSaved", { name: saved.name }) });
          onClose();
        },
      },
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={menu ? t("renameMenu") : t("newMenu")}
      closeLabel={tc("close")}
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Input label={t("menuName")} value={name} onChange={(e) => setName(e.target.value)} error={error} autoFocus />
        <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{tc("cancel")}</Button>
          <Button type="submit" variant="primary" loading={save.isPending}>
            {menu ? t("saveMenu") : t("createMenu")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function MenuCard({
  locationId,
  menu,
  categories,
  canEdit,
  onRename,
}: {
  locationId: string;
  menu: Menu;
  categories: MenuCategory[];
  canEdit: boolean;
  onRename: () => void;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const archive = useArchiveMenu(locationId);
  const [confirm, setConfirm] = useState(false);
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            {menu.name}
            {menu.offered_here ? (
              <Badge tone="success">{t("offeredHere")}</Badge>
            ) : (
              <Badge tone="neutral">{t("notOfferedHere")}</Badge>
            )}
          </span>
        }
        actions={
          canEdit ? (
            <>
              <Button
                size="sm"
                variant="ghost"
                icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                onClick={onRename}
              >
                {t("rename")}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                icon={<ArchiveIcon aria-hidden className="size-4" />}
                onClick={() => setConfirm(true)}
              >
                {t("archive")}
              </Button>
            </>
          ) : null
        }
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <AvailabilityEditor
          key={JSON.stringify([menu.offered_here, menu.windows])}
          locationId={locationId}
          menu={menu}
          canEdit={canEdit}
        />
        <CategoryEditor locationId={locationId} menu={menu} categories={categories} canEdit={canEdit} />
      </div>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={t("archiveMenuTitle", { name: menu.name })}
        body={t("archiveMenuBody")}
        confirmLabel={t("archive")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={archive.isPending}
        onConfirm={() =>
          archive.mutate(menu.id, {
            onSuccess: () => {
              setConfirm(false);
              toast({ tone: "success", title: t("menuArchived", { name: menu.name }) });
            },
            onError: (error) => toast({ tone: "error", title: error.message }),
          })
        }
      />
    </Card>
  );
}

function AvailabilityEditor({ locationId, menu, canEdit }: { locationId: string; menu: Menu; canEdit: boolean }) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const save = useSetMenuAvailability(locationId);
  const [offered, setOffered] = useState(menu.offered_here);
  const [windows, setWindows] = useState<WindowDraft[]>(() =>
    menu.windows.map((w) => ({
      key: rowKey(),
      weekday: w.weekday,
      start_time: w.start_time.slice(0, 5),
      end_time: w.end_time.slice(0, 5),
    })),
  );
  const [showErrors, setShowErrors] = useState(false);
  const errorFor = (w: WindowDraft) =>
    !w.start_time || !w.end_time ? t("timeRequired") : w.start_time === w.end_time ? t("timesMustDiffer") : undefined;

  const update = (key: string, patch: Partial<WindowDraft>) =>
    setWindows((ws) => ws.map((w) => (w.key === key ? { ...w, ...patch } : w)));

  const submit = () => {
    setShowErrors(true);
    if (windows.some((w) => errorFor(w))) return;
    save.mutate(
      {
        menuId: menu.id,
        offered,
        windows: windows.map(({ weekday, start_time, end_time }) => ({ weekday, start_time, end_time })),
      },
      { onSuccess: () => toast({ tone: "success", title: t("availabilitySaved", { name: menu.name }) }) },
    );
  };

  return (
    <fieldset className="flex flex-col gap-3" disabled={!canEdit}>
      <legend className="mb-2 text-h3 font-semibold">{t("availabilityLegend")}</legend>
      <CheckboxField label={t("offeredAtLocation")} checked={offered} onChange={(e) => setOffered(e.target.checked)} />
      <p className="text-label text-muted">{windows.length ? t("windowsHelp") : t("allDay")}</p>
      <ul className="flex flex-col gap-2">
        {windows.map((w, index) => {
          const error = showErrors ? errorFor(w) : undefined;
          return (
            <li key={w.key} className="flex flex-wrap items-start gap-2">
              <div className="w-36">
                <SelectField
                  label={t("weekdayN", { n: index + 1 })}
                  hideLabel
                  value={String(w.weekday)}
                  onChange={(e) => update(w.key, { weekday: Number(e.target.value) })}
                  options={WEEKDAYS.map((d) => ({ value: String(d), label: t(`weekdays.${d}`) }))}
                />
              </div>
              <div className="w-32">
                <CellInput
                  type="time"
                  label={t("startN", { n: index + 1 })}
                  value={w.start_time}
                  onChange={(e) => update(w.key, { start_time: e.target.value })}
                  error={error}
                />
              </div>
              <div className="w-32">
                <CellInput
                  type="time"
                  label={t("endN", { n: index + 1 })}
                  value={w.end_time}
                  onChange={(e) => update(w.key, { end_time: e.target.value })}
                />
              </div>
              {canEdit ? (
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-1"
                  aria-label={t("removeWindow", { n: index + 1 })}
                  icon={<TrashIcon aria-hidden className="size-4" />}
                  onClick={() => setWindows((ws) => ws.filter((x) => x.key !== w.key))}
                />
              ) : null}
            </li>
          );
        })}
      </ul>
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
      {canEdit ? (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            icon={<PlusIcon aria-hidden className="size-4" />}
            onClick={() =>
              setWindows((ws) => [...ws, { key: rowKey(), weekday: 0, start_time: "11:00", end_time: "15:00" }])
            }
          >
            {t("addWindow")}
          </Button>
          <Button size="sm" variant="primary" loading={save.isPending} onClick={submit}>
            {t("saveAvailability")}
          </Button>
        </div>
      ) : null}
    </fieldset>
  );
}

function CategoryEditor({
  locationId,
  menu,
  categories,
  canEdit,
}: {
  locationId: string;
  menu: Menu;
  categories: MenuCategory[];
  canEdit: boolean;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const save = useSaveCategory(locationId);
  const archive = useArchiveCategory(locationId);
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const [error, setError] = useState<string | undefined>();

  const add = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setError(t("nameRequired"));
      return;
    }
    setError(undefined);
    save.mutate(
      { menu_id: menu.id, name: name.trim() },
      {
        onSuccess: (saved) => {
          setName("");
          toast({ tone: "success", title: t("categorySaved", { name: saved.name }) });
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-h3 font-semibold">{t("categoriesLegend")}</h3>
      {categories.length === 0 ? <p className="text-label text-muted">{t("noCategories")}</p> : null}
      <ul className="flex flex-col divide-y divide-border rounded-md border border-border">
        {categories.map((c) => (
          <li key={c.id} className="flex min-h-11 items-center justify-between gap-2 px-3 py-1">
            {renaming?.id === c.id ? (
              <form
                className="flex flex-1 items-start gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!renaming.name.trim()) return;
                  save.mutate(
                    { id: c.id, menu_id: menu.id, name: renaming.name.trim() },
                    { onSuccess: () => setRenaming(null) },
                  );
                }}
              >
                <div className="flex-1">
                  <CellInput
                    label={t("categoryName")}
                    value={renaming.name}
                    onChange={(e) => setRenaming({ id: c.id, name: e.target.value })}
                    autoFocus
                  />
                </div>
                <Button size="sm" type="submit" variant="primary" loading={save.isPending}>
                  {t("save")}
                </Button>
                <Button size="sm" onClick={() => setRenaming(null)}>
                  {tc("cancel")}
                </Button>
              </form>
            ) : (
              <>
                <span>{c.name}</span>
                {canEdit ? (
                  <span className="flex gap-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("renameCategory", { name: c.name })}
                      icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                      onClick={() => setRenaming({ id: c.id, name: c.name })}
                    />
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("archiveCategory", { name: c.name })}
                      icon={<ArchiveIcon aria-hidden className="size-4" />}
                      loading={archive.isPending && archive.variables === c.id}
                      onClick={() =>
                        archive.mutate(c.id, {
                          onSuccess: () => toast({ tone: "success", title: t("categoryArchived", { name: c.name }) }),
                          onError: (e) => toast({ tone: "error", title: e.message }),
                        })
                      }
                    />
                  </span>
                ) : null}
              </>
            )}
          </li>
        ))}
      </ul>
      {canEdit ? (
        <form onSubmit={add} className="flex items-start gap-2" noValidate>
          <div className="flex-1">
            <CellInput
              label={t("newCategoryFor", { menu: menu.name })}
              placeholder={t("newCategoryPlaceholder")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={error}
            />
          </div>
          <Button
            type="submit"
            size="md"
            loading={save.isPending && !renaming}
            icon={<PlusIcon aria-hidden className="size-4" />}
          >
            {t("addCategory")}
          </Button>
        </form>
      ) : null}
      <FormError error={save.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
    </div>
  );
}
