"use client";

import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/page-header";
import { TabNav, type TabNavItem } from "@/components/ui/tab-nav";
import { useCan } from "@/lib/surface";

export default function InventoryLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("inventoryAdmin");
  const tt = useTranslations("inventoryTransfers");
  const { locationId } = useParams<{ locationId: string }>();
  const canCount = useCan("inventory.count");
  const canPrep = useCan("inventory.prep");
  const base = `/m/${locationId}/inventory`;
  const items: TabNavItem[] = [
    { href: base, label: t("tabStock"), exact: true, also: [`${base}/ingredients`] },
    { href: `${base}/purchase-orders`, label: t("tabPurchaseOrders") },
    { href: `${base}/suppliers`, label: t("tabSuppliers") },
    ...(canCount ? [{ href: `${base}/counts`, label: t("tabCounts") }] : []),
    ...(canPrep ? [{ href: `${base}/prep`, label: t("tabPrep") }] : []),
    { href: `${base}/transfers`, label: tt("tab") },
    { href: `${base}/zones`, label: t("tabZones") },
  ];
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <TabNav label={t("sections")} items={items} />
      {children}
    </>
  );
}
