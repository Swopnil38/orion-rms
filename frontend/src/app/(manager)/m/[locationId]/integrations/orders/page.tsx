"use client";

import { useParams } from "next/navigation";

import { OrdersPanel } from "@/components/integrations/orders-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="partners.view">
      <OrdersPanel locationId={locationId} />
    </RequirePermission>
  );
}
