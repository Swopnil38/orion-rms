"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { parseMoneyInput, formatMinorForInput } from "@/components/staff/money-input";
import { Input } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { MoneyText } from "@/components/ui/money";
import { TextareaField } from "@/components/ui/textarea-field";
import type { Recommendation } from "@/lib/api/intelligence";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { useMinor } from "@/lib/surface";

import {
  priceBounds,
  priceInBounds,
  riseBp,
  type DescriptionPayload,
  type PricePayload,
  type WinbackPayload,
} from "./logic";
import { RecommendationCard } from "./recommendation-card";

const DESCRIPTION_MAX = 400;

const live = (rec: Recommendation) => rec.status === "open" || rec.status === "snoozed";

/**
 * AI-SAGE (MNU-06): a suggested price change with its projected impact in the explanation. The
 * approver can pick a different price inside the server's bounds; the server rechecks both the
 * bounds and that the price has not moved since the suggestion.
 */
export function PriceChangeCard({ rec, price }: { rec: Recommendation; price: PricePayload }) {
  const t = useTranslations("intelligenceSage");
  const minor = useMinor();
  const { currency, symbol } = useLocationMoney();
  const [text, setText] = useState(formatMinorForInput(price.new_price, currency));
  const typed = parseMoneyInput(text, currency);
  const valid = priceInBounds(price.current_price, typed);
  const { low, high } = priceBounds(price.current_price);
  const edited = typed !== null && typed !== price.new_price;
  return (
    <RecommendationCard
      rec={rec}
      approvePayload={{ new_price: typed ?? price.new_price }}
      approveDisabled={!valid}
      evidenceOverride={rec.evidence}
    >
      <div className="flex flex-wrap items-end gap-4 rounded-sm border border-border p-3">
        <p className="text-label">
          <span className="text-muted">{t("currentPrice")} </span>
          <MoneyText value={minor(price.current_price)} className="font-semibold" />
        </p>
        {live(rec) ? (
          <div className="w-40">
            <MoneyInput
              label={t("newPrice")}
              symbol={symbol}
              value={text}
              onChange={(e) => setText(e.target.value)}
              error={
                valid
                  ? undefined
                  : t("priceOutOfRange", {
                      low: formatMinorForInput(low, currency),
                      high: formatMinorForInput(high, currency),
                    })
              }
            />
          </div>
        ) : (
          <p className="text-label">
            <span className="text-muted">{t("newPrice")} </span>
            <MoneyText value={minor(price.new_price)} className="font-semibold" />
          </p>
        )}
        {valid && typed !== null ? (
          <p className="text-label text-muted">
            {t("rise", { percent: (riseBp(price.current_price, typed) / 100).toFixed(1) })}
          </p>
        ) : null}
      </div>
      {edited && valid ? <p className="text-caption text-muted">{t("priceEdited")}</p> : null}
      <p className="text-caption text-muted">{t("priceNote")}</p>
    </RecommendationCard>
  );
}

/** AI-SAGE: a drafted menu description. The text can be edited before it is applied to the item. */
export function DescriptionCard({ rec, draft }: { rec: Recommendation; draft: DescriptionPayload }) {
  const t = useTranslations("intelligenceSage");
  const [text, setText] = useState(draft.description);
  const empty = text.trim().length === 0;
  const tooLong = text.length > DESCRIPTION_MAX;
  return (
    <RecommendationCard rec={rec} approvePayload={{ description: text }} approveDisabled={empty || tooLong}>
      {live(rec) ? (
        <TextareaField
          label={t("descriptionLabel")}
          helper={t("descriptionHelp", { count: text.length, max: DESCRIPTION_MAX })}
          error={
            empty ? t("descriptionEmpty") : tooLong ? t("descriptionTooLong", { max: DESCRIPTION_MAX }) : undefined
          }
          value={text}
          rows={4}
          onChange={(e) => setText(e.target.value)}
        />
      ) : (
        <p className="rounded-sm border border-border p-3 text-body">{draft.description}</p>
      )}
      <p className="text-caption text-muted">{t("descriptionNote")}</p>
    </RecommendationCard>
  );
}

/**
 * AI-PULSE: a win-back message for regulars who went quiet. Approving creates a DRAFT campaign
 * (name, subject and message can be edited first); sending is a separate step on the Campaigns page.
 */
export function WinbackCard({ rec, winback }: { rec: Recommendation; winback: WinbackPayload }) {
  const t = useTranslations("intelligencePulse");
  const [name, setName] = useState(winback.name);
  const [subject, setSubject] = useState(winback.subject);
  const [body, setBody] = useState(winback.body);
  const email = winback.channel === "email";
  const invalid = !name.trim() || !body.trim() || (email && !subject.trim());
  return (
    <RecommendationCard
      rec={rec}
      approvePayload={{ name: name.trim(), subject: subject.trim(), body }}
      approveDisabled={invalid}
    >
      {live(rec) ? (
        <div className="flex flex-col gap-3 rounded-sm border border-border p-3">
          <p className="text-caption text-muted">
            {t("winbackAudience", {
              segment: winback.segment_name,
              channel: t(`channel.${winback.channel === "sms" ? "sms" : "email"}`),
            })}
          </p>
          <Input label={t("campaignName")} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          {email ? (
            <Input label={t("subject")} value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
          ) : null}
          <TextareaField
            label={t("message")}
            helper={t("messageHelp")}
            rows={5}
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
        </div>
      ) : (
        <blockquote className="rounded-sm border border-border p-3 text-body whitespace-pre-line">{body}</blockquote>
      )}
      <p className="text-caption text-muted">{t("winbackNote")}</p>
    </RecommendationCard>
  );
}
