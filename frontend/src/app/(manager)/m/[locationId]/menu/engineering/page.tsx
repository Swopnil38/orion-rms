import { MenuEngineering } from "@/components/menu/menu-engineering";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="reports.food_cost">
      <MenuEngineering />
    </RequirePermission>
  );
}
