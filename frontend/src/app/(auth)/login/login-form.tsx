"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { AuthCard } from "@/components/auth/auth-card";
import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useLogin } from "@/lib/api/hooks";

/** Only same-site relative paths are followed after sign-in. */
export function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

export function LoginForm() {
  const t = useTranslations("auth");
  const tc = useTranslations("common");
  const router = useRouter();
  const params = useSearchParams();
  const login = useLogin();

  const schema = z.object({
    email: z.email(t("emailInvalid")),
    password: z.string().min(1, t("passwordRequired")),
  });
  type Values = z.infer<typeof schema>;
  const form = useForm<Values>({ resolver: zodResolver(schema), mode: "onBlur" });

  const onSubmit = form.handleSubmit((values) =>
    login.mutate(values, {
      onSuccess: (session) => {
        const next = safeNext(params.get("next"));
        if (next) router.replace(next);
        else if (session.locations.length === 1) router.replace(`/m/${session.locations[0].location.id}`);
        else router.replace("/locations");
      },
    }),
  );

  return (
    <AuthCard title={t("signInTitle")} description={t("signInDescription")}>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <FormError error={login.error} fallback={tc("errorGeneric")} referenceLabel={(id) => tc("reference", { id })} />
        <Input
          label={t("email")}
          type="email"
          autoComplete="username"
          error={form.formState.errors.email?.message}
          {...form.register("email")}
        />
        <Input
          label={t("password")}
          type="password"
          autoComplete="current-password"
          error={form.formState.errors.password?.message}
          {...form.register("password")}
        />
        <Button type="submit" variant="primary" fullWidth loading={login.isPending}>
          {login.isPending ? t("signingIn") : t("signIn")}
        </Button>
        <Link href="/forgot-password" className="self-center text-label text-muted underline-offset-4 hover:underline">
          {t("forgotPassword")}
        </Link>
      </form>
    </AuthCard>
  );
}
