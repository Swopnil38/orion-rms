"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { AuthCard } from "@/components/auth/auth-card";
import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useLogin, useMfaEnroll, useMfaEnrollConfirm, useMfaVerify } from "@/lib/api/hooks";

/** Only same-site relative paths are followed after sign-in. */
export function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

type Session = ReturnType<typeof useLogin>["data"];

function useAfterSignIn() {
  const router = useRouter();
  const params = useSearchParams();
  return (session: NonNullable<Session>) => {
    const next = safeNext(params.get("next"));
    if (next) router.replace(next);
    else if (session.locations.length === 1) router.replace(`/m/${session.locations[0].location.id}`);
    else router.replace("/locations");
  };
}

function MfaVerifyStep({ onDone }: { onDone: (session: NonNullable<Session>) => void }) {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const verify = useMfaVerify();
  const [recovery, setRecovery] = useState(false);
  const schema = z.object({
    value: recovery
      ? z.string().min(1, t("mfaRecoveryRequired"))
      : z.string().regex(/^\s*\d{3}\s?\d{3}\s*$/, t("mfaCodeInvalid")),
  });
  const form = useForm<{ value: string }>({ resolver: zodResolver(schema), mode: "onBlur" });
  const onSubmit = form.handleSubmit(({ value }) =>
    verify.mutate(recovery ? { recovery_code: value.trim() } : { code: value.trim() }, { onSuccess: onDone }),
  );
  return (
    <AuthCard title={t("mfaVerifyTitle")} description={t("mfaVerifyDescription")}>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <FormError
          error={verify.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        <Input
          className="h-12"
          label={recovery ? t("mfaRecoveryCode") : t("mfaCode")}
          inputMode={recovery ? "text" : "numeric"}
          autoComplete="one-time-code"
          error={form.formState.errors.value?.message}
          {...form.register("value")}
        />
        <Button type="submit" variant="primary" size="lg" fullWidth loading={verify.isPending}>
          {verify.isPending ? t("mfaVerifying") : t("mfaVerify")}
        </Button>
        <Button
          type="button"
          variant="ghost"
          onClick={() => {
            setRecovery(!recovery);
            form.reset({ value: "" });
          }}
        >
          {recovery ? t("mfaUseCode") : t("mfaUseRecovery")}
        </Button>
      </form>
    </AuthCard>
  );
}

function MfaEnrollStep({ onDone }: { onDone: (session: NonNullable<Session>) => void }) {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const enroll = useMfaEnroll();
  const confirm = useMfaEnrollConfirm();
  const schema = z.object({ code: z.string().regex(/^\s*\d{3}\s?\d{3}\s*$/, t("mfaCodeInvalid")) });
  const form = useForm<{ code: string }>({ resolver: zodResolver(schema), mode: "onBlur" });
  const onSubmit = form.handleSubmit(({ code }) => confirm.mutate({ code: code.trim() }));

  if (confirm.data) {
    const confirmed = confirm.data;
    return (
      <AuthCard title={t("mfaRecoveryTitle")} description={t("mfaRecoveryDescription")}>
        <ul className="grid grid-cols-2 gap-2 font-mono text-body">
          {confirmed.recovery_codes.map((code) => (
            <li key={code}>{code}</li>
          ))}
        </ul>
        <Button variant="primary" fullWidth onClick={() => onDone(confirmed.session)}>
          {t("mfaContinue")}
        </Button>
      </AuthCard>
    );
  }

  return (
    <AuthCard title={t("mfaEnrollTitle")} description={t("mfaEnrollDescription")}>
      <div className="flex flex-col gap-4">
        <FormError
          error={enroll.error ?? confirm.error}
          fallback={tc("errorGeneric")}
          referenceLabel={(id) => tc("reference", { id })}
        />
        {enroll.data ? (
          <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
            <p className="text-label text-muted">{t("mfaSecret")}</p>
            <code className="break-all text-body">{enroll.data.secret}</code>
            <a href={enroll.data.otpauth_uri} className="text-label text-muted underline">
              {t("mfaUri")}
            </a>
            <Input
              className="h-12"
              label={t("mfaCode")}
              inputMode="numeric"
              autoComplete="one-time-code"
              error={form.formState.errors.code?.message}
              {...form.register("code")}
            />
            <Button type="submit" variant="primary" size="lg" fullWidth loading={confirm.isPending}>
              {confirm.isPending ? t("mfaConfirming") : t("mfaConfirm")}
            </Button>
          </form>
        ) : (
          <Button variant="primary" fullWidth loading={enroll.isPending} onClick={() => enroll.mutate()}>
            {enroll.isPending ? t("mfaStarting") : t("mfaStart")}
          </Button>
        )}
      </div>
    </AuthCard>
  );
}

export function LoginForm() {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const login = useLogin();
  const afterSignIn = useAfterSignIn();

  const schema = z.object({
    email: z.email(t("emailInvalid")),
    password: z.string().min(1, t("passwordRequired")),
  });
  type Values = z.infer<typeof schema>;
  const form = useForm<Values>({ resolver: zodResolver(schema), mode: "onBlur" });

  const onSubmit = form.handleSubmit((values) =>
    login.mutate(values, {
      onSuccess: (session) => {
        if (!session.mfa.pending) afterSignIn(session);
      },
    }),
  );

  // Password accepted but a second step is owed (PLT-02): code entry, or enrollment first.
  if (login.data?.mfa.pending === "verify") return <MfaVerifyStep onDone={afterSignIn} />;
  if (login.data?.mfa.pending === "enroll") return <MfaEnrollStep onDone={afterSignIn} />;

  return (
    <AuthCard title={t("signInTitle")} description={t("signInDescription")}>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <FormError error={login.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
        <Input
          className="h-12"
          label={t("email")}
          type="email"
          autoComplete="username"
          error={form.formState.errors.email?.message}
          {...form.register("email")}
        />
        <Input
          className="h-12"
          label={t("password")}
          type="password"
          autoComplete="current-password"
          error={form.formState.errors.password?.message}
          {...form.register("password")}
        />
        <Button type="submit" variant="primary" size="lg" fullWidth loading={login.isPending}>
          {login.isPending ? t("signingIn") : t("signIn")}
        </Button>
        <Link href="/forgot-password" className="self-center text-label text-muted underline-offset-4 hover:underline">
          {t("forgotPassword")}
        </Link>
      </form>
    </AuthCard>
  );
}
