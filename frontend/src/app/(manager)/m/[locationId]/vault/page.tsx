import { VaultPage } from "@/components/intelligence/vault-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="alerts.view">
      <VaultPage />
    </RequirePermission>
  );
}
