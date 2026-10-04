"use client";

import { LockIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/ui/empty-state";
import { useCan } from "@/lib/surface";

/** Shows the page only to people with ``permission`` (the server enforces it regardless). */
export function PermissionGate({ permission, children }: { permission: string; children: ReactNode }) {
  const t = useTranslations("fohCommon");
  const allowed = useCan(permission);
  if (!allowed) {
    return <EmptyState icon={<LockIcon className="size-10" />} title={t("noAccessTitle")} body={t("noAccessBody")} />;
  }
  return <>{children}</>;
}
