"use client";

import { CheckCircleIcon, LinkBreakIcon, StarFourIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, type ReactNode } from "react";

import { EmptyState } from "@/components/ui/empty-state";
import { LoadError } from "@/components/ui/query-state";
import { ApiError } from "@/lib/api/client";
import { DensityProvider } from "@/lib/density";
import { formatMoney } from "@/lib/format";

/** Guest web layout (Design System §3.2): one column, 560 px wide, phone first, no session. */
export function PublicPage({ children }: { children: ReactNode }) {
  const t = useTranslations("guest");
  return (
    <DensityProvider value="touch">
      <div className="min-h-dvh bg-bg">
        <header className="bg-sidebar text-sidebar-fg">
          <div className="mx-auto flex h-14 w-full max-w-140 items-center gap-2 px-4">
            <StarFourIcon aria-hidden weight="fill" className="size-5 text-primary" />
            <p className="text-body font-bold tracking-wide">{t("brand")}</p>
          </div>
        </header>
        <main className="mx-auto flex w-full max-w-140 flex-col gap-5 px-4 pt-6 pb-28">{children}</main>
      </div>
    </DensityProvider>
  );
}

/** Formats minor units in a currency (guest pages have no location context; the API names the currency). */
export function useFormatMinor(currency: string): (amount: number) => string {
  return useMemo(() => (amount: number) => formatMoney({ amount, currency }, "en-US"), [currency]);
}

/** Skeleton shaped like a stack of cards while a guest page loads. */
export function PageSkeleton({ rows = 3 }: { rows?: number }) {
  const t = useTranslations("common");
  return (
    <div role="status" aria-label={t("loading")} className="flex flex-col gap-3">
      <div className="h-8 w-2/3 animate-pulse rounded-sm bg-surface-sunken motion-reduce:animate-none" />
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-20 animate-pulse rounded-md bg-surface-sunken motion-reduce:animate-none" />
      ))}
    </div>
  );
}

/**
 * A guest page whose link does not work (expired, rotated, canceled, disabled) says so plainly;
 * any other failure offers a retry. Raw error codes are never shown (Design System §3.3).
 */
export function PublicLoadFailure({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const t = useTranslations("guest");
  if (error instanceof ApiError && (error.status === 404 || error.status === 410)) {
    return (
      <EmptyState
        icon={<LinkBreakIcon className="size-10" />}
        title={t("linkInvalid")}
        body={error.message && error.code !== "not_found" ? error.message : t("linkInvalidBody")}
      />
    );
  }
  return <LoadError error={error} onRetry={onRetry} />;
}

/** Loading, failed or ready for one guest query. */
export function PublicQuery<T>({
  query,
  skeleton,
  children,
}: {
  query: { isPending: boolean; isError: boolean; error: unknown; data: T | undefined; refetch: () => unknown };
  skeleton?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.isPending) return <>{skeleton ?? <PageSkeleton />}</>;
  if (query.isError || query.data === undefined)
    return <PublicLoadFailure error={query.error} onRetry={() => void query.refetch()} />;
  return <>{children(query.data)}</>;
}

/** A numbered section heading for a multi-step guest form ("1  When are you coming?"). */
export function StepHeading({ step, children }: { step: number; children: ReactNode }) {
  return (
    <h2 className="flex items-center gap-3 text-h3 font-semibold tracking-tight">
      <span
        aria-hidden
        className="tabular flex size-8 shrink-0 items-center justify-center rounded-full bg-brand text-label font-bold text-brand-fg"
      >
        {step}
      </span>
      {children}
    </h2>
  );
}

/** The friendly end of a guest flow: a big check, a title and a sentence, then whatever follows. */
export function SuccessHero({ title, body, children }: { title: string; body?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg bg-success-bg p-8 text-center">
      <CheckCircleIcon aria-hidden weight="fill" className="size-16 text-success" />
      <h1 className="text-h1 font-bold tracking-tight">{title}</h1>
      {body ? (
        <p role="status" className="max-w-sm text-body text-muted">
          {body}
        </p>
      ) : null}
      {children}
    </div>
  );
}
