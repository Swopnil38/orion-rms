"use client";

import { BackspaceIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { cn } from "@/lib/cn";

export interface PinPadLabels {
  pad: string;
  digit: (digit: string) => string;
  clear: string;
  backspace: string;
  entered: (count: number, length: number) => string;
}

/**
 * 3 × 4 PIN pad with 80 px keys, masked dots, auto-submit on the final digit, and a shake
 * plus message on failure (Design System §4.2).
 */
export function PinPad({
  length = 4,
  onSubmit,
  error,
  disabled = false,
  labels,
}: {
  length?: number;
  onSubmit: (pin: string) => void;
  /** Set after a failed attempt; clears the entry and shakes the dots. */
  error?: string | null;
  disabled?: boolean;
  labels: PinPadLabels;
}) {
  const [pin, setPin] = useState("");
  const [shakeKey, setShakeKey] = useState(0);
  const [seenError, setSeenError] = useState(error);

  // A new failure clears the entry and shakes the dots (adjusting state during render).
  if (error !== seenError) {
    setSeenError(error);
    if (error) {
      setPin("");
      setShakeKey((k) => k + 1);
    }
  }

  const press = (digit: string) => {
    if (disabled || pin.length >= length) return;
    const next = pin + digit;
    setPin(next);
    if (next.length === length) onSubmit(next);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (/^\d$/.test(event.key)) press(event.key);
      else if (event.key === "Backspace") setPin((p) => p.slice(0, -1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const keyClass = cn(
    "flex h-20 w-24 items-center justify-center rounded-md border border-border bg-surface shadow-1",
    "text-display font-semibold text-text tabular transition-colors active:bg-primary active:text-primary-fg disabled:opacity-50",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus",
  );

  return (
    <div className="flex flex-col items-center gap-4" role="group" aria-label={labels.pad}>
      <div
        key={shakeKey}
        className={cn("flex gap-4", shakeKey > 0 && "animate-shake motion-reduce:animate-none")}
        aria-live="polite"
        aria-label={labels.entered(pin.length, length)}
        role="status"
      >
        {Array.from({ length }, (_, i) => (
          <span
            key={i}
            data-filled={i < pin.length}
            className={cn(
              "size-5 rounded-full border-2 transition-colors",
              i < pin.length ? "border-primary bg-primary" : "border-border-strong bg-transparent",
            )}
          />
        ))}
      </div>
      <p className="min-h-6 text-body text-danger" role="alert">
        {error ?? ""}
      </p>
      <div className="grid grid-cols-3 gap-3">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => (
          <button
            key={d}
            type="button"
            className={keyClass}
            disabled={disabled}
            aria-label={labels.digit(d)}
            onClick={() => press(d)}
          >
            {d}
          </button>
        ))}
        <button
          type="button"
          className={cn(keyClass, "text-body font-medium text-muted")}
          disabled={disabled}
          onClick={() => setPin("")}
        >
          {labels.clear}
        </button>
        <button
          type="button"
          className={keyClass}
          disabled={disabled}
          aria-label={labels.digit("0")}
          onClick={() => press("0")}
        >
          0
        </button>
        <button
          type="button"
          className={keyClass}
          disabled={disabled}
          aria-label={labels.backspace}
          onClick={() => setPin((p) => p.slice(0, -1))}
        >
          <BackspaceIcon aria-hidden weight="bold" className="size-6" />
        </button>
      </div>
    </div>
  );
}
