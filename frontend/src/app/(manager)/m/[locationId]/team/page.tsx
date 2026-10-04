import { Suspense } from "react";

import { RequirePermission } from "@/components/staff/require-permission";
import { TeamPage } from "@/components/staff/team/team-page";

export default function Page() {
  return (
    <RequirePermission permission="staff.view">
      <Suspense>
        <TeamPage />
      </Suspense>
    </RequirePermission>
  );
}
