"use client";

import { BookOpenTextIcon, PlusIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";

import { useBusinessDay } from "@/components/staff/use-location-format";
import { Button, buttonVariants } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { LEDGER_SOURCES, useLedgerEntries, type LedgerEntrySource } from "@/lib/api/ledger";
import { cn } from "@/lib/cn";
import { useCan, useSurface } from "@/lib/surface";

import { EntriesTable } from "./entry-parts";
import { EntrySheet } from "./entry-sheet";

const PAGE_SIZE = 25;

/** The journal: filter by dates and source, page through entries, open one to read or reverse it. */
export function JournalPanel() {
  const t = useTranslations("ledgerJournal");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const canPost = useCan("accounting.post");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const start = params.get("start") ?? "";
  const end = params.get("end") ?? "";
  const rawSource = params.get("source");
  const source = LEDGER_SOURCES.includes(rawSource as LedgerEntrySource) ? (rawSource as LedgerEntrySource) : undefined;
  const page = Math.max(1, Number(params.get("page")) || 1);
  const entryId = params.get("entry");
  const rangeInvalid = start !== "" && end !== "" && end < start;
  const query = useLedgerEntries(location.id, {
    start: rangeInvalid ? undefined : start,
    end: rangeInvalid ? undefined : end,
    source,
    page,
    pageSize: PAGE_SIZE,
  });
  const set = (next: Record<string, string | null>) => {
    const q = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v === null || v === "") q.delete(k);
      else q.set(k, v);
    }
    const qs = q.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const filtered = start !== "" || end !== "" || source !== undefined;
  return (
    <div className="flex flex-col gap-6">
      <SectionToolbar
        title={t("title")}
        description={t("help")}
        actions={
          canPost ? (
            <Link
              href={`/m/${location.id}/accounting/journal/new`}
              className={cn(buttonVariants({ variant: "primary" }))}
            >
              <PlusIcon aria-hidden className="size-4" />
              {t("new")}
            </Link>
          ) : null
        }
      />
      <form
        role="search"
        aria-label={t("filters")}
        className="flex flex-wrap items-start gap-3"
        onSubmit={(e) => e.preventDefault()}
      >
        <Input
          label={t("from")}
          type="date"
          value={start}
          max={today}
          onChange={(e) => set({ start: e.target.value, page: null })}
        />
        <Input
          label={t("to")}
          type="date"
          value={end}
          max={today}
          error={rangeInvalid ? t("rangeError") : undefined}
          onChange={(e) => set({ end: e.target.value, page: null })}
        />
        <SelectField
          label={t("sourceLabel")}
          value={source ?? ""}
          placeholder={t("allSources")}
          options={LEDGER_SOURCES.map((value) => ({ value, label: t(`source.${value}`) }))}
          onChange={(e) => set({ source: e.target.value, page: null })}
        />
        {filtered ? (
          <div className="self-end">
            <Button
              type="button"
              variant="ghost"
              onClick={() => set({ start: null, end: null, source: null, page: null })}
            >
              {t("clear")}
            </Button>
          </div>
        ) : null}
      </form>
      <QueryState query={query}>
        {(result) => {
          const pages = Math.max(1, Math.ceil(result.count / PAGE_SIZE));
          return result.results.length === 0 ? (
            <EmptyState
              icon={<BookOpenTextIcon className="size-10" />}
              title={filtered ? t("noMatchTitle") : t("emptyTitle")}
              body={filtered ? t("noMatchBody") : t("emptyBody")}
            />
          ) : (
            <div className="flex flex-col gap-3">
              <EntriesTable
                entries={result.results}
                caption={t("title")}
                onOpen={(entry) => set({ entry: entry.id })}
              />
              <nav aria-label={t("paging")} className="flex flex-wrap items-center justify-between gap-3">
                <span className="text-label text-muted" aria-live="polite">
                  {t("pageOf", { page: result.page, pages, count: result.count })}
                </span>
                <span className="flex gap-2">
                  <Button size="sm" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>
                    {t("previous")}
                  </Button>
                  <Button size="sm" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}>
                    {t("next")}
                  </Button>
                </span>
              </nav>
            </div>
          );
        }}
      </QueryState>
      <EntrySheet entryId={entryId} onOpenEntry={(id) => set({ entry: id })} onClose={() => set({ entry: null })} />
    </div>
  );
}
