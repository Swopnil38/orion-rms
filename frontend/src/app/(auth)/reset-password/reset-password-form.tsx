"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { AuthCard } from "@/components/auth/auth-card";
import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import { usePasswordResetConfirm } from "@/lib/api/hooks";

export function ResetPasswordForm() {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const params = useSearchParams();
  const confirm = usePasswordResetConfirm();
  const [password, setPassword] = useState("");
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    confirm.mutate({ uid, token, new_password: password });
  };

  const fieldError = confirm.error instanceof ApiError ? confirm.error.fields.new_password?.join(" ") : undefined;

  return (
    <AuthCard title={t("resetTitle")}>
      {confirm.isSuccess ? (
        <p role="status" className="rounded-sm bg-success-bg p-3 text-body text-success">
          {t("passwordChanged")}
        </p>
      ) : !uid || !token ? (
        <p role="alert" className="rounded-sm bg-danger-bg p-3 text-body text-danger">
          {t("resetLinkInvalid")}
        </p>
      ) : (
        <form onSubmit={onSubmit} className="flex flex-col gap-4">
          {!fieldError ? (
            <FormError
              error={confirm.error}
              fallback={tc("errorGeneric")}
              referenceLabel={(id) => tc("reference", { id })}
            />
          ) : null}
          <Input
            label={t("newPassword")}
            type="password"
            autoComplete="new-password"
            required
            minLength={10}
            helper={t("newPasswordHelp")}
            error={fieldError}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" variant="primary" fullWidth loading={confirm.isPending}>
            {t("savePassword")}
          </Button>
        </form>
      )}
      <Link href="/login" className="mt-4 block text-center text-label text-muted underline-offset-4 hover:underline">
        {t("backToSignIn")}
      </Link>
    </AuthCard>
  );
}
