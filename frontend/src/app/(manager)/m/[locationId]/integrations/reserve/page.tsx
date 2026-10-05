"use client";

import { useParams } from "next/navigation";

import { ReservePanel } from "@/components/integrations/reserve-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="partners.view">
      <ReservePanel locationId={locationId} />
    </RequirePermission>
  );
}
