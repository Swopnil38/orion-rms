"use client";

import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Stepper, TextAreaField } from "@/components/floor/fields";
import { QUOTE_PRESETS } from "@/components/floor/reservation-logic";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { WaitlistWrite } from "@/lib/api/floor";
import { cn } from "@/lib/cn";

/** FOH-04 add a walk-in: name, phone (for SMS), party size, quoted wait, notes. */
export function WaitlistForm({
  initial,
  onSubmit,
  onCancel,
}: {
  initial?: { name?: string; phone?: string };
  onSubmit: (input: WaitlistWrite) => void;
  onCancel: () => void;
}) {
  const t = useTranslations("fohWaitlist");
  const tc = useTranslations("common");
  const [name, setName] = useState(initial?.name ?? "");
  const [phone, setPhone] = useState(initial?.phone ?? "");
  const [size, setSize] = useState(2);
  const [quoted, setQuoted] = useState(15);
  const [notes, setNotes] = useState("");
  const [nameError, setNameError] = useState<string | undefined>();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setNameError(t("nameRequired"));
      return;
    }
    onSubmit({ name: name.trim(), phone: phone.trim(), party_size: size, quoted_minutes: quoted, notes: notes.trim() });
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <Input
        label={t("name")}
        value={name}
        onChange={(e) => {
          setName(e.target.value);
          setNameError(undefined);
        }}
        maxLength={120}
        autoComplete="off"
        required
        error={nameError}
      />
      <Input
        label={t("phone")}
        type="tel"
        value={phone}
        onChange={(e) => setPhone(e.target.value)}
        maxLength={32}
        autoComplete="off"
        helper={t("phoneHelp")}
      />
      <Stepper
        label={t("partySize")}
        value={size}
        onChange={setSize}
        max={100}
        decrementLabel={t("fewer")}
        incrementLabel={t("more")}
      />
      <fieldset>
        <legend className="mb-2 text-label font-medium">{t("quotedWait")}</legend>
        <div className="grid grid-cols-4 gap-2">
          {QUOTE_PRESETS.map((minutes) => (
            <label
              key={minutes}
              className={cn(
                "flex h-14 cursor-pointer items-center justify-center rounded-sm border font-semibold",
                "has-focus-visible:outline-2 has-focus-visible:outline-focus",
                quoted === minutes ? "border-primary bg-surface-sunken" : "border-border-strong",
              )}
            >
              <input
                type="radio"
                name="quoted"
                className="sr-only"
                checked={quoted === minutes}
                onChange={() => setQuoted(minutes)}
              />
              {t("minutes", { minutes })}
            </label>
          ))}
        </div>
      </fieldset>
      <TextAreaField label={t("notes")} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={200} />
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{tc("cancel")}</Button>
        <Button type="submit" variant="primary">
          {t("addSubmit")}
        </Button>
      </div>
    </form>
  );
}
