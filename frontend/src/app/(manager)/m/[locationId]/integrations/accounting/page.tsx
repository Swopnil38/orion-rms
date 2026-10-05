"use client";

import { useParams } from "next/navigation";

import { AccountingPanel } from "@/components/integrations/accounting-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="accounting.view">
      <AccountingPanel locationId={locationId} />
    </RequirePermission>
  );
}
