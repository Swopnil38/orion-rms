import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

/** Headline number with a small label and an optional caption line (house style: confident tabular numbers). */
export function MetricCard({
  label,
  value,
  caption,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  caption?: ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("flex flex-col gap-1 p-5", className)}>
      <span className="text-label font-medium text-muted">{label}</span>
      <span className="tabular text-h1 font-semibold tracking-tight">{value}</span>
      {caption ? <span className="text-label text-muted">{caption}</span> : null}
    </Card>
  );
}
