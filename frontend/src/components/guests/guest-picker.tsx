"use client";

import { MagnifyingGlassIcon, WarningOctagonIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useGuestSearch, type Guest } from "@/lib/api/guests";
import { cn } from "@/lib/cn";
import { useDensity } from "@/lib/density";
import { useSurface } from "@/lib/surface";

export function useDebounced<T>(value: T, ms = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

/** Guest search by name, phone or email with a result list (GST-01 lookup). */
export function GuestPicker({
  onPick,
  selectedId,
  label,
  autoFocus,
}: {
  onPick: (guest: Guest) => void;
  selectedId?: string | null;
  label?: string;
  autoFocus?: boolean;
}) {
  const t = useTranslations("fohGuests");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const touch = useDensity() === "touch";
  const [q, setQ] = useState("");
  const query = useDebounced(q);
  const results = useGuestSearch(location.id, query, query.trim().length >= 2);

  return (
    <div className="flex flex-col gap-2">
      <Input
        label={label ?? t("search")}
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder={t("searchPlaceholder")}
        autoFocus={autoFocus}
        autoComplete="off"
      />
      {query.trim().length < 2 ? null : results.isPending ? (
        <Spinner label={tc("loading")} />
      ) : results.isError ? (
        <FormError
          error={results.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
      ) : results.data.length === 0 ? (
        <p className="flex items-center gap-2 text-muted" role="status">
          <MagnifyingGlassIcon aria-hidden className="size-4" />
          {t("noMatches")}
        </p>
      ) : (
        <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto" aria-label={t("results")}>
          {results.data.map((guest) => (
            <li key={guest.id}>
              <button
                type="button"
                aria-pressed={selectedId === guest.id}
                onClick={() => onPick(guest)}
                className={cn(
                  "flex w-full items-center justify-between gap-3 rounded-sm border px-3 text-left hover:bg-surface-sunken",
                  "focus-visible:outline-2 focus-visible:outline-focus",
                  touch ? "min-h-14" : "min-h-10",
                  selectedId === guest.id ? "border-primary" : "border-border",
                )}
              >
                <span className="flex flex-col">
                  <span className="font-semibold">{guest.display_name}</span>
                  <span className="text-label text-muted">
                    {[guest.phone, guest.email].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span className="flex items-center gap-2 text-label">
                  {guest.allergies.length ? (
                    <span className="flex items-center gap-1 font-semibold text-danger">
                      <WarningOctagonIcon aria-hidden weight="bold" className="size-4" />
                      {t("hasAllergies")}
                    </span>
                  ) : null}
                  <span className="tabular text-muted">{t("visits", { count: guest.visit_count })}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
