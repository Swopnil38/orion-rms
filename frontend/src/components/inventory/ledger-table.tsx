"use client";

import { useFormatter, useTranslations } from "next-intl";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import type { BaseUnit, MovementKind, StockMovement } from "@/lib/api/inventory";
import { formatQuantity, formatUnitCost } from "@/lib/backoffice/decimal";
import { useLocationMoney } from "@/lib/backoffice/forms";
import { cn } from "@/lib/cn";

const KIND_TONE: Record<MovementKind, NonNullable<BadgeProps["tone"]>> = {
  receive: "success",
  sale: "neutral",
  sale_reversal: "info",
  waste: "danger",
  transfer_in: "info",
  transfer_out: "info",
  count: "warning",
  prep_produced: "success",
  prep_used: "neutral",
};

/** INV-02: append-only stock movements, newest first, with signed quantities. */
export function LedgerTable({ movements, baseUnit }: { movements: StockMovement[]; baseUnit: BaseUnit }) {
  const t = useTranslations("inventoryAdmin");
  const format = useFormatter();
  const { currency, locale } = useLocationMoney();
  if (movements.length === 0) return <p className="text-muted">{t("ledgerEmpty")}</p>;
  const unit = t(`units.${baseUnit}`);
  return (
    <Table aria-label={t("ledgerTitle")}>
      <THead>
        <Tr>
          <Th>{t("when")}</Th>
          <Th>{t("movement")}</Th>
          <Th numeric>{t("quantity")}</Th>
          <Th numeric>{t("unitCost")}</Th>
          <Th>{t("reason")}</Th>
        </Tr>
      </THead>
      <TBody>
        {movements.map((m) => {
          const negative = m.quantity.trim().startsWith("-");
          return (
            <Tr key={m.id}>
              <Td className="text-muted">
                <time dateTime={m.created_at}>
                  {format.dateTime(new Date(m.created_at), { dateStyle: "medium", timeStyle: "short" })}
                </time>
              </Td>
              <Td>
                <Badge tone={KIND_TONE[m.kind]}>{t(`movementKinds.${m.kind}`)}</Badge>
              </Td>
              <Td numeric className={cn(negative && "text-danger")}>
                {negative ? "" : "+"}
                {t("qtyUnit", { qty: formatQuantity(m.quantity, locale), unit })}
              </Td>
              <Td numeric>{t("perUnit", { cost: formatUnitCost(m.unit_cost, currency, locale), unit })}</Td>
              <Td className="text-muted">{m.reason || "—"}</Td>
            </Tr>
          );
        })}
      </TBody>
    </Table>
  );
}
