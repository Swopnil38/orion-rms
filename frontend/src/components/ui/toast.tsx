"use client";

import * as RadixToast from "@radix-ui/react-toast";
import { CheckCircleIcon, InfoIcon, WarningOctagonIcon, XIcon } from "@phosphor-icons/react";
import { create } from "zustand";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

export type ToastTone = "success" | "error" | "info";

interface ToastItem {
  id: number;
  tone: ToastTone;
  title: string;
  description?: string;
}

interface ToastStore {
  toasts: ToastItem[];
  push: (toast: Omit<ToastItem, "id">) => void;
  dismiss: (id: number) => void;
}

let nextId = 1;

/** Max 3 visible; success auto-dismisses after 5 s, errors stay until dismissed (§4.6). */
export const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  push: (toast) => set((s) => ({ toasts: [...s.toasts, { ...toast, id: nextId++ }].slice(-3) })),
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

export function toast(t: Omit<ToastItem, "id">): void {
  useToastStore.getState().push(t);
}

const ICONS = { success: CheckCircleIcon, error: WarningOctagonIcon, info: InfoIcon } as const;
const TONES = {
  success: "border-success text-success",
  error: "border-danger text-danger",
  info: "border-info text-info",
} as const;

export function Toaster({ closeLabel }: { closeLabel: string }) {
  const { toasts, dismiss } = useToastStore();
  const density = useDensity();
  return (
    <RadixToast.Provider swipeDirection={density === "touch" ? "up" : "right"}>
      {toasts.map((t) => {
        const Icon = ICONS[t.tone];
        return (
          <RadixToast.Root
            key={t.id}
            type={t.tone === "error" ? "foreground" : "background"}
            duration={t.tone === "error" ? Infinity : 5000}
            onOpenChange={(open) => !open && dismiss(t.id)}
            className="flex items-start gap-3 rounded-md border-l-4 border-y border-r border-y-border border-r-border bg-surface-raised p-4 text-text shadow-2"
          >
            <Icon aria-hidden className={cn("mt-0.5 size-5 shrink-0", TONES[t.tone])} />
            <div className="flex flex-1 flex-col gap-1">
              <RadixToast.Title className="font-semibold">{t.title}</RadixToast.Title>
              {t.description ? (
                <RadixToast.Description className="text-label text-muted">{t.description}</RadixToast.Description>
              ) : null}
            </div>
            <RadixToast.Close aria-label={closeLabel} className="rounded-sm p-1 text-muted hover:bg-surface-sunken">
              <XIcon aria-hidden className="size-4" />
            </RadixToast.Close>
          </RadixToast.Root>
        );
      })}
      <RadixToast.Viewport
        className={cn(
          "fixed z-50 flex w-full max-w-sm flex-col gap-2 p-4 outline-none",
          density === "touch" ? "top-0 left-1/2 -translate-x-1/2" : "right-0 bottom-0",
        )}
      />
    </RadixToast.Provider>
  );
}
