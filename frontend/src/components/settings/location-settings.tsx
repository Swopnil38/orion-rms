"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { CheckboxField } from "@/components/ui/checkbox-field";
import { Input } from "@/components/ui/input";
import { SectionToolbar } from "@/components/ui/section-toolbar";
import { toast } from "@/components/ui/toast";
import { useUpdateLocationProfile } from "@/lib/api/settings";
import { useCan, useSurface } from "@/lib/surface";

/** PLT-01: the location's timezone, currency and business-day cutoff (and contact details). */
export function LocationSettings({ locationId }: { locationId: string }) {
  const t = useTranslations("settingsAdmin");
  const tc = useTranslations("common");
  const canEdit = useCan("location.manage");
  const { location } = useSurface();
  const save = useUpdateLocationProfile(locationId);
  const [name, setName] = useState(location.name);
  const [timezone, setTimezone] = useState(location.timezone);
  const [currency, setCurrency] = useState(location.currency);
  const [cutoff, setCutoff] = useState(location.business_day_cutoff.slice(0, 5));
  const [address, setAddress] = useState(location.address);
  const [phone, setPhone] = useState(location.phone);
  const [includeTax, setIncludeTax] = useState(location.prices_include_tax);
  const [errors, setErrors] = useState<Record<string, string | undefined>>({});

  const validTimezone = (value: string) => {
    try {
      new Intl.DateTimeFormat("en", { timeZone: value });
      return true;
    } catch {
      return false;
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next = {
      name: name.trim() ? undefined : t("locNameRequired"),
      timezone: validTimezone(timezone.trim()) ? undefined : t("locTimezoneInvalid"),
      currency: /^[A-Za-z]{3}$/.test(currency.trim()) ? undefined : t("locCurrencyInvalid"),
      cutoff: cutoff ? undefined : t("locCutoffRequired"),
    };
    setErrors(next);
    if (Object.values(next).some(Boolean)) return;
    save.mutate(
      {
        name: name.trim(),
        timezone: timezone.trim(),
        currency: currency.trim().toUpperCase(),
        business_day_cutoff: `${cutoff}:00`,
        prices_include_tax: includeTax,
        address: address.trim(),
        phone: phone.trim(),
      },
      { onSuccess: () => toast({ tone: "success", title: t("locSaved") }) },
    );
  };

  return (
    <section className="flex flex-col gap-4">
      <SectionToolbar title={t("locationTitle")} description={t("locationHelp")} />
      <Card>
        <form onSubmit={submit} noValidate className="grid max-w-2xl gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Input
              label={t("locName")}
              value={name}
              disabled={!canEdit}
              error={errors.name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <Input
            label={t("locTimezone")}
            value={timezone}
            disabled={!canEdit}
            error={errors.timezone}
            onChange={(e) => setTimezone(e.target.value)}
          />
          <Input
            label={t("locCurrency")}
            value={currency}
            maxLength={3}
            disabled={!canEdit}
            error={errors.currency}
            onChange={(e) => setCurrency(e.target.value)}
          />
          <Input
            label={t("locCutoff")}
            helper={t("locCutoffHelp")}
            type="time"
            value={cutoff}
            disabled={!canEdit}
            error={errors.cutoff}
            onChange={(e) => setCutoff(e.target.value)}
          />
          <Input label={t("locPhone")} value={phone} disabled={!canEdit} onChange={(e) => setPhone(e.target.value)} />
          <div className="sm:col-span-2">
            <Input
              label={t("locAddress")}
              value={address}
              disabled={!canEdit}
              onChange={(e) => setAddress(e.target.value)}
            />
          </div>
          <div className="sm:col-span-2">
            <CheckboxField
              label={t("locPricesIncludeTax")}
              checked={includeTax}
              disabled={!canEdit}
              onChange={(e) => setIncludeTax(e.target.checked)}
            />
          </div>
          {canEdit ? (
            <div className="flex flex-col gap-2 sm:col-span-2">
              <div>
                <Button type="submit" variant="primary" loading={save.isPending}>
                  {t("save")}
                </Button>
              </div>
              <FormError
                error={save.error}
                fallback={tc("errorGeneric")}
                referenceLabel={(id) => tc("reference", { id })}
              />
            </div>
          ) : null}
        </form>
      </Card>
    </section>
  );
}
