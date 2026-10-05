"use client";

import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { ChoiceChips } from "@/components/pos/stepper";
import { LoadError } from "@/components/ui/query-state";
import { ApiError } from "@/lib/api/client";
import {
  usePlaceGuestOrder,
  usePublicTable,
  usePublicTableMenu,
  type MenuItem,
  type PublicMenu,
  type TableInfo,
} from "@/lib/api/public";
import { uuid7 } from "@/lib/ids";
import { addLine, cartCount, cartTotal, setQuantity, toCartRequest, type CartLine } from "@/lib/public/cart";

import { ItemSheet, type ItemChoice } from "./item-sheet";
import { PageSkeleton, PublicPage, PublicQuery, useFormatMinor } from "./public-page";
import { CartBar, CartSheet, OrderStatusCard } from "./table-cart";
import { TableCheckView } from "./table-check";
import { MenuFilterPanel, MenuList, type MenuFilters } from "./table-menu";

type View = "menu" | "check";

/** The page a guest lands on after scanning the QR code on their table (FOH-06). */
export function TableOrdering({ token }: { token: string }) {
  const table = usePublicTable(token);
  return (
    <PublicPage>
      <PublicQuery query={table} skeleton={<PageSkeleton rows={4} />}>
        {(info) => <TableShell token={token} info={info} />}
      </PublicQuery>
    </PublicPage>
  );
}

function TableShell({ token, info }: { token: string; info: TableInfo }) {
  const t = useTranslations("guestTable");
  const [view, setView] = useState<View>(info.ordering_enabled ? "menu" : "check");
  const views = [
    ...(info.ordering_enabled ? [{ value: "menu" as const, label: t("tabs.menu") }] : []),
    { value: "check" as const, label: t("tabs.check") },
  ];
  return (
    <>
      <div className="flex flex-col gap-1">
        <h1 className="text-display font-bold tracking-tight">{t("title", { table: info.table_name })}</h1>
        <p className="text-body text-muted">{info.location_name}</p>
      </div>
      {info.ordering_enabled && !info.seated ? (
        <p role="status" className="rounded-md bg-info-bg p-3 text-label text-info">
          {t("notSeated")}
        </p>
      ) : null}
      {views.length > 1 ? (
        <ChoiceChips label={t("tabs.label")} value={view} onChange={setView} options={views} />
      ) : null}
      {view === "menu" && info.ordering_enabled ? (
        <MenuView token={token} info={info} />
      ) : (
        <TableCheckView token={token} paymentEnabled={info.payment_enabled} />
      )}
    </>
  );
}

interface PlacedOrder {
  clientId: string;
  summary: string;
}

function MenuView({ token, info }: { token: string; info: TableInfo }) {
  const t = useTranslations("guestTable");
  const [filters, setFilters] = useState<MenuFilters>({ allergens: [], dietary: [] });
  const menu = usePublicTableMenu(token, filters.allergens, filters.dietary);
  const filtered = filters.allergens.length + filters.dietary.length > 0;
  return (
    <div className="flex flex-col gap-4">
      <MenuFilterPanel value={filters} onChange={setFilters} />
      {menu.isError && menu.data === undefined ? (
        <LoadError error={menu.error} onRetry={() => void menu.refetch()} />
      ) : menu.data === undefined ? (
        <PageSkeleton rows={5} />
      ) : (
        <MenuWithCart
          token={token}
          info={info}
          menu={menu.data}
          filtered={filtered}
          loadingLabel={t("updating")}
          refreshing={menu.isFetching}
        />
      )}
    </div>
  );
}

function MenuWithCart({
  token,
  info,
  menu,
  filtered,
  refreshing,
  loadingLabel,
}: {
  token: string;
  info: TableInfo;
  menu: PublicMenu;
  filtered: boolean;
  refreshing: boolean;
  loadingLabel: string;
}) {
  const t = useTranslations("guestTable");
  const money = useFormatMinor(menu.currency);
  const [lines, setLines] = useState<CartLine[]>([]);
  const [note, setNote] = useState("");
  const [picked, setPicked] = useState<MenuItem | null>(null);
  const [cartOpen, setCartOpen] = useState(false);
  const [placed, setPlaced] = useState<PlacedOrder[]>([]);
  const place = usePlaceGuestOrder(token);
  // One id per cart: a retry after a lost response returns the first order instead of adding another.
  const clientId = useRef(uuid7());

  const groups = menu.modifier_groups;

  const add = (item: MenuItem, choice: ItemChoice) => {
    setLines((current) => addLine(current, { key: uuid7(), item, ...choice }));
    setPicked(null);
  };

  const send = () => {
    const body = toCartRequest(lines, groups, clientId.current, note);
    const summary = t("order.summary", { count: cartCount(lines), total: money(cartTotal(lines, groups)) });
    place.mutate(body, {
      onSuccess: (order) => {
        setPlaced((p) => [{ clientId: order.client_id, summary }, ...p]);
        setLines([]);
        setNote("");
        setCartOpen(false);
        clientId.current = uuid7();
        place.reset();
      },
      onError: (error) => {
        // A definite answer from the server means this id is spent on a refused cart; a network
        // failure keeps the id so the retry cannot double-order.
        if (error instanceof ApiError) clientId.current = uuid7();
      },
    });
  };

  return (
    <>
      <div aria-live="polite" className="sr-only">
        {refreshing ? loadingLabel : ""}
      </div>
      {placed.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-label={t("order.listLabel")}>
          {placed.map((o) => (
            <li key={o.clientId}>
              <OrderStatusCard token={token} clientId={o.clientId} summary={o.summary} />
            </li>
          ))}
        </ul>
      ) : null}
      <MenuList menu={menu} canOrder={info.ordering_enabled} filtered={filtered} onPick={setPicked} />
      <ItemSheet item={picked} groups={groups} currency={menu.currency} onClose={() => setPicked(null)} onAdd={add} />
      <CartBar lines={lines} groups={groups} currency={menu.currency} onOpen={() => setCartOpen(true)} />
      <CartSheet
        open={cartOpen}
        onClose={() => setCartOpen(false)}
        lines={lines}
        groups={groups}
        currency={menu.currency}
        note={note}
        onNote={setNote}
        onQuantity={(key, q) => setLines((current) => setQuantity(current, key, q))}
        onPlace={send}
        placing={place.isPending}
        error={place.error}
        canPlace={info.seated && lines.length > 0}
        autoSend={info.auto_send}
      />
    </>
  );
}
