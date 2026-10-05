"use client";

import { useParams } from "next/navigation";

import { WebhooksPanel } from "@/components/integrations/webhooks-panel";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="api.manage">
      <WebhooksPanel locationId={locationId} />
    </RequirePermission>
  );
}
