/** The Integrations section: one tab per screen, each behind the permission its API needs. */
export interface IntegrationTab {
  slug: "api" | "webhooks" | "accounting" | "reconciliation" | "delivery" | "orders" | "failures" | "reserve";
  /** Key in the `integrations` messages. */
  label: string;
  permission: string;
}

export const INTEGRATION_TABS: readonly IntegrationTab[] = [
  { slug: "api", label: "tabApi", permission: "api.manage" },
  { slug: "webhooks", label: "tabWebhooks", permission: "api.manage" },
  { slug: "accounting", label: "tabAccounting", permission: "accounting.view" },
  { slug: "reconciliation", label: "tabReconciliation", permission: "accounting.view" },
  { slug: "delivery", label: "tabDelivery", permission: "partners.view" },
  { slug: "orders", label: "tabOrders", permission: "partners.view" },
  { slug: "failures", label: "tabFailures", permission: "partners.view" },
  { slug: "reserve", label: "tabReserve", permission: "partners.view" },
];

export function integrationTabs(permissions: readonly string[]): IntegrationTab[] {
  return INTEGRATION_TABS.filter((tab) => permissions.includes(tab.permission));
}

/** Where the Integrations nav entry lands: the first tab this person may open, or null. */
export function firstIntegrationTab(permissions: readonly string[]): IntegrationTab["slug"] | null {
  return integrationTabs(permissions)[0]?.slug ?? null;
}
