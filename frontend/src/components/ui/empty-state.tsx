import type { ReactNode } from "react";

/** Icon, one sentence on what goes here, and the action that fills it (§3.3). */
export function EmptyState({
  icon,
  title,
  body,
  action,
}: {
  icon: ReactNode;
  title: string;
  body: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed border-border-strong bg-surface p-10 text-center">
      <div className="text-muted" aria-hidden>
        {icon}
      </div>
      <h2 className="text-h3 font-semibold">{title}</h2>
      <p className="max-w-md text-body text-muted">{body}</p>
      {action}
    </div>
  );
}
