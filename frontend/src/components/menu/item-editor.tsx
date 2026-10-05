"use client";

import { ArrowLeftIcon, ArchiveIcon, ProhibitIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MoneyText } from "@/components/ui/money";
import { MoneyInput } from "@/components/ui/money-input";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { toast } from "@/components/ui/toast";
import {
  useArchiveMenuItem,
  useCategories,
  useMenuItem,
  useModifierGroups,
  useSaveMenuItem,
  useSetEightySix,
  useSetItemPriceOverride,
  type MenuItem,
} from "@/lib/api/menu";
import { useTaxCategories } from "@/lib/api/settings";
import { formatMinorForInput, parseMoneyInput } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useCan } from "@/lib/surface";

import { ItemForm, itemToValues } from "./item-form";
import { RecipeEditor } from "./recipe-editor";

/** Create (itemId null) or edit one menu item, its location price, 86 state and recipe. */
export function ItemEditor({ locationId, itemId }: { locationId: string; itemId: string | null }) {
  const t = useTranslations("menuAdmin");
  const router = useRouter();
  const canEdit = useCan("menu.edit");
  const canEightySix = useCan("menu.eighty_six");
  const canSeeRecipe = useCan("inventory.view");
  const canEditRecipe = useCan("inventory.edit");
  const { currency } = useLocationMoney();
  const item = useMenuItem(locationId, itemId);
  const categories = useCategories(locationId);
  const taxCategories = useTaxCategories(locationId);
  const groups = useModifierGroups(locationId);
  const save = useSaveMenuItem(locationId);
  const back = `/m/${locationId}/menu`;

  const loading =
    (itemId !== null && item.isPending) || categories.isPending || taxCategories.isPending || groups.isPending;
  const failed = item.error ?? categories.error ?? taxCategories.error ?? groups.error;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button asChild variant="ghost" size="sm">
            <Link href={back}>
              <ArrowLeftIcon aria-hidden className="size-4" />
              {t("backToItems")}
            </Link>
          </Button>
          <h2 className="text-h1 font-bold tracking-tight">
            {itemId ? (item.data?.name ?? t("editItem")) : t("newItem")}
          </h2>
          {item.data?.is_86d ? (
            <Badge tone="danger" icon={<ProhibitIcon aria-hidden className="size-3" />}>
              {t("eightySixBadge")}
            </Badge>
          ) : null}
        </div>
      </div>

      {loading ? (
        <TableSkeleton rows={8} />
      ) : failed ? (
        <LoadError
          error={failed}
          onRetry={() => {
            void item.refetch();
            void categories.refetch();
            void taxCategories.refetch();
            void groups.refetch();
          }}
        />
      ) : (
        <>
          <ItemForm
            key={item.data?.id ?? "new"}
            initial={itemToValues(item.data, currency, categories.data?.[0]?.id ?? "")}
            categories={categories.data ?? []}
            taxCategories={taxCategories.data ?? []}
            modifierGroups={groups.data ?? []}
            canEdit={canEdit}
            pending={save.isPending}
            error={save.error}
            submitLabel={itemId ? t("saveItem") : t("createItem")}
            onSubmit={(body) =>
              save.mutate(
                { id: itemId ?? undefined, body },
                {
                  onSuccess: (saved) => {
                    toast({ tone: "success", title: t("itemSaved", { name: saved.name }) });
                    if (!itemId) router.replace(`/m/${locationId}/menu/items/${saved.id}`);
                  },
                },
              )
            }
          />
          {item.data ? (
            <>
              <LocationPrice locationId={locationId} item={item.data} canEdit={canEdit} />
              {canSeeRecipe ? (
                <RecipeEditor
                  locationId={locationId}
                  owner={{ kind: "item", id: item.data.id }}
                  priceMinor={item.data.effective_price.amount}
                  canEdit={canEditRecipe}
                />
              ) : null}
              <ItemDangerZone
                locationId={locationId}
                item={item.data}
                canEdit={canEdit}
                canEightySix={canEightySix}
                onArchived={() => router.replace(back)}
              />
            </>
          ) : null}
        </>
      )}
    </div>
  );
}

