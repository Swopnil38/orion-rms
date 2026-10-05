"use client";

import { DnaIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { MoneyText } from "@/components/ui/money";
import { QueryState } from "@/components/staff/query-state";
import { useGuestDna, type GuestDna } from "@/lib/api/engagement";
import { useSurface } from "@/lib/surface";

import { visitRhythm } from "./dna-math";

/**
 * GST-02: one profile built from visits, checks, QR orders and loyalty. Favorites, spend, rhythm,
 * where and with whom they like to sit, whether we may market to them, and the churn flag.
 */
export function GuestDnaCard({ guestId }: { guestId: string }) {
  const t = useTranslations("guestDna");
  const { location } = useSurface();
  const dna = useGuestDna(location.id, guestId);
  return (
    <Card aria-labelledby="guest-dna-title">
      <CardHeader
        title={
          <span id="guest-dna-title" className="flex items-center gap-2">
            <DnaIcon aria-hidden className="size-5" />
            {t("title")}
          </span>
        }
        description={t("description")}
      />
      <QueryState query={dna} rows={3}>
        {(data) => <DnaBody dna={data} />}
      </QueryState>
    </Card>
  );
}

function Stat({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-caption text-muted">{label}</dt>
      <dd className="tabular text-body font-semibold">{children}</dd>
    </div>
  );
}

function DnaBody({ dna }: { dna: GuestDna }) {
  const t = useTranslations("guestDna");
  const format = useFormatter();
  const { location } = useSurface();
  const date = (iso: string | null) =>
    iso ? format.dateTime(new Date(iso), { dateStyle: "medium", timeZone: location.timezone }) : t("never");
  const rhythm = visitRhythm(dna.average_days_between_visits, dna.visits_per_month);
  const prefs = dna.preferences;
  const hasPrefs =
    prefs !== null && (prefs.favorite_items.length > 0 || prefs.preferred_server || prefs.preferred_section);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap gap-2">
        <Badge tone={dna.consent.marketing ? "success" : "neutral"}>
          {dna.consent.marketing ? t("consentYes") : t("consentNo")}
        </Badge>
        {dna.churn?.at_risk ? <Badge tone="warning">{t("atRisk")}</Badge> : null}
        {dna.loyalty ? <Badge tone="info">{t("tier", { tier: dna.loyalty.tier })}</Badge> : null}
        {dna.tags.map((tag) => (
          <Badge key={tag}>{tag}</Badge>
        ))}
      </div>

      <dl className="grid grid-cols-2 gap-4 md:grid-cols-3">
        <Stat label={t("visits")}>{dna.visit_count}</Stat>
        <Stat label={t("lifetimeSpend")}>
          <MoneyText value={dna.lifetime_spend} />
        </Stat>
        <Stat label={t("averageSpend")}>
          <MoneyText value={dna.average_spend} />
        </Stat>
        <Stat label={t("firstVisit")}>{date(dna.first_visit_at)}</Stat>
        <Stat label={t("lastVisit")}>{date(dna.last_visit_at)}</Stat>
        <Stat label={t("noShows")}>{dna.no_show_count}</Stat>
        <Stat label={t("rhythm")}>
          {rhythm.kind === "none"
            ? t("rhythmNone")
            : rhythm.kind === "days"
              ? t("rhythmDays", { days: rhythm.days })
              : t("rhythmMonthly", { count: rhythm.perMonth })}
        </Stat>
        <Stat label={t("visitsPerMonth")}>{format.number(dna.visits_per_month, { maximumFractionDigits: 1 })}</Stat>
      </dl>

      {dna.churn?.at_risk ? (
        <p className="rounded-md bg-warning-bg p-3 text-label text-warning">
          {t("atRiskBody", {
            days: dna.churn.days_since_last_visit ?? 0,
            usual: dna.churn.usual_days_between_visits ?? 0,
          })}
        </p>
      ) : null}

      <section aria-label={t("preferences")} className="flex flex-col gap-2">
        <h4 className="text-label font-semibold">{t("preferences")}</h4>
        {hasPrefs && prefs ? (
          <>
            {prefs.favorite_items.length > 0 ? (
              <div>
                <p className="text-caption text-muted">{t("favorites")}</p>
                <ol className="mt-1 flex flex-wrap gap-2">
                  {prefs.favorite_items.map((item) => (
                    <li key={item.name}>
                      <Badge tone="ai">{t("favoriteItem", { name: item.name, count: item.quantity })}</Badge>
                    </li>
                  ))}
                </ol>
              </div>
            ) : null}
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {prefs.preferred_server ? <Stat label={t("preferredServer")}>{prefs.preferred_server}</Stat> : null}
              {prefs.preferred_section ? <Stat label={t("preferredSection")}>{prefs.preferred_section}</Stat> : null}
              {prefs.preferred_location ? <Stat label={t("preferredLocation")}>{prefs.preferred_location}</Stat> : null}
            </dl>
          </>
        ) : (
          <p className="text-muted">{t("noPreferences")}</p>
        )}
      </section>
    </div>
  );
}
