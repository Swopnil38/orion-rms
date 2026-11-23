"use client";

import { useTranslations } from "next-intl";

import { NotificationList } from "@/components/notifications/notification-bell";
import { PageHeader } from "@/components/ui/page-header";

/** PLT-06: the full notification center page (the bell opens the same list in a sheet). */
export default function NotificationsPage() {
  const t = useTranslations("notificationCenter");
  return (
    <>
      <PageHeader title={t("title")} description={t("pageDescription")} />
      <div className="max-w-3xl">
        <NotificationList />
      </div>
    </>
  );
}
