import { EntryForm } from "@/components/ledger/entry-form";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="accounting.post">
      <EntryForm />
    </RequirePermission>
  );
}
