"use client";

import { ArrowsClockwiseIcon, WarningIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { discard, retry, useOutbox } from "@/lib/offline/outbox";

/** Status-strip chip: how many writes are waiting to sync, and a sheet to resolve failed ones. */
export function OutboxIndicator() {
  const t = useTranslations("outbox");
  const tc = useTranslations("common");
  const { pending, failed } = useOutbox();
  const [open, setOpen] = useState(false);
  if (!pending && failed.length === 0) return null;
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 rounded-sm px-2 py-1 text-label font-medium hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
      >
        {failed.length ? (
          <WarningIcon aria-hidden weight="bold" className="size-5 text-danger" />
        ) : (
          <ArrowsClockwiseIcon aria-hidden weight="bold" className="size-5 text-warning" />
        )}
        {failed.length ? t("failed", { count: failed.length }) : t("pending", { count: pending })}
      </button>
      <Sheet open={open} onOpenChange={setOpen} title={t("title")} closeLabel={tc("close")}>
        <p className="mb-4 text-muted">{t("description")}</p>
        <ul className="flex flex-col gap-3">
          {failed.map((entry) => (
            <li key={entry.id} className="rounded-md border border-border p-3">
              <p className="font-semibold">{entry.label}</p>
              <p className="text-danger">{entry.error?.message}</p>
              <div className="mt-2 flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => retry(entry.id)}>
                  {tc("retry")}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => discard(entry.id)}>
                  {t("discard")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
        {pending ? <p className="mt-4 text-muted">{t("pending", { count: pending })}</p> : null}
      </Sheet>
    </>
  );
}
