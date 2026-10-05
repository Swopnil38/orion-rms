"use client";

import { AddressBookIcon, PlusIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { QueryState } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { PageHeader } from "@/components/ui/page-header";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useHouseAccounts, type HouseAccount } from "@/lib/api/house";
import { useSurface } from "@/lib/surface";

import { AccountDialog } from "./account-dialog";
import { utilizationBp } from "./house-math";

/** House accounts (POS-04): who may charge to a tab, the limit, what is owed, and statements. */
export function AccountsPage() {
  const t = useTranslations("houseAccounts");
  const { location } = useSurface();
  const fmt = useLocationFormat();
  const query = useHouseAccounts(location.id);
  const [editing, setEditing] = useState<HouseAccount | "new" | null>(null);

  const add = (
    <Button variant="primary" icon={<PlusIcon aria-hidden className="size-4" />} onClick={() => setEditing("new")}>
      {t("new")}
    </Button>
  );
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} action={add} />
      <QueryState query={query} rows={5}>
        {(accounts) =>
          accounts.length === 0 ? (
            <EmptyState
              icon={<AddressBookIcon className="size-10" />}
              title={t("emptyTitle")}
              body={t("emptyBody")}
              action={add}
            />
          ) : (
            <Table>
              <caption className="sr-only">{t("tableCaption")}</caption>
              <THead>
                <Tr>
                  <Th>{t("name")}</Th>
                  <Th className="hidden md:table-cell">{t("contact")}</Th>
                  <Th numeric>{t("creditLimit")}</Th>
                  <Th numeric>{t("balance")}</Th>
                  <Th numeric>{t("available")}</Th>
                  <Th>{t("status")}</Th>
                  <Th>
                    <span className="sr-only">{t("actions")}</span>
                  </Th>
                </Tr>
              </THead>
              <TBody>
                {accounts.map((a) => {
                  const used = utilizationBp(a);
                  return (
                    <Tr key={a.id}>
                      <Td>
                        <Link
                          href={`/m/${location.id}/accounts/${a.id}`}
                          className="font-semibold text-text underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                        >
                          {a.name}
                        </Link>
                      </Td>
                      <Td className="hidden text-muted md:table-cell">{a.contact_name || a.email || "—"}</Td>
                      <Td numeric>
                        <MoneyText value={a.credit_limit} />
                      </Td>
                      <Td numeric>
                        <MoneyText value={a.balance} />
                        {used >= 8000 && (a.balance?.amount ?? 0) > 0 ? (
                          <span className="block text-caption text-warning">
                            {t("nearLimit", { percent: fmt.percentBp(used) })}
                          </span>
                        ) : null}
                      </Td>
                      <Td numeric>
                        <MoneyText value={a.available_credit} />
                      </Td>
                      <Td>
                        <Badge tone={a.is_active ? "success" : "neutral"}>
                          {a.is_active ? t("active") : t("closed")}
                        </Badge>
                      </Td>
                      <Td>
                        <div className="flex justify-end gap-1">
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={t("editNamed", { name: a.name })}
                            onClick={() => setEditing(a)}
                          >
                            {t("edit")}
                          </Button>
                        </div>
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
          )
        }
      </QueryState>
      <AccountDialog
        account={editing === "new" ? null : editing}
        open={editing !== null}
        onClose={() => setEditing(null)}
      />
    </>
  );
}
