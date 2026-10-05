import { AccountsPage } from "@/components/house/accounts-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="payments.house_accounts">
      <AccountsPage />
    </RequirePermission>
  );
}
