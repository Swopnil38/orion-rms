"use client";

import { SparkleIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useTableSuggestions, type NoShowRisk, type WaitEta } from "@/lib/api/intelligence";
import { useSurface } from "@/lib/surface";

import { riskTone } from "./logic";

/**
 * AI-HOST at seating: ranked tables for the party, each with the reasons, plus the predicted
 * turn time. Picking one only selects it on the map; the host still confirms the seating.
 */
export function TableSuggestions({
  covers,
  selectedIds,
  onPick,
}: {
  covers: number;
  selectedIds: readonly string[];
  onPick: (tableId: string) => void;
}) {
  const t = useTranslations("intelligenceHost");
  const tc = useTranslations("common");
  const format = useFormatter();
  const { location } = useSurface();
  const query = useTableSuggestions(location.id, covers);
  const time = (iso: string) =>
    format.dateTime(new Date(iso), { hour: "numeric", minute: "2-digit", timeZone: location.timezone });

  return (
    <section aria-label={t("suggestTitle")} className="flex flex-col gap-2 rounded-md bg-ai-bg p-3">
      <h3 className="flex items-center gap-2 text-label font-semibold text-ai">
        <SparkleIcon aria-hidden weight="fill" className="size-4" />
        {t("suggestTitle")}
        <span className="font-normal text-muted">{t("suggestHelp", { size: covers })}</span>
      </h3>
      {query.isPending ? (
        <Spinner label={tc("loading")} className="size-5" />
      ) : query.isError ? (
        <p role="alert" className="text-label text-muted">
          {t("suggestLoadError")}
        </p>
      ) : (
        <>
          {query.data.tables.length === 0 ? (
            <p className="text-label">{query.data.message || t("suggestEmpty")}</p>
          ) : (
            <ol className="flex flex-col gap-2">
              {query.data.tables.slice(0, 3).map((table) => (
                <li key={table.table_id} className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-col">
                    <span className="font-semibold">
                      {table.name}
                      {table.section_name ? (
                        <span className="font-normal text-muted"> · {table.section_name}</span>
                      ) : null}
                    </span>
                    <span className="text-caption text-muted">
                      {[
                        t("suggestSeats", { min: table.seats_min, max: table.seats_max }),
                        table.free_until ? t("suggestFreeUntil", { time: time(table.free_until) }) : null,
                        ...table.reasons,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </div>
                  <Button
                    size="sm"
                    variant={selectedIds.includes(table.table_id) ? "primary" : "secondary"}
                    aria-pressed={selectedIds.includes(table.table_id)}
                    onClick={() => onPick(table.table_id)}
                  >
                    {t("suggestUse", { name: table.name })}
                  </Button>
                </li>
              ))}
            </ol>
          )}
          <p className="text-caption text-muted">
            {t("predictedTurn", {
              size: covers,
              minutes: query.data.predicted_turn.minutes,
              samples: query.data.predicted_turn.samples,
            })}
          </p>
        </>
      )}
    </section>
  );
}

/** The ETA a waiting party is shown: minutes, or "ready now", with the reason behind the estimate. */
export function WaitEtaLine({ eta }: { eta: WaitEta | undefined }) {
  const t = useTranslations("intelligenceHost");
  if (!eta) return null;
  return (
    <p className="flex flex-wrap items-center gap-2 text-label">
      <Badge tone="ai" icon={<SparkleIcon aria-hidden className="size-3" />}>
        {eta.eta_minutes === null
          ? t("etaUnknown")
          : eta.eta_minutes <= 0
            ? t("etaNow")
            : t("etaMinutes", { minutes: eta.eta_minutes })}
      </Badge>
      {eta.explanation ? <span className="text-muted">{eta.explanation}</span> : null}
    </p>
  );
}

/** A reservation's no-show risk; low risk stays quiet, and the score and reasons are one hover away. */
export function NoShowRiskBadge({ risk, detailed = false }: { risk: NoShowRisk | undefined; detailed?: boolean }) {
  const t = useTranslations("intelligenceHost");
  if (!risk || (risk.level === "low" && !detailed)) return null;
  const reasons = risk.reasons
    .filter((r) => r.points !== 0)
    .map((r) => t("riskPoints", { detail: r.detail, points: r.points }));
  return (
    <span className="flex flex-col items-start gap-1">
      <Badge tone={riskTone(risk.level)} title={t("riskScore", { score: risk.score })}>
        {t(`riskBadge.${risk.level}`)}
      </Badge>
      {detailed && reasons.length ? (
        <span className="text-caption text-muted">{t("riskReasons", { reasons: reasons.join("; ") })}</span>
      ) : null}
    </span>
  );
}
