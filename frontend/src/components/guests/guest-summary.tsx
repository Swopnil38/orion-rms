"use client";

import { NoteIcon, TagIcon, WarningOctagonIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";

import { FormError } from "@/components/auth/form-error";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { useGuest, type GuestDetail } from "@/lib/api/guests";
import { useSurface } from "@/lib/surface";

/** Allergy band: the one place a solid danger fill is used (Design System §2.3). */
export function AllergyBand({ allergies }: { allergies: readonly string[] }) {
  const t = useTranslations("fohGuests");
  if (!allergies.length) return null;
  return (
    <p className="flex items-center gap-2 rounded-sm bg-danger px-3 py-2 font-semibold text-inverse">
      <WarningOctagonIcon aria-hidden weight="bold" className="size-5 shrink-0" />
      {t("allergiesLine", { allergies: allergies.join(", ") })}
    </p>
  );
}

/** What the host needs at seating: allergies, notes, tags and visit history (GST-01, J-05). */
export function GuestSummaryView({ guest, visitLimit = 3 }: { guest: GuestDetail; visitLimit?: number }) {
  const t = useTranslations("fohGuests");
  const format = useFormatter();
  const { location } = useSurface();
  return (
    <div className="flex flex-col gap-3">
      <AllergyBand allergies={guest.allergies} />
      <div className="flex flex-wrap gap-2">
        <Badge tone="info">{t("visits", { count: guest.visit_count })}</Badge>
        {guest.no_show_count ? <Badge tone="warning">{t("noShows", { count: guest.no_show_count })}</Badge> : null}
        {guest.tags.map((tag) => (
          <Badge key={tag} icon={<TagIcon aria-hidden className="size-3" />}>
            {tag}
          </Badge>
        ))}
      </div>
      {guest.notes ? (
        <p className="flex gap-2 rounded-sm bg-surface-sunken p-3">
          <NoteIcon aria-hidden className="mt-1 size-4 shrink-0 text-muted" />
          <span className="whitespace-pre-line">{guest.notes}</span>
        </p>
      ) : null}
      {guest.visits.length ? (
        <div>
          <h4 className="mb-1 text-label font-semibold text-muted">{t("recentVisits")}</h4>
          <ul className="flex flex-col gap-1 text-label">
            {guest.visits.slice(0, visitLimit).map((visit) => (
              <li key={visit.id} className="flex justify-between gap-2">
                <span>
                  {format.dateTime(new Date(visit.visited_at), {
                    dateStyle: "medium",
                    timeZone: location.timezone,
                  })}
                  {" · "}
                  {visit.location_name}
                </span>
                <span className="tabular text-muted">{t("coversCount", { count: visit.covers })}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="text-label text-muted">{t("firstVisit")}</p>
      )}
    </div>
  );
}

export function GuestSummary({ guestId }: { guestId: string }) {
  const tc = useTranslations("common");
  const { location } = useSurface();
  const guest = useGuest(location.id, guestId);
  if (guest.isPending) return <Spinner label={tc("loading")} />;
  if (guest.isError) {
    return (
      <FormError error={guest.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
    );
  }
  return <GuestSummaryView guest={guest.data} />;
}
