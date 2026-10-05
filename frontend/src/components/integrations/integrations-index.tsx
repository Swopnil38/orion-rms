"use client";

import { LockKeyIcon } from "@phosphor-icons/react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect } from "react";

import { EmptyState } from "@/components/ui/empty-state";
import { TableSkeleton } from "@/components/ui/query-state";
import { useSurface } from "@/lib/surface";

import { firstIntegrationTab } from "./tabs";

/** /integrations itself has no content: it sends people to the first screen they may open. */
export function IntegrationsIndex() {
  const t = useTranslations("staffCommon");
  const router = useRouter();
  const { location, permissions } = useSurface();
  const first = firstIntegrationTab(permissions);

  useEffect(() => {
    if (first) router.replace(`/m/${location.id}/integrations/${first}`);
  }, [first, location.id, router]);

  if (!first) {
    return (
      <EmptyState icon={<LockKeyIcon className="size-10" />} title={t("noAccessTitle")} body={t("noAccessBody")} />
    );
  }
  return <TableSkeleton rows={2} />;
}
