"use client";

import { ProhibitIcon, TrashIcon } from "@phosphor-icons/react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MoneyText } from "@/components/ui/money";
import { Sheet } from "@/components/ui/sheet";
import { toast } from "@/components/ui/toast";
import { useCheckMutations, useDiscounts, type Check, type OrderItem } from "@/lib/api/orders";

import { COURSES } from "./courses";
import { usePos } from "./pos-context";
import { ReasonPicker } from "./reason-picker";
import { ChoiceChips, Stepper } from "./stepper";

/** One line: change or remove it before it's sent; void, comp or discount it after (POS-05, J-03). */
export function LineSheet({
  check,
  item,
  syncing,
  onClose,
}: {
  check: Check;
  item: OrderItem | null;
  syncing: boolean;
  onClose: () => void;
}) {
  const tc = useTranslations("common");
  const t = useTranslations("pos.line");
  return (
    <Sheet
      open={item !== null}
      onOpenChange={(open) => !open && onClose()}
      title={item ? t("title", { qty: item.quantity, name: item.name }) : ""}
      description={item ? t(`status.${item.status}`) : undefined}
      closeLabel={tc("close")}
    >
      {item ? <LineBody key={item.id} check={check} item={item} live={!syncing} onClose={onClose} /> : null}
    </Sheet>
  );
}

function LineBody({
  check,
  item,
  live,
  onClose,
}: {
  check: Check;
  item: OrderItem;
  live: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("pos.line");
  const { queue } = usePos();
  const pending = item.status === "unsent" || item.status === "held";
  const active = pending || item.status === "sent";
  return (
    <div className="flex flex-col gap-8">
      {item.modifiers.length ? <p className="text-muted">{item.modifiers.map((m) => m.name).join(", ")}</p> : null}
      {pending ? <EditLine check={check} item={item} onClose={onClose} /> : null}
      {pending ? (
        <Button
          variant="danger"
          size="lg"
          icon={<TrashIcon aria-hidden weight="bold" className="size-5" />}
          onClick={() => {
            queue.removeItem(check.id, check.table_label, item.id);
            onClose();
          }}
        >
          {t("remove")}
        </Button>
      ) : null}
      {item.status === "sent" ? <VoidLine check={check} item={item} live={live} onClose={onClose} /> : null}
      {active && !item.is_comp ? <CompOrDiscountLine check={check} item={item} live={live} onClose={onClose} /> : null}
      {item.status === "voided" ? (
        <p className="text-muted">{t("voidedBecause", { reason: item.void_reason })}</p>
      ) : null}
    </div>
  );
}

function EditLine({ check, item, onClose }: { check: Check; item: OrderItem; onClose: () => void }) {
  const t = useTranslations("pos.line");
  const to = useTranslations("pos.order");
  const { queue } = usePos();
  const [quantity, setQuantity] = useState(item.quantity);
  const [seat, setSeat] = useState(item.seat);
  const [course, setCourse] = useState(item.course);
  const [notes, setNotes] = useState(item.notes);
  const [allergy, setAllergy] = useState(item.allergy);
  const seats = Math.max(check.covers, item.seat);
  const changed: Record<string, string | number> = {};
  if (quantity !== item.quantity) changed.quantity = quantity;
  if (seat !== item.seat) changed.seat = seat;
  if (course !== item.course) changed.course = course;
  if (notes !== item.notes) changed.notes = notes.trim();
  if (allergy !== item.allergy) changed.allergy = allergy.trim();
  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        queue.updateItem(check.id, check.table_label, item.id, changed);
        onClose();
      }}
    >
      <Stepper
        label={t("quantity")}
        value={quantity}
        onChange={setQuantity}
        min={1}
        max={999}
        decreaseLabel={t("less")}
        increaseLabel={t("more")}
      />
      <div className="flex flex-col gap-2">
        <span className="text-label font-medium" aria-hidden>
          {to("seat")}
        </span>
        <ChoiceChips
          label={to("seat")}
          size="sm"
          value={seat}
          onChange={setSeat}
          options={[
            { value: 0, label: to("shared") },
            ...Array.from({ length: seats }, (_, i) => ({ value: i + 1, label: to("seatN", { n: i + 1 }) })),
          ]}
        />
      </div>
      <div className="flex flex-col gap-2">
        <span className="text-label font-medium" aria-hidden>
          {to("course")}
        </span>
        <ChoiceChips
          label={to("course")}
          size="sm"
          value={course}
          onChange={setCourse}
          options={COURSES.map((c) => ({ value: c, label: to(`courseName.${c}`) }))}
        />
      </div>
      <Input label={t("notes")} value={notes} maxLength={200} onChange={(e) => setNotes(e.target.value)} />
      <Input label={t("allergy")} value={allergy} maxLength={200} onChange={(e) => setAllergy(e.target.value)} />
      <Button type="submit" variant="primary" size="lg" disabled={Object.keys(changed).length === 0}>
        {t("save")}
      </Button>
    </form>
  );
}

