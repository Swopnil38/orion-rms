import { AssistantPage } from "@/components/assistant/assistant-page";
import { RequirePermission } from "@/components/staff/require-permission";

export default function Page() {
  return (
    <RequirePermission permission="assistant.use">
      <AssistantPage />
    </RequirePermission>
  );
}
