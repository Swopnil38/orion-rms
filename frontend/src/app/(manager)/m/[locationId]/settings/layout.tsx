"use client";

import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/page-header";
import { TabNav, type TabNavItem } from "@/components/ui/tab-nav";
import { useSurface } from "@/lib/surface";

export default function SettingsLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("settingsAdmin");
  const { locationId } = useParams<{ locationId: string }>();
  const { permissions } = useSurface();
  const can = (p: string) => permissions.includes(p);
  const base = `/m/${locationId}/settings`;
  const items: TabNavItem[] = [
    ...(can("location.view") ? [{ href: `${base}/location`, label: t("tabLocation") }] : []),
    ...(can("menu.view") ? [{ href: base, label: t("tabTaxes"), exact: true }] : []),
    ...(can("orders.view") ? [{ href: `${base}/orders`, label: t("tabOrders") }] : []),
    ...(can("orders.view") ? [{ href: `${base}/discounts`, label: t("tabDiscounts") }] : []),
    ...(can("orders.view") ? [{ href: `${base}/reason-codes`, label: t("tabReasonCodes") }] : []),
    ...(can("kitchen.view") ? [{ href: `${base}/stations`, label: t("tabStations") }] : []),
    ...(can("payments.cash_drawer") ? [{ href: `${base}/drawers`, label: t("tabDrawers") }] : []),
    ...(can("print.use") ? [{ href: `${base}/printers`, label: t("tabPrinters") }] : []),
    ...(can("print.use") ? [{ href: `${base}/print-queue`, label: t("tabPrintQueue") }] : []),
  ];
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <TabNav label={t("sections")} items={items} />
      {children}
    </>
  );
}
