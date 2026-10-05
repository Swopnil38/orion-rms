"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";

export interface TabNavItem {
  href: string;
  label: string;
  /** Match this tab only on its exact path (for the section's index tab). */
  exact?: boolean;
  /** Other path prefixes that also belong to this tab (detail pages under the index tab). */
  also?: readonly string[];
}

/** Section tabs as links: underline style, 2 px primary indicator (Design System §4.5). */
export function TabNav({ label, items }: { label: string; items: readonly TabNavItem[] }) {
  const pathname = usePathname();
  return (
    <nav aria-label={label} className="mb-8 overflow-x-auto border-b border-border">
      <ul className="flex min-w-max gap-1">
        {items.map((item) => {
          const under = (href: string) => pathname === href || pathname.startsWith(`${href}/`);
          const active = (item.exact ? pathname === item.href : under(item.href)) || (item.also ?? []).some(under);
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "-mb-px flex h-11 items-center border-b-2 px-4 text-body font-medium transition-colors",
                  "focus-visible:outline-2 focus-visible:outline-focus",
                  active ? "border-primary font-semibold text-text" : "border-transparent text-muted hover:text-text",
                )}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
