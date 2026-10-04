"use client";

import { useEffect, useSyncExternalStore } from "react";

export type Theme = "light" | "dark" | "system";

const STORAGE_KEY = "orion.theme";

export function readStoredTheme(): Theme {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The device's chosen theme ("system" until the device picks one). */
export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, readStoredTheme, () => "system");
}

export function storeTheme(theme: Theme): void {
  try {
    if (theme === "system") window.localStorage.removeItem(STORAGE_KEY);
    else window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Storage can be unavailable (private mode); the theme still applies for this session.
  }
  applyTheme(theme);
  listeners.forEach((listener) => listener());
}

/** Applies the device's stored theme (manual toggle per device, Design System §5). */
export function ThemeSync() {
  useEffect(() => {
    applyTheme(readStoredTheme());
  }, []);
  return null;
}

/** Forces a theme while mounted (KDS forces dark, Design System §6). */
export function ForceTheme({ theme }: { theme: Exclude<Theme, "system"> }) {
  useEffect(() => {
    const root = document.documentElement;
    const previous = root.getAttribute("data-theme");
    root.setAttribute("data-theme", theme);
    return () => {
      if (previous) root.setAttribute("data-theme", previous);
      else root.removeAttribute("data-theme");
    };
  }, [theme]);
  return null;
}
