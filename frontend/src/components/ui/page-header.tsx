import type { ReactNode } from "react";

/** Page anatomy: title, description, one primary action at right (Design System §3.2). */
export function PageHeader({
  title,
  description,
  action,
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <header className="mb-8 flex flex-wrap items-start justify-between gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-h1 font-bold tracking-tight">{title}</h1>
        {description ? <p className="max-w-prose text-body text-muted">{description}</p> : null}
      </div>
      {action}
    </header>
  );
}
