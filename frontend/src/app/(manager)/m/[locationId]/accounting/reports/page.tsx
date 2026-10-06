import { Suspense } from "react";

import { LedgerReports } from "@/components/ledger/reports-panel";

export default function Page() {
  return (
    <Suspense>
      <LedgerReports />
    </Suspense>
  );
}
