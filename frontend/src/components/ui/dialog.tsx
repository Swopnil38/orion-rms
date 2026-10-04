"use client";

import * as RadixDialog from "@radix-ui/react-dialog";
import { XIcon } from "@phosphor-icons/react";
import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

/** Centred dialog, max 560 px, focus-trapped (Design System §4.6). */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  closeLabel,
  dismissible = true,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  closeLabel: string;
  /** Destructive confirmations mid-action set this false so Esc and outside clicks do nothing. */
  dismissible?: boolean;
}) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-text/40" />
        <RadixDialog.Content
          onEscapeKeyDown={(e) => !dismissible && e.preventDefault()}
          onPointerDownOutside={(e) => !dismissible && e.preventDefault()}
          className={cn(
            "fixed top-1/2 left-1/2 z-40 w-[calc(100%-32px)] max-w-140 -translate-x-1/2 -translate-y-1/2",
            "rounded-lg bg-surface-raised p-6 text-text shadow-3",
          )}
        >
          <div className="mb-4 flex items-start justify-between gap-4">
            <div className="flex flex-col gap-1">
              <RadixDialog.Title className="text-h2 font-semibold">{title}</RadixDialog.Title>
              {description ? (
                <RadixDialog.Description className="text-body text-muted">{description}</RadixDialog.Description>
              ) : null}
            </div>
            {dismissible ? (
              <RadixDialog.Close
                aria-label={closeLabel}
                className="rounded-sm p-1 text-muted hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
              >
                <XIcon aria-hidden className="size-5" />
              </RadixDialog.Close>
            ) : null}
          </div>
          {children}
          {footer ? <div className="mt-6 flex justify-end gap-2">{footer}</div> : null}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
