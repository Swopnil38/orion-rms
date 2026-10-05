"use client";

import { useTranslations } from "next-intl";
import { useCallback, useState } from "react";

import { toast } from "@/components/ui/toast";
import { usePosLiveUpdates } from "@/lib/api/orders";
import { useFlushOnLoad } from "@/lib/offline/outbox";
import { useSurface } from "@/lib/surface";

import { DrawerScreen } from "./drawer-screen";
import { OrderScreen } from "./order-screen";
import { PosProvider } from "./pos-context";
import { ShiftReportScreen } from "./shift-report";
import { TablesScreen } from "./tables-screen";

export type PosView = { kind: "tables" } | { kind: "check"; checkId: string } | { kind: "drawer" } | { kind: "shift" };

/** The POS surface (POS-01..09): tables, order entry, payments, drawer and shift report. */
export function PosApp() {
  return (
    <PosProvider>
      <PosScreens />
    </PosProvider>
  );
}

function PosScreens() {
  const t = useTranslations("pos");
  const { location } = useSurface();
  useFlushOnLoad();
  const [view, setView] = useState<PosView>({ kind: "tables" });

  const onReady = useCallback(() => {
    toast({ tone: "info", title: t("itemsReady") });
  }, [t]);
  usePosLiveUpdates(location.id, onReady);

  const home = () => setView({ kind: "tables" });
  switch (view.kind) {
    case "check":
      return (
        <OrderScreen
          key={view.checkId}
          checkId={view.checkId}
          onBack={home}
          onOpenCheck={(checkId) => setView({ kind: "check", checkId })}
        />
      );
    case "drawer":
      return <DrawerScreen onBack={home} />;
    case "shift":
      return <ShiftReportScreen onBack={home} />;
    default:
      return <TablesScreen onOpen={(checkId) => setView({ kind: "check", checkId })} onNavigate={setView} />;
  }
}
