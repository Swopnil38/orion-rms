import type { HTMLAttributes, TdHTMLAttributes, ThHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

/** Desk data table primitives (Design System §4.4). TanStack Table builds on these. */
export function Table({ className, ...props }: HTMLAttributes<HTMLTableElement>) {
  return (
    <div tabIndex={0} className="w-full overflow-x-auto rounded-lg border border-border bg-surface shadow-1">
      <table className={cn("w-full border-collapse text-body", className)} {...props} />
    </div>
  );
}

export function THead({ className, ...props }: HTMLAttributes<HTMLTableSectionElement>) {
  return <thead className={cn("sticky top-0 bg-surface-sunken/70", className)} {...props} />;
}

export function TBody(props: HTMLAttributes<HTMLTableSectionElement>) {
  return <tbody {...props} />;
}

/** Totals row group; a top rule and a sunken background set it apart from the body. */
export function TFoot({ className, ...props }: HTMLAttributes<HTMLTableSectionElement>) {
  return <tfoot className={cn("border-t-2 border-border bg-surface-sunken/70", className)} {...props} />;
}

export function Tr({ className, ...props }: HTMLAttributes<HTMLTableRowElement>) {
  return (
    <tr
      className={cn(
        "h-12 border-b border-border transition-colors last:border-b-0 hover:bg-surface-sunken/60",
        className,
      )}
      {...props}
    />
  );
}

export function Th({ className, numeric, ...props }: ThHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  return (
    <th
      scope="col"
      className={cn(
        "h-10 px-4 text-left text-caption font-semibold tracking-wider text-muted uppercase",
        numeric && "text-right",
        className,
      )}
      {...props}
    />
  );
}

export function Td({ className, numeric, ...props }: TdHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  return <td className={cn("px-4", numeric && "tabular text-right", className)} {...props} />;
}
