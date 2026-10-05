"use client";

import { useTranslations } from "next-intl";

import { PageHeader } from "@/components/ui/page-header";

import { AlertsFeed } from "./alerts-feed";

/**
 * AI-VAULT: loss prevention. Rules that look for patterns in voids, discounts, drawer variance,
 * refunds after close and stock shrinkage, each with the numbers behind it. A flag is a reason to
 * look, never an accusation, and dismissing one records why so the rule can learn.
 */
export function VaultPage() {
  const t = useTranslations("intelligenceVault");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <p className="mb-4 max-w-prose rounded-md bg-info-bg p-3 text-label text-info">{t("fairness")}</p>
      <AlertsFeed fixedDomain="vault" emptyTitle={t("emptyTitle")} emptyBody={t("emptyBody")} />
    </>
  );
}
