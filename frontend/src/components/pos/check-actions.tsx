"use client";

import {
  ArrowsLeftRightIcon,
  CoinsIcon,
  PrinterIcon,
  ProhibitIcon,
  TagIcon,
  UserSwitchIcon,
  UsersThreeIcon,
  XIcon,
} from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { useCheckMutations, useDiscounts, useOpenChecks, useServers, type Check } from "@/lib/api/orders";
import { useCan } from "@/lib/surface";

import { GuestRewardsForm } from "./guest-rewards";
import { MoneyInput, parseMinor } from "./money-input";
import { useCheckTitle, usePos } from "./pos-context";
import { ReasonPicker } from "./reason-picker";
import { ReceiptDialog } from "./receipt-dialog";
import { ChoiceChips, Stepper } from "./stepper";

type Section = "menu" | "guest" | "discount" | "transfer" | "merge" | "server" | "void" | "covers";

/** Check-level actions (POS-02, POS-05, POS-07): print, discounts, move, merge, hand over, void. */
export function CheckActionsSheet({
  open,
  check,
  syncing,
  onClose,
  onOpenCheck,
}: {
  open: boolean;
  check: Check;
  syncing: boolean;
  onClose: () => void;
  onOpenCheck: (id: string) => void;
}) {
  const t = useTranslations("pos.actions");
  const tc = useTranslations("common");
  const { queue, online } = usePos();
  const [section, setSection] = useState<Section>("menu");
  const [receipt, setReceipt] = useState(false);
  const close = () => {
    setSection("menu");
    onClose();
  };
  const live = online && !syncing;
  const canRedeem = useCan("loyalty.redeem");
  const canViewLoyalty = useCan("loyalty.view");
  const canGuest = canRedeem || canViewLoyalty;

  const item = (key: Section, icon: ReactNode, label: string, needsLive = true) => (
    <li>
      <Button
        fullWidth
        size="lg"
        className="justify-start"
        icon={icon}
        disabled={needsLive && !live}
        onClick={() => setSection(key)}
      >
        {label}
      </Button>
    </li>
  );

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={(next) => !next && close()}
        title={section === "menu" ? t("title") : t(`section.${section}`)}
        closeLabel={tc("close")}
      >
        {section === "menu" ? (
          <div className="flex flex-col gap-4">
            <ul className="flex flex-col gap-2">
              <li>
                <Button
                  fullWidth
                  size="lg"
                  className="justify-start"
                  icon={<PrinterIcon aria-hidden weight="bold" className="size-5" />}
                  onClick={() => {
                    queue.print(check.id, check.table_label);
                    setReceipt(true);
                    close();
                  }}
                >
                  {t("print")}
                </Button>
              </li>
              {item(
                "covers",
                <UsersThreeIcon aria-hidden weight="bold" className="size-5" />,
                t("section.covers"),
                false,
              )}
              {item("discount", <TagIcon aria-hidden weight="bold" className="size-5" />, t("section.discount"))}
              {canGuest
                ? item("guest", <CoinsIcon aria-hidden weight="bold" className="size-5" />, t("section.guest"))
                : null}
              {check.mode === "table"
                ? item(
                    "transfer",
                    <ArrowsLeftRightIcon aria-hidden weight="bold" className="size-5" />,
                    t("section.transfer"),
                  )
                : null}
              {check.mode === "table"
                ? item(
                    "merge",
                    <ArrowsLeftRightIcon aria-hidden weight="bold" className="size-5" />,
                    t("section.merge"),
                  )
                : null}
              {item("server", <UserSwitchIcon aria-hidden weight="bold" className="size-5" />, t("section.server"))}
              {item("void", <ProhibitIcon aria-hidden weight="bold" className="size-5" />, t("section.void"))}
            </ul>
            {!live ? (
              <p className="text-caption text-muted">{syncing ? t("waitForSync") : t("needsConnection")}</p>
            ) : null}
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            <Button variant="ghost" size="sm" className="self-start" onClick={() => setSection("menu")}>
              {t("back")}
            </Button>
            {section === "covers" ? <CoversForm check={check} onDone={close} /> : null}
            {section === "guest" ? <GuestRewardsForm check={check} onDone={close} /> : null}
            {section === "discount" ? <DiscountForm check={check} onDone={close} /> : null}
            {section === "transfer" ? <TransferForm check={check} onDone={close} /> : null}
            {section === "merge" ? <MergeForm check={check} onDone={close} /> : null}
            {section === "server" ? <ServerForm check={check} onDone={close} /> : null}
            {section === "void" ? (
              <VoidCheckForm
                check={check}
                onDone={() => {
                  close();
                  onOpenCheck(check.id);
                }}
              />
            ) : null}
          </div>
        )}
      </Sheet>
      <ReceiptDialog open={receipt} checkId={check.id} onClose={() => setReceipt(false)} />
    </>
  );
}

function CoversForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.actions");
  const { queue } = usePos();
  const [covers, setCovers] = useState(check.covers);
  return (
    <div className="flex flex-col gap-4">
      <Stepper
        label={t("covers")}
        value={covers}
        onChange={setCovers}
        min={1}
        max={500}
        decreaseLabel={t("fewer")}
        increaseLabel={t("more")}
      />
      <Button
        variant="primary"
        size="lg"
        disabled={covers === check.covers}
        onClick={() => {
          queue.updateCheck(check.id, check.table_label, { covers });
          onDone();
        }}
      >
        {t("saveCovers")}
      </Button>
    </div>
  );
}

function DiscountForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.actions");
  const { loc, approve, fail, currency } = usePos();
  const { discount, removeDiscount } = useCheckMutations(loc, check.id);
  const configured = (useDiscounts(loc).data ?? []).filter((d) => d.is_active && d.applies_to === "check");
  const [reason, setReason] = useState("");
  const [kind, setKind] = useState<"percent" | "amount">("percent");
  const [percent, setPercent] = useState("");
  const [amount, setAmount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const apply = async (v: { discountId?: string; kind?: "percent" | "amount"; value?: number; name: string }) => {
    setError(null);
    try {
      const done = await approve(
        "orders.discount",
        (token) => discount.mutateAsync({ ...v, comp: false, reason, token }),
        t("discountApproval", { discount: v.name }),
      );
      if (done) onDone();
    } catch (e) {
      fail(e);
    }
  };

  const custom = () => {
    if (!reason) return setError(t("pickReason"));
    if (kind === "percent") {
      // Percent with up to two decimals is basis points: "12.5" → 1250 bp (string maths, no floats).
      const bp = /^\d{1,3}([.,]\d{1,2})?$/.test(percent) ? parseMinor(percent, 2) : null;
      if (bp === null || bp <= 0 || bp > 10_000) return setError(t("badPercent"));
      return void apply({ kind, value: bp, name: t("customPercent", { value: percent }) });
    }
    if (!amount) return setError(t("badAmount"));
    void apply({ kind, value: amount, name: t("customAmount") });
  };

  return (
    <div className="flex flex-col gap-5">
      {check.discounts.length ? (
        <ul className="flex flex-col gap-2">
          {check.discounts.map((d) => (
            <li key={d.id} className="flex items-center gap-2 rounded-md border border-border p-2">
              <span className="flex-1">{d.name}</span>
              <MoneyText value={d.amount} />
              <Button
                size="sm"
                variant="ghost"
                aria-label={t("removeDiscount", { name: d.name })}
                loading={removeDiscount.isPending}
                icon={<XIcon aria-hidden className="size-4" />}
                onClick={() => removeDiscount.mutate(d.id, { onError: fail })}
              />
            </li>
          ))}
        </ul>
      ) : null}
      <ReasonPicker kind="discount" label={t("reason")} value={reason} onChange={setReason} />
      {configured.length ? (
        <div className="flex flex-wrap gap-2">
          {configured.map((d) => (
            <Button
              key={d.id}
              size="lg"
              disabled={discount.isPending}
              onClick={() => void apply({ discountId: d.id, name: d.name })}
            >
              {d.name}
            </Button>
          ))}
        </div>
      ) : null}
      <div className="flex flex-col gap-3 rounded-md border border-border p-3">
        <ChoiceChips
          label={t("customKind")}
          size="sm"
          value={kind}
          onChange={setKind}
          options={[
            { value: "percent", label: t("percent") },
            { value: "amount", label: t("amount") },
          ]}
        />
        {kind === "percent" ? (
          <Input
            label={t("percentLabel")}
            inputMode="decimal"
            value={percent}
            onChange={(e) => setPercent(e.target.value.trim())}
          />
        ) : (
          <MoneyInput
            label={t("amountLabel")}
            value={amount}
            onChange={setAmount}
            currency={currency}
            invalidMessage={t("badAmount")}
          />
        )}
        {error ? (
          <p role="alert" className="text-label text-danger">
            {error}
          </p>
        ) : null}
        <Button variant="primary" loading={discount.isPending} onClick={custom}>
          {t("applyCustom")}
        </Button>
      </div>
    </div>
  );
}

