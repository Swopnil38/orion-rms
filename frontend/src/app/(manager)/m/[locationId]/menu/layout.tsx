"use client";

import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/page-header";
import { TabNav } from "@/components/ui/tab-nav";
import { useCan } from "@/lib/surface";

export default function MenuLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("menuAdmin");
  const { locationId } = useParams<{ locationId: string }>();
  const base = `/m/${locationId}/menu`;
  const canEngineering = useCan("reports.food_cost");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <TabNav
        label={t("sections")}
        items={[
          { href: base, label: t("tabItems"), exact: true, also: [`${base}/items`] },
          { href: `${base}/menus`, label: t("tabMenus") },
          { href: `${base}/modifiers`, label: t("tabModifiers") },
          { href: `${base}/eighty-six`, label: t("tabEightySix") },
          ...(canEngineering ? [{ href: `${base}/engineering`, label: t("tabEngineering") }] : []),
        ]}
      />
      {children}
    </>
  );
}
