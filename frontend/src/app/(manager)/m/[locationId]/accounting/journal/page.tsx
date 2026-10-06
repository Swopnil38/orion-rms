import { Suspense } from "react";

import { JournalPanel } from "@/components/ledger/journal-panel";

export default function Page() {
  return (
    <Suspense>
      <JournalPanel />
    </Suspense>
  );
}
