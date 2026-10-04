"use client";

import { ProhibitIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { Spinner } from "@/components/ui/spinner";
import { kdsPrepActions, useMenuItems } from "@/lib/api/kds-prep";

/** 86 an item from the kitchen (MNU-05 on the KDS). Changes queue through the outbox. */
export function EightySixSheet({
  locationId,
  open,
  onOpenChange,
}: {
  locationId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("kds86");
  const tc = useTranslations("common");
  const menu = useMenuItems(locationId);
  const [search, setSearch] = useState("");

  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return menu.items
      .filter(({ item }) => !needle || item.name.toLowerCase().includes(needle))
      .sort((a, b) => Number(b.item.is_86d) - Number(a.item.is_86d));
  }, [menu.items, search]);
  const count = menu.items.filter(({ item }) => item.is_86d).length;

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={t("title")}
      description={t("description", { count })}
      closeLabel={tc("close")}
    >
      <div className="flex flex-col gap-4">
        <Input label={t("search")} value={search} onChange={(e) => setSearch(e.target.value)} type="search" />
        {menu.isPending ? (
          <Spinner label={tc("loading")} className="size-8 self-center" />
        ) : menu.isError ? (
          <div role="alert" className="flex flex-col gap-2">
            <p className="text-danger">{t("loadError")}</p>
            <Button onClick={() => void menu.refetch()}>{tc("retry")}</Button>
          </div>
        ) : rows.length === 0 ? (
          <p className="text-muted">{t("noMatch")}</p>
        ) : (
          <ul className="flex flex-col divide-y divide-border">
            {rows.map(({ item, syncing }) => (
              <li key={item.id} className="flex min-h-16 items-center gap-3 py-2">
                <span className="flex flex-1 flex-col gap-1">
                  <span className="font-semibold">{item.name}</span>
                  <span className="flex gap-2">
                    {item.is_86d ? (
                      <Badge tone="danger" icon={<ProhibitIcon aria-hidden weight="bold" className="size-3" />}>
                        {t("is86")}
                      </Badge>
                    ) : (
                      <Badge tone="success">{t("available")}</Badge>
                    )}
                    {syncing ? <Badge tone="warning">{t("syncing")}</Badge> : null}
                  </span>
                </span>
                <Button
                  variant={item.is_86d ? "secondary" : "danger"}
                  onClick={() =>
                    kdsPrepActions.setEightySix(
                      locationId,
                      item.id,
                      !item.is_86d,
                      item.is_86d ? t("outboxRestore", { name: item.name }) : t("outbox86", { name: item.name }),
                    )
                  }
                >
                  {item.is_86d ? t("restore") : t("mark")}
                  <span className="sr-only">{` ${item.name}`}</span>
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Sheet>
  );
}
