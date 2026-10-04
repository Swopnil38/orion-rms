"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useSession } from "@/lib/api/hooks";

/** Sends signed-out users to /login, remembering where they were going. */
export function useRequireSession() {
  const query = useSession();
  const router = useRouter();
  const pathname = usePathname();
  useEffect(() => {
    if (query.isSuccess && query.data === null) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [query.isSuccess, query.data, router, pathname]);
  return query;
}
