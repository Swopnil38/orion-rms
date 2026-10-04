"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { AuthCard } from "@/components/auth/auth-card";
import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { usePasswordResetRequest } from "@/lib/api/hooks";

export default function ForgotPasswordPage() {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const request = usePasswordResetRequest();
  const [email, setEmail] = useState("");

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    request.mutate(email);
  };

  return (
    <AuthCard title={t("forgotTitle")} description={t("forgotDescription")}>
      {request.isSuccess ? (
        <p role="status" className="rounded-sm bg-success-bg p-3 text-body text-success">
          {t("resetSent")}
        </p>
      ) : (
        <form onSubmit={onSubmit} className="flex flex-col gap-4">
          <FormError
            error={request.error}
            fallback={tc("errorGeneric")}
            referenceLabel={(id) => tc("reference", { id })}
          />
          <Input
            label={t("email")}
            type="email"
            required
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Button type="submit" variant="primary" fullWidth loading={request.isPending}>
            {t("sendResetLink")}
          </Button>
        </form>
      )}
      <Link href="/login" className="mt-4 block text-center text-label text-muted underline-offset-4 hover:underline">
        {t("backToSignIn")}
      </Link>
    </AuthCard>
  );
}
