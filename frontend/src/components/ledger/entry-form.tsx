"use client";

import { PlusIcon, TrashIcon, WarningCircleIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { useBusinessDay } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CellInput } from "@/components/ui/cell-input";
import { Input } from "@/components/ui/input";
import { QueryState } from "@/components/ui/query-state";
import { SelectField } from "@/components/ui/select-field";
import { TBody, TFoot, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { TextareaField } from "@/components/ui/textarea-field";
import { toast } from "@/components/ui/toast";
import { useLedgerAccounts, usePostLedgerEntry, type LedgerAccount } from "@/lib/api/ledger";
import { fieldError, rowKey } from "@/lib/backoffice/forms";
import { cn } from "@/lib/cn";
import { useSurface } from "@/lib/surface";

import { blankLine, checkEntry, type LineDraft } from "./logic";
import { useLedgerMoney } from "./use-ledger-money";

/** A hand-written journal entry: dynamic lines, live totals, Save only once debits equal credits. */
export function EntryForm() {
  const t = useTranslations("ledgerJournal");
  const { location } = useSurface();
  const accounts = useLedgerAccounts(location.id);
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="text-h3 font-semibold tracking-tight">{t("newTitle")}</h2>
        <p className="text-body text-muted">{t("newHelp")}</p>
      </div>
      <QueryState query={accounts}>{(list) => <Form accounts={list} />}</QueryState>
    </div>
  );
}

function Form({ accounts }: { accounts: readonly LedgerAccount[] }) {
  const t = useTranslations("ledgerJournal");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const router = useRouter();
  const { today } = useBusinessDay();
  const money = useLedgerMoney();
  const post = usePostLedgerEntry(location.id);
  const [entryDate, setEntryDate] = useState(today);
  const [memo, setMemo] = useState("");
  const [lines, setLines] = useState<LineDraft[]>(() => [blankLine(rowKey()), blankLine(rowKey())]);
  const [touched, setTouched] = useState(false);
  const options = useMemo(
    () =>
      accounts
        .filter((a) => a.is_active)
        .sort((a, b) => a.code.localeCompare(b.code, "en", { numeric: true }))
        .map((a) => ({ value: a.id, label: `${a.code} · ${a.name}` })),
    [accounts],
  );
  const check = checkEntry({ entryDate, memo, lines }, location.currency, today);
  const { totals } = check;
  const base = `/m/${location.id}/accounting/journal`;
  const update = (key: string, patch: Partial<LineDraft>) =>
    setLines((all) => all.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const hint = check.errors.includes("tooFewLines")
    ? t("hintLines")
    : check.errors.includes("unbalanced")
      ? t("hintUnbalanced", { difference: money.full(Math.abs(totals.difference)) })
      : null;

  return (
    <form
      className="flex flex-col gap-6"
      aria-label={t("newTitle")}
      onSubmit={(e) => {
        e.preventDefault();
        setTouched(true);
        if (!check.body || post.isPending) return;
        post.mutate(check.body, {
          onSuccess: (entry) => {
            toast({ tone: "success", title: t("posted") });
            router.push(`${base}?entry=${entry.id}`);
          },
        });
      }}
    >
      <Card className="grid gap-4 md:grid-cols-[14rem_1fr]">
        <Input
          label={t("entryDate")}
          type="date"
          value={entryDate}
          max={today}
          error={
            fieldError(post.error, "entry_date") ??
            (touched && check.errors.includes("date") ? t("dateError") : undefined)
          }
          onChange={(e) => setEntryDate(e.target.value)}
        />
        <TextareaField
          label={t("memo")}
          rows={2}
          maxLength={500}
          value={memo}
          error={
            fieldError(post.error, "memo") ?? (touched && check.errors.includes("memo") ? t("memoError") : undefined)
          }
          onChange={(e) => setMemo(e.target.value)}
        />
      </Card>

      <Table>
        <caption className="sr-only">{t("linesCaption")}</caption>
        <THead>
          <tr>
            <Th>{t("colAccount")}</Th>
            <Th className="w-44" numeric>
              {t("colDebit")}
            </Th>
            <Th className="w-44" numeric>
              {t("colCredit")}
            </Th>
            <Th className="w-14">
              <span className="sr-only">{t("colRemove")}</span>
            </Th>
          </tr>
        </THead>
        <TBody>
          {lines.map((line, index) => {
            const lineError = check.lineErrors[line.key];
            const n = index + 1;
            return (
              <Tr key={line.key} className="h-auto align-top">
                <Td className="py-2">
                  <SelectField
                    label={t("accountForLine", { n })}
                    hideLabel
                    value={line.accountId}
                    placeholder={t("pickAccount")}
                    options={options}
                    error={touched && lineError === "account" ? t(`lineError.account`) : undefined}
                    onChange={(e) => update(line.key, { accountId: e.target.value })}
                  />
                </Td>
                <Td className="py-2">
                  <CellInput
                    label={t("debitForLine", { n })}
                    inputMode="decimal"
                    autoComplete="off"
                    className="text-right"
                    value={line.debit}
                    error={
                      lineError === "amount" || (touched && lineError === "bothSides")
                        ? t(`lineError.${lineError}`)
                        : undefined
                    }
                    onChange={(e) => update(line.key, { debit: e.target.value })}
                  />
                </Td>
                <Td className="py-2">
                  <CellInput
                    label={t("creditForLine", { n })}
                    inputMode="decimal"
                    autoComplete="off"
                    className="text-right"
                    value={line.credit}
                    error={touched && lineError === "noAmount" ? t("lineError.noAmount") : undefined}
                    onChange={(e) => update(line.key, { credit: e.target.value })}
                  />
                </Td>
                <Td className="py-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="md"
                    aria-label={t("removeLine", { n })}
                    disabled={lines.length <= 2}
                    icon={<TrashIcon aria-hidden className="size-4" />}
                    onClick={() => setLines((all) => all.filter((l) => l.key !== line.key))}
                  />
                </Td>
              </Tr>
            );
          })}
        </TBody>
        <TFoot>
          <Tr className="h-auto font-semibold">
            <Td className="py-3">
              <span className="flex flex-wrap items-center gap-3">
                {t("totals")}
                {totals.balanced ? (
                  <Badge tone="success">{t("balanced")}</Badge>
                ) : totals.debit === 0 && totals.credit === 0 ? (
                  <Badge tone="neutral">{t("enterAmounts")}</Badge>
                ) : (
                  <Badge tone="warning" icon={<WarningCircleIcon aria-hidden className="size-3.5" />}>
                    {t("notBalanced", { difference: money.full(Math.abs(totals.difference)) })}
                  </Badge>
                )}
              </span>
            </Td>
            <Td numeric data-testid="total-debit">
              {money.full(totals.debit)}
            </Td>
            <Td numeric data-testid="total-credit">
              {money.full(totals.credit)}
            </Td>
            <Td />
          </Tr>
        </TFoot>
      </Table>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button
          type="button"
          icon={<PlusIcon aria-hidden className="size-4" />}
          disabled={lines.length >= 200}
          onClick={() => setLines((all) => [...all, blankLine(rowKey())])}
        >
          {t("addLine")}
        </Button>
        <p role="status" className="text-label text-muted">
          {hint}
        </p>
      </div>

      <FormError error={post.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />

      <div className="flex flex-wrap justify-end gap-2">
        <Link href={base} className={cn(buttonVariants({ variant: "secondary" }))}>
          {tc("cancel")}
        </Link>
        <Button type="submit" variant="primary" loading={post.isPending} disabled={check.body === null}>
          {t("save")}
        </Button>
      </div>
    </form>
  );
}
