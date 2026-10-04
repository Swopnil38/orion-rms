"use client";

import { WarningOctagonIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { ApiError } from "@/lib/api/client";

import { Button } from "./button";

/** Skeleton rows shaped like a desk table while a page loads (Design System §3.3). */
export function TableSkeleton({ rows = 5, label }: { rows?: number; label?: string }) {
  const tc = useTranslations("common");
  return (
    <div role="status" aria-label={label ?? tc("loading")} className="flex flex-col gap-2">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-11 animate-pulse rounded-sm bg-surface-sunken motion-reduce:animate-none" />
      ))}
    </div>
  );
}

/** A failed load: what happened in plain words, a reference ID, and a retry button. */
export function LoadError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const tc = useTranslations("common");
  const message = error instanceof ApiError ? error.message : tc("errorGeneric");
  const requestId = error instanceof ApiError ? error.requestId : "";
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-md bg-danger-bg p-4 text-body text-danger">
      <WarningOctagonIcon aria-hidden className="mt-0.5 size-5 shrink-0" />
      <div className="flex flex-1 flex-col gap-1">
        <span>{message}</span>
        {requestId ? (
          <span className="font-mono text-caption select-all">{tc("reference", { id: requestId })}</span>
        ) : null}
      </div>
      {onRetry ? (
        <Button size="sm" onClick={onRetry}>
          {tc("retry")}
        </Button>
      ) : null}
    </div>
  );
}

/**
 * Renders loading / error / content for a TanStack query so every async view handles each state.
 */
export function QueryState<T>({
  query,
  children,
  skeleton,
}: {
  query: { isPending: boolean; isError: boolean; error: unknown; data: T | undefined; refetch: () => unknown };
  children: (data: T) => ReactNode;
  skeleton?: ReactNode;
}) {
  if (query.isPending) return <>{skeleton ?? <TableSkeleton />}</>;
  if (query.isError || query.data === undefined)
    return <LoadError error={query.error} onRetry={() => void query.refetch()} />;
  return <>{children(query.data)}</>;
}
