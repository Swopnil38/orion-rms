"use client";

import { XIcon } from "@phosphor-icons/react";
import { useId, useState, type KeyboardEvent } from "react";

import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";

/** Adds a value to a tag list: trimmed, max length, no duplicates (case-insensitive). */
export function addTag(tags: readonly string[], raw: string, maxLength = 40): string[] {
  const value = raw.trim().replace(/,+$/, "").trim().slice(0, maxLength);
  if (!value || tags.some((t) => t.toLowerCase() === value.toLowerCase())) return [...tags];
  return [...tags, value];
}

/** Chips with a text box: Enter or comma adds, Backspace on an empty box removes the last. */
export function TagInput({
  label,
  value,
  onChange,
  removeLabel,
  helper,
  tone = "neutral",
}: {
  label: string;
  value: readonly string[];
  onChange: (tags: string[]) => void;
  removeLabel: (tag: string) => string;
  helper?: string;
  tone?: "neutral" | "danger";
}) {
  const id = useId();
  const touch = useDensity() === "touch";
  const [draft, setDraft] = useState("");

  const commit = () => {
    if (!draft.trim()) return;
    onChange(addTag(value, draft));
    setDraft("");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      commit();
    } else if (event.key === "Backspace" && !draft && value.length) {
      onChange(value.slice(0, -1));
    }
  };

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-label font-medium">
        {label}
      </label>
      <div
        className={cn(
          "flex flex-wrap items-center gap-2 rounded-sm border border-border-strong bg-surface px-2 py-1",
          "focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-focus",
          touch ? "min-h-14" : "min-h-10",
        )}
      >
        <ul className="contents">
          {value.map((tag) => (
            <li
              key={tag}
              className={cn(
                "flex h-7 items-center gap-1 rounded-full pr-1 pl-3 text-label font-medium",
                tone === "danger" ? "bg-danger-bg text-danger" : "bg-surface-sunken text-text",
              )}
            >
              {tag}
              <button
                type="button"
                aria-label={removeLabel(tag)}
                onClick={() => onChange(value.filter((t) => t !== tag))}
                className="rounded-full p-1 hover:bg-surface focus-visible:outline-2 focus-visible:outline-focus"
              >
                <XIcon aria-hidden className="size-3" />
              </button>
            </li>
          ))}
        </ul>
        <input
          id={id}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          onBlur={commit}
          aria-describedby={helper ? `${id}-h` : undefined}
          className="min-w-24 flex-1 bg-transparent py-1 text-text outline-none"
          maxLength={40}
        />
      </div>
      {helper ? (
        <p id={`${id}-h`} className="text-caption text-muted">
          {helper}
        </p>
      ) : null}
    </div>
  );
}
