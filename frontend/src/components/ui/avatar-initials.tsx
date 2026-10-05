import { cn } from "@/lib/cn";

const initialsOf = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");

/** Decorative initials disc; the person's name is always printed next to it. */
export function AvatarInitials({ name, className }: { name: string; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex size-9 shrink-0 items-center justify-center rounded-full bg-brand text-label font-semibold text-brand-fg",
        className,
      )}
    >
      {initialsOf(name)}
    </span>
  );
}
