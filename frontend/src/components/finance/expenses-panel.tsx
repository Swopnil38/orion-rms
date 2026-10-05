"use client";

import { PencilSimpleIcon, PlusIcon, ReceiptIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { ConfirmDialog } from "@/components/staff/confirm-dialog";
import { MoneyInput } from "@/components/staff/money-input";
import { FormLevelError, QueryState, fieldError } from "@/components/staff/query-state";
import { SelectField } from "@/components/staff/select-field";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { formatMinorForInput } from "@/lib/backoffice/decimal";
import {
  EXPENSE_CATEGORIES,
  useExpenses,
  useSaveExpense,
  useVoidExpense,
  type Expense,
  type ExpenseCategory,
} from "@/lib/api/finance";
import { useSurface } from "@/lib/surface";

import { expenseBody, monthEnd, type ExpenseDraft, type ExpenseErrors, type Period } from "./period";

function isWholeMonth(e: Expense): boolean {
  return e.period_start.endsWith("-01") && monthEnd(e.period_start) === e.period_end;
}

function draftOf(expense: Expense | null, today: string, currency: string): ExpenseDraft {
  if (!expense) {
    return {
      category: "rent",
      amount: "",
      mode: "month",
      month: today.slice(0, 7),
      start: today,
      end: today,
      note: "",
    };
  }
  const whole = isWholeMonth(expense);
  return {
    category: expense.category as ExpenseCategory,
    amount: formatMinorForInput(expense.amount.amount, currency),
    mode: whole ? "month" : "range",
    month: expense.period_start.slice(0, 7),
    start: expense.period_start,
    end: expense.period_end,
    note: expense.note,
  };
}

/** Operating expenses that feed the P&L: add, edit, void (FIN-05). Voided rows leave the list but stay audited. */
export function ExpensesPanel({ period }: { period: Period }) {
  const t = useTranslations("financeExpenses");
  const tf = useTranslations("financeCommon");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const query = useExpenses(location.id, period);
  const voidExpense = useVoidExpense(location.id);
  const [editing, setEditing] = useState<Expense | "new" | null>(null);
  const [voiding, setVoiding] = useState<Expense | null>(null);

  const label = (e: Expense) =>
    isWholeMonth(e)
      ? new Intl.DateTimeFormat(fmt.locale, { timeZone: "UTC", month: "long", year: "numeric" }).format(
          new Date(`${e.period_start}T12:00:00Z`),
        )
      : t("rangeLabel", { start: fmt.date(e.period_start), end: fmt.date(e.period_end) });

  const add = (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-4" />} onClick={() => setEditing("new")}>
      {t("add")}
    </Button>
  );

  return (
    <section aria-labelledby="expenses-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="expenses-title" className="text-h2 font-semibold">
            {t("title")}
          </h2>
          <p className="text-body text-muted">{t("description")}</p>
        </div>
        {add}
      </div>
      <QueryState query={query} rows={3}>
        {(expenses) =>
          expenses.length === 0 ? (
            <EmptyState
              icon={<ReceiptIcon className="size-10" />}
              title={t("emptyTitle")}
              body={t("emptyBody")}
              action={add}
            />
          ) : (
            <Table>
              <caption className="sr-only">{t("tableCaption")}</caption>
              <THead>
                <Tr>
                  <Th>{t("category")}</Th>
                  <Th>{t("period")}</Th>
                  <Th className="hidden md:table-cell">{t("note")}</Th>
                  <Th className="hidden lg:table-cell">{t("addedBy")}</Th>
                  <Th numeric>{t("amount")}</Th>
                  <Th>
                    <span className="sr-only">{tf("actions")}</span>
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {expenses.map((e) => (
                  <Tr key={e.id}>
                    <Td className="font-medium">{t(`categories.${e.category as "rent"}`)}</Td>
                    <Td>{label(e)}</Td>
                    <Td className="hidden text-muted md:table-cell">{e.note || "—"}</Td>
                    <Td className="hidden text-muted lg:table-cell">{e.created_by_name || "—"}</Td>
                    <Td numeric>
                      <MoneyText value={e.amount} />
                    </Td>
                    <Td>
                      <div className="flex justify-end gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("editNamed", {
                            category: t(`categories.${e.category as "rent"}`),
                            period: label(e),
                          })}
                          icon={<PencilSimpleIcon aria-hidden className="size-4" />}
                          onClick={() => setEditing(e)}
                        />
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("voidNamed", {
                            category: t(`categories.${e.category as "rent"}`),
                            period: label(e),
                          })}
                          icon={<TrashIcon aria-hidden className="size-4" />}
                          onClick={() => setVoiding(e)}
                        />
                      </div>
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          )
        }
      </QueryState>
      <ExpenseDialog
        expense={editing === "new" ? null : editing}
        open={editing !== null}
        onClose={() => setEditing(null)}
      />
      <ConfirmDialog
        open={voiding !== null}
        onOpenChange={(open) => !open && setVoiding(null)}
        title={t("voidTitle")}
        body={
          voiding
            ? t("voidBody", { category: t(`categories.${voiding.category as "rent"}`), period: label(voiding) })
            : ""
        }
        confirmLabel={t("void")}
        destructive
        pending={voidExpense.isPending}
        error={voidExpense.error}
        onConfirm={() =>
          voiding &&
          voidExpense.mutate(voiding.id, {
            onSuccess: () => {
              setVoiding(null);
              toast({ tone: "success", title: t("voided") });
            },
          })
        }
      />
    </section>
  );
}

