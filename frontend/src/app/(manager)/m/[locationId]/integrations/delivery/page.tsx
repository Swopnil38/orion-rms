"use client";

import { useParams } from "next/navigation";

import { DeliveryPanel } from "@/components/integrations/delivery-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="partners.view">
      <DeliveryPanel locationId={locationId} />
    </RequirePermission>
  );
}
