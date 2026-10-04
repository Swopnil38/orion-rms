"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { FormError } from "@/components/auth/form-error";
import { CheckboxField, TextAreaField } from "@/components/floor/fields";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import { useCreateGuest, useUpdateGuest, type GuestDetail, type GuestWrite } from "@/lib/api/guests";
import { useSurface } from "@/lib/surface";

import { TagInput } from "./tag-input";

/** GST-01 create or edit a guest: name, contact, notes, allergies, tags, marketing consent. */
export function GuestForm({
  guest,
  disabled = false,
  onSaved,
  onCancel,
}: {
  guest?: GuestDetail;
  disabled?: boolean;
  onSaved: (guest: GuestDetail) => void;
  onCancel?: () => void;
}) {
  const t = useTranslations("fohGuests");
  const tc = useTranslations("common");
  const { location } = useSurface();
  const create = useCreateGuest(location.id);
  const update = useUpdateGuest(location.id);
  const mutation = guest ? update : create;
  const [values, setValues] = useState<Required<GuestWrite>>({
    first_name: guest?.first_name ?? "",
    last_name: guest?.last_name ?? "",
    phone: guest?.phone ?? "",
    email: guest?.email ?? "",
    notes: guest?.notes ?? "",
    allergies: guest?.allergies ?? [],
    tags: guest?.tags ?? [],
    marketing_consent: guest?.marketing_consent ?? false,
  });
  const fields = mutation.error instanceof ApiError ? mutation.error.fields : {};
  const err = (key: string) => fields[key]?.join(" ");
  const set = <K extends keyof GuestWrite>(key: K, value: Required<GuestWrite>[K]) =>
    setValues((v) => ({ ...v, [key]: value }));
  const empty = !values.first_name.trim() && !values.last_name.trim() && !values.phone.trim() && !values.email.trim();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = {
      ...values,
      first_name: values.first_name.trim(),
      last_name: values.last_name.trim(),
      phone: values.phone.trim(),
      email: values.email.trim(),
    };
    if (guest) update.mutate({ id: guest.id, body }, { onSuccess: onSaved });
    else create.mutate(body, { onSuccess: onSaved });
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <fieldset disabled={disabled} className="flex flex-col gap-4">
        {Object.keys(fields).length === 0 ? (
          <FormError
            error={mutation.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            label={t("firstName")}
            value={values.first_name}
            maxLength={80}
            autoComplete="off"
            onChange={(e) => set("first_name", e.target.value)}
            error={err("first_name")}
          />
          <Input
            label={t("lastName")}
            value={values.last_name}
            maxLength={80}
            autoComplete="off"
            onChange={(e) => set("last_name", e.target.value)}
            error={err("last_name")}
          />
          <Input
            label={t("phone")}
            type="tel"
            value={values.phone}
            maxLength={32}
            autoComplete="off"
            onChange={(e) => set("phone", e.target.value)}
            error={err("phone")}
          />
          <Input
            label={t("email")}
            type="email"
            value={values.email}
            autoComplete="off"
            onChange={(e) => set("email", e.target.value)}
            error={err("email")}
          />
        </div>
        <TagInput
          label={t("allergies")}
          value={values.allergies}
          onChange={(tags) => set("allergies", tags)}
          removeLabel={(tag) => t("removeAllergy", { tag })}
          helper={t("allergiesHelp")}
          tone="danger"
        />
        <TagInput
          label={t("tags")}
          value={values.tags}
          onChange={(tags) => set("tags", tags)}
          removeLabel={(tag) => t("removeTag", { tag })}
          helper={t("tagsHelp")}
        />
        <TextAreaField
          label={t("notes")}
          value={values.notes}
          onChange={(e) => set("notes", e.target.value)}
          error={err("notes")}
        />
        <CheckboxField
          label={t("marketingConsent")}
          checked={values.marketing_consent}
          onChange={(v) => set("marketing_consent", v)}
        />
      </fieldset>
      {!disabled ? (
        <div className="flex justify-end gap-2">
          {onCancel ? <Button onClick={onCancel}>{tc("cancel")}</Button> : null}
          <Button type="submit" variant="primary" loading={mutation.isPending} disabled={empty}>
            {guest ? t("save") : t("create")}
          </Button>
        </div>
      ) : null}
    </form>
  );
}
