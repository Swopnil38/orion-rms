"use client";

import { DesktopIcon, MoonIcon, SunIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { cn } from "@/lib/cn";
import { storeTheme, useTheme, type Theme } from "@/lib/theme";

const OPTIONS: { value: Theme; icon: typeof SunIcon; key: "themeLight" | "themeDark" | "themeSystem" }[] = [
  { value: "light", icon: SunIcon, key: "themeLight" },
  { value: "dark", icon: MoonIcon, key: "themeDark" },
  { value: "system", icon: DesktopIcon, key: "themeSystem" },
];

export function ThemeToggle({ inverted = false }: { inverted?: boolean }) {
  const t = useTranslations("nav");
  const theme = useTheme();
  return (
    <div role="radiogroup" aria-label={t("theme")} className="flex gap-1">
      {OPTIONS.map(({ value, icon: Icon, key }) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={theme === value}
          aria-label={t(key)}
          title={t(key)}
          onClick={() => storeTheme(value)}
          className={cn(
            "flex size-9 items-center justify-center rounded-sm focus-visible:outline-2 focus-visible:outline-focus",
            inverted ? "text-sidebar-fg hover:bg-sidebar-active" : "text-muted hover:bg-surface-sunken",
            theme === value && (inverted ? "bg-sidebar-active" : "bg-surface-sunken text-text"),
          )}
        >
          <Icon aria-hidden className="size-5" />
        </button>
      ))}
    </div>
  );
}
