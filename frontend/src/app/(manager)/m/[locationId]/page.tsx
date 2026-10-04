"use client";

import { ChartLineUpIcon } from "@phosphor-icons/react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";

import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { useSession } from "@/lib/api/hooks";

export default function TodayPage() {
  const t = useTranslations("today");
  const { locationId } = useParams<{ locationId: string }>();
  const { data: session } = useSession();
  const location = session?.locations.find((l) => l.location.id === locationId)?.location;
  return (
    <>
      <PageHeader title={t("title")} description={t("description", { location: location?.name ?? "" })} />
      <EmptyState icon={<ChartLineUpIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
    </>
  );
}