/** MNU-02: this location's price override; clearing it falls back to the base price. */
function LocationPrice({ locationId, item, canEdit }: { locationId: string; item: MenuItem; canEdit: boolean }) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const { currency, symbol } = useLocationMoney();
  const setPrice = useSetItemPriceOverride(locationId);
  const [text, setText] = useState(
    item.price_override ? formatMinorForInput(item.price_override.amount, currency) : "",
  );
  const [error, setError] = useState<string | undefined>();

  const submit = () => {
    const amount = parseMoneyInput(text, currency);
    if (amount === null) {
      setError(t("priceInvalid"));
      return;
    }
    setError(undefined);
    setPrice.mutate(
      { itemId: item.id, amount, currency },
      { onSuccess: () => toast({ tone: "success", title: t("overrideSaved") }) },
    );
  };
  const clear = () =>
    setPrice.mutate(
      { itemId: item.id, amount: null, currency },
      {
        onSuccess: () => {
          setText("");
          toast({ tone: "success", title: t("overrideCleared") });
        },
      },
    );

  return (
    <Card>
      <CardHeader
        title={t("locationPriceTitle")}
        description={t("locationPriceHelp")}
        actions={
          <span className="text-label text-muted">
            {t("basePrice")}: <MoneyText value={item.price} />
          </span>
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-48">
          <MoneyInput
            label={t("priceOverride")}
            symbol={symbol}
            value={text}
            onChange={(e) => setText(e.target.value)}
            error={error}
            disabled={!canEdit}
          />
        </div>
        {canEdit ? (
          <>
            <Button
              variant="primary"
              loading={setPrice.isPending && setPrice.variables?.amount !== null}
              onClick={submit}
            >
              {t("saveOverride")}
            </Button>
            {item.price_override ? (
              <Button loading={setPrice.isPending && setPrice.variables?.amount === null} onClick={clear}>
                {t("clearOverride")}
              </Button>
            ) : null}
          </>
        ) : null}
        <p className="text-label text-muted">
          {t("effectivePrice")}: <MoneyText value={item.effective_price} className="font-semibold text-text" />
        </p>
      </div>
      <div className="mt-3">
        <FormError
          error={setPrice.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
      </div>
    </Card>
  );
}

function ItemDangerZone({
  locationId,
  item,
  canEdit,
  canEightySix,
  onArchived,
}: {
  locationId: string;
  item: MenuItem;
  canEdit: boolean;
  canEightySix: boolean;
  onArchived: () => void;
}) {
  const t = useTranslations("menuAdmin");
  const tc = useTranslations("common");
  const setEightySix = useSetEightySix(locationId);
  const archive = useArchiveMenuItem(locationId);
  const [confirm, setConfirm] = useState(false);
  if (!canEdit && !canEightySix) return null;
  return (
    <Card>
      <CardHeader title={t("availabilityTitle")} description={t("availabilityHelp")} />
      <div className="flex flex-wrap gap-3">
        {canEightySix ? (
          <Button
            variant={item.is_86d ? "primary" : "secondary"}
            icon={<ProhibitIcon aria-hidden className="size-5" />}
            loading={setEightySix.isPending}
            onClick={() =>
              setEightySix.mutate(
                { itemId: item.id, is86d: !item.is_86d },
                {
                  onSuccess: (updated) =>
                    toast({
                      tone: "success",
                      title: updated.is_86d
                        ? t("eightySixed", { name: updated.name })
                        : t("backOn", { name: updated.name }),
                    }),
                  onError: (error) => toast({ tone: "error", title: error.message }),
                },
              )
            }
          >
            {item.is_86d ? t("backOnAction") : t("eightySixAction")}
          </Button>
        ) : null}
        {canEdit ? (
          <Button
            variant="danger"
            icon={<ArchiveIcon aria-hidden className="size-5" />}
            onClick={() => setConfirm(true)}
          >
            {t("archiveItem")}
          </Button>
        ) : null}
      </div>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={t("archiveItemTitle", { name: item.name })}
        body={t("archiveItemBody")}
        confirmLabel={t("archiveItem")}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={archive.isPending}
        onConfirm={() =>
          archive.mutate(item.id, {
            onSuccess: () => {
              setConfirm(false);
              toast({ tone: "success", title: t("itemArchived", { name: item.name }) });
              onArchived();
            },
            onError: (error) => toast({ tone: "error", title: error.message }),
          })
        }
      />
    </Card>
  );
}
