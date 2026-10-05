"use client";

import { LockKeyIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/ui/empty-state";
import { useCan } from "@/lib/surface";

/**
 * Shows a plain "no access" state instead of a page whose API calls would all be refused.
 * The server enforces every permission; this only spares people a page of errors.
 */
export function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  const t = useTranslations("staffCommon");
  const allowed = useCan(permission);
  if (!allowed) {
    return (
      <EmptyState icon={<LockKeyIcon className="size-10" />} title={t("noAccessTitle")} body={t("noAccessBody")} />
    );
  }
  return <>{children}</>;
}
