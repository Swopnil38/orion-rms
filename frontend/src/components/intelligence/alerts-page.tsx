"use client";

import { useTranslations } from "next-intl";

import { PageHeader } from "@/components/ui/page-header";

import { AlertsFeed } from "./alerts-feed";

/** PLT-07: everything the intelligence layer wants a person to look at, limited to what they may see. */
export function AlertsPage() {
  const t = useTranslations("intelligence");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <AlertsFeed />
    </>
  );
}
