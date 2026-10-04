import { Suspense } from "react";

import { RequirePermission } from "@/components/staff/require-permission";
import { SchedulePage } from "@/components/staff/schedule/schedule-page";

export default function Page() {
  return (
    <RequirePermission permission="staff.schedule">
      <Suspense>
        <SchedulePage />
      </Suspense>
    </RequirePermission>
  );
}
