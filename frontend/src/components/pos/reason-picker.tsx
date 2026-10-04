"use client";

import { useTranslations } from "next-intl";

import { Spinner } from "@/components/ui/spinner";
import { useReasonCodes } from "@/lib/api/orders";

import { usePos } from "./pos-context";
import { ChoiceChips } from "./stepper";

/** Reason codes of one kind (void, comp, discount, refund, pay_out) as one-tap chips (POS-05). */
export function ReasonPicker({
  kind,
  value,
  onChange,
  label,
}: {
  kind: "void" | "comp" | "discount" | "refund" | "pay_out";
  value: string;
  onChange: (reason: string) => void;
  label: string;
}) {
  const t = useTranslations("pos.reasons");
  const tc = useTranslations("common");
  const { loc } = usePos();
  const reasons = useReasonCodes(loc);
  const options = (reasons.data ?? [])
    .filter((r) => r.kind === kind && r.is_active)
    .map((r) => ({ value: r.label, label: r.label }));
  return (
    <div className="flex flex-col gap-2">
      <span className="text-label font-medium" aria-hidden>
        {label}
      </span>
      {reasons.isPending && !reasons.data ? (
        <Spinner label={tc("loading")} />
      ) : options.length ? (
        <ChoiceChips label={label} value={value} onChange={onChange} options={options} />
      ) : (
        <p className="text-label text-muted">{t("none")}</p>
      )}
    </div>
  );
}
