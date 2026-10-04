import { AuditLogPage } from "@/components/audit/audit-log";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="audit.view">
      <AuditLogPage />
    </RequirePermission>
  );
}
