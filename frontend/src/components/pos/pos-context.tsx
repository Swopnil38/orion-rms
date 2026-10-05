"use client";

import { useTranslations } from "next-intl";
import { createContext, useContext, useMemo, type ReactNode } from "react";

import { useApproval } from "@/components/approval/approval-dialog";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { posQueue } from "@/lib/api/orders";
import { useOnline } from "@/lib/hooks/use-online";
import { useSurface } from "@/lib/surface";

type Run = ReturnType<typeof useApproval>["run"];

interface PosContextValue {
  loc: string;
  currency: string;
  online: boolean;
  queue: ReturnType<typeof posQueue>;
  /** Runs an action that may need a manager PIN (J-03). */
  approve: Run;
  /** Shows an API failure as a plain-words toast (with the support reference). */
  fail: (error: unknown) => void;
}

const PosContext = createContext<PosContextValue | null>(null);

export function PosProvider({ children }: { children: ReactNode }) {
  const t = useTranslations("pos.outbox");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const online = useOnline();
  const { run, dialog } = useApproval();
  const loc = location.id;

  const value = useMemo<PosContextValue>(() => {
    const table = (label: string) => label || t("counter");
    return {
      loc,
      currency: location.currency,
      online,
      approve: run,
      queue: posQueue(loc, {
        open: (l) => t("open", { table: table(l) }),
        add: (l) => t("add", { table: table(l) }),
        change: (l) => t("change", { table: table(l) }),
        remove: (l) => t("remove", { table: table(l) }),
        send: (l) => t("send", { table: table(l) }),
        course: (l) => t("course", { table: table(l) }),
        pay: (l) => t("pay", { table: table(l) }),
        close: (l) => t("close", { table: table(l) }),
        print: (l) => t("print", { table: table(l) }),
        discard: (l) => t("discard", { table: table(l) }),
      }),
      fail: (error) => {
        const e = error instanceof ApiError ? error : null;
        toast({
          tone: "error",
          title: e?.message ?? tc("errorGeneric"),
          description: e?.requestId ? tc("reference", { id: e.requestId }) : undefined,
        });
      },
    };
  }, [loc, location.currency, online, run, t, tc]);

  return (
    <PosContext.Provider value={value}>
      {children}
      {dialog}
    </PosContext.Provider>
  );
}

export function usePos(): PosContextValue {
  const value = useContext(PosContext);
  if (!value) throw new Error("usePos must be used inside PosProvider");
  return value;
}

/** Table label shown everywhere: "Table 12", or "Counter #4". */
export function useCheckTitle() {
  const t = useTranslations("pos");
  return (check: { mode: string; table_label: string; number: number }) => {
    if (check.mode === "counter") return check.number ? t("orderNumber", { number: check.number }) : t("newOrder");
    return check.table_label ? t("tableName", { name: check.table_label }) : t("checkNumber", { number: check.number });
  };
}
