import { CampaignsPage } from "@/components/campaigns/campaigns-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="campaigns.view">
      <CampaignsPage />
    </RequirePermission>
  );
}
