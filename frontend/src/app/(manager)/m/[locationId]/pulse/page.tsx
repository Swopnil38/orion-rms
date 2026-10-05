import { PulsePage } from "@/components/intelligence/pulse-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="alerts.view">
      <PulsePage />
    </RequirePermission>
  );
}
