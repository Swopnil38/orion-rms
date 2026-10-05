import { Suspense } from "react";

import { ForecastPage } from "@/components/intelligence/forecast-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="forecast.view">
      <Suspense>
        <ForecastPage />
      </Suspense>
    </RequirePermission>
  );
}
