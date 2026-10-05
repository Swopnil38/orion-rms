"use client";

import { ArmchairIcon, CakeIcon, NoteIcon, WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Stepper } from "@/components/floor/fields";
import { AllergyBand, GuestSummary } from "@/components/guests/guest-summary";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TableSuggestions } from "@/components/intelligence/host-hooks";
import type { TableState } from "@/lib/api/floor";

import { draftGuestId, draftName, seatFit, type SeatDraft } from "./seat-draft";

/**
 * The party being seated: covers, the tables tapped on the map (several = combined), fit
 * warnings, and the guest's allergies, notes and visit history (J-05: seen at seating).
 */
export function SeatPanel({
  draft,
  covers,
  onCovers,
  selectedIds,
  rows,
  onConfirm,
  onCancel,
  onPickSuggestion,
}: {
  draft: SeatDraft;
  covers: number;
  onCovers: (covers: number) => void;
  selectedIds: readonly string[];
  rows: readonly TableState[];
  onConfirm: () => void;
  onCancel: () => void;
  /** Selects a suggested table on the map (AI-HOST); omit to hide suggestions. */
  onPickSuggestion?: (tableId: string) => void;
}) {
  const t = useTranslations("fohHost");
  const fit = seatFit(rows, selectedIds, covers);
  const guestId = draftGuestId(draft);
  const name = draftName(draft);
  const reservation = draft.kind === "reservation" ? draft.reservation : null;
  const blocked = selectedIds.length === 0 || !fit.combinable;

  return (
    <Card className="flex flex-col gap-4 border-focus p-4" role="region" aria-label={t("seatingRegion")}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 className="text-h2 font-semibold">{name ? t("seatingName", { name }) : t("seatingWalkIn")}</h2>
          <p className="text-muted" aria-live="polite">
            {selectedIds.length
              ? t("seatingTables", { tables: fit.names, seats: fit.capacity })
              : t("seatingTapTables")}
          </p>
        </div>
        <Stepper
          label={t("covers")}
          value={covers}
          onChange={onCovers}
          max={200}
          decrementLabel={t("fewerCovers")}
          incrementLabel={t("moreCovers")}
        />
      </div>

      {onPickSuggestion ? (
        <TableSuggestions covers={covers} selectedIds={selectedIds} onPick={onPickSuggestion} />
      ) : null}

      {fit.tooSmall || !fit.combinable || fit.reservedForOthers ? (
        <ul className="flex flex-col gap-1" aria-live="polite">
          {!fit.combinable ? (
            <li className="flex items-center gap-2 font-medium text-danger">
              <WarningIcon aria-hidden weight="bold" className="size-5" />
              {t("notCombinable")}
            </li>
          ) : null}
          {fit.tooSmall ? (
            <li className="flex items-center gap-2 font-medium text-warning">
              <WarningIcon aria-hidden weight="bold" className="size-5" />
              {t("tooSmall", { seats: fit.capacity, covers })}
            </li>
          ) : null}
          {fit.reservedForOthers && draft.kind !== "reservation" ? (
            <li className="flex items-center gap-2 font-medium text-warning">
              <WarningIcon aria-hidden weight="bold" className="size-5" />
              {t("reservedSoon")}
            </li>
          ) : null}
        </ul>
      ) : null}

      {reservation ? (
        <div className="flex flex-col gap-2">
          <AllergyBand allergies={reservation.guest_allergies} />
          <div className="flex flex-wrap gap-2">
            {reservation.occasion ? (
              <Badge tone="info" icon={<CakeIcon aria-hidden className="size-3" />}>
                {reservation.occasion}
              </Badge>
            ) : null}
            {reservation.tags.map((tag) => (
              <Badge key={tag}>{tag}</Badge>
            ))}
          </div>
          {reservation.notes ? (
            <p className="flex gap-2 rounded-sm bg-surface-sunken p-3">
              <NoteIcon aria-hidden className="mt-1 size-4 shrink-0 text-muted" />
              <span className="whitespace-pre-line">{reservation.notes}</span>
            </p>
          ) : null}
        </div>
      ) : null}

      {guestId ? (
        <details className="rounded-sm border border-border p-3" open={draft.kind !== "reservation"}>
          <summary className="cursor-pointer font-semibold">{t("guestProfile")}</summary>
          <div className="mt-3">
            <GuestSummary guestId={guestId} />
          </div>
        </details>
      ) : null}

      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancelSeating")}</Button>
        <Button
          variant="primary"
          size="xl"
          icon={<ArmchairIcon aria-hidden weight="bold" className="size-6" />}
          disabled={blocked}
          onClick={onConfirm}
        >
          {selectedIds.length ? t("seatAt", { tables: fit.names }) : t("seat")}
        </Button>
      </div>
    </Card>
  );
}
