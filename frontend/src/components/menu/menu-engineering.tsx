"use client";

import { ChartScatterIcon, ShieldStarIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { AlertsFeed } from "@/components/intelligence/alerts-feed";
import { MutationError, QueryState } from "@/components/staff/query-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { StatStrip, StatTile } from "@/components/ui/stat-strip";
import { toast } from "@/components/ui/toast";
import {
  useDraftDescription,
  useMenuMatrix,
  useSaveUpsellSettings,
  useUpsellSettings,
  type MatrixRow,
  type MenuMatrix,
  type Quadrant,
} from "@/lib/api/sage";
import { useCan, useSurface } from "@/lib/surface";

import { groupByQuadrant, suggestedAction, totalMargin } from "./engineering-logic";
import { MatrixScatter } from "./matrix-scatter";

const TONE: Record<Quadrant, "success" | "warning" | "info" | "danger"> = {
  star: "success",
  plowhorse: "warning",
  puzzle: "info",
  dog: "danger",
};

/** Popularity runs left to right, margin bottom to top: puzzles top-left, stars top-right. */
const GRID_ORDER: readonly Quadrant[] = ["puzzle", "star", "dog", "plowhorse"];

/**
 * MNU-06 (AI-SAGE): every item placed as star, plowhorse, puzzle or dog from 28 days of sales and
 * today's plate cost, with what to do about it. Price and description suggestions come through the
 * alerts feed below and change nothing until a person approves them.
 */
export function MenuEngineering() {
  const t = useTranslations("menuEngineering");
  const { location } = useSurface();
  const canAlerts = useCan("alerts.view");
  const canEdit = useCan("menu.edit");
  const matrix = useMenuMatrix(location.id);
  return (
    <div className="flex flex-col gap-8">
      <QueryState query={matrix} rows={4}>
        {(data) => <MatrixView matrix={data} canEdit={canEdit} />}
      </QueryState>
      {canAlerts ? (
        <section aria-labelledby="sage-suggestions">
          <h2 id="sage-suggestions" className="mb-1 text-h2 font-semibold">
            {t("suggestionsTitle")}
          </h2>
          <p className="mb-4 text-body text-muted">{t("suggestionsHelp")}</p>
          <AlertsFeed
            fixedDomain="sage"
            emptyTitle={t("suggestionsEmptyTitle")}
            emptyBody={t("suggestionsEmptyBody")}
          />
        </section>
      ) : null}
      {canEdit ? <UpsellSettingsCard /> : null}
    </div>
  );
}

function MatrixView({ matrix, canEdit }: { matrix: MenuMatrix; canEdit: boolean }) {
  const t = useTranslations("menuEngineering");
  const format = useFormatter();
  const groups = groupByQuadrant(matrix.rows);
  const period = `${format.dateTime(new Date(`${matrix.period_start}T12:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })} – ${format.dateTime(new Date(`${matrix.period_end}T12:00:00Z`), { dateStyle: "medium", timeZone: "UTC" })}`;

  if (matrix.rows.length === 0) {
    return (
      <EmptyState
        icon={<ChartScatterIcon className="size-10" />}
        title={t("notEnoughTitle")}
        body={matrix.message || t("notEnoughBody")}
      />
    );
  }
  return (
    <section aria-labelledby="matrix-title" className="flex flex-col gap-4">
      <div>
        <h2 id="matrix-title" className="text-h2 font-semibold tracking-tight">
          {t("matrixTitle")}
        </h2>
        <p className="text-body text-muted">{t("matrixHelp", { period, units: format.number(matrix.total_units) })}</p>
        <p className="text-label text-muted">
          {t("thresholds", {
            popular: format.number(matrix.popularity_threshold_bp / 10_000, {
              style: "percent",
              maximumFractionDigits: 1,
            }),
          })}{" "}
          <MoneyText value={matrix.margin_threshold} />
        </p>
      </div>
      <StatStrip label={t("statsLabel")}>
        <StatTile label={t("quadrant.star")} value={groups.star.length} tone="success" hint={t("statStarHint")} />
        <StatTile label={t("quadrant.plowhorse")} value={groups.plowhorse.length} hint={t("statPlowhorseHint")} />
        <StatTile label={t("quadrant.puzzle")} value={groups.puzzle.length} hint={t("statPuzzleHint")} />
        <StatTile label={t("quadrant.dog")} value={groups.dog.length} hint={t("statDogHint")} />
      </StatStrip>
      <Card>
        <MatrixScatter matrix={matrix} />
        <p className="mt-3 text-caption text-muted">{t("axes")}</p>
      </Card>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {GRID_ORDER.map((q) => (
          <QuadrantCard key={q} quadrant={q} rows={groups[q]} canEdit={canEdit} />
        ))}
      </div>
      {matrix.unclassified.length > 0 ? (
        <Card>
          <CardHeader title={t("unclassifiedTitle")} description={t("unclassifiedHelp")} />
          <ul className="flex flex-col gap-1 text-body">
            {matrix.unclassified.map((u) => (
              <li key={u.item_id}>
                <span className="font-medium">{u.name}</span>
                <span className="text-muted"> · {u.reason === "no_recipe" ? t("reasonNoRecipe") : u.reason}</span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </section>
  );
}

function QuadrantCard({ quadrant, rows, canEdit }: { quadrant: Quadrant; rows: MatrixRow[]; canEdit: boolean }) {
  const t = useTranslations("menuEngineering");
  const format = useFormatter();
  const { location } = useSurface();
  const draft = useDraftDescription(location.id);
  const [drafting, setDrafting] = useState<string | null>(null);
  const id = `quadrant-${quadrant}`;
  return (
    <Card aria-labelledby={id} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 id={id} className="flex items-center gap-2 text-h3 font-semibold">
            {t(`quadrant.${quadrant}`)}
            <Badge tone={TONE[quadrant]}>{t("itemCount", { count: rows.length })}</Badge>
          </h3>
          <p className="text-label text-muted">{t(`quadrantHelp.${quadrant}`)}</p>
        </div>
        <div className="text-right">
          <p className="text-caption text-muted">{t("totalMargin")}</p>
          <MoneyText value={{ amount: totalMargin(rows), currency: location.currency }} className="font-semibold" />
        </div>
      </div>
      <p className="rounded-sm bg-surface-sunken p-2 text-label">
        <ShieldStarIcon aria-hidden className="mr-1 inline size-4 align-text-bottom" />
        {t(`action.${suggestedAction(quadrant)}`)}
      </p>
      {rows.length === 0 ? (
        <p className="text-muted">{t("noneInQuadrant")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-label">
            <caption className="sr-only">{t(`quadrant.${quadrant}`)}</caption>
            <thead>
              <tr className="text-left text-muted">
                <th scope="col" className="py-1 pr-3 font-medium">
                  {t("item")}
                </th>
                <th scope="col" className="py-1 pr-3 text-right font-medium">
                  {t("units")}
                </th>
                <th scope="col" className="py-1 pr-3 text-right font-medium">
                  {t("margin")}
                </th>
                <th scope="col" className="py-1 text-right font-medium">
                  {t("foodCost")}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.item_id} className="border-t border-border align-top">
                  <th scope="row" className="py-1 pr-3 text-left font-medium">
                    {r.name}
                    <span className="block text-caption font-normal text-muted">{r.category}</span>
                    {quadrant === "puzzle" && canEdit ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="mt-1"
                        aria-label={t("draftFor", { name: r.name })}
                        loading={draft.isPending && drafting === r.item_id}
                        onClick={() => {
                          setDrafting(r.item_id);
                          draft.mutate(r.item_id, {
                            onSuccess: () => toast({ tone: "success", title: t("draftedToast", { name: r.name }) }),
                          });
                        }}
                      >
                        {t("draftDescription")}
                      </Button>
                    ) : null}
                  </th>
                  <td className="tabular py-1 pr-3 text-right">{format.number(r.units)}</td>
                  <td className="py-1 pr-3 text-right">
                    <MoneyText value={r.margin} />
                    <span className="block text-caption text-muted">
                      <MoneyText value={r.price} />
                    </span>
                  </td>
                  <td className="tabular py-1 text-right">
                    {format.number(r.food_cost_bp / 10_000, { style: "percent", maximumFractionDigits: 1 })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {quadrant === "puzzle" ? <MutationError error={draft.error} /> : null}
    </Card>
  );
}

function UpsellSettingsCard() {
  const t = useTranslations("menuEngineering");
  const { location } = useSurface();
  const settings = useUpsellSettings(location.id);
  const save = useSaveUpsellSettings(location.id);
  return (
    <Card>
      <CardHeader title={t("upsellTitle")} description={t("upsellHelp")} />
      <QueryState query={settings} rows={1}>
        {(data) => (
          <div className="flex flex-col gap-2">
            <CheckboxField
              label={t("upsellEnabled")}
              description={t("upsellEnabledHelp")}
              checked={data.upsell_enabled}
              disabled={save.isPending}
              onChange={(e) =>
                save.mutate(e.target.checked, {
                  onSuccess: (saved) =>
                    toast({ tone: "success", title: saved.upsell_enabled ? t("upsellOn") : t("upsellOff") }),
                })
              }
            />
            <MutationError error={save.error} />
          </div>
        )}
      </QueryState>
    </Card>
  );
}
