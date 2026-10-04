"use client";

import * as RadixDialog from "@radix-ui/react-dialog";
import { XIcon } from "@phosphor-icons/react";
import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

/** Side sheet: from the right on Desk and POS (modifiers), from the bottom on phones (§4.6). */
export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  side = "right",
  children,
  closeLabel,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  side?: "right" | "bottom";
  children?: ReactNode;
  closeLabel: string;
}) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-30 bg-text/30" />
        <RadixDialog.Content
          className={cn(
            "fixed z-30 flex flex-col bg-surface-raised text-text shadow-3",
            "duration-(--motion-slow) ease-out",
            side === "right"
              ? "inset-y-0 right-0 w-full max-w-105 border-l border-border"
              : "inset-x-0 bottom-0 max-h-[85dvh] rounded-t-lg border-t border-border",
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-border p-4">
            <div className="flex flex-col gap-1">
              <RadixDialog.Title className="text-h3 font-semibold">{title}</RadixDialog.Title>
              {description ? (
                <RadixDialog.Description className="text-label text-muted">{description}</RadixDialog.Description>
              ) : null}
            </div>
            <RadixDialog.Close
              aria-label={closeLabel}
              className="rounded-sm p-1 text-muted hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
            >
              <XIcon aria-hidden className="size-5" />
            </RadixDialog.Close>
          </div>
          <div className="flex-1 overflow-y-auto p-4">{children}</div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
