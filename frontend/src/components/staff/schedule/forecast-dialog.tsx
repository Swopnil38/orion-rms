"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { formatMinorForInput, MoneyInput, parseMoneyInput } from "@/components/staff/money-input";
import { fieldError, FormLevelError } from "@/components/staff/query-state";
import { useLocationFormat } from "@/components/staff/use-location-format";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { useSetForecast } from "@/lib/api/staff";
import type { Money } from "@/lib/format";
import { useSurface } from "@/lib/surface";

/** Manual weekly sales forecast (R1) that labor % is measured against (STF-03). */
export function ForecastDialog({
  open,
  onOpenChange,
  week,
  current,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  week: string;
  current: Money | null;
}) {
  const t = useTranslations("staffSchedule");
  const tc = useTranslations("common");
  const fmt = useLocationFormat();
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("forecastTitle", { week: fmt.date(week) })}
      description={t("forecastHint")}
      closeLabel={tc("close")}
    >
      {open ? <ForecastForm week={week} current={current} onDone={() => onOpenChange(false)} /> : null}
    </Dialog>
  );
}

function ForecastForm({ week, current, onDone }: { week: string; current: Money | null; onDone: () => void }) {
  const t = useTranslations("staffSchedule");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const save = useSetForecast(location.id);
  const [text, setText] = useState(
    current && current.amount ? formatMinorForInput(current.amount, location.currency) : "",
  );
  const [error, setError] = useState<string | undefined>();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const amount = parseMoneyInput(text, location.currency);
    if (amount === null) {
      setError(t("forecastInvalid"));
      return;
    }
    setError(undefined);
    save.mutate(
      { week, forecast_sales: { amount, currency: location.currency } },
      {
        onSuccess: () => {
          toast({ tone: "success", title: t("forecastSaved") });
          onDone();
        },
      },
    );
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <MoneyInput
        currency={location.currency}
        label={t("forecastLabel")}
        value={text}
        onChange={(e) => setText(e.target.value)}
        error={error ?? fieldError(save.error, "forecast_sales")}
        helper={t("forecastHelp")}
        autoFocus
      />
      <FormLevelError error={save.error} shownFields={["forecast_sales"]} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone}>
          {tc("cancel")}
        </Button>
        <Button type="submit" variant="primary" loading={save.isPending}>
          {t("saveForecast")}
        </Button>
      </div>
    </form>
  );
}
