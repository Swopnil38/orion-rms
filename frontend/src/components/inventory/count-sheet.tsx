"use client";

import { ArrowLeftIcon, CheckCircleIcon, PaperPlaneTiltIcon, TrashIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { MoneyText } from "@/components/ui/money";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import {
  useCount,
  useCountAction,
  useIngredients,
  useRecordCounts,
  useZones,
  type CountAction,
  type Ingredient,
  type StockCountDetail,
} from "@/lib/api/inventory";
import { formatQuantity, isDecimal } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { cn } from "@/lib/cn";
import { useCan, useMinor } from "@/lib/surface";

import { COUNT_STATUS_TONE } from "./count-list";
import { trimZeros } from "@/components/menu/recipe-editor";

/** INV-05 / J-07: enter counts for a zone, see variance vs theoretical, manager approves. */
export function CountSheet({ locationId, countId }: { locationId: string; countId: string }) {
  const t = useTranslations("inventoryAdmin");
  const count = useCount(locationId, countId);
  const ingredients = useIngredients(locationId);
  const zones = useZones(locationId);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <Button asChild variant="ghost" size="sm">
          <Link href={`/m/${locationId}/inventory/counts`}>
            <ArrowLeftIcon aria-hidden className="size-4" />
            {t("backToCounts")}
          </Link>
        </Button>
        <h2 className="text-h1 font-bold tracking-tight">
          {count.data?.storage_zone_id
            ? t("countOfZone", {
                zone: zones.data?.find((z) => z.id === count.data?.storage_zone_id)?.name ?? "",
              })
            : t("countAllZones")}
        </h2>
        {count.data ? (
          <Badge tone={COUNT_STATUS_TONE[count.data.status]}>{t(`countStatus.${count.data.status}`)}</Badge>
        ) : null}
      </div>
      {count.isPending || ingredients.isPending ? (
        <TableSkeleton rows={8} />
      ) : count.isError || ingredients.isError ? (
        <LoadError
          error={count.error ?? ingredients.error}
          onRetry={() => {
            void count.refetch();
            void ingredients.refetch();
          }}
        />
      ) : (
        <CountBody locationId={locationId} count={count.data} ingredients={ingredients.data} />
      )}
    </div>
  );
}

