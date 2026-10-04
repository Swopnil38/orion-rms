import { Suspense } from "react";

import { RequirePermission } from "@/components/staff/require-permission";
import { TimesheetsPage } from "@/components/staff/timesheets/timesheets-page";

export default function Page() {
  return (
    <RequirePermission permission="staff.approve_time">
      <Suspense>
        <TimesheetsPage />
      </Suspense>
    </RequirePermission>
  );
}
