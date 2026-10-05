"use client";

import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/page-header";
import { TabNav, type TabNavItem } from "@/components/ui/tab-nav";
import { useSurface } from "@/lib/surface";

import { integrationTabs } from "@/components/integrations/tabs";

export default function IntegrationsLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("integrations");
  const { locationId } = useParams<{ locationId: string }>();
  const { permissions } = useSurface();
  const base = `/m/${locationId}/integrations`;
  const items: TabNavItem[] = integrationTabs(permissions).map((tab) => ({
    href: `${base}/${tab.slug}`,
    label: t(tab.label),
  }));
  return (
    <>
      <PageHeader title={t("title")} description={t("pageDescription")} />
      <TabNav label={t("sections")} items={items} />
      {children}
    </>
  );
}
