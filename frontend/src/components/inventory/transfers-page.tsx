"use client";

import { ArrowsLeftRightIcon, PlusIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { QueryState } from "@/components/staff/query-state";
import { SectionTabs } from "@/components/staff/section-tabs";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useIncomingTransfers, useOutgoingTransfers, type Transfer } from "@/lib/api/transfers";
import { useCan, useMinor, useSurface } from "@/lib/surface";

import { TransferDetail } from "./transfer-detail";
import { TRANSFER_TONE } from "./transfer-tone";
import { TransferForm } from "./transfer-form";
import { hasVariance } from "./transfer-math";

type Direction = "outgoing" | "incoming";

/** INV-07: transfers between this location and the organization's other locations (commissary). */
export function TransfersPage() {
  const t = useTranslations("inventoryTransfers");
  const { location } = useSurface();
  const canTransfer = useCan("inventory.transfer");
  const [direction, setDirection] = useState<Direction>("outgoing");
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const outgoing = useOutgoingTransfers(location.id);
  const incoming = useIncomingTransfers(location.id);
  const active = direction === "outgoing" ? outgoing : incoming;
  const openTransfer = [...(outgoing.data ?? []), ...(incoming.data ?? [])].find((x) => x.id === openId) ?? null;
  const awaiting = (incoming.data ?? []).filter((x) => x.status === "sent").length;

  return (
    <section>
      <SectionToolbar
        title={t("title")}
        description={location.is_commissary ? t("commissaryHelp") : t("help")}
        actions={
          canTransfer ? (
            <Button
              variant="primary"
              icon={<PlusIcon aria-hidden className="size-5" />}
              onClick={() => setCreating(true)}
            >
              {t("new")}
            </Button>
          ) : null
        }
      />
      <SectionTabs
        label={t("directions")}
        active={direction}
        onChange={setDirection}
        tabs={[
          { key: "outgoing", label: t("outgoing") },
          { key: "incoming", label: awaiting ? t("incomingWaiting", { count: awaiting }) : t("incoming") },
        ]}
      >
        <QueryState query={active} rows={4}>
          {(rows) => (
            <TransferTable
              rows={rows}
              direction={direction}
              onOpen={setOpenId}
              onCreate={canTransfer ? () => setCreating(true) : undefined}
            />
          )}
        </QueryState>
      </SectionTabs>
      <TransferForm open={creating} onClose={() => setCreating(false)} onCreated={setOpenId} />
      <TransferDetail transfer={openTransfer} onClose={() => setOpenId(null)} />
    </section>
  );
}

function TransferTable({
  rows,
  direction,
  onOpen,
  onCreate,
}: {
  rows: Transfer[];
  direction: Direction;
  onOpen: (id: string) => void;
  onCreate?: () => void;
}) {
  const t = useTranslations("inventoryTransfers");
  const fmt = useLocationFormat();
  const minor = useMinor();
  if (rows.length === 0) {
    return (
      <EmptyState
        icon={<ArrowsLeftRightIcon className="size-10" />}
        title={direction === "outgoing" ? t("emptyOutgoingTitle") : t("emptyIncomingTitle")}
        body={direction === "outgoing" ? t("emptyOutgoingBody") : t("emptyIncomingBody")}
        action={
          direction === "outgoing" && onCreate ? (
            <Button variant="primary" onClick={onCreate}>
              {t("new")}
            </Button>
          ) : undefined
        }
      />
    );
  }
  return (
    <Table>
      <caption className="sr-only">{direction === "outgoing" ? t("outgoing") : t("incoming")}</caption>
      <THead>
        <Tr>
          <Th>{t("number")}</Th>
          <Th>{direction === "outgoing" ? t("to") : t("from")}</Th>
          <Th>{t("status")}</Th>
          <Th numeric>{t("lines")}</Th>
          <Th numeric className="hidden md:table-cell">
            {t("value")}
          </Th>
          <Th className="hidden md:table-cell">{t("created")}</Th>
        </Tr>
      </THead>
      <TBody>
        {rows.map((r) => {
          const other = direction === "outgoing" ? r.to_location : r.from_location;
          const value = r.lines.reduce((sum, l) => sum + l.value.amount, 0);
          const short = hasVariance(r.lines);
          return (
            <Tr key={r.id}>
              <Td className="font-medium">
                <button
                  type="button"
                  onClick={() => onOpen(r.id)}
                  className="underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-focus"
                >
                  {t("transferTitle", { number: r.number })}
                </button>
              </Td>
              <Td>
                {other.name}
                {other.is_commissary ? <span className="ml-2 text-caption text-muted">{t("commissary")}</span> : null}
              </Td>
              <Td>
                <div className="flex flex-wrap items-center gap-1">
                  <Badge tone={TRANSFER_TONE[r.status]}>{t(`status_${r.status}`)}</Badge>
                  {short ? <Badge tone="warning">{t("hasVariance")}</Badge> : null}
                </div>
              </Td>
              <Td numeric>{r.lines.length}</Td>
              <Td numeric className="hidden md:table-cell">
                {r.status === "draft" ? "—" : <MoneyText value={minor(value)} />}
              </Td>
              <Td className="hidden text-muted md:table-cell">{fmt.dateTime(r.created_at)}</Td>
            </Tr>
          );
        })}
      </TBody>
    </Table>
  );
}
