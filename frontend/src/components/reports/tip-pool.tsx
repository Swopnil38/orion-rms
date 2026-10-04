"use client";

import { CoinsIcon } from "@phosphor-icons/react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { WeekPicker } from "@/components/staff/date-pickers";
import { QueryState } from "@/components/staff/query-state";
import { useRoleLabel } from "@/components/staff/roles";
import { addDays } from "@/components/staff/time";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { useTipPool } from "@/lib/api/reports";
import { useCan, useSurface } from "@/lib/surface";

import { DownloadButton } from "./download-button";

/** Weekly tip pool by the location's rule (STF-06), with its CSV. */
export function TipPoolView({ thisWeek }: { thisWeek: string }) {
  const t = useTranslations("reportsTips");
  const roleLabel = useRoleLabel();
  const { location } = useSurface();
  const canManage = useCan("staff.manage");
  const fmt = useLocationFormat();
  const [week, setWeek] = useState(thisWeek);
  const query = useTipPool(location.id, week);
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <WeekPicker week={week} onChange={setWeek} thisWeek={thisWeek} />
        <DownloadButton target={{ kind: "tips-csv", week }} label={t("downloadCsv")} />
      </div>
      <QueryState query={query} rows={5}>
        {(pool) => (
          <Card className="p-4 md:p-6">
            <CardHeader
              title={t("title", { start: fmt.date(pool.start), end: fmt.date(addDays(pool.end, -1)) })}
              description={t(`method_${pool.method}`)}
              actions={
                canManage ? (
                  <Link
                    href={`/m/${location.id}/team?tab=settings`}
                    className="text-label font-medium text-primary underline-offset-4 hover:underline"
                  >
                    {t("changeRules")}
                  </Link>
                ) : null
              }
            />
            <p className="mb-4 text-body">
              {t("pool")} <MoneyText className="font-semibold" value={pool.pool} />
            </p>
            {pool.shares.length === 0 ? (
              <EmptyState icon={<CoinsIcon className="size-10" />} title={t("emptyTitle")} body={t("emptyBody")} />
            ) : (
              <Table>
                <caption className="sr-only">{t("sharesCaption")}</caption>
                <THead>
                  <Tr>
                    <Th>{t("name")}</Th>
                    <Th>{t("role")}</Th>
                    <Th numeric>{t("hours")}</Th>
                    {pool.method === "points" ? <Th numeric>{t("points")}</Th> : null}
                    <Th numeric>{t("share")}</Th>
                  </Tr>
                </THead>
                <TBody>
                  {pool.shares.map((s) => (
                    <Tr key={s.user_id}>
                      <Td className="font-medium">{s.name}</Td>
                      <Td>{s.role ? roleLabel(s.role) : "—"}</Td>
                      <Td numeric>{fmt.hours(s.minutes)}</Td>
                      {pool.method === "points" ? <Td numeric>{s.points}</Td> : null}
                      <Td numeric>
                        <MoneyText value={s.amount} />
                      </Td>
                    </Tr>
                  ))}
                </TBody>
              </Table>
            )}
          </Card>
        )}
      </QueryState>
    </div>
  );
}
