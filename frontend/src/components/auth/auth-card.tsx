import { ChefHatIcon, ReceiptIcon, SparkleIcon, StarFourIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { cn } from "@/lib/cn";
import { DensityProvider } from "@/lib/density";

/**
 * Sign-in layout: a navy brand panel on large screens next to a clean form card. Below 1024 px the
 * panel collapses to a compact brand mark above the card. Every auth and location page uses it.
 */
export function AuthCard({
  title,
  description,
  wide = false,
  children,
}: {
  title: string;
  description?: string;
  /** The location picker needs more room than a form. */
  wide?: boolean;
  children: ReactNode;
}) {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const points = [
    { icon: ReceiptIcon, text: t("brandPointService") },
    { icon: ChefHatIcon, text: t("brandPointKitchen") },
    { icon: SparkleIcon, text: t("brandPointInsight") },
  ];
  return (
    <DensityProvider value="desk">
      <div className="grid min-h-dvh bg-bg lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <aside className="relative hidden flex-col justify-between overflow-hidden bg-linear-to-br from-sidebar to-brand p-12 text-sidebar-fg lg:flex">
          <StarFourIcon
            aria-hidden
            weight="fill"
            className="pointer-events-none absolute -right-16 -bottom-16 size-96 text-sidebar-active"
          />
          <p className="flex items-center gap-3 text-h2 font-bold tracking-wide">
            <StarFourIcon aria-hidden weight="fill" className="size-8 text-primary" />
            {tc("appName")}
          </p>
          <div className="relative flex max-w-md flex-col gap-8">
            <p className="text-display font-bold tracking-tight">{t("brandHeadline")}</p>
            <ul className="flex flex-col gap-4">
              {points.map(({ icon: Icon, text }) => (
                <li key={text} className="flex items-center gap-3 text-body text-sidebar-muted">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-sidebar-active text-sidebar-fg">
                    <Icon aria-hidden weight="bold" className="size-5" />
                  </span>
                  {text}
                </li>
              ))}
            </ul>
          </div>
          <p className="relative text-label text-sidebar-muted">{t("brandFooter")}</p>
        </aside>
        <main className="flex flex-col items-center justify-center gap-6 p-4 py-10 sm:p-8">
          <p className="flex items-center gap-2 text-h3 font-bold tracking-wide text-brand lg:hidden">
            <StarFourIcon aria-hidden weight="fill" className="size-6 text-primary" />
            {tc("appName")}
          </p>
          <div
            className={cn(
              "w-full rounded-lg border border-border bg-surface p-6 shadow-2 sm:p-10",
              wide ? "max-w-xl" : "max-w-md",
            )}
          >
            <h1 className="text-h1 font-bold tracking-tight">{title}</h1>
            {description ? <p className="mt-1 mb-8 text-body text-muted">{description}</p> : <div className="mb-8" />}
            {children}
          </div>
        </main>
      </div>
    </DensityProvider>
  );
}
