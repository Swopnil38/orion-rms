"use client";

import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { RequirePermission } from "@/components/staff/require-permission";
import { PageHeader } from "@/components/ui/page-header";
import { TabNav, type TabNavItem } from "@/components/ui/tab-nav";

export default function AccountingLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("ledger");
  const { locationId } = useParams<{ locationId: string }>();
  const base = `/m/${locationId}/accounting`;
  const items: TabNavItem[] = [
    { href: base, label: t("tabOverview"), exact: true },
    { href: `${base}/accounts`, label: t("tabAccounts") },
    { href: `${base}/journal`, label: t("tabJournal") },
    { href: `${base}/reports`, label: t("tabReports") },
  ];
  return (
    <RequirePermission permission="accounting.view">
      <PageHeader title={t("title")} description={t("pageDescription")} />
      <TabNav label={t("sections")} items={items} />
      {children}
    </RequirePermission>
  );
}
