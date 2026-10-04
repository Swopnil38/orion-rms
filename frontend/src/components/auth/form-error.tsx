import { WarningOctagonIcon } from "@phosphor-icons/react/dist/ssr";

import { ApiError } from "@/lib/api/client";

/** Plain-words error plus a copyable reference ID for support (Design System §3.3). */
export function FormError({
  error,
  fallback,
  referenceLabel,
}: {
  error: unknown;
  fallback: string;
  referenceLabel: (id: string) => string;
}) {
  if (!error) return null;
  const message = error instanceof ApiError ? error.message : fallback;
  const requestId = error instanceof ApiError ? error.requestId : "";
  return (
    <div role="alert" className="flex gap-2 rounded-sm bg-danger-bg p-3 text-body text-danger">
      <WarningOctagonIcon aria-hidden className="mt-0.5 size-5 shrink-0" />
      <div className="flex flex-col gap-1">
        <span>{message}</span>
        {requestId ? <span className="font-mono text-caption select-all">{referenceLabel(requestId)}</span> : null}
      </div>
    </div>
  );
}
