"use client";

import { useTranslations } from "next-intl";
import { useCallback } from "react";

/** Human label for a role code, falling back to the code for roles added later. */
export function useRoleLabel(): (role: string) => string {
  const t = useTranslations("roles");
  return useCallback((role: string) => (role && t.has(role) ? t(role) : role), [t]);
}

/** Roles that can be scheduled and paid, in display order. */
export const SCHEDULABLE_ROLES = ["shift_manager", "chef", "cook", "server", "cashier", "host", "staff"] as const;
