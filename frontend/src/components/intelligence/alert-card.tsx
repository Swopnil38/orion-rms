"use client";

import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { useLocationFormat } from "@/components/staff/use-location-format";
import { MoneyText } from "@/components/ui/money";
import type { Recommendation } from "@/lib/api/intelligence";
import { useSurface } from "@/lib/surface";

import {
  parseDescriptionPayload,
  parseDraftSchedule,
  parsePoPayload,
  parsePricePayload,
  parseQuantity,
  parseWinbackPayload,
  poTotal,
  type DraftShift,
  type PoLine,
  type PoPayload,
} from "./logic";
import { RecommendationCard } from "./recommendation-card";
import { DescriptionCard, PriceChangeCard, WinbackCard } from "./sage-pulse-cards";

/** Picks the preview for the recommendation's kind; unknown kinds get the generic card. */
export function AlertCard({ rec }: { rec: Recommendation }) {
  if (rec.kind === "atlas.purchase_order") {
    const po = parsePoPayload(rec.payload);
    if (po) return <PurchaseOrderCard rec={rec} po={po} />;
  }
  if (rec.kind === "vanguard.draft_schedule") {
    const draft = parseDraftSchedule(rec.payload);
    if (draft) return <DraftScheduleCard rec={rec} shifts={draft.shifts} />;
  }
  if (rec.kind === "sage.price_change") {
    const price = parsePricePayload(rec.payload);
    if (price) return <PriceChangeCard rec={rec} price={price} />;
  }
  if (rec.kind === "sage.description") {
    const draft = parseDescriptionPayload(rec.payload);
    if (draft) return <DescriptionCard rec={rec} draft={draft} />;
  }
  if (rec.kind === "pulse.winback_campaign") {
    const winback = parseWinbackPayload(rec.payload);
    if (winback) return <WinbackCard rec={rec} winback={winback} />;
  }
  return <RecommendationCard rec={rec} />;
}

/** AI-ATLAS: the suggested order. Quantities can be adjusted before approving (creates a draft PO). */
function PurchaseOrderCard({ rec, po }: { rec: Recommendation; po: PoPayload }) {
  const t = useTranslations("intelligence");
  const { location } = useSurface();
  const editable = rec.status === "open" || rec.status === "snoozed";
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const lines: PoLine[] = useMemo(
    () => po.lines.map((l) => ({ ...l, quantity: quantities[l.ingredient_id] ?? l.quantity })),
    [po.lines, quantities],
  );
  const invalid = lines.some((l) => parseQuantity(l.quantity) === null);
  const kept = lines.filter((l) => (parseQuantity(l.quantity) ?? 0) > 0);
  const edited = lines.some((l, i) => l.quantity !== po.lines[i].quantity);
  const total = poTotal(lines);
  return (
    <RecommendationCard
      rec={rec}
      approvePayload={edited ? { supplier_id: po.supplier_id, lines: lines } : undefined}
      approveDisabled={invalid || kept.length === 0}
      evidenceOverride={without(rec.evidence, "lines")}
    >
      <div className="overflow-x-auto">
        <table className="w-full text-label">
          <caption className="sr-only">{t("poLines")}</caption>
          <thead>
            <tr className="text-left text-muted">
              <th scope="col" className="py-1 pr-3 font-medium">
                {t("poItem")}
              </th>
              <th scope="col" className="py-1 pr-3 font-medium">
                {t("poQuantity")}
              </th>
              <th scope="col" className="py-1 text-right font-medium">
                {t("poLineTotal")}
              </th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => {
              const qty = parseQuantity(line.quantity);
              return (
                <tr key={line.ingredient_id} className="border-t border-border">
                  <td className="py-1 pr-3">
                    <span className="font-medium">{line.ingredient_name}</span>
                    <span className="block text-caption text-muted">{line.why}</span>
                  </td>
                  <td className="py-1 pr-3 whitespace-nowrap">
                    {editable ? (
                      <input
                        inputMode="decimal"
                        aria-label={t("poQuantityFor", { name: line.ingredient_name })}
                        aria-invalid={qty === null}
                        value={line.quantity}
                        onChange={(e) => setQuantities((q) => ({ ...q, [line.ingredient_id]: e.target.value }))}
                        className="tabular h-8 w-16 rounded-sm border border-border-strong bg-surface px-2 text-right"
                      />
                    ) : (
                      <span className="tabular">{line.quantity}</span>
                    )}{" "}
                    <span className="text-muted">{line.unit_name}</span>
                  </td>
                  <td className="py-1 text-right">
                    <MoneyText
                      value={{ amount: Math.round((qty ?? 0) * line.unit_price), currency: location.currency }}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr className="border-t border-border-strong font-semibold">
              <th scope="row" colSpan={2} className="py-1 text-left">
                {t("poTotal")}
              </th>
              <td className="py-1 text-right">
                <MoneyText value={{ amount: total, currency: location.currency }} />
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      {invalid ? <p className="text-label text-danger">{t("poInvalid")}</p> : null}
      {edited && !invalid ? <p className="text-caption text-muted">{t("poEdited")}</p> : null}
      <p className="text-caption text-muted">{t("poDraftNote")}</p>
    </RecommendationCard>
  );
}

/** AI-VANGUARD: the proposed week by day. Approving creates draft shifts; it never publishes. */
function DraftScheduleCard({ rec, shifts }: { rec: Recommendation; shifts: DraftShift[] }) {
  const t = useTranslations("intelligence");
  const fmt = useLocationFormat();
  const byDay = useMemo(() => {
    const days = new Map<string, DraftShift[]>();
    for (const s of shifts) {
      const day = new Intl.DateTimeFormat("en-CA", { timeZone: fmt.timeZone }).format(new Date(s.starts_at));
      days.set(day, [...(days.get(day) ?? []), s]);
    }
    return [...days.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [shifts, fmt.timeZone]);
  const open = shifts.filter((s) => s.user_id === null).length;
  return (
    <RecommendationCard rec={rec} evidenceOverride={without(rec.evidence, "needs")}>
      <details className="rounded-md bg-surface-sunken/60 p-3">
        <summary className="cursor-pointer text-label font-semibold">
          {t("draftShifts", { count: shifts.length, open })}
        </summary>
        <ul className="mt-2 flex flex-col gap-3">
          {byDay.map(([day, list]) => (
            <li key={day}>
              <h3 className="text-label font-semibold">{fmt.dayLong(day)}</h3>
              <ul className="mt-1 flex flex-col gap-1 text-label">
                {list.map((s, i) => (
                  <li key={`${s.starts_at}-${s.role}-${i}`} className="flex flex-wrap gap-x-2">
                    <span className="tabular">{fmt.timeRange(s.starts_at, s.ends_at)}</span>
                    <span>{s.role}</span>
                    <span className={s.user_id === null ? "font-medium text-warning" : "text-muted"}>
                      {s.user_id === null ? t("draftOpen", { why: s.why_open }) : s.user_name}
                    </span>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </details>
      <p className="text-caption text-muted">{t("draftNote")}</p>
    </RecommendationCard>
  );
}

/** The preview already shows the per-line detail, so the evidence list keeps only the headline facts. */
function without(evidence: unknown, omit: string): unknown {
  if (typeof evidence !== "object" || evidence === null || Array.isArray(evidence)) return evidence;
  return Object.fromEntries(Object.entries(evidence).filter(([key]) => key !== omit));
}
