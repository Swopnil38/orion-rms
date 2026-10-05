"use client";

import {
  CashRegisterIcon,
  ChartBarIcon,
  ListIcon,
  MapTrifoldIcon,
  ReceiptIcon,
  StorefrontIcon,
} from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { MoneyText } from "@/components/ui/money";
import { Spinner } from "@/components/ui/spinner";
import {
  useCleanTable,
  useClosedChecks,
  useFloor,
  useMyStaffId,
  useOpenChecks,
  useSeatTable,
  type CheckSummary,
  type FloorTable,
} from "@/lib/api/orders";
import { useClock } from "@/lib/hooks/use-clock";
import { useCan } from "@/lib/surface";

import { GuestOrdersButton } from "./guest-orders";
import type { PosView } from "./pos-app";
import { useCheckTitle, usePos } from "./pos-context";
import { ChoiceChips, Stepper } from "./stepper";
import { TableTile } from "./table-tile";
import { checksForTable, displayState, layoutBox } from "./tables";

type ListTab = "mine" | "all" | "closed";

/** Home screen: the floor (list or map) and open checks; counter mode for quick service (J-02). */
export function TablesScreen({
  onOpen,
  onNavigate,
}: {
  onOpen: (checkId: string) => void;
  onNavigate: (v: PosView) => void;
}) {
  const t = useTranslations("pos.tables");
  const tc = useTranslations("common");
  const { loc, queue, online, fail } = usePos();
  const staffId = useMyStaffId(loc);
  const canDrawer = useCan("payments.cash_drawer");
  const canSeat = useCan("floor.seat");
  const floor = useFloor(loc);
  const open = useOpenChecks(loc);
  const seat = useSeatTable(loc);
  const clean = useCleanTable(loc);
  const now = useClock();
  const [mode, setMode] = useState<"list" | "map">("list");
  const [planId, setPlanId] = useState<string | null>(null);
  const [picked, setPicked] = useState<FloorTable | null>(null);
  const [covers, setCovers] = useState(2);

  const plans = floor.data?.plans ?? [];
  const currentPlan = planId ?? plans[0]?.id ?? null;
  const tables = (floor.data?.tables ?? []).filter((t) => !currentPlan || t.table.floor_plan_id === currentPlan);
  const checks = open.checks;

  const openTable = async (table: FloorTable) => {
    const onTable = checksForTable(table, checks);
    if (onTable.length === 1) return onOpen(onTable[0]!.id);
    if (onTable.length > 1 || table.state === "needs_cleaning" || !table.seating) {
      setCovers(Math.min(table.table.seats_max ?? 2, 2) || 2);
      return setPicked(table);
    }
    onOpen(queue.openCheck({ mode: "table", seating_id: table.seating.id, covers: table.seating.covers }));
  };

  const seatAndOpen = async (table: FloorTable) => {
    try {
      if (online && canSeat) {
        const seating = await seat.mutateAsync({
          tableId: table.table.id ?? "",
          covers,
          serverId: staffId ?? undefined,
        });
        onOpen(queue.openCheck({ mode: "table", seating_id: seating.id, covers }));
      } else {
        // Offline: the check carries the table name; the host's floor catches up when we sync.
        onOpen(queue.openCheck({ mode: "table", table_label: table.table.name, covers }));
      }
      setPicked(null);
    } catch (e) {
      fail(e);
    }
  };

  return (
    <div className="flex min-h-0 flex-1">
      <section aria-labelledby="pos-tables-title" className="flex min-w-0 flex-1 flex-col gap-4 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 id="pos-tables-title" className="text-h1 font-bold">
            {t("title")}
          </h1>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button
              variant="primary"
              icon={<StorefrontIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => onOpen(queue.openCheck({ mode: "counter", covers: 1 }))}
            >
              {t("counterOrder")}
            </Button>
            <GuestOrdersButton />
            {canDrawer ? (
              <Button
                icon={<CashRegisterIcon aria-hidden weight="bold" className="size-5" />}
                onClick={() => onNavigate({ kind: "drawer" })}
              >
                {t("drawer")}
              </Button>
            ) : null}
            <Button
              icon={<ChartBarIcon aria-hidden weight="bold" className="size-5" />}
              onClick={() => onNavigate({ kind: "shift" })}
            >
              {t("myShift")}
            </Button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {plans.length > 1 ? (
            <ChoiceChips
              label={t("plan")}
              size="sm"
              value={currentPlan ?? ""}
              onChange={setPlanId}
              options={plans.map((p) => ({ value: p.id, label: p.name }))}
            />
          ) : null}
          <div className="ml-auto flex gap-2" role="radiogroup" aria-label={t("view")}>
            <Button
              size="sm"
              role="radio"
              aria-checked={mode === "list"}
              variant={mode === "list" ? "primary" : "secondary"}
              icon={<ListIcon aria-hidden className="size-4" />}
              onClick={() => setMode("list")}
            >
              {t("list")}
            </Button>
            <Button
              size="sm"
              role="radio"
              aria-checked={mode === "map"}
              variant={mode === "map" ? "primary" : "secondary"}
              icon={<MapTrifoldIcon aria-hidden className="size-4" />}
              onClick={() => setMode("map")}
            >
              {t("map")}
            </Button>
          </div>
        </div>

        {floor.isPending && !floor.data ? (
          <div className="flex flex-1 items-center justify-center">
            <Spinner label={tc("loading")} className="size-8" />
          </div>
        ) : floor.isError && !floor.data ? (
          <EmptyState
            icon={<MapTrifoldIcon className="size-10" />}
            title={t("floorError")}
            body={t("floorErrorBody")}
            action={<Button onClick={() => void floor.refetch()}>{tc("retry")}</Button>}
          />
        ) : tables.length === 0 ? (
          <EmptyState
            icon={<MapTrifoldIcon className="size-10" />}
            title={t("noTables")}
            body={t("noTablesBody")}
            action={
              <Button variant="primary" onClick={() => onOpen(queue.openCheck({ mode: "counter", covers: 1 }))}>
                {t("counterOrder")}
              </Button>
            }
          />
        ) : (
          <FloorTables
            mode={mode}
            tables={tables}
            checks={checks}
            now={now}
            onPick={(table) => void openTable(table)}
          />
        )}
      </section>

      <OpenChecksPanel checks={checks} loading={open.isPending && !open.data} onOpen={onOpen} />

      <Dialog
        open={picked !== null}
        onOpenChange={(next) => !next && setPicked(null)}
        title={picked ? t("tableTitle", { name: picked.table.name }) : ""}
        description={picked ? t(`state.${displayState(picked, checksForTable(picked, checks).length)}`) : undefined}
        closeLabel={tc("close")}
      >
        {picked ? (
          <TableDialogBody
            table={picked}
            checks={checksForTable(picked, checks)}
            covers={covers}
            setCovers={setCovers}
            busy={seat.isPending || clean.isPending}
            onOpen={(id) => {
              setPicked(null);
              onOpen(id);
            }}
            onSeat={() => void seatAndOpen(picked)}
            onNewCheck={() => {
              const id = queue.openCheck({
                mode: "table",
                seating_id: picked.seating?.id ?? null,
                table_label: picked.seating ? undefined : picked.table.name,
                covers,
              });
              setPicked(null);
              onOpen(id);
            }}
            onClean={() =>
              clean.mutate(picked.table.id ?? "", {
                onSuccess: () => setPicked(null),
                onError: fail,
              })
            }
          />
        ) : null}
      </Dialog>
    </div>
  );
}