function CountBody({
  locationId,
  count,
  ingredients,
}: {
  locationId: string;
  count: StockCountDetail;
  ingredients: Ingredient[];
}) {
  const t = useTranslations("inventoryAdmin");
  const tc = useTranslations("common");
  const minor = useMinor();
  const { locale } = useLocationMoney();
  const canApprove = useCan("inventory.approve_count");
  const record = useRecordCounts(locationId);
  const action = useCountAction(locationId);
  const [confirm, setConfirm] = useState<CountAction | null>(null);
  const isOpen = count.status === "open";
  const inZone = useMemo(
    () => ingredients.filter((i) => !count.storage_zone_id || i.stock?.storage_zone_id === count.storage_zone_id),
    [ingredients, count.storage_zone_id],
  );
  const recorded = useMemo(
    () => new Map(count.lines.map((l) => [l.ingredient_id, trimZeros(l.counted)])),
    [count.lines],
  );
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(recorded));
  const [showErrors, setShowErrors] = useState(false);
  const invalid = (id: string) => {
    const v = values[id]?.trim() ?? "";
    return v !== "" && !isDecimal(v);
  };

  const save = (then?: () => void) => {
    setShowErrors(true);
    if (inZone.some((i) => invalid(i.id))) return;
    const lines = inZone
      .filter((i) => (values[i.id]?.trim() ?? "") !== "" && values[i.id] !== recorded.get(i.id))
      .map((i) => ({ ingredient_id: i.id, counted_quantity: values[i.id]!.trim() }));
    if (lines.length === 0) {
      then?.();
      return;
    }
    record.mutate(
      { countId: count.id, lines },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("countsSaved", { count: lines.length }) });
          then?.();
        },
      },
    );
  };

  const run = (kind: CountAction) =>
    action.mutate(
      { countId: count.id, action: kind },
      {
        onSuccess: () => {
          setConfirm(null);
          toast({ tone: "success", title: t(`countDone.${kind}`) });
        },
        onError: (e) => toast({ tone: "error", title: e.message }),
      },
    );

  const totalValue = count.lines.reduce((sum, l) => sum + l.variance_value.amount, 0);

  return (
    <>
      {isOpen ? (
        <Card>
          <CardHeader title={t("enterCounts")} description={t("enterCountsHelp")} />
          {inZone.length === 0 ? (
            <p className="text-muted">{t("zoneEmpty")}</p>
          ) : (
            <ul className="grid gap-x-6 gap-y-2 md:grid-cols-2">
              {inZone.map((i) => (
                <li key={i.id} className="flex items-center justify-between gap-3 border-b border-border py-2">
                  <span className="flex flex-col">
                    <span className="font-medium">{i.name}</span>
                    {recorded.has(i.id) ? <span className="text-caption text-success">{t("counted")}</span> : null}
                  </span>
                  <div className="w-40">
                    <CellInput
                      label={t("countedQuantityN", { name: i.name })}
                      inputMode="decimal"
                      value={values[i.id] ?? ""}
                      suffix={t(`units.${i.base_unit}`)}
                      onChange={(e) => setValues((v) => ({ ...v, [i.id]: e.target.value }))}
                      error={showErrors && invalid(i.id) ? t("quantityInvalid") : undefined}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-4">
            <FormError
              error={record.error}
              fallback={tc("errorGeneric")}
              referenceLabel={(id) => tc("reference", { id })}
            />
          </div>
          <div className="mt-4 flex flex-wrap justify-end gap-2">
            <Button loading={record.isPending && confirm === null} onClick={() => save()}>
              {t("saveCounts")}
            </Button>
            <Button
              variant="primary"
              icon={<PaperPlaneTiltIcon aria-hidden className="size-5" />}
              onClick={() => save(() => setConfirm("submit"))}
            >
              {t("submitCount")}
            </Button>
          </div>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title={t("varianceTitle")}
          description={t("varianceHelp")}
          actions={
            <span className="text-label text-muted">
              {t("varianceTotal")}:{" "}
              <MoneyText
                value={minor(totalValue)}
                className={cn("font-semibold", totalValue < 0 ? "text-danger" : "text-text")}
              />
            </span>
          }
        />
        {count.lines.length === 0 ? (
          <p className="text-muted">{t("varianceEmpty")}</p>
        ) : (
          <Table aria-label={t("varianceTitle")}>
            <THead>
              <Tr>
                <Th>{t("ingredient")}</Th>
                <Th numeric>{t("expected")}</Th>
                <Th numeric>{t("countedHeader")}</Th>
                <Th numeric>{t("variance")}</Th>
                <Th numeric>{t("varianceValue")}</Th>
              </Tr>
            </THead>
            <TBody>
              {count.lines.map((l) => {
                const unit = t(`units.${l.base_unit as Ingredient["base_unit"]}`);
                const negative = l.variance.trim().startsWith("-");
                const zero = /^-?0(\.0+)?$/.test(l.variance.trim());
                return (
                  <Tr key={l.ingredient_id}>
                    <Td className="font-medium">{l.ingredient_name}</Td>
                    <Td numeric>{t("qtyUnit", { qty: formatQuantity(l.expected, locale), unit })}</Td>
                    <Td numeric>{t("qtyUnit", { qty: formatQuantity(l.counted, locale), unit })}</Td>
                    <Td numeric className={cn(negative && "text-danger")}>
                      {!negative && !zero ? "+" : ""}
                      {t("qtyUnit", { qty: formatQuantity(l.variance, locale), unit })}
                    </Td>
                    <Td numeric className={cn(l.variance_value.amount < 0 && "text-danger")}>
                      <MoneyText value={l.variance_value} />
                    </Td>
                  </Tr>
                );
              })}
            </TBody>
          </Table>
        )}
        {count.status === "submitted" ? (
          canApprove ? (
            <div className="mt-4 flex flex-wrap justify-end gap-2">
              <Button
                variant="ghost"
                icon={<TrashIcon aria-hidden className="size-5" />}
                onClick={() => setConfirm("discard")}
              >
                {t("discardCount")}
              </Button>
              <Button
                variant="primary"
                icon={<CheckCircleIcon aria-hidden className="size-5" />}
                onClick={() => setConfirm("approve")}
              >
                {t("approveCount")}
              </Button>
            </div>
          ) : (
            <p className="mt-4 text-label text-muted">{t("awaitingApproval")}</p>
          )
        ) : null}
        {count.status === "approved" ? <p className="mt-4 text-label text-success">{t("approvedNote")}</p> : null}
      </Card>

      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
        tone={confirm === "discard" ? "danger" : "primary"}
        title={confirm ? t(`countConfirm.${confirm}.title`) : ""}
        body={confirm ? t(`countConfirm.${confirm}.body`) : ""}
        confirmLabel={confirm ? t(`countConfirm.${confirm}.action`) : ""}
        cancelLabel={tc("cancel")}
        closeLabel={tc("close")}
        pending={action.isPending}
        onConfirm={() => confirm && run(confirm)}
      />
    </>
  );
}
