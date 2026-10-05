"use client";

import { StarIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { SettingsCard } from "@/components/loyalty/settings-card";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { QueryState } from "@/components/staff/query-state";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useFeedback, useFeedbackSummary, type FeedbackSummary } from "@/lib/api/engagement";
import { useCan, useSurface } from "@/lib/surface";

import { AlertsFeed } from "./alerts-feed";
import { averageRating, distributionBars, responseRatePercent } from "./pulse-logic";

/**
 * AI-PULSE (GST-04, GST-05): regulars who have gone quiet with a win-back draft to review, what
 * guests say after a visit, and the survey settings. PULSE proposes; a person sends.
 */
export function PulsePage() {
  const t = useTranslations("intelligencePulse");
  const canFeedback = useCan("feedback.view");
  const canAlerts = useCan("alerts.view");
  const canManage = useCan("loyalty.manage");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <div className="flex flex-col gap-10">
        {canAlerts ? (
          <section aria-labelledby="pulse-suggestions">
            <h2 id="pulse-suggestions" className="mb-1 text-h2 font-semibold tracking-tight">
              {t("suggestionsTitle")}
            </h2>
            <p className="mb-4 max-w-prose rounded-md bg-info-bg p-3 text-label text-info">{t("fairness")}</p>
            <AlertsFeed fixedDomain="pulse" emptyTitle={t("emptyTitle")} emptyBody={t("emptyBody")} />
          </section>
        ) : null}
        {canFeedback ? <FeedbackSection /> : null}
        {canManage ? (
          <SettingsCard
            title={t("surveyTitle")}
            description={t("surveyHelp")}
            numbers={["feedback_delay_minutes", "low_score_threshold"]}
            feedbackToggle
          />
        ) : null}
      </div>
    </>
  );
}

function FeedbackSection() {
  const t = useTranslations("intelligencePulse");
  const { location } = useSurface();
  const summary = useFeedbackSummary(location.id);
  const [filter, setFilter] = useState<"all" | "low">("all");
  const list = useFeedback(location.id, filter === "low" ? 3 : null);
  const fmt = useLocationFormat();
  return (
    <section aria-labelledby="pulse-feedback" className="flex flex-col gap-4">
      <div>
        <h2 id="pulse-feedback" className="text-h2 font-semibold">
          {t("feedbackTitle")}
        </h2>
        <p className="text-body text-muted">{t("feedbackHelp")}</p>
      </div>
      <QueryState query={summary} rows={2}>
        {(data) => <SummaryCard summary={data} />}
      </QueryState>
      <div className="max-w-xs">
        <SelectField
          label={t("filterLabel")}
          value={filter}
          onChange={(e) => setFilter(e.target.value === "low" ? "low" : "all")}
          options={[
            { value: "all", label: t("filterAll") },
            { value: "low", label: t("filterLow") },
          ]}
        />
      </div>
      <QueryState query={list} rows={3}>
        {(entries) =>
          entries.length === 0 ? (
            <EmptyState
              icon={<StarIcon className="size-10" />}
              title={t("noFeedbackTitle")}
              body={filter === "low" ? t("noLowBody") : t("noFeedbackBody")}
            />
          ) : (
            <Table>
              <caption className="sr-only">{t("feedbackTitle")}</caption>
              <THead>
                <Tr>
                  <Th>{t("when")}</Th>
                  <Th>{t("guest")}</Th>
                  <Th>{t("rating")}</Th>
                  <Th>{t("comment")}</Th>
                </Tr>
              </THead>
              <TBody>
                {entries.map((entry) => (
                  <Tr key={entry.id}>
                    <Td className="whitespace-nowrap text-muted">{fmt.dateTime(entry.answered_at)}</Td>
                    <Td>{entry.guest_name || t("anonymous")}</Td>
                    <Td>
                      <Badge tone={entry.rating <= 2 ? "danger" : entry.rating === 3 ? "warning" : "success"}>
                        {t("stars", { count: entry.rating })}
                      </Badge>
                    </Td>
                    {/* Guest-written text: rendered as plain text, never as markup. */}
                    <Td className="max-w-md break-words">{entry.comment || <span className="text-muted">—</span>}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )
        }
      </QueryState>
    </section>
  );
}

function SummaryCard({ summary }: { summary: FeedbackSummary }) {
  const t = useTranslations("intelligencePulse");
  const format = useFormatter();
  if (summary.responses === 0) {
    return (
      <Card>
        <p className="text-muted">{t("noResponses", { sent: summary.sent })}</p>
      </Card>
    );
  }
  const rate = responseRatePercent(summary.responses, summary.sent);
  return (
    <Card>
      <CardHeader title={t("summaryTitle")} />
      <div className="grid gap-6 md:grid-cols-2">
        <dl className="grid grid-cols-3 gap-4">
          <div>
            <dt className="text-label font-medium text-muted">{t("average")}</dt>
            <dd className="tabular text-display font-semibold tracking-tight">
              {format.number(averageRating(summary.average_rating_x100), {
                minimumFractionDigits: 1,
                maximumFractionDigits: 2,
              })}
            </dd>
          </div>
          <div>
            <dt className="text-label font-medium text-muted">{t("responses")}</dt>
            <dd className="tabular text-display font-semibold tracking-tight">{format.number(summary.responses)}</dd>
          </div>
          <div>
            <dt className="text-label font-medium text-muted">{t("responseRate")}</dt>
            <dd className="tabular text-display font-semibold tracking-tight">
              {rate === null ? "—" : format.number(rate / 100, { style: "percent" })}
            </dd>
          </div>
        </dl>
        <ul aria-label={t("distribution")} className="flex flex-col gap-1">
          {distributionBars(summary.distribution).map((bar) => (
            <li key={bar.rating} className="flex items-center gap-2 text-label">
              <span className="w-14 shrink-0">{t("stars", { count: bar.rating })}</span>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-sunken" aria-hidden>
                <div className="h-full rounded-full bg-chart-4" style={{ width: `${bar.percent}%` }} />
              </div>
              <span className="tabular w-8 text-right">{bar.count}</span>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