function OtherChecks({
  check,
  value,
  onChange,
  label,
}: {
  check: Check;
  value: string;
  onChange: (id: string) => void;
  label: string;
}) {
  const t = useTranslations("pos.actions");
  const { loc } = usePos();
  const title = useCheckTitle();
  const others = useOpenChecks(loc).checks.filter((c) => c.id !== check.id && c.mode === "table");
  if (!others.length) return <p className="text-muted">{t("noOtherChecks")}</p>;
  return (
    <div className="flex flex-col gap-2">
      <span className="text-label font-medium" aria-hidden>
        {label}
      </span>
      <ChoiceChips
        label={label}
        value={value}
        onChange={onChange}
        options={others.map((c) => ({ value: c.id, label: title(c) }))}
      />
    </div>
  );
}

function TransferForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.actions");
  const { loc, fail } = usePos();
  const { transfer } = useCheckMutations(loc, check.id);
  const [target, setTarget] = useState("");
  const [items, setItems] = useState<string[]>([]);
  const movable = check.items.filter((i) => ["unsent", "held", "sent"].includes(i.status));
  return (
    <div className="flex flex-col gap-4">
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-label font-medium">{t("pickItems")}</legend>
        {movable.map((i) => (
          <label key={i.id} className="flex min-h-12 items-center gap-3 rounded-md border border-border px-3">
            <input
              type="checkbox"
              className="size-5"
              checked={items.includes(i.id)}
              onChange={(e) => setItems((s) => (e.target.checked ? [...s, i.id] : s.filter((x) => x !== i.id)))}
            />
            <span className="flex-1">{t("itemLine", { qty: i.quantity, name: i.name })}</span>
          </label>
        ))}
      </fieldset>
      <OtherChecks check={check} value={target} onChange={setTarget} label={t("moveTo")} />
      <Button
        variant="primary"
        size="lg"
        disabled={!target || !items.length}
        loading={transfer.isPending}
        onClick={() =>
          transfer.mutate(
            { targetCheckId: target, itemIds: items },
            {
              onSuccess: () => {
                toast({ tone: "success", title: t("moved", { count: items.length }) });
                onDone();
              },
              onError: fail,
            },
          )
        }
      >
        {t("moveItems", { count: items.length })}
      </Button>
    </div>
  );
}

function MergeForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.actions");
  const { loc, fail } = usePos();
  const { merge } = useCheckMutations(loc, check.id);
  const [other, setOther] = useState("");
  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted">{t("mergeBody")}</p>
      <OtherChecks check={check} value={other} onChange={setOther} label={t("mergeFrom")} />
      <Button
        variant="primary"
        size="lg"
        disabled={!other}
        loading={merge.isPending}
        onClick={() => merge.mutate(other, { onSuccess: onDone, onError: fail })}
      >
        {t("merge")}
      </Button>
    </div>
  );
}

function ServerForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.actions");
  const { loc, fail } = usePos();
  const { setServer } = useCheckMutations(loc, check.id);
  const openChecks = useOpenChecks(loc).checks;
  const servers = useServers(loc, openChecks).filter((s) => s.id !== check.server_id);
  const [server, setServerId] = useState(0);
  return (
    <div className="flex flex-col gap-4">
      {servers.length ? (
        <ChoiceChips
          label={t("newServer")}
          value={server}
          onChange={setServerId}
          options={servers.map((s) => ({ value: s.id, label: s.name }))}
        />
      ) : (
        <p className="text-muted">{t("noServers")}</p>
      )}
      <Button
        variant="primary"
        size="lg"
        disabled={!server}
        loading={setServer.isPending}
        onClick={() => setServer.mutate(server, { onSuccess: onDone, onError: fail })}
      >
        {t("handOver")}
      </Button>
    </div>
  );
}

function VoidCheckForm({ check, onDone }: { check: Check; onDone: () => void }) {
  const t = useTranslations("pos.actions");
  const { loc, approve, fail } = usePos();
  const title = useCheckTitle();
  const { action } = useCheckMutations(loc, check.id);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const sent = check.items.some((i) => i.status === "sent");
  const submit = async () => {
    if (sent && !reason) return setError(t("pickReason"));
    try {
      const done = await approve(
        "orders.void_sent_item",
        (token) => action.mutateAsync({ action: "void", reason, token }),
        t("voidApproval", { title: title(check) }),
      );
      if (done) onDone();
    } catch (e) {
      fail(e);
    }
  };
  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted">{t("voidBody", { title: title(check) })}</p>
      <ReasonPicker kind="void" label={t("reason")} value={reason} onChange={setReason} />
      {error ? (
        <p role="alert" className="text-label text-danger">
          {error}
        </p>
      ) : null}
      <Button variant="danger" size="lg" loading={action.isPending} onClick={() => void submit()}>
        {t("voidCheck", { title: title(check) })}
      </Button>
    </div>
  );
}
