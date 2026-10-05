import { Suspense } from "react";

import { ReportsPage } from "@/components/reports/reports-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="reports.view">
      <Suspense>
        <ReportsPage />
      </Suspense>
    </RequirePermission>
  );
}
