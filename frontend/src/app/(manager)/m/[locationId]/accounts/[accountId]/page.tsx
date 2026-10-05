"use client";

import { useParams } from "next/navigation";

import { StatementPage } from "@/components/house/statement-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  const { accountId } = useParams<{ accountId: string }>();
  return (
    <RequirePermission permission="payments.house_accounts">
      <StatementPage accountId={accountId} />
    </RequirePermission>
  );
}
