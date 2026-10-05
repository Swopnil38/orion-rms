"use client";

import { useParams } from "next/navigation";

import { ReconciliationPanel } from "@/components/integrations/reconciliation-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="accounting.view">
      <ReconciliationPanel locationId={locationId} />
    </RequirePermission>
  );
}
