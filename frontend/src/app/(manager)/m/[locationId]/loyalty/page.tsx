"use client";

import { useParams } from "next/navigation";

import { LoyaltyPage } from "@/components/loyalty/loyalty-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { locationId } = useParams<{ locationId: string }>();
  return (
    <RequirePermission permission="loyalty.view">
      <LoyaltyPage locationId={locationId} />
    </RequirePermission>
  );
}