function ExpenseDialog({ expense, open, onClose }: { expense: Expense | null; open: boolean; onClose: () => void }) {
  const t = useTranslations("financeExpenses");
  const tc = useTranslations("common");
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={expense ? t("editTitle") : t("addTitle")}
      description={t("formHelp")}
      closeLabel={tc("close")}
    >
      {open ? <ExpenseForm key={expense?.id ?? "new"} expense={expense} onClose={onClose} /> : null}
    </Dialog>
  );
}

function ExpenseForm({ expense, onClose }: { expense: Expense | null; onClose: () => void }) {
  const t = useTranslations("financeExpenses");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const save = useSaveExpense(location.id);
  const [draft, setDraft] = useState(() => draftOf(expense, today, location.currency));
  const [errors, setErrors] = useState<ExpenseErrors>({});
  const set = <K extends keyof ExpenseDraft>(key: K, value: ExpenseDraft[K]) =>
    setDraft((d) => ({ ...d, [key]: value }));
  const message = (field: keyof ExpenseErrors) => {
    const local = errors[field];
    if (local) return t(`error.${local}`);
    return fieldError(save.error, field);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = expenseBody(draft, location.currency);
    if (!result.body) {
      setErrors(result.errors);
      return;
    }
    setErrors({});
    save.mutate(
      { id: expense?.id, body: result.body },
      {
        onSuccess: () => {
          toast({ tone: "success", title: expense ? t("saved") : t("added") });
          onClose();
        },
      },
    );
  };

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <SelectField
        label={t("category")}
        value={draft.category}
        onChange={(e) => set("category", e.target.value as ExpenseCategory)}
        options={EXPENSE_CATEGORIES.map((c) => ({ value: c, label: t(`categories.${c as "rent"}`) }))}
      />
      <MoneyInput
        label={t("amount")}
        currency={location.currency}
        value={draft.amount}
        onChange={(e) => set("amount", e.target.value)}
        error={message("amount")}
        helper={draft.mode === "month" ? t("amountMonthHelp") : t("amountRangeHelp")}
      />
      <SelectField
        label={t("appliesTo")}
        value={draft.mode}
        onChange={(e) => set("mode", e.target.value as ExpenseDraft["mode"])}
        options={[
          { value: "month", label: t("modeMonth") },
          { value: "range", label: t("modeRange") },
        ]}
      />
      {draft.mode === "month" ? (
        <Input
          label={t("month")}
          type="month"
          value={draft.month}
          onChange={(e) => set("month", e.target.value)}
          error={message("month")}
        />
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <Input
            label={t("from")}
            type="date"
            value={draft.start}
            onChange={(e) => set("start", e.target.value)}
            error={message("start")}
          />
          <Input
            label={t("to")}
            type="date"
            value={draft.end}
            onChange={(e) => set("end", e.target.value)}
            error={message("end")}
          />
        </div>
      )}
      <Input
        label={t("note")}
        value={draft.note}
        maxLength={200}
        onChange={(e) => set("note", e.target.value)}
        error={fieldError(save.error, "note")}
      />
      <FormLevelError error={save.error} shownFields={["amount", "month", "start", "end", "note", "category"]} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose} disabled={save.isPending}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {expense ? t("save") : t("add")}
        </Button>
      </div>
    </form>
  );
}
