import { AlertsPage } from "@/components/intelligence/alerts-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="alerts.view">
      <AlertsPage />
    </RequirePermission>
  );
}
