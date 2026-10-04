"use client";

import { useParams, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, type ReactNode } from "react";

import { DeskShell } from "@/components/shell/desk-shell";
import { Spinner } from "@/components/ui/spinner";
import { useRequireSession } from "@/lib/hooks/use-require-session";

export default function ManagerLayout({ children }: { children: ReactNode }) {
  const { locationId } = useParams<{ locationId: string }>();
  const { data: session } = useRequireSession();
  const router = useRouter();
  const tc = useTranslations("common");
  const access = session?.locations.find((l) => l.location.id === locationId);

  useEffect(() => {
    // A location this user cannot open is treated like one that does not exist.
    if (session && !access) router.replace("/locations");
  }, [session, access, router]);

  if (!session || !access) {
    return (
      <div className="flex min-h-dvh items-center justify-center">
        <Spinner label={tc("loading")} />
      </div>
    );
  }
  return (
    <DeskShell session={session} access={access}>
      {children}
    </DeskShell>
  );
}