function VoidLine({
  check,
  item,
  live,
  onClose,
}: {
  check: Check;
  item: OrderItem;
  live: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("pos.line");
  const { loc, approve, fail, online: connected } = usePos();
  const online = connected && live;
  const { voidItem } = useCheckMutations(loc, check.id);
  const [reason, setReason] = useState("");
  const [made, setMade] = useState<"made" | "not_made">("made");
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!reason) return setError(t("pickReason"));
    setError(null);
    try {
      const done = await approve(
        "orders.void_sent_item",
        (token) => voidItem.mutateAsync({ itemId: item.id, reason, wasMade: made === "made", token }),
        t("voidApproval", { qty: item.quantity, name: item.name, table: check.table_label || "—" }),
      );
      if (done) {
        toast({ tone: "success", title: t("voided", { name: item.name }) });
        onClose();
      }
    } catch (e) {
      fail(e);
    }
  };

  return (
    <section aria-labelledby="void-line" className="flex flex-col gap-4 rounded-md border border-border p-4">
      <h3 id="void-line" className="text-h3 font-semibold">
        {t("voidTitle")}
      </h3>
      <p className="text-label text-muted">{t("voidBody")}</p>
      <ReasonPicker kind="void" label={t("reason")} value={reason} onChange={setReason} />
      <div className="flex flex-col gap-2">
        <span className="text-label font-medium" aria-hidden>
          {t("wasMade")}
        </span>
        <ChoiceChips
          label={t("wasMade")}
          size="sm"
          value={made}
          onChange={setMade}
          options={[
            { value: "made", label: t("made") },
            { value: "not_made", label: t("notMade") },
          ]}
        />
      </div>
      {error ? (
        <p role="alert" className="text-label text-danger">
          {error}
        </p>
      ) : null}
      <Button
        variant="danger"
        size="lg"
        disabled={!online}
        loading={voidItem.isPending}
        icon={<ProhibitIcon aria-hidden weight="bold" className="size-5" />}
        onClick={() => void submit()}
      >
        {t("void", { qty: item.quantity, name: item.name })}
      </Button>
      {!online ? <p className="text-caption text-muted">{t("needsConnection")}</p> : null}
    </section>
  );
}

function CompOrDiscountLine({
  check,
  item,
  live,
  onClose,
}: {
  check: Check;
  item: OrderItem;
  live: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("pos.line");
  const { loc, approve, fail, online: connected } = usePos();
  const online = connected && live;
  const { discount } = useCheckMutations(loc, check.id);
  const discounts = (useDiscounts(loc).data ?? []).filter((d) => d.is_active && d.applies_to === "item");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  const comp = async () => {
    if (!reason) return setError(t("pickReason"));
    setError(null);
    try {
      const done = await approve(
        "orders.comp",
        (token) => discount.mutateAsync({ itemId: item.id, comp: true, reason, token }),
        t("compApproval", { name: item.name }),
      );
      if (done) onClose();
    } catch (e) {
      fail(e);
    }
  };

  const applyDiscount = async (id: string, name: string) => {
    try {
      const done = await approve(
        "orders.discount",
        (token) => discount.mutateAsync({ itemId: item.id, discountId: id, comp: false, reason, token }),
        t("discountApproval", { discount: name, name: item.name }),
      );
      if (done) onClose();
    } catch (e) {
      fail(e);
    }
  };

  return (
    <section aria-labelledby="comp-line" className="flex flex-col gap-4 rounded-md border border-border p-4">
      <h3 id="comp-line" className="text-h3 font-semibold">
        {t("compTitle")}
      </h3>
      <ReasonPicker kind="comp" label={t("reason")} value={reason} onChange={setReason} />
      {error ? (
        <p role="alert" className="text-label text-danger">
          {error}
        </p>
      ) : null}
      <Button size="lg" disabled={!online} loading={discount.isPending} onClick={() => void comp()}>
        {t("comp")}
      </Button>
      {discounts.length ? (
        <div className="flex flex-wrap gap-2">
          {discounts.map((d) => (
            <Button
              key={d.id}
              size="sm"
              disabled={!online || discount.isPending}
              onClick={() => void applyDiscount(d.id ?? "", d.name)}
            >
              {d.name}
            </Button>
          ))}
        </div>
      ) : null}
      <p className="text-caption text-muted">
        <MoneyText value={item.line_subtotal} />
      </p>
      {!online ? <p className="text-caption text-muted">{t("needsConnection")}</p> : null}
    </section>
  );
}
