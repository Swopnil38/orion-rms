"use client";

import { ArrowLeftIcon, CoinsIcon, ReceiptIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { periodError, presetPeriod, type Period } from "@/components/finance/period";
import { PeriodPicker } from "@/components/finance/period-picker";
import { QueryState } from "@/components/staff/query-state";
import { useBusinessDay, useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useHouseAccounts, useHouseStatement, type HouseStatement } from "@/lib/api/house";
import { useSurface } from "@/lib/surface";

import { AccountDialog } from "./account-dialog";
import { RecordPaymentDialog } from "./record-payment-dialog";

/** One account's statement for a period, with record payment and edit (POS-04). */
export function StatementPage({ accountId }: { accountId: string }) {
  const t = useTranslations("houseAccounts");
  const { location } = useSurface();
  const { today } = useBusinessDay();
  const [period, setPeriod] = useState<Period>(() => presetPeriod("month", today));
  const invalid = periodError(period) !== null;
  const effective = invalid ? presetPeriod("month", today) : period;
  const statement = useHouseStatement(location.id, accountId, effective.start, effective.end);
  const accounts = useHouseAccounts(location.id);
  const account = accounts.data?.find((a) => a.id === accountId) ?? statement.data?.account ?? null;
  const [paying, setPaying] = useState(false);
  const [editing, setEditing] = useState(false);

  return (
    <>
      <Link
        href={`/m/${location.id}/accounts`}
        className="mb-4 flex w-fit items-center gap-1 text-label font-medium text-text underline underline-offset-4"
      >
        <ArrowLeftIcon aria-hidden className="size-4" />
        {t("backToAccounts")}
      </Link>
      <PageHeader
        title={account?.name ?? t("statement")}
        description={account?.contact_name || account?.email || t("statementDescription")}
        action={
          account ? (
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => setEditing(true)}>
                {t("edit")}
              </Button>
              <Button
                variant="primary"
                icon={<CoinsIcon aria-hidden className="size-4" />}
                disabled={(account.balance?.amount ?? 0) <= 0}
                onClick={() => setPaying(true)}
              >
                {t("recordPayment")}
              </Button>
            </div>
          ) : null
        }
      />
      <div className="mb-6">
        <PeriodPicker period={period} onChange={setPeriod} today={today} />
      </div>
      {invalid ? null : (
        <QueryState query={statement} rows={6}>
          {(s) => <Statement statement={s} />}
        </QueryState>
      )}
      {account ? (
        <>
          <RecordPaymentDialog account={account} open={paying} onClose={() => setPaying(false)} />
          <AccountDialog account={account} open={editing} onClose={() => setEditing(false)} />
        </>
      ) : null}
    </>
  );
}

function Statement({ statement }: { statement: HouseStatement }) {
  const t = useTranslations("houseAccounts");
  const fmt = useLocationFormat();
  const stats = [
    { key: "opening", label: t("opening"), value: statement.opening_balance },
    { key: "charges", label: t("charges"), value: statement.charges },
    { key: "refunds", label: t("refunds"), value: statement.refunds },
    { key: "payments", label: t("payments"), value: statement.payments },
    { key: "closing", label: t("closing"), value: statement.closing_balance },
  ];
  return (
    <div className="flex flex-col gap-6">
      <section aria-label={t("summary")} className="grid grid-cols-2 gap-6 md:grid-cols-5">
        {stats.map((s) => (
          <Card key={s.key} className="flex flex-col gap-1 p-5">
            <span className="text-label font-medium text-muted">{s.label}</span>
            <MoneyText
              value={s.value}
              className={
                s.key === "closing" ? "text-h1 font-semibold tracking-tight" : "text-h2 font-semibold tracking-tight"
              }
            />
          </Card>
        ))}
      </section>
      {statement.entries.length === 0 ? (
        <EmptyState icon={<ReceiptIcon className="size-10" />} title={t("noEntriesTitle")} body={t("noEntriesBody")} />
      ) : (
        <Table>
          <caption className="sr-only">
            {t("entriesCaption", { start: fmt.date(statement.start), end: fmt.date(statement.end) })}
          </caption>
          <THead>
            <Tr>
              <Th>{t("day")}</Th>
              <Th>{t("kind")}</Th>
              <Th>{t("detail")}</Th>
              <Th className="hidden md:table-cell">{t("locationCol")}</Th>
              <Th numeric>{t("amount")}</Th>
            </Tr>
          </THead>
          <TBody>
            {statement.entries.map((e) => (
              <Tr key={e.id}>
                <Td>{fmt.date(e.business_day)}</Td>
                <Td>
                  <Badge tone={e.kind === "payment" ? "success" : e.kind === "refund" ? "info" : "neutral"}>
                    {t(`kinds.${e.kind as "charge"}`)}
                  </Badge>
                </Td>
                <Td className="text-muted">
                  {e.kind === "payment"
                    ? [t(`methods.${e.method as "cash"}`), e.reference].filter(Boolean).join(" · ")
                    : e.check_number
                      ? t("checkNumber", { number: e.check_number })
                      : "—"}
                </Td>
                <Td className="hidden text-muted md:table-cell">{e.location_name}</Td>
                <Td numeric>
                  <MoneyText value={e.amount} />
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </div>
  );
}