function TableDialogBody({
  table,
  checks,
  covers,
  setCovers,
  busy,
  onOpen,
  onSeat,
  onNewCheck,
  onClean,
}: {
  table: FloorTable;
  checks: CheckSummary[];
  covers: number;
  setCovers: (n: number) => void;
  busy: boolean;
  onOpen: (id: string) => void;
  onSeat: () => void;
  onNewCheck: () => void;
  onClean: () => void;
}) {
  const t = useTranslations("pos.tables");
  const { online } = usePos();
  const title = useCheckTitle();
  if (table.state === "needs_cleaning" && checks.length === 0) {
    return (
      <div className="flex flex-col gap-4">
        <p>{t("cleanPrompt")}</p>
        <Button variant="primary" size="lg" loading={busy} disabled={!online} onClick={onClean}>
          {t("markClean")}
        </Button>
        {!online ? <p className="text-caption text-muted">{t("needsConnection")}</p> : null}
      </div>
    );
  }
  if (checks.length > 0) {
    return (
      <div className="flex flex-col gap-3">
        <ul className="flex flex-col gap-2">
          {checks.map((c) => (
            <li key={c.id}>
              <Button fullWidth size="lg" onClick={() => onOpen(c.id)} className="justify-between">
                <span>{t("checkLine", { title: title(c), server: c.server_name })}</span>
                <MoneyText value={c.total} />
              </Button>
            </li>
          ))}
        </ul>
        <Button variant="secondary" size="lg" onClick={onNewCheck}>
          {t("newCheck")}
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      {table.upcoming ? (
        <p className="text-muted">
          {t("reservedFor", { name: table.upcoming.guest_name, size: table.upcoming.party_size })}
        </p>
      ) : null}
      <Stepper
        label={t("covers")}
        value={covers}
        onChange={setCovers}
        min={1}
        max={50}
        decreaseLabel={t("fewerGuests")}
        increaseLabel={t("moreGuests")}
      />
      <Button variant="primary" size="xl" loading={busy} onClick={onSeat}>
        {t("seatAndOrder")}
      </Button>
    </div>
  );
}

function FloorTables({
  mode,
  tables,
  checks,
  now,
  onPick,
}: {
  mode: "list" | "map";
  tables: FloorTable[];
  checks: CheckSummary[];
  now: Date | null;
  onPick: (table: FloorTable) => void;
}) {
  const t = useTranslations("pos.tables");
  const minutes = (table: FloorTable) =>
    table.seating && now
      ? Math.max(0, Math.floor((now.getTime() - Date.parse(table.seating.seated_at)) / 60_000))
      : null;
  const zones = useMemo(() => {
    const byZone = new Map<string, FloorTable[]>();
    for (const table of tables) {
      const zone = table.section_name || t("noSection");
      byZone.set(zone, [...(byZone.get(zone) ?? []), table]);
    }
    return [...byZone.entries()];
  }, [tables, t]);

  if (mode === "map") {
    const box = layoutBox(tables);
    return (
      <div
        className="relative w-full rounded-md border border-border bg-surface-sunken"
        style={{ aspectRatio: String(box.aspect) }}
        role="group"
        aria-label={t("map")}
      >
        {tables.map((table) => (
          <TableTile
            key={table.table.id}
            compact
            table={table}
            state={displayState(table, checksForTable(table, checks).length)}
            minutes={minutes(table)}
            checks={checksForTable(table, checks).length}
            onClick={() => onPick(table)}
            style={box.place(table)}
          />
        ))}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-6 overflow-y-auto">
      {zones.map(([zone, list]) => (
        <section key={zone} aria-label={zone} className="flex flex-col gap-2">
          <h2 className="text-label font-semibold text-muted">{zone}</h2>
          <div className="grid grid-cols-4 gap-3 xl:grid-cols-6">
            {list.map((table) => (
              <TableTile
                key={table.table.id}
                table={table}
                state={displayState(table, checksForTable(table, checks).length)}
                minutes={minutes(table)}
                checks={checksForTable(table, checks).length}
                onClick={() => onPick(table)}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function OpenChecksPanel({
  checks,
  loading,
  onOpen,
}: {
  checks: (CheckSummary & { syncing?: boolean })[];
  loading: boolean;
  onOpen: (id: string) => void;
}) {
  const t = useTranslations("pos.tables");
  const tc = useTranslations("common");
  const { loc } = usePos();
  const staffId = useMyStaffId(loc);
  const title = useCheckTitle();
  const [tab, setTab] = useState<ListTab>("mine");
  const closed = useClosedChecks(loc, tab === "closed");
  const mine = checks.filter((c) => c.server_id === staffId);
  const rows = tab === "mine" ? mine : tab === "all" ? checks : (closed.data ?? []);

  return (
    <aside
      aria-labelledby="pos-checks-title"
      className="flex w-100 shrink-0 flex-col border-l border-border bg-surface"
    >
      <div className="flex flex-col gap-3 border-b border-border p-4">
        <h2 id="pos-checks-title" className="text-h2 font-semibold">
          {t("checks")}
        </h2>
        <ChoiceChips
          label={t("checks")}
          size="sm"
          value={tab}
          onChange={setTab}
          options={[
            { value: "mine", label: t("mine", { count: mine.length }) },
            { value: "all", label: t("all", { count: checks.length }) },
            { value: "closed", label: t("closedToday") },
          ]}
        />
      </div>
      <div className="flex-1 overflow-y-auto p-2">
        {loading || (tab === "closed" && closed.isPending) ? (
          <div className="flex justify-center p-6">
            <Spinner label={tc("loading")} />
          </div>
        ) : rows.length === 0 ? (
          <p className="p-6 text-center text-muted">{tab === "closed" ? t("noClosed") : t("noChecks")}</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {rows.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => onOpen(c.id)}
                  className="flex min-h-14 w-full items-center gap-3 rounded-md px-3 py-2 text-left hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-focus"
                >
                  <ReceiptIcon aria-hidden weight="bold" className="size-5 shrink-0 text-muted" />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate font-semibold">{title(c)}</span>
                    <span className="truncate text-caption text-muted">
                      {t("checkMeta", { server: c.server_name, covers: c.covers })}
                    </span>
                  </span>
                  <span className="flex flex-col items-end gap-1">
                    <MoneyText value={tab === "closed" ? c.total : c.balance_due} className="font-semibold" />
                    {"syncing" in c && c.syncing ? <Badge tone="warning">{t("syncing")}</Badge> : null}
                    {c.printed_at && tab !== "closed" ? <Badge tone="info">{t("printed")}</Badge> : null}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </aside>
  );
}
