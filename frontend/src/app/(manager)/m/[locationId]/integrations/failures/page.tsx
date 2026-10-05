"use client";

import { useParams } from "next/navigation";

import { FailuresPanel } from "@/components/integrations/failures-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="partners.view">
      <FailuresPanel locationId={locationId} />
    </RequirePermission>
  );
}
