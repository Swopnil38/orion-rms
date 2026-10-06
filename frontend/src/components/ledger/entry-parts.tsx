"use client";

import { ArrowUUpLeftIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import type { LedgerEntry, LedgerEntrySource } from "@/lib/api/ledger";
import { cn } from "@/lib/cn";

import { useLedgerMoney } from "./use-ledger-money";

const SOURCE_TONE = { daily_sales: "info", expense: "neutral", manual: "neutral", reversal: "warning" } as const;

export function SourceBadge({ source }: { source: LedgerEntrySource }) {
  const t = useTranslations("ledger");
  return <Badge tone={SOURCE_TONE[source]}>{t(`source.${source}`)}</Badge>;
}

/** "Reversed" marks an entry that has been cancelled out by a later reversal. */
export function ReversedBadge() {
  const t = useTranslations("ledger");
  return (
    <Badge tone="danger" icon={<ArrowUUpLeftIcon aria-hidden className="size-3.5" />}>
      {t("reversed")}
    </Badge>
  );
}

/** Entries as a desk table; the memo opens the entry. Reversed entries are struck through and badged. */
export function EntriesTable({
  entries,
  onOpen,
  caption,
}: {
  entries: readonly LedgerEntry[];
  onOpen: (entry: LedgerEntry) => void;
  caption: string;
}) {
  const t = useTranslations("ledger");
  const fmt = useLocationFormat();
  const money = useLedgerMoney();
  return (
    <Table>
      <caption className="sr-only">{caption}</caption>
      <THead>
        <tr>
          <Th>{t("colDate")}</Th>
          <Th>{t("colMemo")}</Th>
          <Th>{t("colSource")}</Th>
          <Th numeric>{t("colTotal")}</Th>
        </tr>
      </THead>
      <TBody>
        {entries.map((entry) => (
          <Tr key={entry.id} data-reversed={entry.is_reversed ? "true" : undefined}>
            <Td className="whitespace-nowrap">{fmt.date(entry.entry_date)}</Td>
            <Td className="max-w-md py-2">
              <button
                type="button"
                onClick={() => onOpen(entry)}
                className={cn(
                  "rounded-sm text-left font-medium hover:underline focus-visible:outline-2 focus-visible:outline-focus",
                  entry.is_reversed && "text-muted line-through",
                )}
              >
                {entry.memo || entry.reference}
              </button>
              <span className="block truncate font-mono text-caption text-muted">{entry.reference}</span>
            </Td>
            <Td>
              <span className="flex flex-wrap items-center gap-1">
                <SourceBadge source={entry.source} />
                {entry.is_reversed ? <ReversedBadge /> : null}
              </span>
            </Td>
            <Td numeric className={cn(entry.is_reversed && "text-muted line-through")}>
              {money.full(entry.total)}
            </Td>
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}
