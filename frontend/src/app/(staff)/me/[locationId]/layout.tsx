"use client";

import { useParams, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, type ReactNode } from "react";

import { StaffShell } from "@/components/staff/app/staff-shell";
import { Spinner } from "@/components/ui/spinner";
import { useRequireSession } from "@/lib/hooks/use-require-session";
import { SurfaceProvider } from "@/lib/surface";

/** Staff app (STF-02/04/05, J-08, J-09): the signed-in person's own schedule, clock and requests. */
export default function StaffLayout({ children }: { children: ReactNode }) {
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
    <SurfaceProvider
      value={{
        location: access.location,
        permissions: access.permissions,
        user: { id: session.user.id, name: session.user.full_name },
      }}
    >
      <StaffShell locationId={access.location.id} locationName={access.location.name}>
        {children}
      </StaffShell>
    </SurfaceProvider>
  );
}
