"use client";

import { WarningOctagonIcon } from "@phosphor-icons/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/cn";

/** Skeleton blocks shaped like the content that is loading (Design System §3.3). */
export function Skeleton({ rows = 3, className }: { rows?: number; className?: string }) {
  const tc = useTranslations("common");
  return (
    <div role="status" aria-label={tc("loading")} className={cn("flex flex-col gap-3", className)}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-11 animate-pulse rounded-sm bg-surface-sunken motion-reduce:animate-none" />
      ))}
    </div>
  );
}

/** Plain-words error with a copyable reference and a retry button. */
export function ErrorPanel({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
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
        <Button size="sm" variant="secondary" onClick={onRetry}>
          {tc("retry")}
        </Button>
      ) : null}
    </div>
  );
}

/** Renders loading, error or the data of one query. */
export function QueryState<T>({
  query,
  rows,
  children,
}: {
  query: UseQueryResult<T>;
  rows?: number;
  children: (data: T) => ReactNode;
}) {
  if (query.isPending) return <Skeleton rows={rows} />;
  if (query.isError) return <ErrorPanel error={query.error} onRetry={() => void query.refetch()} />;
  return <>{children(query.data)}</>;
}

/** A mutation's error, inline next to the action that failed. */
export function MutationError({ error }: { error: unknown }) {
  if (!error) return null;
  return <ErrorPanel error={error} />;
}

/**
 * A form's error when it is not about specific fields (those show under their inputs).
 * ``shownFields`` lists the fields the form displays; errors on any other field show here.
 */
export function FormLevelError({ error, shownFields }: { error: unknown; shownFields: readonly string[] }) {
  if (!error) return null;
  if (error instanceof ApiError) {
    const keys = Object.keys(error.fields);
    if (keys.length > 0 && keys.every((k) => shownFields.includes(k))) return null;
  }
  return <ErrorPanel error={error} />;
}

/** Field errors from an ApiError, for mapping server validation onto inputs. */
export function fieldError(error: unknown, field: string): string | undefined {
  if (error instanceof ApiError) return error.fields[field]?.[0];
  return undefined;
}
