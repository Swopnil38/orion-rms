"use client";

import { ArrowUUpLeftIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/ui/query-state";
import { Sheet } from "@/components/ui/sheet";
import { TBody, TFoot, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { useLedgerEntry, useReverseLedgerEntry, type LedgerEntryDetail } from "@/lib/api/ledger";
import { fieldError } from "@/lib/backoffice/forms";
import { useCan, useSurface } from "@/lib/surface";

import { ReversedBadge, SourceBadge } from "./entry-parts";
import { useLedgerMoney } from "./use-ledger-money";

/** One entry's lines, with the reverse action for people who may post. */
export function EntrySheet({
  entryId,
  onClose,
  onOpenEntry,
}: {
  entryId: string | null;
  onClose: () => void;
  onOpenEntry: (id: string) => void;
}) {
  const t = useTranslations("ledgerJournal");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const query = useLedgerEntry(location.id, entryId);
  // The dialog lives here, outside the data-dependent content, so swapping the sheet to the
  // new reversal never unmounts an open dialog (that leaves a stale focus layer behind).
  const [reversing, setReversing] = useState<LedgerEntryDetail | null>(null);
  return (
    <>
      <Sheet
        open={entryId !== null}
        onOpenChange={(open) => !open && onClose()}
        title={t("detailTitle")}
        closeLabel={tc("close")}
      >
        <QueryState query={query}>
          {(entry) => <EntryDetail entry={entry} onOpenEntry={onOpenEntry} onReverse={() => setReversing(entry)} />}
        </QueryState>
      </Sheet>
      {reversing ? (
        <ReverseDialog
          entry={reversing}
          onClose={() => setReversing(null)}
          onDone={(id) => {
            setReversing(null);
            onOpenEntry(id);
          }}
        />
      ) : null}
    </>
  );
}

function EntryDetail({
  entry,
  onOpenEntry,
  onReverse,
}: {
  entry: LedgerEntryDetail;
  onOpenEntry: (id: string) => void;
  onReverse: () => void;
}) {
  const t = useTranslations("ledgerJournal");
  const tl = useTranslations("ledger");
  const fmt = useLocationFormat();
  const money = useLedgerMoney();
  const canPost = useCan("accounting.post");
  const debit = entry.lines.reduce((sum, l) => sum + l.debit, 0);
  const credit = entry.lines.reduce((sum, l) => sum + l.credit, 0);
  const canReverse = canPost && !entry.is_reversed && entry.source !== "reversal";
  return (
    <div className="flex flex-col gap-4" data-testid="entry-detail">
      <div className="flex flex-col gap-2">
        <p className="text-body font-semibold">{entry.memo || entry.reference}</p>
        <p className="flex flex-wrap items-center gap-2">
          <SourceBadge source={entry.source} />
          {entry.is_reversed ? <ReversedBadge /> : null}
        </p>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-label">
          <dt className="text-muted">{tl("colDate")}</dt>
          <dd>{fmt.date(entry.entry_date)}</dd>
          <dt className="text-muted">{t("reference")}</dt>
          <dd className="font-mono break-all">{entry.reference}</dd>
          <dt className="text-muted">{t("recorded")}</dt>
          <dd>{fmt.dateTime(entry.created_at)}</dd>
        </dl>
      </div>
      {entry.is_reversed && entry.reversed_by_id ? (
        <p
          role="status"
          className="flex flex-wrap items-center gap-2 rounded-md bg-warning-bg p-3 text-label text-warning"
        >
          {t("reversedNotice")}
          <Button size="sm" onClick={() => onOpenEntry(entry.reversed_by_id as string)}>
            {t("openReversal")}
          </Button>
        </p>
      ) : null}
      {entry.reverses_id ? (
        <p className="flex flex-wrap items-center gap-2 rounded-md bg-surface-sunken p-3 text-label text-muted">
          {t("reversalNotice")}
          <Button size="sm" onClick={() => onOpenEntry(entry.reverses_id as string)}>
            {t("openOriginal")}
          </Button>
        </p>
      ) : null}
      <Table>
        <caption className="sr-only">{t("linesCaption")}</caption>
        <THead>
          <tr>
            <Th>{t("colAccount")}</Th>
            <Th numeric>{t("colDebit")}</Th>
            <Th numeric>{t("colCredit")}</Th>
          </tr>
        </THead>
        <TBody>
          {entry.lines.map((line) => (
            <Tr key={line.id} className="h-auto">
              <Td className="py-2">
                <span className="font-mono text-caption text-muted">{line.account_code}</span>{" "}
                <span className="font-medium">{line.account_name}</span>
                {line.memo ? <span className="block text-caption text-muted">{line.memo}</span> : null}
              </Td>
              <Td numeric>{line.debit > 0 ? money.full(line.debit) : ""}</Td>
              <Td numeric>{line.credit > 0 ? money.full(line.credit) : ""}</Td>
            </Tr>
          ))}
        </TBody>
        <TFoot>
          <Tr className="h-auto font-semibold">
            <Td className="py-2">{t("totals")}</Td>
            <Td numeric>{money.full(debit)}</Td>
            <Td numeric>{money.full(credit)}</Td>
          </Tr>
        </TFoot>
      </Table>
      {canReverse ? (
        <div>
          <Button icon={<ArrowUUpLeftIcon aria-hidden className="size-4" />} onClick={onReverse}>
            {t("reverse")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function ReverseDialog({
  entry,
  onClose,
  onDone,
}: {
  entry: LedgerEntryDetail;
  onClose: () => void;
  onDone: (reversalId: string) => void;
}) {
  const t = useTranslations("ledgerJournal");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const reverse = useReverseLedgerEntry(location.id);
  const [memo, setMemo] = useState("");
  const [date, setDate] = useState("");
  return (
    <Dialog
      open
      onOpenChange={(next) => !next && !reverse.isPending && onClose()}
      title={t("reverseTitle")}
      description={t("reverseBody", { memo: entry.memo || entry.reference })}
      closeLabel={tc("close")}
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          reverse.mutate(
            { id: entry.id, memo: memo.trim(), entryDate: date || undefined },
            {
              onSuccess: (reversal) => {
                toast({ tone: "success", title: t("reversedToast") });
                onDone(reversal.id);
              },
            },
          );
        }}
      >
        <TextareaField
          label={t("reverseMemo")}
          value={memo}
          maxLength={500}
          error={fieldError(reverse.error, "memo")}
          onChange={(e) => setMemo(e.target.value)}
        />
        <Input
          label={t("reverseDate")}
          type="date"
          value={date}
          max={today}
          helper={t("reverseDateHelp")}
          error={fieldError(reverse.error, "entry_date")}
          onChange={(e) => setDate(e.target.value)}
        />
        <FormError
          error={reverse.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose} disabled={reverse.isPending}>
            {tc("cancel")}
          </Button>
          <Button type="submit" variant="danger" loading={reverse.isPending} disabled={memo.trim() === ""}>
            {t("reverseConfirm")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
