"use client";

import { CheckCircleIcon, ProhibitIcon } from "@phosphor-icons/react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { LoadError, TableSkeleton } from "@/components/ui/query-state";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { SelectField } from "@/components/ui/select-field";
import { TBody, THead, Table, Td, Th, Tr } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import { useEightySixList, useMenuItems, useSetEightySix } from "@/lib/api/menu";
import { useCan } from "@/lib/surface";

/** MNU-05: what is 86'd right now, since when and why; put items back on or 86 another. */
export function EightySixList({ locationId }: { locationId: string }) {
  const t = useTranslations("menuAdmin");
  const format = useFormatter();
  const canEightySix = useCan("menu.eighty_six");
  const list = useEightySixList(locationId);
  const items = useMenuItems(locationId);
  const setEightySix = useSetEightySix(locationId);
  const [itemId, setItemId] = useState("");
  const [error, setError] = useState<string | undefined>();

  const run = (id: string, is86d: boolean, name: string) =>
    setEightySix.mutate(
      { itemId: id, is86d },
      {
        onSuccess: () => {
          toast({ tone: "success", title: is86d ? t("eightySixed", { name }) : t("backOn", { name }) });
          if (is86d) setItemId("");
        },
        onError: (e) => toast({ tone: "error", title: e.message }),
      },
    );

  const add = (event: FormEvent) => {
    event.preventDefault();
    const item = items.data?.find((i) => i.id === itemId);
    if (!item) {
      setError(t("chooseItemError"));
      return;
    }
    setError(undefined);
    run(item.id, true, item.name);
  };

  const available = (items.data ?? []).filter((i) => i.is_active && !i.is_86d);

  return (
    <section className="flex flex-col gap-6">
      <SectionToolbar title={t("eightySixTitle")} description={t("eightySixHelp")} />
      {canEightySix ? (
        <Card>
          <CardHeader title={t("eightySixAnItem")} />
          <form onSubmit={add} className="flex flex-wrap items-end gap-3" noValidate>
            <div className="min-w-64 flex-1">
              <SelectField
                label={t("item")}
                placeholder={t("chooseItem")}
                value={itemId}
                onChange={(e) => setItemId(e.target.value)}
                error={error}
                disabled={items.isPending}
                options={available.map((i) => ({ value: i.id, label: i.name }))}
              />
            </div>
            <Button
              type="submit"
              variant="danger"
              icon={<ProhibitIcon aria-hidden className="size-5" />}
              loading={setEightySix.isPending && setEightySix.variables?.is86d === true}
            >
              {t("eightySixAction")}
            </Button>
          </form>
        </Card>
      ) : null}

      {list.isPending ? (
        <TableSkeleton rows={3} />
      ) : list.isError ? (
        <LoadError error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <EmptyState
          icon={<CheckCircleIcon className="size-10" />}
          title={t("eightySixEmptyTitle")}
          body={t("eightySixEmptyBody")}
        />
      ) : (
        <Table aria-label={t("eightySixTitle")}>
          <THead>
            <Tr>
              <Th>{t("item")}</Th>
              <Th>{t("since")}</Th>
              <Th>{t("reason")}</Th>
              <Th>
                <span className="sr-only">{t("actions")}</span>
              </Th>
            </Tr>
          </THead>
          <TBody>
            {list.data.map((entry) => (
              <Tr key={entry.item_id}>
                <Td className="font-medium">{entry.item_name}</Td>
                <Td className="text-muted">
                  <time
                    dateTime={entry.since}
                    title={format.dateTime(new Date(entry.since), { dateStyle: "medium", timeStyle: "short" })}
                  >
                    {format.relativeTime(new Date(entry.since), new Date())}
                  </time>
                </Td>
                <Td className="text-muted">{entry.reason || t("reasonManual")}</Td>
                <Td className="text-right">
                  {canEightySix ? (
                    <Button
                      size="sm"
                      aria-label={t("backOnLabel", { name: entry.item_name })}
                      loading={setEightySix.isPending && setEightySix.variables?.itemId === entry.item_id}
                      onClick={() => run(entry.item_id, false, entry.item_name)}
                    >
                      {t("backOnAction")}
                    </Button>
                  ) : null}
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      )}
    </section>
  );
}
