"use client";

import { CheckCircleIcon, ClockIcon, ForkKnifeIcon, XCircleIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";

import { Stepper } from "@/components/pos/stepper";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Sheet } from "@/components/ui/sheet";
import { TextareaField } from "@/components/ui/textarea-field";
import { ApiError } from "@/lib/api/client";
import { useGuestOrderStatus, type MenuGroup } from "@/lib/api/public";
import { MAX_LINE_QUANTITY, cartCount, cartTotal, lineTotal, modifierNames, type CartLine } from "@/lib/public/cart";

import { useFormatMinor } from "./public-page";

/** The sticky bar at the foot of the menu: what is in the cart and a way to review it. */
export function CartBar({
  lines,
  groups,
  currency,
  onOpen,
}: {
  lines: readonly CartLine[];
  groups: MenuGroup[];
  currency: string;
  onOpen: () => void;
}) {
  const t = useTranslations("guestTable.cart");
  const money = useFormatMinor(currency);
  if (lines.length === 0) return null;
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-surface-raised p-4 shadow-3">
      <div className="mx-auto max-w-140">
        <Button variant="primary" size="lg" fullWidth onClick={onOpen}>
          {t("review", { count: cartCount(lines), total: money(cartTotal(lines, groups)) })}
        </Button>
      </div>
    </div>
  );
}

/** Review the cart, add a note for the kitchen, and send it for the server to confirm. */
export function CartSheet({
  open,
  onClose,
  lines,
  groups,
  currency,
  note,
  onNote,
  onQuantity,
  onPlace,
  placing,
  error,
  canPlace,
  autoSend,
}: {
  open: boolean;
  onClose: () => void;
  lines: readonly CartLine[];
  groups: MenuGroup[];
  currency: string;
  note: string;
  onNote: (note: string) => void;
  onQuantity: (key: string, quantity: number) => void;
  onPlace: () => void;
  placing: boolean;
  error: unknown;
  canPlace: boolean;
  autoSend: boolean;
}) {
  const t = useTranslations("guestTable.cart");
  const tc = useTranslations("common");
  const money = useFormatMinor(currency);
  return (
    <Sheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      side="bottom"
      title={t("title")}
      closeLabel={tc("close")}
    >
      {lines.length === 0 ? (
        <EmptyState
          icon={<ForkKnifeIcon className="size-10" />}
          title={t("emptyTitle")}
          body={t("emptyBody")}
          action={<Button onClick={onClose}>{t("backToMenu")}</Button>}
        />
      ) : (
        <div className="flex flex-col gap-5">
          <ul className="flex flex-col gap-4">
            {lines.map((line) => (
              <li key={line.key} className="flex flex-col gap-2 border-b border-border pb-4">
                <div className="flex items-start justify-between gap-3">
                  <span className="text-body-touch font-semibold">{line.item.name}</span>
                  <span className="tabular text-body-touch">{money(lineTotal(line, groups))}</span>
                </div>
                {modifierNames(line, groups).length > 0 ? (
                  <p className="text-label text-muted">{modifierNames(line, groups).join(", ")}</p>
                ) : null}
                {line.allergy ? (
                  <p className="text-label text-warning">{t("allergyNote", { note: line.allergy })}</p>
                ) : null}
                {line.notes ? <p className="text-label text-muted">{line.notes}</p> : null}
                <Stepper
                  label={t("quantityFor", { name: line.item.name })}
                  value={line.quantity}
                  min={0}
                  max={MAX_LINE_QUANTITY}
                  onChange={(q) => onQuantity(line.key, q)}
                  decreaseLabel={
                    line.quantity === 1 ? t("remove", { name: line.item.name }) : t("less", { name: line.item.name })
                  }
                  increaseLabel={t("more", { name: line.item.name })}
                />
              </li>
            ))}
          </ul>
          <TextareaField
            label={t("note")}
            rows={2}
            maxLength={200}
            value={note}
            onChange={(e) => onNote(e.target.value)}
          />
          <div className="flex items-baseline justify-between">
            <span className="text-body-touch font-semibold">{t("estimate")}</span>
            <span className="tabular text-h3 font-semibold">{money(cartTotal(lines, groups))}</span>
          </div>
          <p className="text-caption text-muted">{autoSend ? t("autoSendHelp") : t("confirmHelp")}</p>
          {error ? (
            <p role="alert" className="rounded-md bg-danger-bg p-3 text-label text-danger">
              {error instanceof ApiError ? error.message : tc("errorGeneric")}
            </p>
          ) : null}
          <Button variant="primary" size="lg" fullWidth loading={placing} disabled={!canPlace} onClick={onPlace}>
            {t("place")}
          </Button>
        </div>
      )}
    </Sheet>
  );
}

/** Where one placed order stands: waiting for the server, in the kitchen, or declined. */
export function OrderStatusCard({ token, clientId, summary }: { token: string; clientId: string; summary: string }) {
  const t = useTranslations("guestTable.order");
  const status = useGuestOrderStatus(token, clientId);
  const state = status.data?.status ?? "pending";
  const Icon = state === "sent" ? CheckCircleIcon : state === "rejected" ? XCircleIcon : ClockIcon;
  const tone = state === "sent" ? "text-success" : state === "rejected" ? "text-danger" : "text-muted";
  return (
    <div role="status" className="flex items-start gap-3 rounded-md border border-border bg-surface p-4">
      <Icon aria-hidden weight="fill" className={`size-6 shrink-0 ${tone}`} />
      <div className="flex flex-col gap-1">
        <p className="text-body-touch font-semibold">{t(`title.${state}`)}</p>
        <p className="text-label text-muted">{summary}</p>
        <p className="text-label text-muted">{t(`body.${state}`)}</p>
        {status.isError ? <p className="text-caption text-danger">{t("refreshFailed")}</p> : null}
      </div>
    </div>
  );
}
