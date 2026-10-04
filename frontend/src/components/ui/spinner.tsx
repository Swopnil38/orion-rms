import { CircleNotchIcon } from "@phosphor-icons/react/dist/ssr";

import { cn } from "@/lib/cn";

export function Spinner({ className, label }: { className?: string; label?: string }) {
  return (
    <CircleNotchIcon
      aria-hidden={label ? undefined : true}
      aria-label={label}
      role={label ? "status" : undefined}
      className={cn("size-5 animate-spin motion-reduce:animate-none", className)}
    />
  );
}
