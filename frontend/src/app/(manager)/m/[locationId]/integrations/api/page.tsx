"use client";

import { useParams } from "next/navigation";

import { ApiKeysPanel } from "@/components/integrations/api-keys-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="api.manage">
      <ApiKeysPanel locationId={locationId} />
    </RequirePermission>
  );
}
